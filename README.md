# RAG Server

FastAPI service for the AI Employee Assistant's multi-tenant knowledge base,
document processing and retrieval stack. It implements the Foundation schema
defined in [`../RAG_Server_BRD_SRS.md`](../RAG_Server_BRD_SRS.md).

## Try it locally

```powershell
Copy-Item .env.example .env      # then set OPENAI_API_KEY in .env
docker compose up -d --build
```

Open <http://localhost:8000> for the test page or <http://localhost:8000/docs> for
the API. Run `docker compose up -d` again after changing `.env`. The first start
downloads the bge-m3 model (about 590 MB) into `data/models`; uploaded files are
kept in `data/files`. Both are excluded from Git.

| Endpoint | Purpose |
|---|---|
| `POST /v1/knowledge-bases` | Create a knowledge base |
| `POST /v1/knowledge-bases/{id}/documents` | Upload a PDF, DOCX, TXT or MD file; processed in the background |
| `GET /v1/documents/{id}` | Processing status: `processing`, `published` or `failed` |
| `POST /v1/chat` | Retrieve passages and answer with sources |

How it works: text is split into 512-token chunks, embedded on the CPU with
`BAAI/bge-m3` (int8 ONNX export) and searched in Qdrant. The question and the
passages found are sent to OpenAI (`OPENAI_MODEL`) with `store=false`. Without
`OPENAI_API_KEY`, `/v1/chat` returns only the passages.

Scanned PDF pages are read with Tesseract OCR (Vietnamese and English) inside the
container, at roughly 5 seconds a page. OCR can misread accents, so check important
figures against the original.

Known limits: search is dense only (no hybrid
search or reranking), each question is answered without chat history, documents
publish without review, and processing runs inside the single API process rather
than a separate worker.

**Do not expose this to a network yet.** `DEV_AUTH=true` gives every caller the same
fixed tenant and user. It only works with `APP_ENV=development`; in any other
setup the API answers 503 until Core IAM is connected.

## Phase 1 foundation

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

3. Review the migration, then apply it once to the intended empty database.
   Alembic reads `MIGRATION_DATABASE_URL` from the environment or `.env`:

   ```powershell
   alembic upgrade head
   ```

4. Validate migration state and start the API:

   ```powershell
   alembic current
   uvicorn app.main:app --reload
   pytest
   ```

## Run everything locally with Docker

```powershell
docker compose up -d --build
```

This starts PostgreSQL, Redis and Qdrant, applies the migration, then serves the
API at <http://localhost:8000/docs>. Ports are published on localhost only;
PostgreSQL uses 5433 and Redis 6380 to avoid clashing with other local projects.
Replace the sample development password before any non-local deployment.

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
| 1. Foundation | Repository, metadata DB, KB/document lifecycle, Core IAM contract, object storage | In progress — create, upload and status work locally; needs Core IAM contract and object storage |
| 2. Processing | Parser/OCR, chunking, embedding, Qdrant indexing, worker queues | In progress — OCR for PDFs works; no separate worker yet |
| 3. Retrieval | Hybrid search, ACL re-check, reranking, citations, Agent API | In progress — dense search and cited answers only |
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
