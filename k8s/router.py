"""按用户路由的轻量 Gateway（模型 A，Phase 3）。

职责（对应设计文档 §6「header 路由」）：
- 解析 Authorization: Bearer <jwt> → 解出 user_id（sub）。
- 转发到该用户专属 Service `ai-user-{user_id}:8000`。
- 上游未就绪（Pod 已 scale-to-0 或未建）时，触发 provisioner 拉起再重试。
- 支持 SSE 流式透传（chat/编排都是 SSE）。

部署：单副本 Deployment + Service `ai-router`，Ingress 把域名/前缀指向它。
依赖：httpx + pyjwt（与 backend 同源）；env：SECRET_KEY / NAMESPACE / BACKEND_IMAGE。
"""

from __future__ import annotations

import asyncio
import hmac
import os
import time

import httpx
import jwt
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

SECRET_KEY = os.getenv("SECRET_KEY", "change-me-in-production")
JWT_ALGORITHM = "HS256"
NAMESPACE = os.getenv("NAMESPACE", "ai-platform")
BACKEND_IMAGE = os.getenv("BACKEND_IMAGE", "ai-platform-backend:latest")
# 灰度切换（Phase 4）：已纳入 K8s 的用户 ID 集合；未纳入的回退到旧 compose 后端。
#   "*"            = 全部走 K8s（默认，全量切换后）
#   ""             = 全部回退（灰度开始前）
#   "1,2,3"        = 仅这些 user_id 走 K8s，其余回退
GRADUATED_USER_IDS = os.getenv("GRADUATED_USER_IDS", "*").strip()
# 旧 compose 后端（灰度期间接收未纳入用户）；空 = 未配置（未纳入用户会 503）
FALLBACK_BACKEND_URL = os.getenv("FALLBACK_BACKEND_URL", "").strip().rstrip("/")
# 共享控制面（登录/注册等无 token 的公开端点由它处理，无法按 user_id 路由）；
# 灰度期间指向旧 compose 后端（同一 SECRET_KEY + 同一 MySQL users，token 互通）。
CONTROL_PLANE_URL = os.getenv("CONTROL_PLANE_URL", "").strip().rstrip("/")
# 管理面密钥：admin 后台经 `/admin/instances` 控制用户容器组时用 Bearer 传递；
# 空 = 管理面禁用（所有 /admin/* 返回 403）。与 admin 侧 ai_router_api_key 保持一致。
ADMIN_API_KEY = os.getenv("ADMIN_API_KEY", "").strip()
# 无 token 的公开端点（无需 user_id，转发到控制面）；注意 path 参数不含前导斜杠
PUBLIC_PATHS = {"api/v1/auth/login", "api/v1/auth/register"}
# 唤醒重试：最多等 N 秒，每 RETRY_INTERVAL 秒探测一次
WAKE_TIMEOUT_SECONDS = 60.0
RETRY_INTERVAL_SECONDS = 2.0
CONNECT_TIMEOUT_SECONDS = 5.0

app = FastAPI(title="ai-router")


@app.get("/healthz")
async def healthz():
    """网关自身健康检查（供 readiness/liveness 探针；不依赖上游）。"""
    return {"status": "ok"}


