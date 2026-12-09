"""semantic_cache.py 单测：缓存键确定性 + UUID 合法性 + 命名空间隔离。"""
import uuid

from app.services import semantic_cache


def test_cache_key_deterministic():
    assert semantic_cache._cache_key(1, "m", "hello") == semantic_cache._cache_key(1, "m", "hello")


def test_cache_key_is_valid_uuid():
    key = semantic_cache._cache_key(1, "m", "hello")
    # Qdrant 点 id 只收整数/UUID；此处必须能解析为合法 UUID
    assert str(uuid.UUID(key)) == key


def test_cache_key_namespace_isolation():
    keys = {
        semantic_cache._cache_key(1, "m", "a"),
        semantic_cache._cache_key(2, "m", "a"),
        semantic_cache._cache_key(1, "n", "a"),
        semantic_cache._cache_key(1, "m", "b"),
    }
    assert len(keys) == 4
