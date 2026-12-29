from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    log_level: str = "INFO"
    api_prefix: str = "/v1"
    database_url: str = "postgresql+asyncpg://rag_app:change-me@localhost:5433/rag_server"
    migration_database_url: str = "postgresql+psycopg://rag_app:change-me@localhost:5433/rag_server"
    # NoDecode: the value is comma-separated, so skip the default JSON parsing.
    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost:3000",
        "http://localhost:5173",
    ]

    core_iam_base_url: str = "https://core.example.internal"
    jwt_issuer: str = "https://iam.example.internal"
    jwt_audience: str = "rag-server"
    jwt_jwks_url: str = "https://iam.example.internal/.well-known/jwks.json"

    redis_url: str = "redis://localhost:6380/0"
    qdrant_url: str = "http://localhost:6333"
    s3_endpoint_url: str = "http://localhost:9000"
    s3_bucket: str = "rag-documents"

    # Fixed local identity for testing; only honoured when app_env is "development".
    dev_auth: bool = False

    storage_dir: Path = Path("data/files")
    model_dir: Path = Path("data/models")
    max_upload_mb: int = 20

    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = "gpt-6-luna"

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: str | list[str]) -> list[str]:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
