"""Durable local snapshots of agent runs and their approval boundaries."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from sqlalchemy.pool import StaticPool
from sqlmodel import Field, Session, SQLModel, create_engine, select

from packages.domain.models import AgentRun, utc_now


class PersistedRun(SQLModel, table=True):
    run_id: str = Field(primary_key=True)
    tenant_id: str = Field(index=True)
    payload_json: str
    created_at: datetime = Field(index=True)
    updated_at: datetime = Field(index=True)


class RunStore:
    """Stores complete typed runs so an interrupted local process can resume safely."""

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

    def save(self, run: AgentRun) -> None:
        now = utc_now()
        with Session(self._engine) as session:
            persisted = session.get(PersistedRun, run.run_id)
            if persisted is None:
                session.add(
                    PersistedRun(
                        run_id=run.run_id,
                        tenant_id=run.tenant_id,
                        payload_json=run.model_dump_json(),
                        created_at=run.created_at,
                        updated_at=now,
                    )
                )
            else:
                persisted.tenant_id = run.tenant_id
                persisted.payload_json = run.model_dump_json()
                persisted.updated_at = now
                session.add(persisted)
            session.commit()

    def get(self, *, run_id: str) -> AgentRun | None:
        with Session(self._engine) as session:
            persisted = session.get(PersistedRun, run_id)
        return AgentRun.model_validate_json(persisted.payload_json) if persisted else None

    def prune_before(self, *, before: datetime) -> int:
        with Session(self._engine) as session:
            rows = session.exec(select(PersistedRun).where(PersistedRun.updated_at < before)).all()
            for row in rows:
                session.delete(row)
            session.commit()
        return len(rows)
