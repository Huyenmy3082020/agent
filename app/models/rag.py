from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy import ForeignKeyConstraint, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def json_column(default: dict[str, Any] | list[Any] | None = None) -> Mapped[Any]:
    """Use JSONB in PostgreSQL while retaining a typed model declaration."""
    return mapped_column(JSONB, nullable=False, default=default if default is not None else dict)


class UUIDPrimaryKeyMixin:
    id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, primary_key=True, default=uuid.uuid4)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.text("CURRENT_TIMESTAMP"),
        onupdate=sa.func.now(),
    )


class KnowledgeBase(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "knowledge_bases"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_kb_tenant_id"),
        UniqueConstraint("tenant_id", "name", name="uq_kb_tenant_name"),
        sa.CheckConstraint("chunk_size > 0", name="chunk_size_positive"),
        sa.CheckConstraint(
            "chunk_overlap >= 0 AND chunk_overlap < chunk_size", name="chunk_overlap_valid"
        ),
        sa.Index("ix_kb_tenant_status", "tenant_id", "status"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False, index=True)
    name: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(sa.Text)
    owner_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    language: Mapped[str] = mapped_column(sa.String(16), nullable=False, server_default="vi")
    embedding_model_key: Mapped[str | None] = mapped_column(sa.String(128))
    chunk_strategy: Mapped[str] = mapped_column(
        sa.String(32), nullable=False, server_default="recursive"
    )
    chunk_size: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="512")
    chunk_overlap: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="64")
    retrieval_strategy: Mapped[str] = mapped_column(
        sa.String(32), nullable=False, server_default="hybrid"
    )
    review_required: Mapped[bool] = mapped_column(
        sa.Boolean, nullable=False, server_default=sa.true()
    )
    status: Mapped[str] = mapped_column(sa.String(32), nullable=False, server_default="active")
    config_version: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="1")
    config: Mapped[dict[str, Any]] = json_column()
    deleted_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class Document(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_document_tenant_id"),
        ForeignKeyConstraint(
            ["tenant_id", "knowledge_base_id"],
            ["knowledge_bases.tenant_id", "knowledge_bases.id"],
            ondelete="RESTRICT",
        ),
        sa.Index("ix_document_tenant_kb_status", "tenant_id", "knowledge_base_id", "status"),
        sa.Index("ix_document_tenant_checksum", "tenant_id", "checksum"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    knowledge_base_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    title: Mapped[str] = mapped_column(sa.String(512), nullable=False)
    source_type: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    external_source_id: Mapped[str | None] = mapped_column(sa.String(255))
    owner_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    status: Mapped[str] = mapped_column(sa.String(32), nullable=False, server_default="draft")
    current_published_version_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    checksum: Mapped[str | None] = mapped_column(sa.String(128))
    tags: Mapped[list[Any]] = json_column(default=list)
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict
    )
    deleted_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class DocumentVersion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "document_versions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "document_id", "id", name="uq_document_version_parent_id"),
        UniqueConstraint(
            "tenant_id", "document_id", "version_number", name="uq_document_version_number"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "document_id"],
            ["documents.tenant_id", "documents.id"],
            ondelete="CASCADE",
        ),
        sa.Index(
            "ix_document_version_retrieval", "tenant_id", "document_id", "status", "published_at"
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    document_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    version_number: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    status: Mapped[str] = mapped_column(sa.String(32), nullable=False, server_default="draft")
    file_name: Mapped[str | None] = mapped_column(sa.String(512))
    media_type: Mapped[str | None] = mapped_column(sa.String(128))
    size_bytes: Mapped[int | None] = mapped_column(sa.BigInteger)
    checksum: Mapped[str | None] = mapped_column(sa.String(128))
    storage_key: Mapped[str | None] = mapped_column(sa.String(1024))
    extracted_text_key: Mapped[str | None] = mapped_column(sa.String(1024))
    content_hash: Mapped[str | None] = mapped_column(sa.String(128))
    source_locator: Mapped[dict[str, Any]] = json_column()
    processing_config: Mapped[dict[str, Any]] = json_column()
    created_by: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    reviewed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class DocumentChunk(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "document_chunks"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "document_id",
            "document_version_id",
            "sequence_number",
            name="uq_chunk_sequence",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "document_id", "document_version_id"],
            [
                "document_versions.tenant_id",
                "document_versions.document_id",
                "document_versions.id",
            ],
            ondelete="CASCADE",
        ),
        sa.Index("ix_chunk_retrieval", "tenant_id", "document_id", "document_version_id", "status"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    document_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    document_version_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    sequence_number: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    revision_number: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="1")
    text: Mapped[str] = mapped_column(sa.Text, nullable=False)
    token_count: Mapped[int | None] = mapped_column(sa.Integer)
    content_hash: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    source_locator: Mapped[dict[str, Any]] = json_column()
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict
    )
    vector_id: Mapped[str | None] = mapped_column(sa.String(255))
    status: Mapped[str] = mapped_column(sa.String(32), nullable=False, server_default="active")


