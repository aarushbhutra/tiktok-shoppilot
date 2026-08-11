"""Application dependencies shared by API routers."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from packages.agent.engine import RunService


def get_run_service(request: Request) -> RunService:
    return request.app.state.run_service


RunServiceDep = Annotated[RunService, Depends(get_run_service)]
