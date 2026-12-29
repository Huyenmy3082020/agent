from __future__ import annotations

import asyncio
import hashlib
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Annotated

import sqlalchemy as sa
from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import Principal, get_principal
from app.db.session import get_session
from app.models.rag import (
    Document,
    DocumentChunk,
    DocumentVersion,
    EmbeddingModel,
    Job,
    KnowledgeBase,
    RetrievalLog,
    VectorIndex,
)
from app.services import answer, embedding, ingest, vectors
from app.services.extract import SUPPORTED_EXTENSIONS

router = APIRouter(prefix=settings.api_prefix)

Session = Annotated[AsyncSession, Depends(get_session)]
Caller = Annotated[Principal, Depends(get_principal)]


class KnowledgeBaseCreate(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    description: str | None = Field(default=None, max_length=2000)


class KnowledgeBaseOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    created_at: datetime


class DocumentOut(BaseModel):
    id: uuid.UUID
    knowledge_base_id: uuid.UUID
    title: str
    status: str = Field(description="processing, published (ready to be asked about) or failed")
    progress_percent: int
    chunk_count: int
    error: str | None
    created_at: datetime


class ChatRequest(BaseModel):
    knowledge_base_id: uuid.UUID
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
    ]
    top_k: int = Field(default=5, ge=1, le=20, description="Number of passages to retrieve")


class SourceOut(BaseModel):
    number: int = Field(description="Matches the [n] markers in the answer")
    document_id: uuid.UUID
    title: str
    page: int | None
    text: str
    score: float
    cited: bool


class ChatResponse(BaseModel):
    answer: str | None = Field(description="Null when no answer was generated; see notice")
    notice: str | None
    sources: list[SourceOut]
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0


@router.post("/knowledge-bases", status_code=status.HTTP_201_CREATED, tags=["knowledge bases"])
async def create_knowledge_base(
    body: KnowledgeBaseCreate, session: Session, caller: Caller
) -> KnowledgeBaseOut:
    """Tạo kho kiến thức."""
    model_id = await _embedding_model_id(session, caller.tenant_id)
    knowledge_base = KnowledgeBase(
        tenant_id=caller.tenant_id,
        owner_id=caller.user_id,
        name=body.name,
        description=body.description,
        embedding_model_key=embedding.MODEL_NAME,
        retrieval_strategy="dense",
        review_required=False,  # There is no review API yet, so documents publish directly.
    )
    session.add(knowledge_base)
    try:
        await session.flush()
    except IntegrityError as error:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Đã có kho kiến thức trùng tên. Hãy đặt tên khác."
        ) from error
    session.add(
        VectorIndex(
            tenant_id=caller.tenant_id,
            knowledge_base_id=knowledge_base.id,
            embedding_model_id=model_id,
            index_version=1,
            collection_name=vectors.COLLECTION,
            status="active",
            activated_at=sa.func.now(),
        )
    )
    await session.commit()
    return KnowledgeBaseOut.model_validate(knowledge_base, from_attributes=True)


@router.post(
    "/knowledge-bases/{knowledge_base_id}/documents",
    status_code=status.HTTP_202_ACCEPTED,
    tags=["documents"],
)
async def upload_document(
    knowledge_base_id: uuid.UUID, file: UploadFile, session: Session, caller: Caller
) -> DocumentOut:
    """Upload file PDF, DOCX, TXT hoặc MD. File được xử lý ở chế độ nền."""
    await _get_knowledge_base(session, caller, knowledge_base_id)

    name = Path((file.filename or "").replace("\\", "/")).name[:512]
    extension = Path(name).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Chỉ hỗ trợ file PDF, DOCX, TXT và MD."
        )
    limit = settings.max_upload_mb * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File vượt quá {settings.max_upload_mb} MB.")
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "File rỗng.")

    checksum = hashlib.sha256(data).hexdigest()
    duplicate = await session.scalar(
        sa.select(Document.title).where(
            Document.tenant_id == caller.tenant_id,
            Document.knowledge_base_id == knowledge_base_id,
            Document.checksum == checksum,
            Document.status != "failed",
            Document.deleted_at.is_(None),
        )
    )
    if duplicate is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"File này đã có trong kho: {duplicate}")

    document = Document(
        id=uuid.uuid4(),
        tenant_id=caller.tenant_id,
        knowledge_base_id=knowledge_base_id,
        title=name,
        source_type="upload",
        owner_id=caller.user_id,
        status="processing",
        checksum=checksum,
    )
    version_id = uuid.uuid4()
    # The path is built from ids only; the user's file name never reaches the file system.
    storage_key = f"{caller.tenant_id}/{document.id}/{version_id}{extension}"
    version = DocumentVersion(
        id=version_id,
        tenant_id=caller.tenant_id,
        document_id=document.id,
        version_number=1,
        status="processing",
        file_name=name,
        media_type=(file.content_type or "")[:128] or None,
        size_bytes=len(data),
        checksum=checksum,
        storage_key=storage_key,
        created_by=caller.user_id,
    )
    job = Job(
        id=uuid.uuid4(),
        tenant_id=caller.tenant_id,
        job_type=ingest.JOB_TYPE,
        resource_type="document_version",
        resource_id=version_id,
        requested_by=caller.user_id,
        idempotency_key=f"{ingest.JOB_TYPE}:{version_id}",
    )

    path = ingest.storage_path(storage_key)
    await asyncio.to_thread(_write_file, path, data)
    try:
        for row in (document, version, job):  # Parents first, for the foreign keys.
            session.add(row)
            await session.flush()
        await session.commit()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    ingest.start(job.id)
    return await _document_out(session, document)