def _user_id_from_token(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        return ""
    token = authorization.removeprefix("Bearer ").strip()
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError:
        return ""
    return str(payload.get("sub", ""))


def _is_graduated(user_id: str) -> bool:
    """判断该用户是否已纳入 K8s（灰度名单）。"""
    spec = GRADUATED_USER_IDS
    if spec == "*":
        return True
    if not spec:
        return False
    return user_id in {x.strip() for x in spec.split(",") if x.strip()}


def _upstream_base(user_id: str) -> str:
    """该用户的目标上游 base URL（已纳入→专属 Pod；未纳入→旧后端）。"""
    if _is_graduated(user_id):
        return f"http://ai-user-{user_id}:8000"
    return FALLBACK_BACKEND_URL


def _upstream_url(user_id: str, path: str) -> str:
    return f"{_upstream_base(user_id)}/{path}"


async def _forward_plain(request: Request, base: str, path: str):
    """转发到固定 base（公开端点/控制面），无 token、无唤醒。透传字节 + SSE。"""
    url = f"{base}/{path}"
    if request.url.query:
        url = f"{url}?{request.url.query}"
    headers = {k: v for k, v in request.headers.items() if k.lower() != "host"}
    body = await request.body()

    def _open():
        return httpx.AsyncClient(
            timeout=httpx.Timeout(CONNECT_TIMEOUT_SECONDS, read=None)
        )

    client = _open()
    try:
        req = client.build_request(request.method, url, headers=headers, content=body or None)
        upstream = await client.send(req, stream=True)
        content_type = upstream.headers.get("content-type", "application/json")
        if "text/event-stream" in content_type:
            async def _stream():
                async for chunk in upstream.aiter_bytes():
                    yield chunk
                await client.aclose()

            return StreamingResponse(
                _stream(),
                status_code=upstream.status_code,
                headers={"content-type": content_type},
            )
        resp_body = await upstream.aread()
        await client.aclose()
        return Response(
            content=resp_body,
            status_code=upstream.status_code,
            headers={"content-type": content_type},
        )
    except httpx.HTTPError:
        await client.aclose()
        return JSONResponse({"detail": "控制面不可达"}, status_code=502)


def _ensure_up(user_id: str) -> None:
    """惰性导入 provisioner 并确保实例已拉起（首次登录 / scale-to-0 唤醒）。"""
    # 与 provisioner.py 同目录；本文件被部署到同一镜像/目录时可直接 import
    try:
        from provisioner import ensure_user_instance
    except ImportError:
        return  # provisioner 不可用（如本地联调）则跳过，直接探测
    ensure_user_instance(user_id, BACKEND_IMAGE, NAMESPACE)


async def _wait_until_ready(user_id: str) -> bool:
    """探测用户实例 /health，直到就绪或超时。"""
    url = _upstream_url(user_id, "api/v1/health")
    deadline = time.monotonic() + WAKE_TIMEOUT_SECONDS
    async with httpx.AsyncClient(timeout=CONNECT_TIMEOUT_SECONDS) as client:
        while time.monotonic() < deadline:
            try:
                r = await client.get(url)
                if r.status_code == 200:
                    return True
            except httpx.HTTPError:
                pass
            await asyncio.sleep(RETRY_INTERVAL_SECONDS)
    return False


# ---------------------------------------------------------------------------
# 管理面（admin 后台经此控制用户容器组；须注册在 catch-all 之前）
# ---------------------------------------------------------------------------

def _admin_authorized(request: Request) -> bool:
    """校验管理面 Bearer 密钥（常数时间比较）。"""
    if not ADMIN_API_KEY:
        return False
    auth = request.headers.get("authorization", "")
    token = (
        auth.removeprefix("Bearer ").strip() if auth.startswith("Bearer ") else ""
    )
    return bool(token) and hmac.compare_digest(token, ADMIN_API_KEY)


def _cluster_error(exc: Exception) -> JSONResponse:
    """K8s 未接入/调用失败时的降级响应（admin 据此显示「未接入集群」）。"""
    return JSONResponse(
        {"connected": False, "detail": f"K8s 集群未接入或不可用: {exc}"},
        status_code=503,
    )


@app.get("/admin/instances")
def admin_list_instances(request: Request):
    if not _admin_authorized(request):
        return JSONResponse({"detail": "管理面未授权"}, status_code=403)
    try:
        from provisioner import list_user_instances
    except ImportError as exc:
        return _cluster_error(exc)
    try:
        return {"connected": True, "instances": list_user_instances(NAMESPACE)}
    except Exception as exc:  # noqa: BLE001
        return _cluster_error(exc)


@app.get("/admin/instances/{user_id}")
def admin_get_instance(request: Request, user_id: str):
    if not _admin_authorized(request):
        return JSONResponse({"detail": "管理面未授权"}, status_code=403)
    try:
        from provisioner import get_user_instance
    except ImportError as exc:
        return _cluster_error(exc)
    try:
        return {
            "connected": True,
            "instance": get_user_instance(user_id, NAMESPACE),
        }
    except Exception as exc:  # noqa: BLE001
        return _cluster_error(exc)


@app.post("/admin/instances/{user_id}/wake")
def admin_wake_instance(request: Request, user_id: str):
    """唤醒（scale=1 或首次创建）。"""
    if not _admin_authorized(request):
        return JSONResponse({"detail": "管理面未授权"}, status_code=403)
    try:
        from provisioner import ensure_user_instance
    except ImportError as exc:
        return _cluster_error(exc)
    try:
        return {
            "connected": True,
            "result": ensure_user_instance(user_id, BACKEND_IMAGE, NAMESPACE),
        }
    except Exception as exc:  # noqa: BLE001
        return _cluster_error(exc)


@app.post("/admin/instances/{user_id}/sleep")
def admin_sleep_instance(request: Request, user_id: str):
    """休眠（scale-to-0，PVC 保留）。"""
    if not _admin_authorized(request):
        return JSONResponse({"detail": "管理面未授权"}, status_code=403)
    try:
        from provisioner import scale_user_instance
    except ImportError as exc:
        return _cluster_error(exc)
    try:
        return {
            "connected": True,
            "result": scale_user_instance(user_id, 0, NAMESPACE),
        }
    except Exception as exc:  # noqa: BLE001
        return _cluster_error(exc)


@app.post("/admin/instances/{user_id}/restart")
def admin_restart_instance(request: Request, user_id: str):
    """滚动重启（打 restartedAt 注解触发 RS 重建 Pod）。"""
    if not _admin_authorized(request):
        return JSONResponse({"detail": "管理面未授权"}, status_code=403)
    try:
        from provisioner import restart_user_instance
    except ImportError as exc:
        return _cluster_error(exc)
    try:
        return {
            "connected": True,
            "result": restart_user_instance(user_id, NAMESPACE),
        }
    except Exception as exc:  # noqa: BLE001
        return _cluster_error(exc)


@app.delete("/admin/instances/{user_id}")
def admin_delete_instance(request: Request, user_id: str, delete_pvc: bool = True):
    """删除用户容器组；delete_pvc=True 连同 PVC 删除，False 保留数据卷。"""
    if not _admin_authorized(request):
        return JSONResponse({"detail": "管理面未授权"}, status_code=403)
    try:
        from provisioner import delete_user_instance
    except ImportError as exc:
        return _cluster_error(exc)
    try:
        return {
            "connected": True,
            "result": delete_user_instance(user_id, NAMESPACE, delete_pvc=delete_pvc),
        }
    except Exception as exc:  # noqa: BLE001
        return _cluster_error(exc)


@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"])
async def route(request: Request, path: str):
    # 公开端点（登录/注册）无 token，转发到共享控制面
    if path in PUBLIC_PATHS:
        if not CONTROL_PLANE_URL:
            return JSONResponse(
                {"detail": "控制面未配置，公开端点不可用"}, status_code=503
            )
        return await _forward_plain(request, CONTROL_PLANE_URL, path)

    user_id = _user_id_from_token(request.headers.get("authorization"))
    if not user_id:
        return JSONResponse({"detail": "未登录或 token 无效"}, status_code=401)

    graduated = _is_graduated(user_id)
    base = _upstream_base(user_id)
    if not base:
        # 未纳入灰度且未配置回退后端：明确拒绝，避免静默丢请求
        return JSONResponse(
            {"detail": "该用户未纳入灰度且未配置回退后端"}, status_code=503
        )

    url = _upstream_url(user_id, path)
    query = request.url.query
    if query:
        url = f"{url}?{query}"

    method = request.method
    headers = {k: v for k, v in request.headers.items() if k.lower() != "host"}
    body = await request.body()

    # 透传（含 SSE 流式）。先直连一次；连接失败则唤醒重试。
    # connect=5s 快速失败；read=None 允许 SSE 无限流（非 SSE 由可信上游保证快速返回）
    def _open_stream():
        return httpx.AsyncClient(
            timeout=httpx.Timeout(CONNECT_TIMEOUT_SECONDS, read=None)
        )

    client = _open_stream()
    try:
        req = client.build_request(
            method, url, headers=headers, content=body or None
        )
        try:
            upstream = await client.send(req, stream=True)
        except httpx.HTTPError:
            # 已纳入灰度的用户：Pod 未拉起 → 唤醒 + 重试；未纳入：回退后端不可达 → 502
            if not graduated:
                await client.aclose()
                return JSONResponse({"detail": "回退后端不可达"}, status_code=502)
            _ensure_up(user_id)
            if not await _wait_until_ready(user_id):
                await client.aclose()
                return JSONResponse(
                    {"detail": "实例启动超时，请稍后重试"}, status_code=503
                )
            client = _open_stream()
            req = client.build_request(method, url, headers=headers, content=body or None)
            upstream = await client.send(req, stream=True)

        content_type = upstream.headers.get("content-type", "application/json")
        if "text/event-stream" in content_type:
            async def _stream():
                async for chunk in upstream.aiter_bytes():
                    yield chunk
                await client.aclose()

            return StreamingResponse(
                _stream(),
                status_code=upstream.status_code,
                headers={"content-type": content_type},
            )

        resp_body = await upstream.aread()
        await client.aclose()
        # 原样透传字节与 content-type（勿用 JSONResponse，会二次序列化破坏 JSON/二进制）
        return Response(
            content=resp_body,
            status_code=upstream.status_code,
            headers={"content-type": content_type},
        )
    except Exception:
        await client.aclose()
        return JSONResponse({"detail": "网关转发失败"}, status_code=502)
