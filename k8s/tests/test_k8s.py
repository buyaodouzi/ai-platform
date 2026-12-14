"""k8s/ 组件（provisioner + router）的无集群单测。

运行（需依赖 fastapi/uvicorn/httpx/pyjwt/pyyaml/pytest）：
    pytest k8s/tests/test_k8s.py -v
或从仓库根：
    PYTHONPATH=k8s pytest k8s/tests/test_k8s.py -v
"""

from __future__ import annotations

import asyncio
import http.server
import os
import socket
import sys
import threading

import httpx
import jwt as pyjwt
import pytest

# 让测试能 import 同目录上一级的 provisioner.py / router.py
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import provisioner  # noqa: E402
import router  # noqa: E402


# ---------------------------------------------------------------------------
# provisioner：渲染 + 校验（纯函数，无集群）
# ---------------------------------------------------------------------------

def test_render_user_manifests():
    docs = provisioner.render_user_manifests(101, "reg/backend:v1")
    assert [d["kind"] for d in docs] == [
        "PersistentVolumeClaim",
        "Deployment",
        "Service",
    ]
    assert provisioner.validate_user_manifests(docs) == []


def test_render_router_paths():
    docs = provisioner.render_router_manifests("reg/router:v1", "reg/backend:v1")
    assert len(docs) == 3
    ing = next(d for d in docs if d["kind"] == "Ingress")
    paths = [
        (p["path"], p["backend"]["service"]["name"])
        for p in ing["spec"]["rules"][0]["http"]["paths"]
    ]
    assert paths == [("/api", "ai-router"), ("/", "ai-frontend")]


def test_render_shared_services():
    docs = provisioner.render_shared_services("reg/frontend:v1")
    assert len(docs) == 9
    pvcs = [d["metadata"]["name"] for d in docs if d["kind"] == "PersistentVolumeClaim"]
    assert "shared-mysql-data" in pvcs
    assert "shared-qdrant-storage" in pvcs


def test_validate_missing_env():
    docs = provisioner.render_user_manifests(101, "reg/backend:v1")
    dep = next(d for d in docs if d["kind"] == "Deployment")
    env = dep["spec"]["template"]["spec"]["containers"][0]["env"]
    dep["spec"]["template"]["spec"]["containers"][0]["env"] = [
        e for e in env if e["name"] != "DB_HOST"
    ]
    problems = provisioner.validate_user_manifests(docs)
    assert any("DB_HOST" in p for p in problems)


# ---------------------------------------------------------------------------
# router：healthz / 鉴权 / 转发透传 / SSE / 冷启动唤醒
# ---------------------------------------------------------------------------

def _make_token(sub: str = "42") -> str:
    return pyjwt.encode({"sub": sub}, router.SECRET_KEY, algorithm=router.JWT_ALGORITHM)


class _Handler(http.server.BaseHTTPRequestHandler):
    """mock 上游：/json 返回 JSON，/sse 返回 event-stream，其余返回 echo。"""

    def _reply(self, status, content_type, body: bytes):
        self.send_response(status)
        self.send_header("content-type", content_type)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        if self.path.startswith("/sse"):
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            for i in range(3):
                self.wfile.write(f"data: chunk{i}\n\n".encode())
                self.wfile.flush()
        elif self.path.startswith("/json"):
            self._reply(200, "application/json", b'{"status":"ok"}')
        else:
            self._reply(200, "text/plain", f"echo:{self.path}".encode())

    def do_POST(self):  # noqa: N802
        length = int(self.headers.get("content-length", 0))
        if length:
            self.rfile.read(length)
        self._reply(200, "application/json", b'{"echo":"post"}')

    def log_message(self, *args):  # 静音
        pass


@pytest.fixture
def mock_upstream():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{port}"
    server.shutdown()


def _run(coro):
    return asyncio.run(coro)


