"""Application dependencies shared by API routers."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from packages.agent.engine import RunService
from packages.evals.service import EvaluationService
from packages.observability.tracing import LocalTraceStore


def get_run_service(request: Request) -> RunService:
    return request.app.state.run_service


RunServiceDep = Annotated[RunService, Depends(get_run_service)]


def get_evaluation_service(request: Request) -> EvaluationService:
    return request.app.state.evaluation_service


EvaluationServiceDep = Annotated[EvaluationService, Depends(get_evaluation_service)]


def get_trace_store(request: Request) -> LocalTraceStore:
    return request.app.state.trace_store


TraceStoreDep = Annotated[LocalTraceStore, Depends(get_trace_store)]
