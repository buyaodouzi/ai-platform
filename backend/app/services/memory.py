"""app/services/memory.py —— 长期记忆：滚动摘要（会话内）+ 语义召回（跨会话）。

动机：会话越长，纯 trim（context.py）只会「丢弃」最旧的消息，模型会忘记
早已讨论过的用户偏好、决策与待办。长期记忆用两层补齐：

  1. 滚动摘要（会话内）：消息数超过阈值时，把「最近窗口之外」的旧消息压缩成
     记忆摘要，后续每轮作为 system 消息前置。
  2. 语义召回（跨会话）：每个会话的记忆摘要同时 embedding 进 Qdrant
     （user_memories 集合），每轮把当前 query 向量化，召回该用户历史会话里
     最相关的 top_k 条记忆，一并作为 system 记忆注入。

策略（fail-open）：LLM 摘要 / Embedding / Qdrant 任一失败都静默跳过，
不阻塞对话主流程。
"""
from __future__ import annotations

import time

from app.core.config import settings
from app.services import sqlite_store

# Qdrant 记忆集合（与 RAG 的 documents 集合分离）
_MEMORY_COLLECTION = "user_memories"

# 前置到对话的 system 记忆提示词（明确告诉模型这是历史记忆）
_MEMORY_PREFIX = (
    "[对话历史记忆]\n以下是你们之前对话的要点摘要，用于帮助理解上下文，"
    "回答时若相关请自然地利用这些记忆：\n"
)

_SUMMARIZE_SYSTEM = (
    "你是对话记忆压缩助手。请把下面的对话内容压缩成简洁的记忆要点，"
    "保留：用户的关键信息与偏好、已做出的决策、待办事项、重要事实与结论。"
    "丢弃寒暄和已解决的一次性问答细节。只输出压缩后的记忆文本，"
    "不要任何解释、标题或 Markdown 标记。"
)


# ---------- Qdrant 辅助（语义召回，fail-open） ----------

def _qdrant_client():
    from qdrant_client import QdrantClient

    return QdrantClient(host=settings.qdrant_host, port=settings.qdrant_port)


def _ensure_collection() -> bool:
    """确保 user_memories 集合存在；失败返回 False（fail-open）。"""
    try:
        client = _qdrant_client()
        if not client.collection_exists(_MEMORY_COLLECTION):
            from qdrant_client.models import Distance, VectorParams

            client.create_collection(
                collection_name=_MEMORY_COLLECTION,
                vectors_config=VectorParams(
                    size=settings.embedding_dimensions,
                    distance=Distance.COSINE,
                ),
            )
        return True
    except Exception:  # noqa: BLE001
        return False


async def _embed(text: str) -> list[float] | None:
    """文本向量化；失败返回 None。"""
    from app.services.rag.embedding import embed_query

    try:
        return await embed_query(text)
    except Exception:  # noqa: BLE001
        return None


async def store_memory_vector(user_id: int, conversation_id: int, summary: str) -> None:
    """把记忆摘要 embedding 后写入 Qdrant；失败静默（fail-open）。"""
    if not settings.memory_enabled or not _ensure_collection():
        return
    vec = await _embed(summary)
    if vec is None:
        return
    try:
        from qdrant_client.models import PointStruct

        client = _qdrant_client()
        # 复合 id：user_id:conversation_id 编码为确定性 UUID（Qdrant 点 id 只收整数/UUID），
        # 避免多用户 Pod 共享 Qdrant 时 id 冲突，且同会话重复写入幂等覆盖。
        import uuid

        point_id = str(
            uuid.uuid5(uuid.NAMESPACE_URL, f"{user_id}:{conversation_id}")
        )
        client.upsert(
            collection_name=_MEMORY_COLLECTION,
            points=[
                PointStruct(
                    id=point_id,
                    vector=vec,
                    payload={
                        "user_id": user_id,
                        "conversation_id": conversation_id,
                        "summary": summary,
                        "updated_at": time.time(),
                    },
                )
            ],
        )
    except Exception:  # noqa: BLE001
        pass
    # 写入后懒触发遗忘机制（TTL 过期 + 容量淘汰，fail-open）
    await _evict_memories(user_id)


async def _evict_memories(user_id: int) -> None:
    """遗忘机制：TTL 过期 + 每用户容量淘汰，懒触发（fail-open）。

    - TTL：超过 memory_ttl_days 天未更新的记忆点删除（Qdrant Range 过滤 + SQLite 联表）；
    - 容量：每用户最多保留 memory_max_per_user 条记忆，超出按 updated_at 删最旧。

    0 表示禁用对应机制；任一环节异常静默跳过，不影响对话主流程。
    """
    ttl = settings.memory_ttl_days
    cap = settings.memory_max_per_user
    if not settings.memory_enabled or (not ttl and not cap):
        return

    # 1. Qdrant 侧（payload 有 user_id + updated_at）
    try:
        if _ensure_collection():
            from qdrant_client.models import (
                FieldCondition,
                Filter,
                FilterSelector,
                MatchValue,
                Range,
            )

            client = _qdrant_client()
            if ttl:
                cutoff = time.time() - ttl * 86400
                client.delete(
                    collection_name=_MEMORY_COLLECTION,
                    points_selector=FilterSelector(
                        filter=Filter(
                            must=[
                                FieldCondition(key="user_id", match=MatchValue(value=user_id)),
                                FieldCondition(key="updated_at", range=Range(lt=cutoff)),
                            ]
                        )
                    ),
                )
            if cap:
                points, _ = client.scroll(
                    collection_name=_MEMORY_COLLECTION,
                    scroll_filter=Filter(
                        must=[FieldCondition(key="user_id", match=MatchValue(value=user_id))]
                    ),
                    with_payload=True,
                    with_vectors=False,
                    limit=1000,
                )
                if len(points) > cap:
                    points.sort(
                        key=lambda p: (p.payload or {}).get("updated_at", 0),
                        reverse=True,
                    )
                    stale_ids = [p.id for p in points[cap:]]
                    if stale_ids:
                        client.delete(
                            collection_name=_MEMORY_COLLECTION,
                            points_selector=stale_ids,
                        )
    except Exception:  # noqa: BLE001
        pass

    # 2. SQLite 侧（conversation_memories 联表 conversations 拿 user_id）
    try:
        await sqlite_store.evict_memories(user_id, ttl_days=ttl, max_count=cap)
    except Exception:  # noqa: BLE001
        pass


