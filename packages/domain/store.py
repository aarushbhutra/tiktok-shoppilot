"""Deterministic in-memory adapter used by the local first vertical slice and tests.

The API is deliberately shaped around expected versions and idempotency so the
Postgres repository can replace this adapter without changing workflow safety.
"""

from __future__ import annotations

from datetime import timedelta
from time import perf_counter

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


class StoreError(Exception):
    code = "store_error"


class NotFoundError(StoreError):
    code = "not_found"


class TenantAccessError(StoreError):
    code = "tenant_access_denied"


class VersionConflictError(StoreError):
    code = "version_conflict"


class InMemoryCommerceStore:
    def __init__(self) -> None:
        self._listings: dict[str, Listing] = {}
        self._inventory: dict[str, InventorySnapshot] = {}
        self._inventory_events: dict[str, InventorySyncResult] = {}
        self._orders: dict[str, Order] = {}
        self._refund_receipts_by_idempotency_key: dict[str, ToolReceipt] = {}
        self._campaigns: dict[str, Campaign] = {}
        self._campaign_receipts_by_idempotency_key: dict[str, ToolReceipt] = {}
        self._receipts_by_idempotency_key: dict[str, ToolReceipt] = {}

    def seed_listing(self, listing: Listing) -> None:
        self._listings[listing.listing_id] = listing

    def seed_inventory(self, snapshot: InventorySnapshot) -> None:
        self._inventory[snapshot.sku] = snapshot

    def seed_order(self, order: Order) -> None:
        self._orders[order.order_id] = order

    def get_order(self, *, tenant_id: str, order_id: str) -> Order:
        order = self._orders.get(order_id)
        if order is None:
            raise NotFoundError(f"order {order_id} was not found")
        if order.tenant_id != tenant_id:
            raise TenantAccessError("order belongs to another tenant")
        return order.model_copy(deep=True)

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
        prior = self._refund_receipts_by_idempotency_key.get(idempotency_key)
        if prior is not None:
            return prior.model_copy(update={"replayed": True})
        order = self.get_order(tenant_id=tenant_id, order_id=order_id)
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
        self._orders[order_id] = updated
        receipt = ToolReceipt(
            tool="issue_refund",
            tenant_id=tenant_id,
            entity_id=order_id,
            entity_version_before=order.version,
            entity_version_after=updated.version,
            idempotency_key=idempotency_key,
            postconditions={
                "refund_within_capture": updated.refunded_amount_cents
                <= updated.captured_amount_cents,
                "line_item_refunded_once": line_item_id in updated.refunded_line_item_ids,
            },
            latency_ms=0,
            reversible_until=utc_now() + timedelta(minutes=30),
        )
        self._refund_receipts_by_idempotency_key[idempotency_key] = receipt
        return receipt

    def create_campaign(self, *, plan: PromotionPlan, idempotency_key: str) -> ToolReceipt:
        prior = self._campaign_receipts_by_idempotency_key.get(idempotency_key)
        if prior is not None:
            return prior.model_copy(update={"replayed": True})
        assert_promotion_is_safe(plan)
        if any(
            campaign.tenant_id == plan.tenant_id
            and campaign.sku == plan.sku
            and campaign.starts_at < plan.ends_at
            and plan.starts_at < campaign.ends_at
            for campaign in self._campaigns.values()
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
        self._campaigns[campaign.campaign_id] = campaign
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
        self._campaign_receipts_by_idempotency_key[idempotency_key] = receipt
        return receipt

    def get_inventory(self, *, tenant_id: str, sku: str) -> InventorySnapshot:
        snapshot = self._inventory.get(sku)
        if snapshot is None:
            raise NotFoundError(f"inventory for {sku} was not found")
        if snapshot.tenant_id != tenant_id:
            raise TenantAccessError("inventory belongs to another tenant")
        return snapshot.model_copy(deep=True)

    def apply_inventory_event(self, *, event: InventorySyncEvent) -> InventorySyncResult:
        prior = self._inventory_events.get(event.event_id)
        if prior is not None:
            return prior.model_copy(update={"disposition": InventorySyncDisposition.DUPLICATE})

        current = self.get_inventory(tenant_id=event.tenant_id, sku=event.sku)
        if event.source_sequence <= current.last_source_sequence:
            result = InventorySyncResult(
                disposition=InventorySyncDisposition.STALE,
                snapshot=current,
                message="Ignored an out-of-order source snapshot without overwriting newer stock.",
            )
            self._inventory_events[event.event_id] = result
            return result.model_copy(deep=True)

        updated = current.model_copy(
            update={
                "available_quantity": event.available_quantity,
                "version": current.version + 1,
                "last_source_sequence": event.source_sequence,
                "updated_at": utc_now(),
            }
        )
        assert_inventory_snapshot_is_safe(updated)
        self._inventory[event.sku] = updated
        receipt = ToolReceipt(
            tool="apply_inventory_event",
            tenant_id=event.tenant_id,
            entity_id=event.sku,
            entity_version_before=current.version,
            entity_version_after=updated.version,
            idempotency_key=event.event_id,
            postconditions={"inventory_non_negative": updated.available_quantity >= 0},
            latency_ms=0,
        )
        result = InventorySyncResult(
            disposition=InventorySyncDisposition.APPLIED,
            snapshot=updated,
            receipt=receipt,
            message="Applied the newer source snapshot and recorded an idempotent receipt.",
        )
        self._inventory_events[event.event_id] = result
        return result.model_copy(deep=True)

    def get_listing(self, *, tenant_id: str, listing_id: str) -> Listing:
        listing = self._listings.get(listing_id)
        if listing is None:
            raise NotFoundError(f"listing {listing_id} was not found")
        if listing.tenant_id != tenant_id:
            raise TenantAccessError("listing belongs to another tenant")
        return listing.model_copy(deep=True)

    def list_rejected_listings(self, *, tenant_id: str) -> list[Listing]:
        return [
            listing.model_copy(deep=True)
            for listing in self._listings.values()
            if listing.tenant_id == tenant_id and listing.status is ListingStatus.REJECTED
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
        start = perf_counter()
        prior_receipt = self._receipts_by_idempotency_key.get(idempotency_key)
        if prior_receipt is not None:
            return prior_receipt.model_copy(update={"replayed": True})

        current = self.get_listing(tenant_id=tenant_id, listing_id=listing_id)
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
        self._listings[listing_id] = updated
        receipt = ToolReceipt(
            tool="update_listing",
            tenant_id=tenant_id,
            entity_id=listing_id,
            entity_version_before=current.version,
            entity_version_after=updated.version,
            idempotency_key=idempotency_key,
            postconditions={"listing_active": updated.status is ListingStatus.ACTIVE},
            latency_ms=int((perf_counter() - start) * 1000),
            reversible_until=utc_now() + timedelta(minutes=10),
        )
        self._receipts_by_idempotency_key[idempotency_key] = receipt
        return receipt
