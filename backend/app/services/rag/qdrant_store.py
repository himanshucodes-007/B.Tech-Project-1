import uuid
from dataclasses import dataclass
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PayloadSchemaType,
    PointStruct,
    VectorParams,
)

from app.core.config import get_settings


@dataclass
class VectorHit:
    chunk_id: str
    score: float
    payload: dict


def _client() -> QdrantClient:
    settings = get_settings()
    return QdrantClient(
        url=settings.qdrant_url,
        api_key=settings.qdrant_api_key or None,
        timeout=5.0,
        check_compatibility=False,
    )


def ensure_collection(dim: int | None = None) -> None:
    settings = get_settings()
    vector_dim = dim or settings.embedding_dimension
    client = _client()
    existing = {c.name for c in client.get_collections().collections}
    if settings.qdrant_collection not in existing:
        client.create_collection(
            collection_name=settings.qdrant_collection,
            vectors_config=VectorParams(size=vector_dim, distance=Distance.COSINE),
        )
        client.create_payload_index(
            collection_name=settings.qdrant_collection,
            field_name="user_id",
            field_schema=PayloadSchemaType.KEYWORD,
        )
        client.create_payload_index(
            collection_name=settings.qdrant_collection,
            field_name="document_id",
            field_schema=PayloadSchemaType.KEYWORD,
        )


def upsert_document_vectors(
    *,
    points: list[tuple[str, list[float], dict]],
) -> None:
    if not points:
        return
    settings = get_settings()
    ensure_collection(len(points[0][1]))
    client = _client()
    structs = [
        PointStruct(id=point_id, vector=vec, payload=payload)
        for point_id, vec, payload in points
    ]
    client.upsert(collection_name=settings.qdrant_collection, points=structs)


def delete_document_vectors(*, user_id: uuid.UUID, document_id: uuid.UUID) -> None:
    settings = get_settings()
    client = _client()
    existing = {c.name for c in client.get_collections().collections}
    if settings.qdrant_collection not in existing:
        return
    client.delete(
        collection_name=settings.qdrant_collection,
        points_selector=Filter(
            must=[
                FieldCondition(key="user_id", match=MatchValue(value=str(user_id))),
                FieldCondition(key="document_id", match=MatchValue(value=str(document_id))),
            ]
        ),
    )


def search_user_vectors(
    *,
    user_id: uuid.UUID,
    query_vector: list[float],
    top_k: int = 12,
    document_id: uuid.UUID | None = None,
) -> list[VectorHit]:
    settings = get_settings()
    client = _client()
    existing = {c.name for c in client.get_collections().collections}
    if settings.qdrant_collection not in existing:
        return []

    must_conditions = [
        FieldCondition(key="user_id", match=MatchValue(value=str(user_id)))
    ]
    if document_id is not None:
        must_conditions.append(
            FieldCondition(key="document_id", match=MatchValue(value=str(document_id)))
        )

    res = client.query_points(
        collection_name=settings.qdrant_collection,
        query=query_vector,
        query_filter=Filter(must=must_conditions),
        limit=top_k,
        with_payload=True,
    )
    hits: list[VectorHit] = []
    for pt in res.points:
        payload = pt.payload or {}
        hits.append(
            VectorHit(
                chunk_id=str(payload.get("chunk_id") or pt.id),
                score=float(pt.score),
                payload=payload,
            )
        )
    return hits
