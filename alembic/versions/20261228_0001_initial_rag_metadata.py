"""Create the Phase 1 RAG metadata schema.

This revision targets PostgreSQL 16+.  Tenant, user, role, and subscription
records remain owned by Core IAM; their identifiers are deliberately stored
without cross-service foreign keys.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261228_0001"
down_revision: str | None = None
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

UUID = sa.Uuid()
JSON = postgresql.JSONB(astext_type=sa.Text())
NOW = sa.text("CURRENT_TIMESTAMP")


def upgrade() -> None:
    op.create_table(
        "knowledge_bases",
        sa.Column("id", UUID, nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("description", sa.Text()),
        sa.Column("owner_id", UUID, nullable=False),
        sa.Column("language", sa.String(16), nullable=False, server_default="vi"),
        sa.Column("embedding_model_key", sa.String(128)),
        sa.Column("chunk_strategy", sa.String(32), nullable=False, server_default="recursive"),
        sa.Column("chunk_size", sa.Integer(), nullable=False, server_default="512"),
        sa.Column("chunk_overlap", sa.Integer(), nullable=False, server_default="64"),
        sa.Column("retrieval_strategy", sa.String(32), nullable=False, server_default="hybrid"),
        sa.Column("review_required", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("config_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("config", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("chunk_size > 0", name="ck_knowledge_bases_chunk_size_positive"),
        sa.CheckConstraint(
            "chunk_overlap >= 0 AND chunk_overlap < chunk_size",
            name="ck_knowledge_bases_chunk_overlap_valid",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_knowledge_bases"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_kb_tenant_id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_kb_tenant_name"),
    )
    op.create_index("ix_knowledge_bases_tenant_id", "knowledge_bases", ["tenant_id"])
    op.create_index("ix_kb_tenant_status", "knowledge_bases", ["tenant_id", "status"])

    op.create_table(
        "documents",
        sa.Column("id", UUID, nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("knowledge_base_id", UUID, nullable=False),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("source_type", sa.String(32), nullable=False),
        sa.Column("external_source_id", sa.String(255)),
        sa.Column("owner_id", UUID, nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("current_published_version_id", UUID),
        sa.Column("checksum", sa.String(128)),
        sa.Column("tags", JSON, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("metadata", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.ForeignKeyConstraint(
            ["tenant_id", "knowledge_base_id"],
            ["knowledge_bases.tenant_id", "knowledge_bases.id"],
            name="fk_documents_tenant_id_knowledge_bases",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_documents"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_document_tenant_id"),
    )
    op.create_index(
        "ix_document_tenant_kb_status", "documents", ["tenant_id", "knowledge_base_id", "status"]
    )
    op.create_index("ix_document_tenant_checksum", "documents", ["tenant_id", "checksum"])

    op.create_table(
        "document_versions",
        sa.Column("id", UUID, nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("document_id", UUID, nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column("file_name", sa.String(512)),
        sa.Column("media_type", sa.String(128)),
        sa.Column("size_bytes", sa.BigInteger()),
        sa.Column("checksum", sa.String(128)),
        sa.Column("storage_key", sa.String(1024)),
        sa.Column("extracted_text_key", sa.String(1024)),
        sa.Column("content_hash", sa.String(128)),
        sa.Column("source_locator", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("processing_config", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_by", UUID, nullable=False),
        sa.Column("reviewed_by", UUID),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["tenant_id", "document_id"],
            ["documents.tenant_id", "documents.id"],
            name="fk_document_versions_tenant_id_documents",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_document_versions"),
        sa.UniqueConstraint("tenant_id", "document_id", "id", name="uq_document_version_parent_id"),
        sa.UniqueConstraint(
            "tenant_id", "document_id", "version_number", name="uq_document_version_number"
        ),
    )
    op.create_index(
        "ix_document_version_retrieval",
        "document_versions",
        ["tenant_id", "document_id", "status", "published_at"],
    )

    op.create_table(
        "document_chunks",
        sa.Column("id", UUID, nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("document_id", UUID, nullable=False),
        sa.Column("document_version_id", UUID, nullable=False),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer()),
        sa.Column("content_hash", sa.String(128), nullable=False),
        sa.Column("source_locator", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("metadata", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("vector_id", sa.String(255)),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["tenant_id", "document_id", "document_version_id"],
            [
                "document_versions.tenant_id",
                "document_versions.document_id",
                "document_versions.id",
            ],
            name="fk_document_chunks_tenant_id_document_versions",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_document_chunks"),
        sa.UniqueConstraint(
            "tenant_id",
            "document_id",
            "document_version_id",
            "sequence_number",
            name="uq_chunk_sequence",
        ),
    )
    op.create_index(
        "ix_chunk_retrieval",
        "document_chunks",
        ["tenant_id", "document_id", "document_version_id", "status"],
    )

    op.create_table(
        "embedding_models",
        sa.Column("id", UUID, nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("model_name", sa.String(255), nullable=False),
        sa.Column("model_version", sa.String(128), nullable=False, server_default="default"),
        sa.Column("dimension", sa.Integer(), nullable=False),
        sa.Column("distance_metric", sa.String(32), nullable=False, server_default="cosine"),
        sa.Column("status", sa.String(32), nullable=False, server_default="active"),
        sa.Column("config", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.PrimaryKeyConstraint("id", name="pk_embedding_models"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_embedding_model_tenant_id"),
        sa.UniqueConstraint(
            "tenant_id", "provider", "model_name", "model_version", name="uq_embedding_model"
        ),
    )
    op.create_index("ix_embedding_models_tenant_id", "embedding_models", ["tenant_id"])

    op.create_table(
        "vector_indexes",
        sa.Column("id", UUID, nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("knowledge_base_id", UUID, nullable=False),
        sa.Column("embedding_model_id", UUID, nullable=False),
        sa.Column("index_version", sa.Integer(), nullable=False),
        sa.Column("collection_name", sa.String(255), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="staging"),
        sa.Column("config_snapshot", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("activated_at", sa.DateTime(timezone=True)),
        sa.Column("retired_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.ForeignKeyConstraint(
            ["tenant_id", "knowledge_base_id"],
            ["knowledge_bases.tenant_id", "knowledge_bases.id"],
            name="fk_vector_indexes_tenant_id_knowledge_bases",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "embedding_model_id"],
            ["embedding_models.tenant_id", "embedding_models.id"],
            name="fk_vector_indexes_tenant_id_embedding_models",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_vector_indexes"),
        sa.UniqueConstraint(
            "tenant_id", "knowledge_base_id", "index_version", name="uq_vector_index_version"
        ),
    )
    op.create_index(
        "ix_vector_index_active", "vector_indexes", ["tenant_id", "knowledge_base_id", "status"]
    )

    op.create_table(
        "jobs",
        sa.Column("id", UUID, nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("job_type", sa.String(64), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="pending"),
        sa.Column("resource_type", sa.String(64), nullable=False),
        sa.Column("resource_id", UUID),
        sa.Column("requested_by", UUID),
        sa.Column("idempotency_key", sa.String(255), nullable=False),
        sa.Column("correlation_id", sa.String(128)),
        sa.Column("attempt", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("progress_percent", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("payload", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("result", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("error_code", sa.String(64)),
        sa.Column("error_detail", sa.Text()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.PrimaryKeyConstraint("id", name="pk_jobs"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_job_idempotency"),
    )
    op.create_index("ix_job_tenant_status_created", "jobs", ["tenant_id", "status", "created_at"])
    op.create_index("ix_job_resource", "jobs", ["tenant_id", "resource_type", "resource_id"])

    op.create_table(
        "acl_projections",
        sa.Column("id", UUID, nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("resource_type", sa.String(64), nullable=False),
        sa.Column("resource_id", UUID, nullable=False),
        sa.Column("principal_type", sa.String(32), nullable=False),
        sa.Column("principal_id", UUID, nullable=False),
        sa.Column("permission", sa.String(128), nullable=False),
        sa.Column("source_version", sa.BigInteger(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.PrimaryKeyConstraint("id", name="pk_acl_projections"),
        sa.UniqueConstraint(
            "tenant_id",
            "resource_type",
            "resource_id",
            "principal_type",
            "principal_id",
            "permission",
            name="uq_acl_projection",
        ),
    )
    op.create_index(
        "ix_acl_lookup",
        "acl_projections",
        ["tenant_id", "resource_type", "resource_id", "permission", "is_active"],
    )

    op.create_table(
        "retrieval_logs",
        sa.Column("id", UUID, nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("requester_type", sa.String(32), nullable=False),
        sa.Column("requester_id", UUID),
        sa.Column("delegated_user_id", UUID),
        sa.Column("request_id", sa.String(128), nullable=False),
        sa.Column("query_hash", sa.String(128), nullable=False),
        sa.Column(
            "knowledge_base_ids", JSON, nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column("retrieval_config", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("result_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer()),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.PrimaryKeyConstraint("id", name="pk_retrieval_logs"),
    )
    op.create_index("ix_retrieval_tenant_created", "retrieval_logs", ["tenant_id", "created_at"])

    op.create_table(
        "usage_events",
        sa.Column("id", UUID, nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("metric", sa.String(64), nullable=False),
        sa.Column("quantity", sa.BigInteger(), nullable=False),
        sa.Column("unit", sa.String(32), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("resource_type", sa.String(64)),
        sa.Column("resource_id", UUID),
        sa.Column("idempotency_key", sa.String(255), nullable=False),
        sa.Column("metadata", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.PrimaryKeyConstraint("id", name="pk_usage_events"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_usage_event_idempotency"),
    )
    op.create_index(
        "ix_usage_tenant_metric_created", "usage_events", ["tenant_id", "metric", "occurred_at"]
    )

    op.create_table(
        "audit_logs",
        sa.Column("id", UUID, nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("actor_type", sa.String(32), nullable=False),
        sa.Column("actor_id", UUID),
        sa.Column("action", sa.String(128), nullable=False),
        sa.Column("resource_type", sa.String(64), nullable=False),
        sa.Column("resource_id", UUID),
        sa.Column("request_id", sa.String(128)),
        sa.Column("outcome", sa.String(32), nullable=False),
        sa.Column("details", JSON, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.PrimaryKeyConstraint("id", name="pk_audit_logs"),
    )
    op.create_index(
        "ix_audit_tenant_action_created", "audit_logs", ["tenant_id", "action", "created_at"]
    )

    op.create_table(
        "idempotency_requests",
        sa.Column("id", UUID, nullable=False),
        sa.Column("tenant_id", UUID, nullable=False),
        sa.Column("idempotency_key", sa.String(255), nullable=False),
        sa.Column("request_hash", sa.String(128), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="in_progress"),
        sa.Column("response_code", sa.Integer()),
        sa.Column("response_body", JSON),
        sa.Column("job_id", UUID),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_idempotency_requests"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_idempotency_request"),
    )
    op.create_index("ix_idempotency_expiry", "idempotency_requests", ["expires_at"])

    op.create_table(
        "processed_events",
        sa.Column("id", UUID, nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("event_id", sa.String(128), nullable=False),
        sa.Column("tenant_id", UUID),
        sa.Column("event_type", sa.String(128), nullable=False),
        sa.Column("payload_hash", sa.String(128), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.PrimaryKeyConstraint("id", name="pk_processed_events"),
        sa.UniqueConstraint("source", "event_id", name="uq_processed_event_source_id"),
    )


def downgrade() -> None:
    op.drop_table("processed_events")
    op.drop_table("idempotency_requests")
    op.drop_table("audit_logs")
    op.drop_table("usage_events")
    op.drop_table("retrieval_logs")
    op.drop_table("acl_projections")
    op.drop_table("jobs")
    op.drop_table("vector_indexes")
    op.drop_table("embedding_models")
    op.drop_table("document_chunks")
    op.drop_table("document_versions")
    op.drop_table("documents")
    op.drop_table("knowledge_bases")
