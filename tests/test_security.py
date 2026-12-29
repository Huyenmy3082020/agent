import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.core.security import DEV_PRINCIPAL, get_principal


@pytest.mark.parametrize(
    ("app_env", "dev_auth"), [("production", True), ("production", False), ("development", False)]
)
async def test_api_is_closed_without_explicit_dev_mode(
    monkeypatch: pytest.MonkeyPatch, app_env: str, dev_auth: bool
) -> None:
    monkeypatch.setattr(settings, "app_env", app_env)
    monkeypatch.setattr(settings, "dev_auth", dev_auth)

    with pytest.raises(HTTPException) as error:
        await get_principal()

    assert error.value.status_code == 503


async def test_dev_mode_uses_the_fixed_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "dev_auth", True)

    assert await get_principal() == DEV_PRINCIPAL