async def recall_memories(
    user_id: int,
    query: str,
    top_k: int | None = None,
    exclude_conversation_id: int | None = None,
) -> list[str]:
    """按语义召回该用户的历史会话记忆摘要；失败返回空列表（fail-open）。"""
    if not settings.memory_enabled or not query or not query.strip():
        return []
    if not _ensure_collection():
        return []
    vec = await _embed(query.strip())
    if vec is None:
        return []

    k = top_k or settings.memory_recall_top_k
    try:
        from qdrant_client.models import FieldCondition, Filter, MatchValue

        client = _qdrant_client()
        # 多取一条，供排除当前会话后仍能凑满 top_k
        result = client.query_points(
            collection_name=_MEMORY_COLLECTION,
            query=vec,
            query_filter=Filter(
                must=[FieldCondition(key="user_id", match=MatchValue(value=user_id))]
            ),
            limit=k + 1,
        )
        out: list[str] = []
        for p in result.points:
            payload = p.payload or {}
            if exclude_conversation_id is not None and payload.get("conversation_id") == exclude_conversation_id:
                continue
            summary = payload.get("summary")
            if summary:
                out.append(str(summary))
            if len(out) >= k:
                break
        return out
    except Exception:  # noqa: BLE001
        return []


# ---------- 滚动摘要（会话内） ----------

def _keep_count() -> int:
    return max(1, settings.memory_recent_keep)


def _older_messages(messages: list[dict], last_summarized_id: int | None) -> list[dict]:
    """落在保留窗口之外、且尚未被摘要过的消息（按 id 递增）。"""
    keep = _keep_count()
    older = messages[:-keep]
    if last_summarized_id is not None:
        older = [m for m in older if m["id"] > last_summarized_id]
    return older


async def get_memory(conversation_id: int) -> dict | None:
    """读取会话当前记忆摘要。"""
    return await sqlite_store.get_memory(conversation_id)


async def _llm_summarize(
    username: str,
    model: str,
    old_summary: str | None,
    new_messages: list[dict],
) -> str | None:
    """调用 LLM 把「旧摘要 + 新增对话」合并压缩；失败返回 None（fail-open）。"""
    from app.services import llm

    transcript = "\n".join(f"{m['role']}: {m['content']}" for m in new_messages)
    prompt = f"[已有记忆]\n{old_summary or '（无）'}\n\n[新增对话]\n{transcript}"
    try:
        return await llm.chat(
            username,
            model,
            [
                {"role": "system", "content": _SUMMARIZE_SYSTEM},
                {"role": "user", "content": prompt},
            ],
            reasoning_level="low",
        )
    except Exception:  # noqa: BLE001
        return None


async def roll_memory(
    conversation_id: int,
    user_id: int,
    username: str,
    model: str,
) -> str | None:
    """滚动更新长期记忆；返回最新摘要文本（无需更新或无记忆时返回 None）。"""
    if not settings.memory_enabled:
        return None

    messages = await sqlite_store.get_messages(conversation_id)
    existing = await sqlite_store.get_memory(conversation_id)

    # 未到阈值：直接返回已有摘要（若有）
    if len(messages) <= settings.memory_trigger_count:
        return existing["summary"] if existing else None

    # 到阈值：只压缩「新增且落在保留窗口之外」的消息
    last_id = existing["last_message_id"] if existing else None
    older = _older_messages(messages, last_id)
    if not older:
        return existing["summary"] if existing else None

    old_summary = existing["summary"] if existing else None
    summary = await _llm_summarize(username, model, old_summary, older)
    if summary is None:
        # LLM 摘要失败：保留旧摘要（fail-open），不影响主流程
        return old_summary

    await sqlite_store.upsert_memory(conversation_id, summary, older[-1]["id"])
    # 语义召回用：摘要同步写入 Qdrant（失败静默）
    await store_memory_vector(user_id, conversation_id, summary)
    return summary


# ---------- 组合 ----------

async def memory_context(
    conversation_id: int,
    user_id: int,
    username: str,
    model: str,
    query: str | None = None,
) -> str | None:
    """组合「滚动摘要 + 语义召回」为一段 system 记忆消息；无记忆返回 None。"""
    rolling = await roll_memory(conversation_id, user_id, username, model)
    recalled = await recall_memories(
        user_id, query or "", exclude_conversation_id=conversation_id
    )

    parts: list[str] = []
    if rolling:
        parts.append(rolling)
    if recalled:
        parts.append(
            "（以下是与当前问题相关的历史会话记忆，按语义相似度召回）\n"
            + "\n".join(f"- {s}" for s in recalled)
        )
    if not parts:
        return None
    return _MEMORY_PREFIX + "\n\n".join(parts)
