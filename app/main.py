from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.api.v1 import router
from app.core.config import settings
from app.db.session import engine
from app.services import ingest, vectors
from app.services.embedding import embedder

logging.basicConfig(level=settings.log_level)
logger = logging.getLogger(__name__)

TEST_PAGE = Path(__file__).parent / "static" / "index.html"


async def _warm_up() -> None:
    """Resume interrupted work and load the embedding model without delaying startup."""
    try:
        await ingest.resume_unfinished()
        await asyncio.to_thread(embedder.load)
    except Exception:
        logger.exception("Warm-up failed; the model will be loaded on first use")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    warm_up = asyncio.create_task(_warm_up())
    yield
    warm_up.cancel()
    await ingest.stop()
    await vectors.client.close()
    await engine.dispose()


app = FastAPI(
    title="RAG Server",
    version="0.1.0",
    description="Multi-tenant knowledge and retrieval service for AI Employee Assistant.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
)
app.include_router(router)


@app.get("/", include_in_schema=False)
async def test_page() -> FileResponse:
    return FileResponse(TEST_PAGE)


@app.get("/health/live", tags=["health"])
async def liveness() -> dict[str, str]:
    """Process health only; it intentionally does not disclose dependency state."""
    return {"status": "ok", "service": "rag-server"}


@app.get("/health/ready", tags=["health"])
async def readiness() -> dict[str, str]:
    """Foundation readiness endpoint; database probes arrive with Phase 1 IAM wiring."""
    return {"status": "pending_iam_configuration", "service": "rag-server"}
