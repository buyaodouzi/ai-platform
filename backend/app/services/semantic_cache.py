"""app/services/semantic_cache.py —— 语义缓存：按查询向量相似度命中缓存。

动机：用户反复问相似问题（或多人问同一问题）时，每次都重调 LLM 既慢又费钱。
做法：把「查询 → 回答」连同查询向量写入 Qdrant 专用集合（semantic_cache），
下次查询先向量化，若与缓存中最相似项的余弦相似度 ≥ 阈值则直接返回缓存回答。

键设计：以 user_id:model 复合命名空间隔离（不同用户/不同模型的答案不可串用），
payload 里带 user_id + model，检索时过滤，保证命中不跨用户、不跨模型。

fail-open：Qdrant / Embedding 任一失败都静默跳过，回退到正常 LLM 调用。
"""
from __future__ import annotations

from app.core.config import settings


def _collection() -> str:
    return settings.semantic_cache_collection


def _client():
    from qdrant_client import QdrantClient

    return QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port)


def _ensure_collection() -> bool:
    try:
        client = _client()
        if not client.collection_exists(_collection()):
            from qdrant_client.models import Distance, VectorParams

            client.create_collection(
                collection_name=_collection(),
                vectors_config=VectorParams(
                    size=settings.embedding_dimensions,
                    distance=Distance.COSINE,
                ),
            )
        return True
    except Exception:  # noqa: BLE001
        return False


async def _embed(text: str) -> list[float] | None:
    from app.services.rag.embedding import embed_query

    try:
        return await embed_query(text)
    except Exception:  # noqa: BLE001
        return None


def _cache_key(user_id: int, model: str, query: str) -> str:
    """缓存点 id：user_id:model 命名空间 + 查询指纹，编码为确定性 UUID。

    Qdrant 点 id 仅接受无符号整数或 UUID；用 uuid5(URL namespace) 从稳定键派生，
    保证同一「用户+模型+查询」始终映射到同一 UUID（幂等 upsert 覆盖）。
    """
    import uuid

    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"{user_id}:{model}:{query}"))


async def lookup(user_id: int, model: str, query: str) -> str | None:
    """按查询向量相似度命中缓存回答；未命中返回 None（fail-open）。"""
    if not settings.semantic_cache_enabled or not query.strip():
        return None
    if not _ensure_collection():
        return None
    vec = await _embed(query.strip())
    if vec is None:
        return None
    try:
        from qdrant_client.models import FieldCondition, Filter, MatchValue

        result = _client().query_points(
            collection_name=_collection(),
            query=vec,
            query_filter=Filter(
                must=[
                    FieldCondition(key="user_id", match=MatchValue(value=user_id)),
                    FieldCondition(key="model", match=MatchValue(value=model)),
                ]
            ),
            limit=1,
        )
        points = result.points
        if not points:
            return None
        top = points[0]
        if top.score is None or top.score < settings.semantic_cache_threshold:
            return None
        answer = (top.payload or {}).get("answer")
        return str(answer) if answer else None
    except Exception:  # noqa: BLE001
        return None


async def store(user_id: int, model: str, query: str, answer: str) -> None:
    """缓存「查询 → 回答」；失败静默（fail-open）。"""
    if not settings.semantic_cache_enabled or not query.strip() or not answer:
        return
    if not _ensure_collection():
        return
    vec = await _embed(query.strip())
    if vec is None:
        return
    try:
        from qdrant_client.models import PointStruct

        _client().upsert(
            collection_name=_collection(),
            points=[
                PointStruct(
                    id=_cache_key(user_id, model, query),
                    vector=vec,
                    payload={"user_id": user_id, "model": model, "answer": answer},
                )
            ],
        )
    except Exception:  # noqa: BLE001
        return
