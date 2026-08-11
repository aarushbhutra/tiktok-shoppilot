"""JWT test authentication for the local multi-tenant simulator."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from packages.domain.models import Actor, Role

from services.api.app.config import Settings, get_settings

security = HTTPBearer(auto_error=True)
SettingsDep = Annotated[Settings, Depends(get_settings)]


def create_dev_token(*, actor: Actor, settings: Settings) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": actor.user_id,
            "tenant_id": actor.tenant_id,
            "role": actor.role.value,
            "iat": now,
            "exp": now + timedelta(hours=8),
        },
        settings.jwt_secret,
        algorithm="HS256",
    )


def get_current_actor(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(security)],
    settings: SettingsDep,
) -> Actor:
    try:
        claims = jwt.decode(credentials.credentials, settings.jwt_secret, algorithms=["HS256"])
        return Actor(
            user_id=claims["sub"],
            tenant_id=claims["tenant_id"],
            role=Role(claims["role"]),
        )
    except (KeyError, ValueError, jwt.PyJWTError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="invalid local development token",
        ) from exc


CurrentActor = Annotated[Actor, Depends(get_current_actor)]
