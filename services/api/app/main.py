"""Local ShopPilot API entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from packages.agent.engine import RunService

from services.api.app.config import get_settings
from services.api.app.routes import router


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.run_service = RunService()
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


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok", "mode": "local"}