@router.get("/documents/{document_id}", tags=["documents"])
async def get_document(document_id: uuid.UUID, session: Session, caller: Caller) -> DocumentOut:
    """Xem file đã xử lý xong chưa."""
    document = await session.scalar(
        sa.select(Document).where(
            Document.tenant_id == caller.tenant_id,
            Document.id == document_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy tài liệu.")
    return await _document_out(session, document)


@router.post("/chat", tags=["chat"])
async def chat(body: ChatRequest, session: Session, caller: Caller) -> ChatResponse:
    """Tìm các đoạn liên quan trong kho và trả lời kèm nguồn."""
    await _get_knowledge_base(session, caller, body.knowledge_base_id)
    started = time.monotonic()
    sources = await _retrieve(session, caller, body)
    session.add(
        RetrievalLog(
            tenant_id=caller.tenant_id,
            requester_type="user",
            requester_id=caller.user_id,
            request_id=str(uuid.uuid4()),
            query_hash=hashlib.sha256(body.question.encode()).hexdigest(),
            knowledge_base_ids=[str(body.knowledge_base_id)],
            retrieval_config={"strategy": "dense", "top_k": body.top_k},
            result_count=len(sources),
            latency_ms=int((time.monotonic() - started) * 1000),
            status="succeeded",
        )
    )
    # Also returns the connection to the pool before the slow call to the model.
    await session.commit()

    if not sources:
        return ChatResponse(
            answer=None, notice="Kho này chưa có tài liệu nào xử lý xong.", sources=[]
        )
    if not answer.is_configured():
        return ChatResponse(
            answer=None,
            notice="Chưa có OPENAI_API_KEY nên chỉ hiển thị các đoạn tìm được.",
            sources=sources,
        )
    try:
        result = await answer.answer_question(
            body.question, [answer.Passage(source.title, source.text) for source in sources]
        )
    except answer.AnswerError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from error

    for index in result.cited:
        sources[index].cited = True
    return ChatResponse(
        answer=result.text,
        notice=None,
        sources=sources,
        model=result.model,
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
    )


async def _retrieve(session: AsyncSession, caller: Principal, body: ChatRequest) -> list[SourceOut]:
    vector = await asyncio.to_thread(embedding.embedder.embed, body.question)
    scores = await vectors.search(caller.tenant_id, body.knowledge_base_id, vector, body.top_k)
    # PostgreSQL decides what may be shown: Qdrant can hold vectors of unpublished documents.
    rows = await session.execute(
        sa.select(DocumentChunk, Document.title)
        .join(
            Document,
            sa.and_(
                Document.tenant_id == DocumentChunk.tenant_id,
                Document.id == DocumentChunk.document_id,
                Document.current_published_version_id == DocumentChunk.document_version_id,
            ),
        )
        .where(
            DocumentChunk.tenant_id == caller.tenant_id,
            DocumentChunk.id.in_(scores),
            DocumentChunk.status == "active",
            Document.knowledge_base_id == body.knowledge_base_id,
            Document.status == "published",
            Document.deleted_at.is_(None),
        )
    )
    ranked = sorted(rows.all(), key=lambda row: scores[row[0].id], reverse=True)
    return [
        SourceOut(
            number=number,
            document_id=chunk.document_id,
            title=title,
            page=chunk.source_locator.get("page"),
            text=chunk.text,
            score=round(scores[chunk.id], 4),
            cited=False,
        )
        for number, (chunk, title) in enumerate(ranked, start=1)
    ]


async def _get_knowledge_base(
    session: AsyncSession, caller: Principal, knowledge_base_id: uuid.UUID
) -> KnowledgeBase:
    knowledge_base = await session.scalar(
        sa.select(KnowledgeBase).where(
            KnowledgeBase.tenant_id == caller.tenant_id,
            KnowledgeBase.id == knowledge_base_id,
            KnowledgeBase.deleted_at.is_(None),
        )
    )
    if knowledge_base is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy kho kiến thức.")
    return knowledge_base


async def _embedding_model_id(session: AsyncSession, tenant_id: uuid.UUID) -> uuid.UUID:
    """Register bge-m3 for the tenant on first use."""
    key = {
        "tenant_id": tenant_id,
        "provider": embedding.PROVIDER,
        "model_name": embedding.MODEL_NAME,
        "model_version": embedding.MODEL_VERSION,
    }
    query = sa.select(EmbeddingModel.id).filter_by(**key)
    model_id = await session.scalar(query)
    if model_id is None:
        model = EmbeddingModel(**key, dimension=embedding.DIMENSION)
        try:
            async with session.begin_nested():
                session.add(model)
        except IntegrityError:  # Another request registered it first.
            return (await session.scalars(query)).one()
        return model.id
    return model_id


async def _document_out(session: AsyncSession, document: Document) -> DocumentOut:
    job = await session.scalar(
        sa.select(Job)
        .join(DocumentVersion, DocumentVersion.id == Job.resource_id)
        .where(Job.tenant_id == document.tenant_id, DocumentVersion.document_id == document.id)
        .order_by(Job.created_at.desc())
        .limit(1)
    )
    return DocumentOut(
        id=document.id,
        knowledge_base_id=document.knowledge_base_id,
        title=document.title,
        status=document.status,
        progress_percent=job.progress_percent if job else 0,
        chunk_count=job.result.get("chunk_count", 0) if job else 0,
        error=job.error_detail if job else None,
        created_at=document.created_at,
    )


def _write_file(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
