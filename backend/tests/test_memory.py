"""memory.py 单测：滚动摘要的窗口裁剪与增量判断（纯函数部分）。"""
from app.services import memory


def _msg(i: int) -> dict:
    return {"id": i, "role": "user", "content": f"msg{i}"}


def test_keep_count_min_one(monkeypatch):
    monkeypatch.setattr(memory.settings, "memory_recent_keep", 0)
    assert memory._keep_count() == 1


def test_keep_count(monkeypatch):
    monkeypatch.setattr(memory.settings, "memory_recent_keep", 20)
    assert memory._keep_count() == 20


def test_older_messages_basic(monkeypatch):
    monkeypatch.setattr(memory.settings, "memory_recent_keep", 3)
    msgs = [_msg(i) for i in range(1, 11)]  # 10 条消息
    older = memory._older_messages(msgs, None)
    assert [m["id"] for m in older] == [1, 2, 3, 4, 5, 6, 7]


def test_older_messages_last_summarized(monkeypatch):
    monkeypatch.setattr(memory.settings, "memory_recent_keep", 3)
    msgs = [_msg(i) for i in range(1, 11)]
    # 已摘要到 id=5，只取 id>5 且落在窗口外的消息
    older = memory._older_messages(msgs, 5)
    assert [m["id"] for m in older] == [6, 7]


def test_older_messages_empty(monkeypatch):
    monkeypatch.setattr(memory.settings, "memory_recent_keep", 3)
    # 消息数不超过 keep → 无旧消息
    assert memory._older_messages([_msg(1), _msg(2)], None) == []


def test_older_messages_all_summarized(monkeypatch):
    monkeypatch.setattr(memory.settings, "memory_recent_keep", 3)
    msgs = [_msg(i) for i in range(1, 11)]
    # 已摘要到 id=7（窗口外全部覆盖）→ 无新增旧消息
    assert memory._older_messages(msgs, 7) == []
