"""调用链埋点：收集 span / log 并批量上报管理后台「监控中心」（fail-open）。

设计目标：
- 埋点调用必须轻量、非阻塞、永不抛出异常（业务主流程不受监控影响）；
- span / log 先入内存缓冲，由后台协程每 2s 批量 POST 到管理后台
  /observability/spans 与 /observability/logs；
- 管理后台不可达时静默丢弃（fail-open），不影响对话主流程；
- 时间戳统一用 naive UTC（与管理后台 datetime.now() 的 naive UTC 对齐，避免 8h 偏移）。
"""
from __future__ import annotations

import asyncio
import os
import time
import uuid
from datetime import datetime, timezone

import httpx

_AGENT_KB_BASE_URL = os.getenv("AGENT_KB_BASE_URL", "http://host.docker.internal:8001/api/v1")
_KB_SERVICE_API_KEY = os.getenv("KB_SERVICE_API_KEY", "kb-internal-9f8e7d6c5b4a")
_ENABLED = os.getenv("OBSERVABILITY_ENABLED", "true").lower() not in ("0", "false", "no", "off")
_TIMEOUT = httpx.Timeout(5.0, connect=3.0)

# 内存缓冲（append 在 CPython GIL 下原子；flush 用 tuple 交换引用避免加锁）
_spans: list[dict] = []
_logs: list[dict] = []
_flush_lock = asyncio.Lock()
_flusher_task: asyncio.Task | None = None


def _utcnow_iso() -> str:
    """naive UTC ISO 字符串（无 tz 后缀），与管理后台 datetime.now() 对齐。"""
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat()


def _headers() -> dict:
    return {"Authorization": f"Bearer {_KB_SERVICE_API_KEY}"}


def new_trace_id() -> str:
    """生成一条调用链 id。"""
    return uuid.uuid4().hex[:16]


def new_span_id() -> str:
    return uuid.uuid4().hex[:12]


def record_span(span: dict) -> None:
    """把一条已完成的 span 入缓冲；任何异常静默。"""
    if not _ENABLED:
        return
    try:
        _spans.append(span)
    except Exception:  # noqa: BLE001
        pass


def record_log(
    message: str,
    *,
    trace_id: str | None = None,
    level: str = "info",
    attributes: dict | None = None,
) -> None:
    """把一条结构化日志入缓冲；任何异常静默。"""
    if not _ENABLED:
        return
    try:
        _logs.append(
            {
                "trace_id": trace_id,
                "service": "ai-platform",
                "level": level,
                "message": message,
                "attributes": attributes,
            }
        )
    except Exception:  # noqa: BLE001
        pass


async def flush() -> None:
    """把缓冲的 span / log 批量上报管理后台；任何异常静默丢弃（fail-open）。"""
    global _spans, _logs
    if not _ENABLED:
        return
    async with _flush_lock:
        spans, _spans = _spans, []
        logs, _logs = _logs, []
        if not spans and not logs:
            return
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
            if spans:
                await client.post(
                    f"{_AGENT_KB_BASE_URL}/observability/spans",
                    json={"spans": spans},
                    headers=_headers(),
                )
            if logs:
                await client.post(
                    f"{_AGENT_KB_BASE_URL}/observability/logs",
                    json={"logs": logs},
                    headers=_headers(),
                )
    except Exception:  # noqa: BLE001
        pass


class Span:
    """一条 span：构造即开始计时，finish() 计算耗时并入缓冲（幂等）。"""

    def __init__(
        self,
        trace_id: str,
        name: str,
        *,
        kind: str = "internal",
        parent_span_id: str | None = None,
        username: str | None = None,
        user_id: int | None = None,
        conversation_id: int | None = None,
        model: str | None = None,
    ) -> None:
        self.trace_id = trace_id
        self.span_id = new_span_id()
        self.parent_span_id = parent_span_id
        self.name = name
        self.kind = kind
        self.username = username
        self.user_id = user_id
        self.conversation_id = conversation_id
        self.model = model
        self.start_time = _utcnow_iso()
        self._start = time.monotonic()
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.attributes: dict | None = None

    def set_tokens(self, prompt: int, completion: int) -> None:
        self.prompt_tokens = int(prompt or 0)
        self.completion_tokens = int(completion or 0)

    def set_attributes(self, attrs: dict) -> None:
        self.attributes = attrs

    def finish(self, status: str = "ok") -> None:
        """结束计时并入缓冲；重复调用只生效一次。"""
        if self._start is None:
            return
        duration_ms = int((time.monotonic() - self._start) * 1000)
        self._start = None
        record_span(
            {
                "trace_id": self.trace_id,
                "span_id": self.span_id,
                "parent_span_id": self.parent_span_id,
                "service": "ai-platform",
                "name": self.name,
                "kind": self.kind,
                "status": status,
                "start_time": self.start_time,
                "duration_ms": duration_ms,
                "user_id": self.user_id,
                "username": self.username,
                "conversation_id": self.conversation_id,
                "model": self.model,
                "prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens,
                "attributes": self.attributes,
            }
        )


async def _flusher_loop(interval: float) -> None:
    while True:
        await asyncio.sleep(interval)
        await flush()


def start_flusher(interval: float = 2.0) -> None:
    """启动后台批量上报协程（幂等）。由 lifespan 调用。"""
    global _flusher_task
    if _flusher_task is None or _flusher_task.done():
        _flusher_task = asyncio.create_task(_flusher_loop(interval))


async def stop_flusher() -> None:
    """停止后台协程并做最后一次 flush。由 lifespan 关闭钩子调用。"""
    global _flusher_task
    if _flusher_task is not None:
        _flusher_task.cancel()
        try:
            await _flusher_task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001
            pass
        _flusher_task = None
    await flush()
