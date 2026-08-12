"""SQLModel document store for the synthetic commerce simulator.

The compact document layout keeps the domain contracts as Pydantic models while
making expected versions and idempotency durable on SQLite or PostgreSQL.
"""

from __future__ import annotations

from pathlib import Path
from time import perf_counter
from typing import Any

from sqlalchemy.pool import StaticPool
from sqlmodel import Field, Session, SQLModel, create_engine, select

from packages.domain.invariants import (
    assert_inventory_snapshot_is_safe,
    assert_promotion_is_safe,
    assert_refund_is_safe,
)
from packages.domain.models import (
    Campaign,
    InventorySnapshot,
    InventorySyncDisposition,
    InventorySyncEvent,
    InventorySyncResult,
    Listing,
    ListingPatch,
    ListingStatus,
    Order,
    PromotionPlan,
    ToolReceipt,
    utc_now,
)
from packages.domain.store import NotFoundError, TenantAccessError, VersionConflictError


class CommerceDocument(SQLModel, table=True):
    document_key: str = Field(primary_key=True)
    kind: str = Field(index=True)
    tenant_id: str = Field(index=True)
    payload_json: str


class IdempotencyDocument(SQLModel, table=True):
    key: str = Field(primary_key=True)
    payload_json: str


class SqlCommerceStore:
    def __init__(self, database_url: str) -> None:
        url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)
        engine_args: dict[str, object] = {}
        if url.startswith("sqlite"):
            engine_args["connect_args"] = {"check_same_thread": False}
            if url == "sqlite://":
                engine_args["poolclass"] = StaticPool
            if url.startswith("sqlite:///./"):
                Path(url.removeprefix("sqlite:///./")).parent.mkdir(parents=True, exist_ok=True)
        self._engine = create_engine(url, **engine_args)
        SQLModel.metadata.create_all(self._engine)

    @staticmethod
    def _key(kind: str, entity_id: str) -> str:
        return f"{kind}:{entity_id}"

    def _read(self, session: Session, *, kind: str, entity_id: str, model: type[Any]) -> Any:
        row = session.get(CommerceDocument, self._key(kind, entity_id))
        if row is None:
            raise NotFoundError(f"{kind} {entity_id} was not found")
        return model.model_validate_json(row.payload_json)

    def _write(
        self, session: Session, *, kind: str, entity_id: str, tenant_id: str, model: Any
    ) -> None:
        key = self._key(kind, entity_id)
        row = session.get(CommerceDocument, key)
        payload_json = model.model_dump_json()
        if row is None:
            session.add(
                CommerceDocument(
                    document_key=key,
                    kind=kind,
                    tenant_id=tenant_id,
                    payload_json=payload_json,
                )
            )
        else:
            row.tenant_id = tenant_id
            row.payload_json = payload_json
            session.add(row)

    def _receipt(self, session: Session, *, tool: str, idempotency_key: str) -> ToolReceipt | None:
        row = session.get(IdempotencyDocument, f"{tool}:{idempotency_key}")
        return None if row is None else ToolReceipt.model_validate_json(row.payload_json)

    def _record_receipt(self, session: Session, receipt: ToolReceipt) -> None:
        session.add(
            IdempotencyDocument(
                key=f"{receipt.tool}:{receipt.idempotency_key}",
                payload_json=receipt.model_dump_json(),
            )
        )

    @staticmethod
    def _tenant(model: Any, tenant_id: str, kind: str) -> None:
        if model.tenant_id != tenant_id:
            raise TenantAccessError(f"{kind} belongs to another tenant")

    def seed_listing(self, listing: Listing) -> None:
        with Session(self._engine) as session:
            self._write(
                session,
                kind="listing",
                entity_id=listing.listing_id,
                tenant_id=listing.tenant_id,
                model=listing,
            )
            session.commit()

    def seed_inventory(self, snapshot: InventorySnapshot) -> None:
        with Session(self._engine) as session:
            self._write(
                session,
                kind="inventory",
                entity_id=snapshot.sku,
                tenant_id=snapshot.tenant_id,
                model=snapshot,
            )
            session.commit()

    def seed_order(self, order: Order) -> None:
        with Session(self._engine) as session:
            self._write(
                session,
                kind="order",
                entity_id=order.order_id,
                tenant_id=order.tenant_id,
                model=order,
            )
            session.commit()

    def get_listing(self, *, tenant_id: str, listing_id: str) -> Listing:
        with Session(self._engine) as session:
            listing = self._read(session, kind="listing", entity_id=listing_id, model=Listing)
        self._tenant(listing, tenant_id, "listing")
        return listing

    def list_rejected_listings(self, *, tenant_id: str) -> list[Listing]:
        with Session(self._engine) as session:
            rows = session.exec(
                select(CommerceDocument).where(
                    CommerceDocument.kind == "listing", CommerceDocument.tenant_id == tenant_id
                )
            ).all()
        return [
            listing
            for row in rows
            if (listing := Listing.model_validate_json(row.payload_json)).status
            is ListingStatus.REJECTED
        ]

    def update_listing(
        self,
        *,
        tenant_id: str,
        listing_id: str,
        patch: ListingPatch,
        expected_version: int,
        idempotency_key: str,
    ) -> ToolReceipt:
        started = perf_counter()
        with Session(self._engine) as session:
            prior = self._receipt(session, tool="update_listing", idempotency_key=idempotency_key)
            if prior is not None:
                return prior.model_copy(update={"replayed": True})
            current = self._read(session, kind="listing", entity_id=listing_id, model=Listing)
            self._tenant(current, tenant_id, "listing")
            if current.version != expected_version:
                raise VersionConflictError(
                    f"listing {listing_id} expected version {expected_version}, found {current.version}"
                )
            updated = current.model_copy(
                update={
                    "title": patch.title if patch.title is not None else current.title,
                    "description": patch.description
                    if patch.description is not None
                    else current.description,
                    "category": patch.category if patch.category is not None else current.category,
                    "status": ListingStatus.ACTIVE,
                    "rejection_reason": None,
                    "version": current.version + 1,
                    "updated_at": utc_now(),
                }
            )
            receipt = ToolReceipt(
                tool="update_listing",
                tenant_id=tenant_id,
                entity_id=listing_id,
                entity_version_before=current.version,
                entity_version_after=updated.version,
                idempotency_key=idempotency_key,
                postconditions={"listing_active": True},
                latency_ms=int((perf_counter() - started) * 1000),
                reversible_until=utc_now(),
            )
            self._write(
                session, kind="listing", entity_id=listing_id, tenant_id=tenant_id, model=updated
            )
            self._record_receipt(session, receipt)
            session.commit()
        return receipt

    def get_inventory(self, *, tenant_id: str, sku: str) -> InventorySnapshot:
        with Session(self._engine) as session:
            snapshot = self._read(session, kind="inventory", entity_id=sku, model=InventorySnapshot)
        self._tenant(snapshot, tenant_id, "inventory")
        return snapshot

    def apply_inventory_event(self, *, event: InventorySyncEvent) -> InventorySyncResult:
        with Session(self._engine) as session:
            event_key = self._key("inventory_event", event.event_id)
            prior_row = session.get(CommerceDocument, event_key)
            if prior_row is not None:
                prior = InventorySyncResult.model_validate_json(prior_row.payload_json)
                return prior.model_copy(update={"disposition": InventorySyncDisposition.DUPLICATE})
            current = self._read(
                session, kind="inventory", entity_id=event.sku, model=InventorySnapshot
            )
            self._tenant(current, event.tenant_id, "inventory")
            if event.source_sequence <= current.last_source_sequence:
                result = InventorySyncResult(
                    disposition=InventorySyncDisposition.STALE,
                    snapshot=current,
                    message="Ignored an out-of-order source snapshot without overwriting newer stock.",
                )
                self._write(
                    session,
                    kind="inventory_event",
                    entity_id=event.event_id,
                    tenant_id=event.tenant_id,
                    model=result,
                )
                session.commit()
                return result
            updated = current.model_copy(
                update={
                    "available_quantity": event.available_quantity,
                    "version": current.version + 1,
                    "last_source_sequence": event.source_sequence,
                    "updated_at": utc_now(),
                }
            )
            assert_inventory_snapshot_is_safe(updated)
            receipt = ToolReceipt(
                tool="apply_inventory_event",
                tenant_id=event.tenant_id,
                entity_id=event.sku,
                entity_version_before=current.version,
                entity_version_after=updated.version,
                idempotency_key=event.event_id,
                postconditions={"inventory_non_negative": True},
                latency_ms=0,
            )
            result = InventorySyncResult(
                disposition=InventorySyncDisposition.APPLIED,
                snapshot=updated,
                receipt=receipt,
                message="Applied the newer source snapshot and recorded an idempotent receipt.",
            )
            self._write(
                session,
                kind="inventory",
                entity_id=event.sku,
                tenant_id=event.tenant_id,
                model=updated,
            )
            self._write(
                session,
                kind="inventory_event",
                entity_id=event.event_id,
                tenant_id=event.tenant_id,
                model=result,
            )
            session.commit()
        return result

    def get_order(self, *, tenant_id: str, order_id: str) -> Order:
        with Session(self._engine) as session:
            order = self._read(session, kind="order", entity_id=order_id, model=Order)
        self._tenant(order, tenant_id, "order")
        return order

    def issue_refund(
        self,
        *,
        tenant_id: str,
        order_id: str,
        line_item_id: str,
        amount_cents: int,
        expected_version: int,
        idempotency_key: str,
    ) -> ToolReceipt:
        with Session(self._engine) as session:
            prior = self._receipt(session, tool="issue_refund", idempotency_key=idempotency_key)
            if prior is not None:
                return prior.model_copy(update={"replayed": True})
            order = self._read(session, kind="order", entity_id=order_id, model=Order)
            self._tenant(order, tenant_id, "order")
            if order.version != expected_version:
                raise VersionConflictError(
                    f"order {order_id} expected version {expected_version}, found {order.version}"
                )
            assert_refund_is_safe(order=order, line_item_id=line_item_id, amount_cents=amount_cents)
            updated = order.model_copy(
                update={
                    "refunded_amount_cents": order.refunded_amount_cents + amount_cents,
                    "refunded_line_item_ids": order.refunded_line_item_ids | {line_item_id},
                    "version": order.version + 1,
                    "updated_at": utc_now(),
                }
            )
            receipt = ToolReceipt(
                tool="issue_refund",
                tenant_id=tenant_id,
                entity_id=order_id,
                entity_version_before=order.version,
                entity_version_after=updated.version,
                idempotency_key=idempotency_key,
                postconditions={"refund_within_capture": True, "line_item_refunded_once": True},
                latency_ms=0,
                reversible_until=utc_now(),
            )
            self._write(
                session, kind="order", entity_id=order_id, tenant_id=tenant_id, model=updated
            )
            self._record_receipt(session, receipt)
            session.commit()
        return receipt

    def create_campaign(self, *, plan: PromotionPlan, idempotency_key: str) -> ToolReceipt:
        with Session(self._engine) as session:
            prior = self._receipt(session, tool="create_campaign", idempotency_key=idempotency_key)
            if prior is not None:
                return prior.model_copy(update={"replayed": True})
            assert_promotion_is_safe(plan)
            campaigns = [
                Campaign.model_validate_json(row.payload_json)
                for row in session.exec(
                    select(CommerceDocument).where(
                        CommerceDocument.kind == "campaign",
                        CommerceDocument.tenant_id == plan.tenant_id,
                    )
                ).all()
            ]
            if any(
                campaign.sku == plan.sku
                and campaign.starts_at < plan.ends_at
                and plan.starts_at < campaign.ends_at
                for campaign in campaigns
            ):
                raise VersionConflictError(
                    "an incompatible campaign already overlaps this product schedule"
                )
            campaign = Campaign(
                campaign_id=f"campaign_{plan.plan_id.removeprefix('promotion_plan_')}",
                tenant_id=plan.tenant_id,
                sku=plan.sku,
                discount_basis_points=plan.discount_basis_points,
                budget_cents=plan.budget_cents,
                starts_at=plan.starts_at,
                ends_at=plan.ends_at,
                version=1,
            )
            receipt = ToolReceipt(
                tool="create_campaign",
                tenant_id=plan.tenant_id,
                entity_id=campaign.campaign_id,
                entity_version_before=1,
                entity_version_after=campaign.version,
                idempotency_key=idempotency_key,
                postconditions={"campaign_scheduled": True, "caps_enforced": True},
                latency_ms=0,
            )
            self._write(
                session,
                kind="campaign",
                entity_id=campaign.campaign_id,
                tenant_id=plan.tenant_id,
                model=campaign,
            )
            self._record_receipt(session, receipt)
            session.commit()
        return receipt
