from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings

app = FastAPI(
    title="RAG Server",
    version="0.1.0",
    description="Multi-tenant knowledge and retrieval service for AI Employee Assistant.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
)


@app.get("/health/live", tags=["health"])
async def liveness() -> dict[str, str]:
    """Process health only; it intentionally does not disclose dependency state."""
    return {"status": "ok", "service": "rag-server"}


@app.get("/health/ready", tags=["health"])
async def readiness() -> dict[str, str]:
    """Foundation readiness endpoint; database probes arrive with Phase 1 IAM wiring."""
    return {"status": "pending_iam_configuration", "service": "rag-server"}
