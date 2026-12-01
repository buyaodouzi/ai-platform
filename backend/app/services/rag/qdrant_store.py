"""Qdrant 向量存储。"""
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchValue,
    PointStruct,
    VectorParams,
)

from app.core.config import settings

_client = QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port)


def ensure_collection() -> None:
    """确保集合存在（不存在则创建）。"""
    if not _client.collection_exists(settings.qdrant_collection):
        _client.create_collection(
            collection_name=settings.qdrant_collection,
            vectors_config=VectorParams(
                size=settings.embedding_dimensions,
                distance=Distance.COSINE,
            ),
        )


def upsert_chunks(
    chunk_ids: list[int], vectors: list[list[float]], payloads: list[dict]
) -> None:
    """批量写入向量 + payload。"""
    ensure_collection()
    points = [
        PointStruct(id=cid, vector=vec, payload=payload)
        for cid, vec, payload in zip(chunk_ids, vectors, payloads)
    ]
    _client.upsert(collection_name=settings.qdrant_collection, points=points)


def delete_by_document(document_id: int) -> None:
    """删除某文档的所有向量。"""
    if not _client.collection_exists(settings.qdrant_collection):
        return
    _client.delete(
        collection_name=settings.qdrant_collection,
        points_selector=FilterSelector(
            filter=Filter(
                must=[
                    FieldCondition(
                        key="document_id", match=MatchValue(value=document_id)
                    )
                ]
            )
        ),
    )
