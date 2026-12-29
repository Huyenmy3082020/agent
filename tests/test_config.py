from pathlib import Path

import pytest

from app.core.config import Settings

ENV_EXAMPLE = Path(__file__).parents[1] / ".env.example"


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("CORS_ORIGINS", "MIGRATION_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)


def test_env_example_is_loadable() -> None:
    settings = Settings(_env_file=ENV_EXAMPLE)

    assert settings.cors_origins == ["http://localhost:3000", "http://localhost:5173"]


def test_cors_origins_environment_value_is_comma_separated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "https://a.example, https://b.example,")

    assert Settings(_env_file=None).cors_origins == ["https://a.example", "https://b.example"]


def test_migration_url_is_read_from_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("MIGRATION_DATABASE_URL=postgresql+psycopg://u:p@db.example/rag\n")

    settings = Settings(_env_file=env_file)

    assert settings.migration_database_url == "postgresql+psycopg://u:p@db.example/rag"
