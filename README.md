# RAG Server

FastAPI service for the AI Employee Assistant's multi-tenant knowledge base,
document processing and retrieval stack. It implements the Foundation schema
defined in [`../RAG_Server_BRD_SRS.md`](../RAG_Server_BRD_SRS.md).

## Current delivery — Phase 1 foundation

- New Git repository and Python 3.12/FastAPI baseline.
- Versioned Alembic migration for the PostgreSQL metadata store.
- Tenant-scoped metadata for knowledge bases, documents, document versions,
  chunks, embedding models, vector-index versions, jobs, ACL projections,
  retrieval logs, usage, audit, idempotency and Core-event deduplication.
- Composite tenant foreign keys prevent a child resource from referencing a
  parent in a different tenant.
- Local PostgreSQL, Redis and Qdrant compose definition.
- Secrets excluded from Git; use `.env` only on the target environment.

The database schema is intentionally metadata-only: document binaries belong
in object storage, vectors in Qdrant, and tenant/user/role/quota policy remain
authoritative in Core IAM as required by the BRD/SRS.

## Important database compatibility check

The BRD/SRS specifies **PostgreSQL**. The supplied database name and username
look like a shared-hosting account convention, which is often MySQL/MariaDB.
Do not run this PostgreSQL migration against it until the provider confirms its
engine and a PostgreSQL connection host/port are available. A MySQL database
needs a separate reviewed migration rather than a blind conversion.

## Configure and migrate PostgreSQL

1. Copy `.env.example` to `.env` and set `DATABASE_URL` and
   `MIGRATION_DATABASE_URL` to the private PostgreSQL endpoints. Do not put
   passwords in this repository or in deployment manifests.
2. Install dependencies with Python 3.12:

   ```powershell
   python -m pip install -e ".[dev]"
   ```

3. Review the migration, then apply it once to the intended empty database:

   ```powershell
   $env:MIGRATION_DATABASE_URL = "postgresql+psycopg://<user>:<password>@<host>:5432/<database>"
   alembic upgrade head
   ```

4. Validate migration state and start the API:

   ```powershell
   alembic current
   uvicorn app.main:app --reload
   pytest
   ```

For local infrastructure only, use `docker compose up -d`. Replace the sample
development password before any non-local deployment.

## Database tables in revision `20261228_0001`

| Area | Tables |
|---|---|
| Knowledge and provenance | `knowledge_bases`, `documents`, `document_versions`, `document_chunks` |
| Indexing | `embedding_models`, `vector_indexes` |
| Async processing | `jobs`, `idempotency_requests`, `processed_events` |
| Authorization and observability | `acl_projections`, `retrieval_logs`, `usage_events`, `audit_logs` |

`acl_projections` is a cache/projection for pre-filtering only. Core IAM remains
the policy decision point; request/worker authorization must fail closed when
the authoritative decision is unavailable.

## Delivery phases

| Phase | Scope | Status |
|---|---|---|
| 1. Foundation | Repository, metadata DB, KB/document lifecycle, Core IAM contract, object storage | In progress — schema ready; needs database endpoint and Core IAM contract |
| 2. Processing | Parser/OCR, chunking, embedding, Qdrant indexing, worker queues | Planned |
| 3. Retrieval | Hybrid search, ACL re-check, reranking, citations, Agent API | Planned |
| 4. Production MVP | Quota, audit completion, monitoring, UAT, backup/restore | Planned |
| 5. Quality | Playground, feedback, datasets, evaluation | Planned |
| 6. Fine-tuning | Training, registry, deployments and rollback | Planned |
| 7. Integration | External-source sync | Planned |

## Required inputs before remote deployment

- Database engine, host, port and TLS/CA requirement.
- Confirmation that the target database is dedicated to this service and is
  safe to initialize.
- Core IAM JWKS URL, issuer, audience and authorization/quota endpoints.
- Object-storage endpoint/bucket and a least-privilege service credential.
- Qdrant/Redis endpoints for the chosen environment.

The database account prefix alone does not identify a person or organization;
only the hosting control panel or provider can authoritatively show its owner.
