# K8s「单用户单容器」部署说明（模型 A）

每个用户 = 一个 Pod（backend）+ 一块 PVC（Retain，独立于容器生命周期）。
会话/消息/checkpoint/审批草稿落该 Pod 的本地 SQLite；控制面（用户/额度/Agent/Skill/MCP/编排）走共享 `agent-knowledge-base`；向量库共享 Qdrant。

## 文件清单

| 文件 | 作用 |
|---|---|
| `storage-class.yaml` | StorageClass `ssd-retain`（`reclaimPolicy: Retain`，数据不随 PVC 误删而丢） |
| `shared-services.yaml` | 共享资源：Secret + 共享 MySQL + 共享 Qdrant + 共享前端 Nginx（admin 由另一仓库部署） |
| `user-instance.yaml` | 每用户实例模板：PVC + Deployment + Service（`{{USER_ID}}` 由 provisioner 渲染） |
| `provisioner.py` | 轻量 provisioner：渲染/建/扩缩容/删/列表/重启 用户实例（渲染+校验可无集群单测） |
| `router.py` | 轻量 Gateway：解析 JWT → user_id → 转发到 `ai-user-{user_id}`（header 路由 + SSE 透传 + 冷启动唤醒 + 灰度 fallback + 公开端点转发控制面 + 管理面 `/admin/instances`） |
| `ingress.yaml` | 入口：`/api/*` → `ai-router`，`/` → `ai-frontend`（含 router Deployment/Service + `/healthz` 探针 + 灰度/控制面 env） |
| `Dockerfile.router` | 构建 `ai-router` 镜像（构建上下文 = `k8s/`，含 router+provisioner+模板） |
| `tests/test_k8s.py` | 无集群单测（27 例）：provisioner 渲染/校验/状态组装 + router healthz/鉴权/透传/SSE/冷启动唤醒/灰度/公开端点控制面/管理面 |
| `../backend/scripts/migrate_legacy_conversations.py` | Phase 4 老会话迁移脚本（MySQL → 每用户 SQLite） |

## 无集群测试

```bash
pip install pytest fastapi uvicorn httpx pyjwt pyyaml
PYTHONPATH=k8s pytest k8s/tests/test_k8s.py -v   # 27 passed
```

## 部署步骤

```bash
# 0. 准备密钥 + 共享服务（生产用 CI/Secret 管理替换占位值）
#    先构建前端镜像，再渲染替换 {{FRONTEND_IMAGE}} 占位：
docker build -f frontend/Dockerfile -t reg.example.com/ai-platform-frontend:v1 frontend/
python k8s/provisioner.py render-shared --frontend-image reg.example.com/ai-platform-frontend:v1   # 预检
kubectl apply -f k8s/shared-services.yaml   # 建 Secret + 共享 MySQL/Qdrant/前端

# 1. 建存储类（一次性）
kubectl apply -f k8s/storage-class.yaml

# 2. 建入口（router + ingress，一次性）
docker build -f k8s/Dockerfile.router -t reg.example.com/ai-router:v1 k8s/   # 构建 router 镜像
# 预检：灰度名单 + 旧后端回退（Phase 4 切流）
python k8s/provisioner.py render-router --image reg.example.com/ai-router:v1 \
    --graduated-user-ids "1,2" --fallback-backend-url http://legacy-backend:8000
# 全量切换后：--graduated-user-ids "*" --fallback-backend-url ""
# 渲染后 apply（或由 CI 渲染）
kubectl apply -f k8s/ingress.yaml   # 若占位符已替换

# 3. 用户首次登录 → provisioner 建实例（或手动预检）
python k8s/provisioner.py render 101        # 预检渲染 + 校验（不连集群）
python k8s/provisioner.py ensure 101        # 建 PVC+Deployment+Service / 唤醒

# 空闲缩容到 0（PVC 保留，数据不丢）
python k8s/provisioner.py scale-to-zero 101
# 等价：kubectl scale deployment ai-user-101 --replicas=0

# 用户删除：显式删除实例 + PVC（Retain 下需显式删 PVC）
python k8s/provisioner.py delete 101
```

