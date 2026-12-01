"""Embedding：阿里云 DashScope text-embedding-v4（OpenAI 兼容协议）。"""
import httpx

from app.core.config import settings

_BATCH_SIZE = 20


async def embed_texts(texts: list[str]) -> list[list[float]]:
    """批量文本 → 向量，按输入顺序返回。"""
    if not texts:
        return []

    url = f"{settings.embedding_base_url}/embeddings"
    headers = {"Authorization": f"Bearer {settings.dashscope_api_key}"}
    results: list[list[float]] = []

    async with httpx.AsyncClient(timeout=60.0) as client:
        for i in range(0, len(texts), _BATCH_SIZE):
            batch = texts[i : i + _BATCH_SIZE]
            resp = await client.post(
                url,
                headers=headers,
                json={
                    "model": settings.embedding_model,
                    "input": batch,
                    "dimensions": settings.embedding_dimensions,
                },
            )
            if resp.status_code != 200:
                raise RuntimeError(f"Embedding API {resp.status_code}: {resp.text}")
            data = resp.json()["data"]
            for item in sorted(data, key=lambda x: x["index"]):
                results.append(item["embedding"])
    return results


async def embed_query(text: str) -> list[float]:
    """单个查询文本 → 向量。"""
    vecs = await embed_texts([text])
    return vecs[0]
