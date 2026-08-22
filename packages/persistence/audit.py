"""Append-only, tenant-scoped audit persistence for local and Compose runs."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from sqlalchemy.pool import StaticPool
from sqlmodel import Field, Session, SQLModel, create_engine, select

from packages.domain.models import AuditEvent, RunStatus


class PersistedAuditEvent(SQLModel, table=True):
    event_id: str = Field(primary_key=True)
    run_id: str = Field(index=True)
    tenant_id: str = Field(index=True)
    actor_id: str
    status: str
    event_type: str
    detail: str
    created_at: datetime = Field(index=True)


class AuditStore:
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

    def record(self, event: AuditEvent) -> None:
        with Session(self._engine) as session:
            if session.get(PersistedAuditEvent, event.event_id) is None:
                session.add(
                    PersistedAuditEvent(
                        event_id=event.event_id,
                        run_id=event.run_id,
                        tenant_id=event.tenant_id,
                        actor_id=event.actor_id,
                        status=event.status.value,
                        event_type=event.event_type,
                        detail=event.detail,
                        created_at=event.created_at,
                    )
                )
                session.commit()

    def list_for_tenant(self, *, tenant_id: str, limit: int = 100) -> list[AuditEvent]:
        with Session(self._engine) as session:
            rows = session.exec(
                select(PersistedAuditEvent)
                .where(PersistedAuditEvent.tenant_id == tenant_id)
                .order_by(PersistedAuditEvent.created_at.desc())
                .limit(limit)
            ).all()
        return [
            AuditEvent(
                event_id=row.event_id,
                run_id=row.run_id,
                tenant_id=row.tenant_id,
                actor_id=row.actor_id,
                status=RunStatus(row.status),
                event_type=row.event_type,
                detail=row.detail,
                created_at=row.created_at,
            )
            for row in rows
        ]

    def prune_before(self, *, before: datetime) -> int:
        """Apply the local retention policy without touching current audit records."""
        with Session(self._engine) as session:
            rows = session.exec(
                select(PersistedAuditEvent).where(PersistedAuditEvent.created_at < before)
            ).all()
            for row in rows:
                session.delete(row)
            session.commit()
        return len(rows)
