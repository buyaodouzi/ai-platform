"""轻量 provisioner：按用户建 / 扩缩容 / 删 K8s 实例（模型 A）。

设计目标（先自研最简版，详见 docs/单用户单容器架构设计.md §7/§10）：
- ensure_user_instance(user_id): 首次登录建 PVC + Deployment + Service；已 scale-to-0 则 scale=1。
- scale_user_instance(user_id, replicas): 空闲缩容到 0（PVC 保留，数据不丢）。
- delete_user_instance(user_id): 用户删除时显式删 PVC + Deployment + Service。

渲染与校验部分只用 stdlib + PyYAML，可在无集群环境单测；
真正操作 K8s 的部分惰性导入 `kubernetes` 官方 client（只在有集群时用）。

用法：
    python k8s/provisioner.py render 101                  # 渲染并校验（不连集群）
    python k8s/provisioner.py ensure 101                  # 建/唤醒实例（连集群）
    python k8s/provisioner.py scale-to-zero 101           # 缩容到 0
    python k8s/provisioner.py delete 101                  # 删除实例

也可作为 admin backend 的模块导入，在登录/删除事件里调用。
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

K8S_DIR = Path(__file__).resolve().parent
TEMPLATE_PATH = K8S_DIR / "user-instance.yaml"
INGRESS_TEMPLATE_PATH = K8S_DIR / "ingress.yaml"
SHARED_TEMPLATE_PATH = K8S_DIR / "shared-services.yaml"

# 默认值（CLI 可用 --image / --namespace 覆盖）
DEFAULT_IMAGE = "ai-platform-backend:latest"
DEFAULT_NAMESPACE = "ai-platform"


# ---------------------------------------------------------------------------
# 渲染 + 校验（无集群依赖，可单测）
# ---------------------------------------------------------------------------

def load_template() -> str:
    """读取用户实例模板原文。"""
    if not TEMPLATE_PATH.exists():
        raise FileNotFoundError(f"模板不存在: {TEMPLATE_PATH}")
    return TEMPLATE_PATH.read_text(encoding="utf-8")


def render_user_manifests(
    user_id: int | str,
    image: str = DEFAULT_IMAGE,
    namespace: str = DEFAULT_NAMESPACE,
) -> list[dict]:
    """把模板渲染成 3 个 K8s 对象（PVC / Deployment / Service）。"""
    text = load_template()
    text = (
        text.replace("{{USER_ID}}", str(user_id))
        .replace("{{BACKEND_IMAGE}}", image)
        .replace("{{NAMESPACE}}", namespace)
    )
    docs = [d for d in yaml.safe_load_all(text) if d]
    if len(docs) != 3:
        raise ValueError(f"模板应产出 3 个对象，实际 {len(docs)}")
    kinds = [d.get("kind") for d in docs]
    if kinds != ["PersistentVolumeClaim", "Deployment", "Service"]:
        raise ValueError(f"对象类型异常: {kinds}")
    return docs


def validate_user_manifests(docs: list[dict]) -> list[str]:
    """返回校验问题列表（空 = 通过）。校验关键字段，保证能 apply。"""
    problems: list[str] = []
    pvc, deployment, service = docs

    # PVC：数据落 Retain 存储类
    if pvc["spec"].get("storageClassName") != "ssd-retain":
        problems.append("PVC storageClassName 应为 ssd-retain（Retain 回收策略）")

    # Deployment：env 与 config.py 对齐的关键变量
    env_names = {e["name"] for e in deployment["spec"]["template"]["spec"]["containers"][0]["env"]}
    required_env = {
        "DATA_DB_PATH",
        "CHECKPOINT_DB_PATH",
        "DB_HOST",
        "QDRANT_HOST",
        "AGENT_KB_BASE_URL",
        "DEEPSEEK_API_KEY",
        "SECRET_KEY",
    }
    missing = required_env - env_names
    if missing:
        problems.append(f"Deployment 缺少 env: {sorted(missing)}")

    # 容器挂载 /data（PVC）
    c = deployment["spec"]["template"]["spec"]["containers"][0]
    mounts = [m["mountPath"] for m in c.get("volumeMounts", [])]
    if "/data" not in mounts:
        problems.append("容器未挂载 /data")
    vols = [v["name"] for v in deployment["spec"]["template"]["spec"].get("volumes", [])]
    if "data" not in vols:
        problems.append("Deployment 缺少 data 卷")

    # Service selector 与 Deployment labels 一致
    dep_labels = deployment["spec"]["template"]["metadata"]["labels"]
    svc_selector = service["spec"]["selector"]
    if svc_selector != dep_labels:
        problems.append(
            f"Service selector {svc_selector} 与 Pod labels {dep_labels} 不一致"
        )

    return problems


def render_and_validate(
    user_id: int | str,
    image: str = DEFAULT_IMAGE,
    namespace: str = DEFAULT_NAMESPACE,
) -> dict:
    """渲染 + 校验，返回摘要（不连集群，供单测 / 预检）。"""
    docs = render_user_manifests(user_id, image, namespace)
    problems = validate_user_manifests(docs)
    return {
        "user_id": str(user_id),
        "namespace": namespace,
        "image": image,
        "objects": [f"{d['kind']}:{d['metadata']['name']}" for d in docs],
        "problems": problems,
        "ok": not problems,
    }


def render_router_manifests(
    router_image: str,
    backend_image: str = DEFAULT_IMAGE,
    namespace: str = DEFAULT_NAMESPACE,
    graduated_user_ids: str = "*",
    fallback_backend_url: str = "",
    control_plane_url: str = "",
) -> list[dict]:
    """渲染入口（router + ingress）模板，供一次性部署。"""
    if not INGRESS_TEMPLATE_PATH.exists():
        raise FileNotFoundError(f"入口模板不存在: {INGRESS_TEMPLATE_PATH}")
    text = INGRESS_TEMPLATE_PATH.read_text(encoding="utf-8")
    text = (
        text.replace("{{ROUTER_IMAGE}}", router_image)
        .replace("{{BACKEND_IMAGE}}", backend_image)
        .replace("{{NAMESPACE}}", namespace)
        .replace("{{GRADUATED_USER_IDS}}", graduated_user_ids)
        .replace("{{FALLBACK_BACKEND_URL}}", fallback_backend_url)
        .replace("{{CONTROL_PLANE_URL}}", control_plane_url)
    )
    docs = [d for d in yaml.safe_load_all(text) if d]
    if not docs:
        raise ValueError("入口模板未产出任何对象")
    return docs


def render_shared_services(
    frontend_image: str,
    namespace: str = DEFAULT_NAMESPACE,
) -> list[dict]:
    """渲染共享控制面（MySQL/Qdrant/前端/Secret），供一次性部署。"""
    if not SHARED_TEMPLATE_PATH.exists():
        raise FileNotFoundError(f"共享服务模板不存在: {SHARED_TEMPLATE_PATH}")
    text = SHARED_TEMPLATE_PATH.read_text(encoding="utf-8")
    text = (
        text.replace("{{FRONTEND_IMAGE}}", frontend_image)
        .replace("{{NAMESPACE}}", namespace)
    )
    docs = [d for d in yaml.safe_load_all(text) if d]
    if not docs:
        raise ValueError("共享服务模板未产出任何对象")
    return docs


# ---------------------------------------------------------------------------
# K8s 操作（惰性导入 kubernetes client，需有集群 + 权限）
# ---------------------------------------------------------------------------

def _client():
    """惰性导入并加载 in-cluster 配置。"""
    from kubernetes import client, config

    try:
        config.load_incluster_config()
    except Exception:
        config.load_kube_config()
    return client


def ensure_user_instance(
    user_id: int | str,
    image: str = DEFAULT_IMAGE,
    namespace: str = DEFAULT_NAMESPACE,
) -> dict:
    """建 PVC + Deployment + Service；已存在则仅 scale=1（唤醒）。"""
    client = _client()
    core = client.CoreV1Api()
    apps = client.AppsV1Api()
    docs = render_user_manifests(user_id, image, namespace)
    pvc, deployment, service = docs

    results = {}

    # PVC：不存在则建（Retain 存储类，误删不丢数据）
    pvc_name = pvc["metadata"]["name"]
    try:
        core.read_namespaced_persistent_volume_claim(pvc_name, namespace)
        results["pvc"] = "exists"
    except client.rest.ApiException as e:
        if e.status == 404:
            core.create_namespaced_persistent_volume_claim(namespace, pvc)
            results["pvc"] = "created"
        else:
            raise

    # Deployment：不存在则建；存在则 scale=1
    dep_name = deployment["metadata"]["name"]
    try:
        apps.read_namespaced_deployment(dep_name, namespace)
        apps.patch_namespaced_deployment_scale(
            dep_name, namespace, {"spec": {"replicas": 1}}
        )
        results["deployment"] = "scaled-to-1"
    except client.rest.ApiException as e:
        if e.status == 404:
            apps.create_namespaced_deployment(namespace, deployment)
            results["deployment"] = "created"
        else:
            raise

    # Service：不存在则建
    svc_name = service["metadata"]["name"]
    try:
        core.read_namespaced_service(svc_name, namespace)
        results["service"] = "exists"
    except client.rest.ApiException as e:
        if e.status == 404:
            core.create_namespaced_service(namespace, service)
            results["service"] = "created"
        else:
            raise

    return results


def scale_user_instance(
    user_id: int | str, replicas: int, namespace: str = DEFAULT_NAMESPACE
) -> dict:
    """扩缩容用户实例（0 = 空闲休眠，PVC 保留）。"""
    client = _client()
    apps = client.AppsV1Api()
    dep_name = f"ai-user-{user_id}"
    apps.patch_namespaced_deployment_scale(
        dep_name, namespace, {"spec": {"replicas": replicas}}
    )
    return {"deployment": dep_name, "replicas": replicas}


def delete_user_instance(
    user_id: int | str, namespace: str = DEFAULT_NAMESPACE, delete_pvc: bool = True
) -> dict:
    """删除用户实例。delete_pvc=True 时显式删 PVC（Retain 下需二次确认）。"""
    client = _client()
    core = client.CoreV1Api()
    apps = client.AppsV1Api()
    dep_name = f"ai-user-{user_id}"
    svc_name = f"ai-user-{user_id}"
    pvc_name = f"ai-user-{user_id}-data"
    results = {}

    for op in (
        lambda: apps.delete_namespaced_deployment(dep_name, namespace),
        lambda: core.delete_namespaced_service(svc_name, namespace),
    ):
        try:
            op()
        except client.rest.ApiException as e:
            if e.status != 404:
                raise
    results["deployment"] = "deleted"
    results["service"] = "deleted"

    if delete_pvc:
        try:
            core.delete_namespaced_persistent_volume_claim(pvc_name, namespace)
            results["pvc"] = "delete-requested"
        except client.rest.ApiException as e:
            if e.status != 404:
                raise
    else:
        results["pvc"] = "kept"
    return results


def restart_user_instance(
    user_id: int | str, namespace: str = DEFAULT_NAMESPACE
) -> dict:
    """滚动重启用户实例：给 Pod 模板打 `ai-platform/restartedAt` 注解，触发 RS 重建 Pod。"""
    client = _client()
    apps = client.AppsV1Api()
    dep_name = f"ai-user-{user_id}"
    dep = apps.read_namespaced_deployment(dep_name, namespace)
    template = dep.spec.template
    ann = dict(template.metadata.annotations or {})
    ann["ai-platform/restartedAt"] = (
        datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )
    template.metadata.annotations = ann
    apps.patch_namespaced_deployment(dep_name, namespace, dep)
    return {"deployment": dep_name, "restarted": True}


def _status_from_objects(
    deployment: dict | None, pods: list[dict], pvc: dict | None
) -> dict:
    """把 K8s 对象（已 sanitize 成 dict）组装成实例状态（纯函数，可无集群单测）。"""
    dep = deployment or {}
    meta = dep.get("metadata", {}) or {}
    spec = dep.get("spec", {}) or {}
    status = dep.get("status", {}) or {}
    template = spec.get("template", {}) or {}
    pod_spec = template.get("spec", {}) or {}
    containers = pod_spec.get("containers", []) or []

    name = meta.get("name", "")
    user_id = name.removeprefix("ai-user-") if name.startswith("ai-user-") else name

    replicas = status.get("replicas", 0) or 0
    ready = status.get("readyReplicas", 0) or 0
    pod_phases = [p.get("status", {}).get("phase", "Unknown") for p in pods]
    if pod_phases:
        phase = pod_phases[0]
    elif replicas > 0 and ready >= replicas:
        phase = "Ready"
    elif replicas > 0:
        phase = "Pending"
    else:
        phase = "Sleeping"

    pvc_meta = (pvc or {}).get("metadata", {}) or {}
    pvc_status = (pvc or {}).get("status", {}) or {}
    pvc_requests = (
        ((pvc or {}).get("spec", {}) or {}).get("resources", {}) or {}
    ).get("requests", {}) or {}

    restarted_at = (template.get("metadata", {}) or {}).get("annotations", {}) or {}
    return {
        "user_id": user_id,
        "name": name,
        "replicas": replicas,
        "ready_replicas": ready,
        "phase": phase,
        "image": containers[0].get("image", "") if containers else "",
        "restarted_at": restarted_at.get("ai-platform/restartedAt"),
        "pvc": {
            "name": pvc_meta.get("name", ""),
            "phase": pvc_status.get("phase", "Absent"),
            "capacity": pvc_requests.get("storage", ""),
        },
        "created_at": meta.get("creationTimestamp"),
    }


def list_user_instances(namespace: str = DEFAULT_NAMESPACE) -> list[dict]:
    """列出全部每用户实例状态（Deployment + Pod + PVC 聚合）。"""
    client = _client()
    apps = client.AppsV1Api()
    core = client.CoreV1Api()
    api = client.ApiClient()

    deps = apps.list_namespaced_deployment(
        namespace, label_selector="component=user-instance"
    ).items
    pods_by_user: dict[str, object] = {}
    for p in core.list_namespaced_pod(
        namespace, label_selector="component=user-instance"
    ).items:
        uid = (p.metadata.labels or {}).get("user")
        if uid:
            pods_by_user[uid] = p

    results: list[dict] = []
    for dep in deps:
        uid = (dep.metadata.labels or {}).get("user") or dep.metadata.name.replace(
            "ai-user-", "", 1
        )
        pvc_name = f"ai-user-{uid}-data"
        try:
            pvc = core.read_namespaced_persistent_volume_claim(pvc_name, namespace)
            pvc_dict = api.sanitize_for_serialization(pvc)
        except client.rest.ApiException:
            pvc_dict = None
        pod = pods_by_user.get(uid)
        results.append(
            _status_from_objects(
                api.sanitize_for_serialization(dep),
                [api.sanitize_for_serialization(pod)] if pod is not None else [],
                pvc_dict,
            )
        )
    return results


def get_user_instance(
    user_id: int | str, namespace: str = DEFAULT_NAMESPACE
) -> dict | None:
    """读取单个用户实例状态；不存在返回 None。"""
    client = _client()
    apps = client.AppsV1Api()
    core = client.CoreV1Api()
    api = client.ApiClient()
    dep_name = f"ai-user-{user_id}"
    try:
        dep = apps.read_namespaced_deployment(dep_name, namespace)
    except client.rest.ApiException as e:
        if e.status == 404:
            return None
        raise

    pods = core.list_namespaced_pod(
        namespace, label_selector=f"user={user_id}"
    ).items
    try:
        pvc = core.read_namespaced_persistent_volume_claim(
            f"ai-user-{user_id}-data", namespace
        )
        pvc_dict = api.sanitize_for_serialization(pvc)
    except client.rest.ApiException:
        pvc_dict = None
    return _status_from_objects(
        api.sanitize_for_serialization(dep),
        [api.sanitize_for_serialization(p) for p in pods],
        pvc_dict,
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="模型 A 每用户 K8s 实例 provisioner")
    p.add_argument(
        "action",
        choices=[
            "render",
            "render-router",
            "render-shared",
            "ensure",
            "scale-to-zero",
            "delete",
        ],
    )
    p.add_argument("user_id", nargs="?", help="用户 id（render-router/render-shared 不需要）")
    p.add_argument(
        "--image",
        default=DEFAULT_IMAGE,
        help="backend 镜像（render/ensure 用）；render-router 时为 router 镜像",
    )
    p.add_argument(
        "--backend-image",
        default=DEFAULT_IMAGE,
        help="render-router 时渲染到模板里的 backend 镜像",
    )
    p.add_argument(
        "--graduated-user-ids",
        default="*",
        help="render-router 时渲染的灰度名单（* = 全量，空 = 全部回退，1,2,3 = 列表）",
    )
    p.add_argument(
        "--fallback-backend-url",
        default="",
        help="render-router 时渲染的旧后端回退地址（未纳入灰度的用户走这里）",
    )
    p.add_argument(
        "--control-plane-url",
        default="",
        help="render-router 时渲染的共享控制面地址（登录/注册等公开端点走这里）",
    )
    p.add_argument(
        "--frontend-image",
        default="ai-platform-frontend:latest",
        help="render-shared 时渲染到模板里的前端镜像",
    )
    p.add_argument("--namespace", default=DEFAULT_NAMESPACE)
    args = p.parse_args(argv)

    if args.action == "render":
        summary = render_and_validate(args.user_id, args.image, args.namespace)
        print(yaml.safe_dump(summary, allow_unicode=True, sort_keys=False))
        return 0 if summary["ok"] else 1
    if args.action == "render-router":
        docs = render_router_manifests(
            args.image, args.backend_image, args.namespace,
            args.graduated_user_ids, args.fallback_backend_url, args.control_plane_url,
        )
        print(
            yaml.safe_dump(
                {"objects": [f"{d['kind']}:{d['metadata']['name']}" for d in docs]},
                allow_unicode=True,
                sort_keys=False,
            )
        )
        return 0
    if args.action == "render-shared":
        docs = render_shared_services(args.frontend_image, args.namespace)
        print(
            yaml.safe_dump(
                {"objects": [f"{d['kind']}:{d['metadata']['name']}" for d in docs]},
                allow_unicode=True,
                sort_keys=False,
            )
        )
        return 0
    if args.action == "ensure":
        print(ensure_user_instance(args.user_id, args.image, args.namespace))
    elif args.action == "scale-to-zero":
        print(scale_user_instance(args.user_id, 0, args.namespace))
    elif args.action == "delete":
        print(delete_user_instance(args.user_id, args.namespace))
    return 0


if __name__ == "__main__":
    sys.exit(main())
