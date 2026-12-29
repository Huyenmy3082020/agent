from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import HTTPException, status

from app.core.config import settings


@dataclass(frozen=True)
class Principal:
    tenant_id: uuid.UUID
    user_id: uuid.UUID


DEV_PRINCIPAL = Principal(
    tenant_id=uuid.UUID("00000000-0000-4000-8000-000000000001"),
    user_id=uuid.UUID("00000000-0000-4000-8000-000000000002"),
)


async def get_principal() -> Principal:
    """Return the caller's identity, failing closed until Core IAM is connected.

    The fixed development identity needs both APP_ENV=development and DEV_AUTH=true, so a
    deployment that forgets its configuration is locked rather than open.
    """
    if settings.app_env == "development" and settings.dev_auth:
        return DEV_PRINCIPAL
    raise HTTPException(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "Chưa kết nối Core IAM. Để chạy thử trên máy, đặt APP_ENV=development và DEV_AUTH=true.",
    )
