from __future__ import annotations

import uuid

from qdrant_client import AsyncQdrantClient, models

from app.core.config import settings
from app.services.embedding import DIMENSION

# One collection is shared by every tenant; each query filters on tenant and knowledge base.
COLLECTION = "rag_bge_m3_int8"

client = AsyncQdrantClient(url=settings.qdrant_url, timeout=30)


async def ensure_collection() -> None:
    if await client.collection_exists(COLLECTION):
        return
    await client.create_collection(
        COLLECTION,
        vectors_config=models.VectorParams(size=DIMENSION, distance=models.Distance.COSINE),
    )
    for name in ("tenant_id", "knowledge_base_id", "document_id"):
        await client.create_payload_index(
            COLLECTION, name, field_schema=models.PayloadSchemaType.KEYWORD
        )


async def upsert(
    tenant_id: uuid.UUID,
    knowledge_base_id: uuid.UUID,
    document_id: uuid.UUID,
    vectors: dict[uuid.UUID, list[float]],
) -> None:
    payload = {
        "tenant_id": str(tenant_id),
        "knowledge_base_id": str(knowledge_base_id),
        "document_id": str(document_id),
    }
    await client.upsert(
        COLLECTION,
        [
            models.PointStruct(id=str(chunk_id), vector=vector, payload=payload)
            for chunk_id, vector in vectors.items()
        ],
        wait=True,
    )


async def delete_document(tenant_id: uuid.UUID, document_id: uuid.UUID) -> None:
    if await client.collection_exists(COLLECTION):
        selector = _match(tenant_id=tenant_id, document_id=document_id)
        await client.delete(COLLECTION, models.FilterSelector(filter=selector))


async def search(
    tenant_id: uuid.UUID, knowledge_base_id: uuid.UUID, vector: list[float], limit: int
) -> dict[uuid.UUID, float]:
    """Return chunk ids with their similarity, best first."""
    if not await client.collection_exists(COLLECTION):
        return {}
    result = await client.query_points(
        COLLECTION,
        query=vector,
        query_filter=_match(tenant_id=tenant_id, knowledge_base_id=knowledge_base_id),
        limit=limit,
        with_payload=False,
    )
    return {uuid.UUID(str(point.id)): point.score for point in result.points}


def _match(**values: uuid.UUID) -> models.Filter:
    return models.Filter(
        must=[
            models.FieldCondition(key=key, match=models.MatchValue(value=str(value)))
            for key, value in values.items()
        ]
    )