## Provisioner 职责

`provisioner.py` 三组能力（详见 `docs/单用户单容器架构设计.md` §7/§10）：

1. **渲染+校验**（无集群依赖，可单测）：`render_user_manifests` / `validate_user_manifests` / `render_and_validate`，校验 PVC 存储类=Retain、Deployment 关键 env 齐全、Service selector 与 Pod labels 一致。
2. **K8s 操作**（惰性导入 `kubernetes` client）：`ensure_user_instance`（建/唤醒）、`scale_user_instance`（0=休眠）、`delete_user_instance`（含显式删 PVC）、`list_user_instances` / `get_user_instance`（列表/单查状态）、`restart_user_instance`（打 `restartedAt` 注解触发滚动重启）。
3. **router / 共享服务渲染**：`render_router_manifests`（入口模板）、`render_shared_services`（共享控制面模板）。

## 管理面 API（admin 后台「容器管理」）

`router.py` 提供管理面端点，供 admin 后台经 `Bearer <ADMIN_API_KEY>` 间接控制用户容器组（admin 不直接持有集群权限）。env：`ADMIN_API_KEY`（与 admin 侧 `AI_ROUTER_API_KEY` 一致，空=管理面禁用）。

| 方法 | 路径 | 作用 |
|---|---|---|
| GET | `/admin/instances` | 列出全部用户实例状态（Deployment+Pod+PVC 聚合） |
| GET | `/admin/instances/{user_id}` | 单查（不存在返回 `instance: null`） |
| POST | `/admin/instances/{user_id}/wake` | 唤醒（scale=1 或首次创建） |
| POST | `/admin/instances/{user_id}/sleep` | 休眠（scale-to-0，PVC 保留） |
| POST | `/admin/instances/{user_id}/restart` | 滚动重启 |
| DELETE | `/admin/instances/{user_id}?delete_pvc=true\|false` | 删除容器组（`delete_pvc` 控制是否连同 PVC） |

所有端点返回 `{connected, ...}` 信封：集群未接入/调用失败时 `connected=false`（HTTP 503），admin 据此显示「未接入集群」。

生产可挂到 admin backend 的登录/删除事件上调用（首次登录→ensure，空闲→scale-to-0，删号→delete）。

## 路由（header 路由，前端无需改 base path）

入口（ingress）按最长前缀路由：`/api/*` → `ai-router`，其余 `/` → `ai-frontend`（共享 Nginx SPA，前端以相对路径 `/api/v1` 调后端）。`router.py` 解析 `Authorization: Bearer <jwt>` → `sub`=user_id → 转发 `http://ai-user-{user_id}:8000`。上游未就绪时先触发 provisioner 拉起再重试；SSE 流式透传。登录/注册等公开端点（`api/v1/auth/*`）无 token，转发到 `CONTROL_PLANE_URL`（共享控制面，灰度期间指向旧 compose 后端）。备选：路径前缀 `/{user_id}/...`（需前端改 base）。

## 应用层改造依赖（Phase 1/2 已完成）

- ✅ 会话 messages → 本地 SQLite（`DATA_DB_PATH=/data/app.db`，`MESSAGE_RETENTION_COUNT=200`）。
- ✅ LangGraph `compile(checkpointer=AsyncSqliteSaver)`（`CHECKPOINT_DB_PATH=/data/checkpoints.db`）。
- ✅ `trim_messages` 上下文裁剪（`CONTEXT_MAX_TOKENS=16000` / `CONTEXT_MAX_MESSAGES=50`）。
- ✅ `_PENDING` 审批草稿落 SQLite。
- ✅ 移除共享 MySQL 的会话/消息依赖（`models/Conversation`/`Message` 已删除）。
- ⏳ 附件路径 `/data/attachments/`（未来功能）。

详见 `docs/单用户单容器架构设计.md`。
