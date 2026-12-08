# Phase 4 灰度切换 Runbook（单用户单容器，模型 A）

> 前置：Phase 1/2/3 代码已完成并全部通过无集群验证。本 Runbook 指导在有 K8s 集群后把生产流量从单机 docker-compose 切到 K8s「每用户一个 Pod + 独立 PVC」架构。
> 关联：`docs/单用户单容器架构设计.md`（§9 四阶段）、`k8s/README.md`（清单与命令）。

## 0. 前置检查（全绿再切）

- [ ] 三个镜像已构建并推送到镜像仓库：backend（`backend/Dockerfile`）、router（`k8s/Dockerfile.router`）、frontend（`frontend/Dockerfile`）。**已本地构建验证**：backend `ai-platform-backend:test-k8s` 592MB boot 通过、router `ai-router:test-k8s` 372MB `/healthz` 200、frontend 已构建。
- [ ] 集群就绪：`kubectl cluster-info` 可连；`kubectl apply -f k8s/storage-class.yaml` 已建 `ssd-retain`（`reclaimPolicy: Retain`）。
- [ ] 共享控制面：`kubectl apply -f k8s/shared-services.yaml`（Secret + 共享 MySQL/Qdrant/前端）；`agent-knowledge-base` 在同一集群可达（admin 作为共享控制面）。
- [ ] 密钥替换：`ai-platform-secrets` 里 `REPLACE-ME` 占位全部换成生产值（DB 密码 / DEEPSEEK_API_KEY / DASHSCOPE_API_KEY / KB_SERVICE_API_KEY / SECRET_KEY）。
- [ ] 无集群单测：`PYTHONPATH=k8s pytest k8s/tests/test_k8s.py -v` → 10 passed。

## 1. 数据迁移（老 MySQL 会话 → 每用户 SQLite）

Phase 2b 已把**新**会话写入本地 SQLite（`/data/app.db`），并删除了 `models/Conversation`/`Message`。但迁移前老用户的历史会话仍在共享 MySQL 的 `conversations` / `messages` 表里（表还在，只是 app 不再读写）。K8s 每用户 Pod 是全新空 SQLite，**历史会话默认不会出现在新 Pod 里**，需显式迁移。

**差异**：老 MySQL `conversations` 用 `workspace_id` FK 连 `workspaces`；新 SQLite `conversations` 用反范式化的 `workspace_name` 字符串。迁移时需 JOIN workspace 取 name。

**推荐做法（离线一次性迁移脚本，已实现 `backend/scripts/migrate_legacy_conversations.py`，Phase 4 第 1 步执行）**：
1. 停机窗口内跑脚本（读 MySQL `conversations LEFT JOIN workspaces` 取 `workspace_name` + `messages`，按 `user_id` 分桶写 `<output-dir>/user_<id>.db`，保留原 id/时间戳）：
   `docker exec ai-platform-backend python -m scripts.migrate_legacy_conversations --output-dir /tmp/migrate --force`
   （当前库有 `14` 会话 + `46` 消息，全属 admin user_1）。
2. 把每用户的 `user_<id>.db` 复制为其 PVC 里的 `/data/app.db`——可由 provisioner 建 PVC 后 `kubectl cp`，或迁移脚本内直连挂载。
3. 校验：抽样用户 `GET /api/v1/conversations` 能列出历史会话。

> 若接受「历史会话不迁移、只迁移用户/额度/Agent 等控制面数据」，则跳过本步，但要**明确知会用户**历史聊天记录会消失。

## 2. 灰度切换（先 1 个 → 小流量 → 全量）

1. **单用户试运行**：`python k8s/provisioner.py render 1 && python k8s/provisioner.py ensure 1`，确认 `ai-user-1` Pod Ready、`/api/v1/health` 200、登录后能正常 chat（SSE）+ 会话持久化到 `/data/app.db`。
2. **入口切换（先只路由 1 个灰度用户）**：Ingress 上线，`/api`→`ai-router`、`/`→`ai-frontend`；router 用 JWT 里的 `sub` 路由。灰度名单已实现：设 `GRADUATED_USER_IDS=1`（仅该用户走 `ai-user-{id}`），其余用户回退 `FALLBACK_BACKEND_URL`（旧 compose 后端地址）；未配置回退则未纳入用户返回 503。**登录/注册（公开端点）**设 `CONTROL_PLANE_URL` 指向共享控制面（灰度期间 = 旧 compose 后端），router 对 `api/v1/auth/*` 无 token 直接转发到控制面（同一 SECRET_KEY + 同一 MySQL users，token 互通）。
3. **逐步放大**：把更多用户纳入（按 user_id 白名单 / 比例），观察 Qdrant 共享负载、冷启动延迟（scale-to-0 唤醒）、SQLite 落盘。
4. **全量**：所有用户都走 K8s，旧 compose 后端停机。

## 3. 回滚

- **快速回滚**：把 Ingress 指回旧后端（或 router fallback 到旧 compose Service），K8s 用户 Pod 不动（PVC 数据保留）。
- **彻底回滚**：停 ingress + `ai-router` + 用户 Deployment；用户数据仍在 PVC（Retain），不丢。
- 注意：切换期间双写风险——回滚后新会话落在 K8s SQLite，旧后端落在 MySQL，需约定单一事实源（建议切换期间只写一边）。

## 4. 运维要点

- **冷启动**：scale-to-0 后首次请求由 router 触发 `ensure_user_instance` 拉起，最长等 `WAKE_TIMEOUT_SECONDS=60` 秒（每 2s 探测）。生产可设「空闲 N 小时 scale-to-0」。
- **数据清理**：`MESSAGE_RETENTION_COUNT=200`（每会话最多保留 200 条消息）；删除用户时 `provisioner.py delete <id>` 显式删 PVC。
- **控制面**：用户/额度/Agent/Skill/MCP/编排仍走 `agent-knowledge-base`（admin），不随用户 Pod 缩放。

## 5. 待决/风险

- ✅ 历史会话迁移脚本已实现（`backend/scripts/migrate_legacy_conversations.py`，见 §1）。
- ✅ 灰度「旧后端 fallback」路由已实现（router `GRADUATED_USER_IDS` + `FALLBACK_BACKEND_URL`，见 §2）。
- ✅ 公开端点「登录/注册 → 控制面」路由已实现（router `CONTROL_PLANE_URL` + `PUBLIC_PATHS`，见 §2）。
- ✅ 本地 Docker Desktop K8s 完整验证通过（backend Pod + PVC + SQLite 持久化、Pod 重启数据不丢、router JWT 路由 + 401 拒绝、scale-to-0 冷启动唤醒 6.5s、登录经控制面转发后 token 路由到用户 Pod；`k8s/tests/test_k8s.py` 15 例全过）。
- ⏳ 剩余：真实 K8s 集群切流（§2 步骤 3/4）——需云集群。
