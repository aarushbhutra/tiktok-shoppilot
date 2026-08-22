"""Local ShopPilot API entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from packages.agent.engine import RunService
from packages.agent.openrouter import ModelRegistry, OpenRouterClient
from packages.agent.planner import ListingPlanner
from packages.domain.models import utc_now
from packages.evals.service import EvaluationService
from packages.observability.tracing import LocalTraceStore
from packages.persistence.audit import AuditStore
from packages.persistence.commerce import SqlCommerceStore
from packages.persistence.runs import RunStore
from packages.retrieval.policy import validate_pgvector
from packages.tools.runtime import create_failure_registry

from services.api.app.config import get_settings
from services.api.app.routes import router


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.trace_store = LocalTraceStore()
    planner = ListingPlanner(trace_store=app.state.trace_store)
    if settings.openrouter_enabled:
        planner = ListingPlanner(
            OpenRouterClient(
                api_key=settings.openrouter_api_key,
                models=ModelRegistry(
                    low_risk=settings.openrouter_low_risk_model,
                    strong=settings.openrouter_strong_model,
                ),
            ),
            trace_store=app.state.trace_store,
        )
    app.state.audit_store = AuditStore(settings.audit_database_url)
    app.state.run_store = RunStore(settings.audit_database_url)
    retention_cutoff = utc_now() - timedelta(days=settings.retention_days)
    app.state.audit_store.prune_before(before=retention_cutoff)
    app.state.run_store.prune_before(before=retention_cutoff)
    if settings.pgvector_enabled:
        validate_pgvector(settings.database_url)
    commerce_store = (
        SqlCommerceStore(settings.commerce_database_url) if settings.commerce_database_url else None
    )
    failure_registry = create_failure_registry(
        redis_enabled=settings.redis_enabled, redis_url=settings.redis_url
    )
    app.state.run_service = RunService(
        store=commerce_store,
        planner=planner,
        audit_store=app.state.audit_store,
        run_store=app.state.run_store,
        trace_store=app.state.trace_store,
        failure_registry=failure_registry,
    )
    app.state.evaluation_service = EvaluationService()
    yield


settings = get_settings()
app = FastAPI(
    title="ShopPilot API",
    version="0.1.0",
    description="Local transaction-safe merchant operations simulator.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)
app.include_router(router)


@app.middleware("http")
async def trace_request(request, call_next):
    with request.app.state.trace_store.span(
        "http.request", method=request.method, path=request.url.path
    ):
        return await call_next(request)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "mode": "local"}
