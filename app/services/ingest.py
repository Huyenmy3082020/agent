from __future__ import annotations

import asyncio
import hashlib
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path

import sqlalchemy as sa

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.rag import Document, DocumentChunk, DocumentVersion, Job, KnowledgeBase
from app.services import vectors
from app.services.chunking import Chunk, chunk_sections
from app.services.embedding import embedder
from app.services.extract import ExtractionError, extract_sections

logger = logging.getLogger(__name__)

JOB_TYPE = "ingest_document"
BATCH_SIZE = 8

# Embedding is CPU and memory heavy, so documents are processed one at a time.
_worker_lock = asyncio.Lock()
_tasks: set[asyncio.Task[None]] = set()


def storage_path(storage_key: str) -> Path:
    return settings.storage_dir / storage_key


def start(job_id: uuid.UUID) -> None:
    """Process a job in the background of this API process."""
    task = asyncio.create_task(_run(job_id))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def stop() -> None:
    for task in list(_tasks):
        task.cancel()
    await asyncio.gather(*_tasks, return_exceptions=True)


async def resume_unfinished() -> None:
    """Restart jobs that were interrupted by a shutdown."""
    async with SessionLocal() as session:
        job_ids = await session.scalars(
            sa.select(Job.id)
            .where(Job.job_type == JOB_TYPE, Job.status.in_(["pending", "running"]))
            .order_by(Job.created_at)
        )
        for job_id in job_ids:
            start(job_id)


async def _run(job_id: uuid.UUID) -> None:
    async with _worker_lock:
        try:
            await _process(job_id)
        except ExtractionError as error:
            await _fail(job_id, "unreadable_file", str(error))
        except Exception:
            logger.exception("Ingestion job %s failed", job_id)
            await _fail(
                job_id, "internal_error", "Lỗi khi xử lý file. Xem log của API để biết thêm."
            )


async def _process(job_id: uuid.UUID) -> None:
    async with SessionLocal() as session:
        job = await session.get_one(Job, job_id)
        if job.attempt >= job.max_attempts:
            raise RuntimeError(f"stopped after {job.attempt} interrupted attempts")
        job.status = "running"
        job.attempt += 1
        job.started_at = datetime.now(UTC)
        version = await session.get_one(DocumentVersion, job.resource_id)
        document = await session.get_one(Document, version.document_id)
        knowledge_base = await session.get_one(KnowledgeBase, document.knowledge_base_id)
        await session.commit()

        sections = await asyncio.to_thread(extract_sections, storage_path(version.storage_key))
        chunks = await asyncio.to_thread(
            chunk_sections,
            sections,
            embedder.token_offsets,
            knowledge_base.chunk_size,
            knowledge_base.chunk_overlap,
        )
        # Deterministic ids: a resumed job overwrites its own vectors instead of duplicating them.
        ids = [uuid.uuid5(version.id, str(number)) for number in range(len(chunks))]

        await vectors.ensure_collection()
        for begin in range(0, len(chunks), BATCH_SIZE):
            batch = chunks[begin : begin + BATCH_SIZE]
            embedded = await asyncio.to_thread(lambda b=batch: [embedder.embed(c.text) for c in b])
            await vectors.upsert(
                document.tenant_id,
                document.knowledge_base_id,
                document.id,
                dict(zip(ids[begin : begin + BATCH_SIZE], embedded, strict=True)),
            )
            job.progress_percent = 99 * (begin + len(batch)) // len(chunks)
            await session.commit()

        # Chunks and the published status become visible together.
        session.add_all(
            _chunk_row(version, number, chunk_id, chunk)
            for number, (chunk_id, chunk) in enumerate(zip(ids, chunks, strict=True))
        )
        now = datetime.now(UTC)
        version.status = document.status = "published"
        version.published_at = now
        document.current_published_version_id = version.id
        job.status, job.progress_percent, job.completed_at = "succeeded", 100, now
        job.result = {"chunk_count": len(chunks)}
        await session.commit()


def _chunk_row(
    version: DocumentVersion, number: int, chunk_id: uuid.UUID, chunk: Chunk
) -> DocumentChunk:
    return DocumentChunk(
        id=chunk_id,
        tenant_id=version.tenant_id,
        document_id=version.document_id,
        document_version_id=version.id,
        sequence_number=number,
        text=chunk.text,
        token_count=chunk.token_count,
        content_hash=hashlib.sha256(chunk.text.encode()).hexdigest(),
        source_locator=chunk.locator,
        vector_id=str(chunk_id),
    )


async def _fail(job_id: uuid.UUID, code: str, detail: str) -> None:
    async with SessionLocal() as session:
        job = await session.get_one(Job, job_id)
        version = await session.get_one(DocumentVersion, job.resource_id)
        document = await session.get_one(Document, version.document_id)
        job.status, job.error_code, job.error_detail = "failed", code, detail
        job.completed_at = datetime.now(UTC)
        version.status = document.status = "failed"
        await session.commit()
        try:
            await vectors.delete_document(document.tenant_id, document.id)
        except Exception:
            # Harmless leftovers: retrieval only accepts chunks of published documents.
            logger.exception("Could not remove vectors of failed document %s", document.id)