class EmbeddingModel(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "embedding_models"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "provider", "model_name", "model_version", name="uq_embedding_model"
        ),
        UniqueConstraint("tenant_id", "id", name="uq_embedding_model_tenant_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False, index=True)
    provider: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    model_name: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    model_version: Mapped[str] = mapped_column(
        sa.String(128), nullable=False, server_default="default"
    )
    dimension: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    distance_metric: Mapped[str] = mapped_column(
        sa.String(32), nullable=False, server_default="cosine"
    )
    status: Mapped[str] = mapped_column(sa.String(32), nullable=False, server_default="active")
    config: Mapped[dict[str, Any]] = json_column()


class VectorIndex(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "vector_indexes"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "knowledge_base_id", "index_version", name="uq_vector_index_version"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "knowledge_base_id"],
            ["knowledge_bases.tenant_id", "knowledge_bases.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "embedding_model_id"],
            ["embedding_models.tenant_id", "embedding_models.id"],
            ondelete="RESTRICT",
        ),
        sa.Index("ix_vector_index_active", "tenant_id", "knowledge_base_id", "status"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    knowledge_base_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    embedding_model_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    index_version: Mapped[int] = mapped_column(sa.Integer, nullable=False)
    collection_name: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    status: Mapped[str] = mapped_column(sa.String(32), nullable=False, server_default="staging")
    config_snapshot: Mapped[dict[str, Any]] = json_column()
    activated_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    retired_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class Job(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_job_idempotency"),
        sa.Index("ix_job_tenant_status_created", "tenant_id", "status", "created_at"),
        sa.Index("ix_job_resource", "tenant_id", "resource_type", "resource_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    job_type: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    status: Mapped[str] = mapped_column(sa.String(32), nullable=False, server_default="pending")
    resource_type: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    resource_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    requested_by: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    idempotency_key: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    correlation_id: Mapped[str | None] = mapped_column(sa.String(128))
    attempt: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")
    max_attempts: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="3")
    progress_percent: Mapped[int] = mapped_column(
        sa.SmallInteger, nullable=False, server_default="0"
    )
    payload: Mapped[dict[str, Any]] = json_column()
    result: Mapped[dict[str, Any]] = json_column()
    error_code: Mapped[str | None] = mapped_column(sa.String(64))
    error_detail: Mapped[str | None] = mapped_column(sa.Text)
    started_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class AclProjection(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "acl_projections"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "resource_type",
            "resource_id",
            "principal_type",
            "principal_id",
            "permission",
            name="uq_acl_projection",
        ),
        sa.Index(
            "ix_acl_lookup", "tenant_id", "resource_type", "resource_id", "permission", "is_active"
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    resource_type: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    resource_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    principal_type: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    principal_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    permission: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    source_version: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    is_active: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=sa.true())
    expires_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))


class RetrievalLog(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "retrieval_logs"
    __table_args__ = (sa.Index("ix_retrieval_tenant_created", "tenant_id", "created_at"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    requester_type: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    requester_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    delegated_user_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    request_id: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    query_hash: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    knowledge_base_ids: Mapped[list[Any]] = json_column(default=list)
    retrieval_config: Mapped[dict[str, Any]] = json_column()
    result_count: Mapped[int] = mapped_column(sa.Integer, nullable=False, server_default="0")
    latency_ms: Mapped[int | None] = mapped_column(sa.Integer)
    status: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
    )


class UsageEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "usage_events"
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_usage_event_idempotency"),
        sa.Index("ix_usage_tenant_metric_created", "tenant_id", "metric", "occurred_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    metric: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    quantity: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    unit: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    event_type: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    resource_type: Mapped[str | None] = mapped_column(sa.String(64))
    resource_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    idempotency_key: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict
    )
    occurred_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
    )


class AuditLog(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        sa.Index("ix_audit_tenant_action_created", "tenant_id", "action", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    actor_type: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    action: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    resource_type: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    resource_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    request_id: Mapped[str | None] = mapped_column(sa.String(128))
    outcome: Mapped[str] = mapped_column(sa.String(32), nullable=False)
    details: Mapped[dict[str, Any]] = json_column()
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
    )


class IdempotencyRequest(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "idempotency_requests"
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_idempotency_request"),
        sa.Index("ix_idempotency_expiry", "expires_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(sa.Uuid, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    request_hash: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    status: Mapped[str] = mapped_column(sa.String(32), nullable=False, server_default="in_progress")
    response_code: Mapped[int | None] = mapped_column(sa.Integer)
    response_body: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    job_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    created_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
    )
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)


class ProcessedEvent(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "processed_events"
    __table_args__ = (UniqueConstraint("source", "event_id", name="uq_processed_event_source_id"),)

    source: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    event_id: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(sa.Uuid)
    event_type: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    payload_hash: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
    )
