"""MCP 工具宿主：连接管理后台「已发布」的 MCP 服务器，加载其 tools 为 LangChain 工具。

- stdio：在助手平台容器内拉起子进程（command/args/env/cwd）
- http：通过 streamable HTTP 端点连接
- 上传第三方包：先从管理后台 /mcps/{id}/download 拉取并解压到本地缓存，再以 cwd 指定运行

返回 (tools, client)：client 需保持存活（其内部持有 MCP 会话），图缓存持引用即可，无需手动关闭。
"""
from __future__ import annotations

import io
import os
import shutil
import zipfile
from pathlib import Path

import httpx
from langchain_mcp_adapters.client import MultiServerMCPClient

KB_BASE = os.getenv("AGENT_KB_BASE_URL", "http://host.docker.internal:8001/api/v1")
KB_MCPS_URL = f"{KB_BASE}/mcps"
KB_SERVICE_API_KEY = os.getenv("KB_SERVICE_API_KEY", "kb-internal-9f8e7d6c5b4a")
_AUTH_HEADERS = {"Authorization": f"Bearer {KB_SERVICE_API_KEY}"}

_CACHE_DIR = Path("/tmp/mcp_cache")


def _download_package(mcp_id: int) -> Path:
    """拉取上传包并解压到本地缓存目录，返回该目录（供 cwd 使用）。"""
    dest = _CACHE_DIR / str(mcp_id)
    resp = httpx.get(f"{KB_MCPS_URL}/{mcp_id}/download", headers=_AUTH_HEADERS, timeout=30.0)
    resp.raise_for_status()
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        for info in zf.infolist():
            # 基本 zip-slip 防护（来源是自家后台，仍保守处理）
            if info.filename.startswith("/") or ".." in info.filename.split("/"):
                continue
            zf.extract(info, dest)
    return dest


async def build_mcp_tools(enabled_ids: frozenset[int] | None = None):
    """连接「已发布」的 MCP（按用户过滤），返回 (tools, client)。

    失败时返回 ([], None)，不阻断 agent 启动。
    """
    try:
        resp = httpx.get(KB_MCPS_URL, headers=_AUTH_HEADERS, timeout=15.0)
        resp.raise_for_status()
        mcps = [m for m in resp.json() if m.get("status") == "published"]
    except Exception:
        return [], None

    if enabled_ids is not None:
        mcps = [m for m in mcps if m.get("id") in enabled_ids]
    if not mcps:
        return [], None

    configs: dict = {}
    for m in mcps:
        sid = m.get("id")
        if m.get("mcp_type") == "http":
            configs[f"mcp_{sid}"] = {
                "url": m.get("url"),
                "transport": "http",
            }
        else:  # stdio
            cfg = {"transport": "stdio", "command": m.get("command") or "python", "args": m.get("args") or []}
            if m.get("env"):
                cfg["env"] = {str(k): str(v) for k, v in m.get("env", {}).items()}
            if m.get("storage_path"):
                try:
                    cfg["cwd"] = str(_download_package(sid))
                except Exception:
                    continue  # 下载失败则跳过该 MCP
            configs[f"mcp_{sid}"] = cfg

    client = MultiServerMCPClient(configs)
    tools = []
    try:
        # 按服务器逐个加载，给工具名加 mcp_{id}_ 前缀避免冲突
        for key in configs:
            try:
                server_tools = await client.get_tools(server_name=key)
            except Exception:
                continue
            for t in server_tools:
                try:
                    t.name = f"{key}_{t.name}"
                except Exception:
                    pass
                tools.append(t)
    except Exception:
        return [], None
    return tools, client