def test_healthz():
    async def _t():
        transport = httpx.ASGITransport(app=router.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.get("/healthz")

    r = _run(_t())
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_no_auth_401():
    async def _t():
        transport = httpx.ASGITransport(app=router.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.get("/api/v1/health")

    r = _run(_t())
    assert r.status_code == 401


def test_user_id_from_token():
    assert router._user_id_from_token(None) == ""
    assert router._user_id_from_token("Bearer bad") == ""
    assert router._user_id_from_token(f"Bearer {_make_token('7')}") == "7"


def test_forward_passthrough(monkeypatch, mock_upstream):
    monkeypatch.setattr(
        router, "_upstream_url", lambda uid, path: f"{mock_upstream}/{path}"
    )

    async def _t():
        transport = httpx.ASGITransport(app=router.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.get("/json", headers={"authorization": f"Bearer {_make_token()}"})

    r = _run(_t())
    assert r.status_code == 200
    # 原样透传字节（无二次序列化）
    assert r.text == '{"status":"ok"}'
    assert r.headers["content-type"] == "application/json"


def test_sse_passthrough(monkeypatch, mock_upstream):
    monkeypatch.setattr(
        router, "_upstream_url", lambda uid, path: f"{mock_upstream}/{path}"
    )

    async def _t():
        transport = httpx.ASGITransport(app=router.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            async with c.stream(
                "GET", "/sse", headers={"authorization": f"Bearer {_make_token()}"}
            ) as r:
                body = await r.aread()
                return r, body

    r, body = _run(_t())
    assert r.status_code == 200
    assert "text/event-stream" in r.headers["content-type"]
    assert body.count(b"data: chunk") == 3


def test_cold_start_wakeup(monkeypatch):
    """上游连接失败 → _ensure_up 拉起 → 重试成功（模拟 scale-to-0 唤醒）。"""
    # 预留一个"死"端口：_upstream_url 先指向它（连接失败），_ensure_up 再在它上面起服务
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()

    state = {"ensure_calls": 0}
    server_holder = {}

    def _ensure(uid):
        state["ensure_calls"] += 1
        if not server_holder:
            server = http.server.ThreadingHTTPServer(("127.0.0.1", port), _Handler)
            server_holder["server"] = server
            threading.Thread(target=server.serve_forever, daemon=True).start()

    async def _ready(uid):
        return True

    monkeypatch.setattr(router, "_upstream_url", lambda uid, path: f"http://127.0.0.1:{port}/{path}")
    monkeypatch.setattr(router, "_ensure_up", _ensure)
    monkeypatch.setattr(router, "_wait_until_ready", _ready)

    async def _t():
        transport = httpx.ASGITransport(app=router.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.get("/json", headers={"authorization": f"Bearer {_make_token()}"})

    r = _run(_t())
    assert r.status_code == 200
    assert r.text == '{"status":"ok"}'
    assert state["ensure_calls"] == 1
    server_holder["server"].shutdown()


def test_graduation(monkeypatch):
    monkeypatch.setattr(router, "GRADUATED_USER_IDS", "*")
    assert router._is_graduated("1") is True
    monkeypatch.setattr(router, "GRADUATED_USER_IDS", "")
    assert router._is_graduated("1") is False
    assert router._is_graduated("99") is False
    monkeypatch.setattr(router, "GRADUATED_USER_IDS", "1,3,5")
    assert router._is_graduated("1") is True
    assert router._is_graduated("3") is True
    assert router._is_graduated("2") is False


def test_fallback_forward(monkeypatch, mock_upstream):
    """未纳入灰度的用户 → 回退到旧后端（FALLBACK_BACKEND_URL）。"""
    monkeypatch.setattr(router, "GRADUATED_USER_IDS", "1")
    monkeypatch.setattr(router, "FALLBACK_BACKEND_URL", mock_upstream)

    async def _t():
        transport = httpx.ASGITransport(app=router.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.get(
                "/json", headers={"authorization": f"Bearer {_make_token('99')}"}
            )

    r = _run(_t())
    assert r.status_code == 200
    assert r.text == '{"status":"ok"}'


def test_fallback_503(monkeypatch):
    """未纳入灰度 + 未配置回退 → 503（不静默丢请求）。"""
    monkeypatch.setattr(router, "GRADUATED_USER_IDS", "1")
    monkeypatch.setattr(router, "FALLBACK_BACKEND_URL", "")

    async def _t():
        transport = httpx.ASGITransport(app=router.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.get(
                "/api/v1/health", headers={"authorization": f"Bearer {_make_token('99')}"}
            )

    r = _run(_t())
    assert r.status_code == 503
    assert "未纳入灰度" in r.text


def test_public_login_forward(monkeypatch, mock_upstream):
    """登录（无 token）→ 转发到共享控制面 CONTROL_PLANE_URL。"""
    monkeypatch.setattr(router, "CONTROL_PLANE_URL", mock_upstream)

    async def _t():
        transport = httpx.ASGITransport(app=router.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.post(
                "/api/v1/auth/login",
                json={"username": "admin", "password": "admin123"},
            )

    r = _run(_t())
    assert r.status_code == 200
    assert r.text == '{"echo":"post"}'


def test_public_login_no_control_plane_503(monkeypatch):
    """登录但未配置控制面 → 503。"""
    monkeypatch.setattr(router, "CONTROL_PLANE_URL", "")

    async def _t():
        transport = httpx.ASGITransport(app=router.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.post(
                "/api/v1/auth/login",
                json={"username": "admin", "password": "admin123"},
            )

    r = _run(_t())
    assert r.status_code == 503
    assert "控制面" in r.text


# ---------------------------------------------------------------------------
# provisioner：实例状态组装（纯函数）+ 重启/列表/单查（无集群）
# ---------------------------------------------------------------------------

def _dep(name="ai-user-7", replicas=1, ready=1, image="reg/backend:v1"):
    return {
        "metadata": {
            "name": name,
            "creationTimestamp": "2026-01-01T00:00:00Z",
        },
        "spec": {
            "template": {
                "spec": {
                    "containers": [{"image": image}],
                },
                "metadata": {"annotations": {}},
            }
        },
        "status": {"replicas": replicas, "readyReplicas": ready},
    }


def _pod(phase="Running"):
    return {"metadata": {"labels": {"user": "7"}}, "status": {"phase": phase}}


def _pvc(name="ai-user-7-data", phase="Bound", storage="5Gi"):
    return {
        "metadata": {"name": name},
        "spec": {"resources": {"requests": {"storage": storage}}},
        "status": {"phase": phase},
    }


def test_status_from_objects_ready():
    st = provisioner._status_from_objects(_dep(), [_pod("Running")], _pvc())
    assert st["user_id"] == "7"
    assert st["phase"] == "Running"  # 有 pod 取首 pod phase
    assert st["replicas"] == 1
    assert st["ready_replicas"] == 1
    assert st["image"] == "reg/backend:v1"
    assert st["pvc"]["phase"] == "Bound"
    assert st["pvc"]["capacity"] == "5Gi"


def test_status_from_objects_sleeping():
    st = provisioner._status_from_objects(_dep(replicas=0, ready=0), [], _pvc())
    assert st["phase"] == "Sleeping"


def test_status_from_objects_pending_no_pods():
    st = provisioner._status_from_objects(_dep(replicas=1, ready=0), [], _pvc())
    assert st["phase"] == "Pending"


def test_status_from_objects_pvc_absent():
    st = provisioner._status_from_objects(_dep(), [], None)
    assert st["pvc"]["phase"] == "Absent"
    assert st["pvc"]["name"] == ""


def test_status_from_objects_restarted_at():
    dep = _dep()
    dep["spec"]["template"]["metadata"]["annotations"] = {
        "ai-platform/restartedAt": "2026-01-01T00:00:00Z"
    }
    st = provisioner._status_from_objects(dep, [], None)
    assert st["restarted_at"] == "2026-01-01T00:00:00Z"


# ---------------------------------------------------------------------------
# router：管理面 /admin/instances（鉴权 + 代理 provisioner + 无集群降级）
# ---------------------------------------------------------------------------

def _admin_headers(key="admin-secret"):
    return {"authorization": f"Bearer {key}"}


def test_admin_requires_key(monkeypatch):
    monkeypatch.setattr(router, "ADMIN_API_KEY", "")

    async def _t():
        transport = httpx.ASGITransport(app=router.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.get("/admin/instances", headers=_admin_headers())

    r = _run(_t())
    assert r.status_code == 403


def test_admin_wrong_key(monkeypatch):
    monkeypatch.setattr(router, "ADMIN_API_KEY", "admin-secret")

    async def _t():
        transport = httpx.ASGITransport(app=router.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.get("/admin/instances", headers=_admin_headers("nope"))

    r = _run(_t())
    assert r.status_code == 403


def test_admin_list_instances(monkeypatch):
    monkeypatch.setattr(router, "ADMIN_API_KEY", "admin-secret")
    monkeypatch.setattr(
        provisioner,
        "list_user_instances",
        lambda ns: [provisioner._status_from_objects(_dep(), [], _pvc())],
    )

    async def _t():
        transport = httpx.ASGITransport(app=router.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.get("/admin/instances", headers=_admin_headers())

    r = _run(_t())
    assert r.status_code == 200
    body = r.json()
    assert body["connected"] is True
    assert len(body["instances"]) == 1
    assert body["instances"][0]["user_id"] == "7"


def test_admin_get_instance(monkeypatch):
    monkeypatch.setattr(router, "ADMIN_API_KEY", "admin-secret")
    monkeypatch.setattr(
        provisioner,
        "get_user_instance",
        lambda uid, ns: provisioner._status_from_objects(_dep(), [], _pvc())
        if uid == "7"
        else None,
    )

    async def _t():
        transport = httpx.ASGITransport(app=router.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.get("/admin/instances/7", headers=_admin_headers())

    r = _run(_t())
    assert r.status_code == 200
    assert r.json()["instance"]["name"] == "ai-user-7"
    assert r.json()["instance"]["user_id"] == "7"


def test_admin_lifecycle_actions(monkeypatch):
    """wake/sleep/restart/delete 正确透传到 provisioner 对应函数。"""
    monkeypatch.setattr(router, "ADMIN_API_KEY", "admin-secret")
    calls = {}
    monkeypatch.setattr(
        provisioner,
        "ensure_user_instance",
        lambda uid, img, ns: calls.setdefault("wake", uid),
    )
    monkeypatch.setattr(
        provisioner, "scale_user_instance", lambda uid, r, ns: calls.setdefault("sleep", uid)
    )
    monkeypatch.setattr(
        provisioner, "restart_user_instance", lambda uid, ns: calls.setdefault("restart", uid)
    )
    monkeypatch.setattr(
        provisioner,
        "delete_user_instance",
        lambda uid, ns, delete_pvc: calls.setdefault("delete", (uid, delete_pvc)),
    )

    async def _t(method, path, **kw):
        transport = httpx.ASGITransport(app=router.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.request(method, path, headers=_admin_headers(), **kw)

    r = _run(_t("POST", "/admin/instances/9/wake"))
    assert r.status_code == 200 and r.json()["connected"] is True
    r = _run(_t("POST", "/admin/instances/9/sleep"))
    assert r.status_code == 200
    r = _run(_t("POST", "/admin/instances/9/restart"))
    assert r.status_code == 200
    r = _run(_t("DELETE", "/admin/instances/9", params={"delete_pvc": "false"}))
    assert r.status_code == 200

    assert calls == {
        "wake": "9",
        "sleep": "9",
        "restart": "9",
        "delete": ("9", False),
    }


def test_admin_delete_pvc_default_true(monkeypatch):
    monkeypatch.setattr(router, "ADMIN_API_KEY", "admin-secret")
    captured = {}
    monkeypatch.setattr(
        provisioner,
        "delete_user_instance",
        lambda uid, ns, delete_pvc: captured.setdefault("d", delete_pvc),
    )

    async def _t():
        transport = httpx.ASGITransport(app=router.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.delete("/admin/instances/9", headers=_admin_headers())

    r = _run(_t())
    assert r.status_code == 200
    assert captured["d"] is True


def test_admin_cluster_degrade(monkeypatch):
    """provisioner 调用抛异常（无集群配置）→ connected:False + 503。"""
    monkeypatch.setattr(router, "ADMIN_API_KEY", "admin-secret")

    def _boom(ns):
        raise RuntimeError("Unable to load kube config")

    monkeypatch.setattr(provisioner, "list_user_instances", _boom)

    async def _t():
        transport = httpx.ASGITransport(app=router.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            return await c.get("/admin/instances", headers=_admin_headers())

    r = _run(_t())
    assert r.status_code == 503
    body = r.json()
    assert body["connected"] is False
    assert "kube config" in body["detail"]
