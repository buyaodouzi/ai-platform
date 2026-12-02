# 云端部署归档文档

> 2026-12 首次云端部署完整记录。以后换服务器/重装，照着这份文档做即可。
>
> 适用项目：**AI Platform（助手平台） + agent-knowledge-base（管理后台）**

---

## 一、部署概览

| 项目 | 值 |
|---|---|
| 服务器 | 阿里云 ECS，2核4G，Ubuntu 22.04.5 LTS |
| 公网 IP | `121.41.190.242` |
| AI Platform（助手平台） | http://121.41.190.242:8081 |
| agent-knowledge-base（管理后台） | http://121.41.190.242:8083 |
| 登录账号 | `admin` / `admin123` |
| 共享网络 | `harness-net`（跨项目 Docker 网络） |
| 镜像仓库 | 阿里云 ACR 个人版 `crpi-273wi8w6pyiod2og.cn-hangzhou.personal.cr.aliyuncs.com`，命名空间 `uesr_harness` |
| CI/CD | GitHub Actions + ACR + SSH |

---

## 二、部署前安全检查（每次重装必做）

```bash
# 1. 检查 .env / 密钥是否进过 git 历史
git log --all --oneline --diff-filter=A -- "*.env" "backend/.env"

# 2. 检查代码里是否有硬编码密钥（只看真实 key 格式）
git grep -n "sk-" -- "*.py" "*.ts" "*.vue" "*.yml"

# 3. 部署后验证鉴权是「强制」的（这一步最容易被忽略）
curl -s -o /dev/null -w "无token应为401 → %{http_code}\n" http://<IP>:8083/api/v1/users
```

> 本项目结论：git 历史干净、无硬编码密钥（`.env` 一直被 gitignore）。

### 安全基线（四条红线）

| # | 红线 | 说明 |
|---|---|---|
| 1 | **鉴权必须强制** | 未提供凭证一律 `401`，**不允许**「无 token 回落默认管理员」这类兼容分支 |
| 2 | **服务间密钥独立** | 助手平台转发用 `SERVICE_API_KEY`，不复用用户 JWT；比较用 `hmac.compare_digest`（常量时间） |
| 3 | **数据库/Qdrant 不暴露公网** | 安全组只放行 22 / 8081 / 8083 |
| 4 | **密钥只走环境变量** | `.env` 已 gitignore；生产密码用 `openssl rand -hex` 生成 |

---

## 三、从零部署步骤

### 3.1 服务器初始化

#### ① 安全组（阿里云控制台）

放行入方向端口：

| 端口 | 用途 |
|---|---|
| 22 | SSH |
| 8081 | AI Platform |
| 8083 | 管理后台 |

> **不要**放行 3306/3307（MySQL）、6333（Qdrant）、8000/8001（后端）——有安全风险。

#### ② 登录服务器

```bash
ssh root@121.41.190.242
```

> 如果报 `Permission denied (publickey)`：服务器禁了密码登录，用**阿里云控制台 → 实例 → 远程连接 → Workbench** 网页终端登录。

#### ③ 安装 Docker + 镜像加速

```bash
# 安装 Docker（阿里云镜像源）
curl -fsSL https://get.docker.com | sh -s -- --mirror Aliyun
systemctl enable docker --now

# 配置镜像加速
mkdir -p /etc/docker
cat > /etc/docker/daemon.json <<'EOF'
{
  "registry-mirrors": ["https://dockerproxy.net", "https://docker.m.daocloud.io", "https://docker.1ms.run"]
}
EOF
systemctl daemon-reload && systemctl restart docker

# 验证
docker --version
docker compose version
docker info | grep -A3 "Registry Mirrors"
```

### 3.2 克隆两个项目

```bash
cd /opt

# GitHub 直连不稳时用镜像加速
git clone https://ghfast.top/https://github.com/buyaodouzi/ai-platform.git
git clone https://ghfast.top/https://github.com/buyaodouzi/agent-knowledge-base.git
```

> 直连报 `GnuTLS recv error (-110)` / `HTTP2 framing layer` 就是网络问题，用 `ghfast.top` 镜像。

### 3.3 配置 .env（自动生成强随机密码）

```bash
# AI Platform
cd /opt/ai-platform
DB_ROOT_PASS=$(openssl rand -hex 16)
DB_PASS=$(openssl rand -hex 16)
SECRET_KEY=$(openssl rand -hex 32)
cat > .env <<EOF
MYSQL_ROOT_PASSWORD=$DB_ROOT_PASS
MYSQL_DATABASE=ai_platform
MYSQL_USER=ai_platform
MYSQL_PASSWORD=$DB_PASS
MYSQL_PORT=3307
SECRET_KEY=$SECRET_KEY
BACKEND_PORT=8000
DASHSCOPE_API_KEY=sk-ws-你的key
AGENT_KB_BASE_URL=http://ai-kb-backend:8000/api/v1
KB_SERVICE_API_KEY=kb-internal-9f8e7d6c5b4a
KB_TOOLS_URL=http://ai-kb-backend:8000/api/v1/tools
FRONTEND_PORT=8081
ADMINER_PORT=8082
QDRANT_PORT=6333
# ACR（生产 compose 用）
ACR_REGISTRY=crpi-273wi8w6pyiod2og.cn-hangzhou.personal.cr.aliyuncs.com
ACR_NAMESPACE=uesr_harness
EOF

# agent-knowledge-base
cd /opt/agent-knowledge-base
DB_ROOT_PASS2=$(openssl rand -hex 16)
DB_PASS2=$(openssl rand -hex 16)
JWT_SECRET=$(openssl rand -hex 32)
cat > .env <<EOF
MYSQL_ROOT_PASSWORD=$DB_ROOT_PASS2
MYSQL_DATABASE=agent_kb
MYSQL_USER=kb_user
MYSQL_PASSWORD=$DB_PASS2
MYSQL_PORT=3306
APP_ENV=production
BACKEND_PORT=8001
DASHSCOPE_API_KEY=sk-ws-你的key
SERVICE_API_KEY=kb-internal-9f8e7d6c5b4a
JWT_SECRET=$JWT_SECRET
QDRANT_HOST=qdrant
FRONTEND_PORT=8083
# ACR（生产 compose 用）
ACR_REGISTRY=crpi-273wi8w6pyiod2og.cn-hangzhou.personal.cr.aliyuncs.com
ACR_NAMESPACE=uesr_harness
EOF
```

**关键约束**：
- 两个项目的 `KB_SERVICE_API_KEY` / `SERVICE_API_KEY` **必须一致**
- AI Platform 的 `AGENT_KB_BASE_URL` / `KB_TOOLS_URL` 指向 `ai-kb-backend:8000`（**容器名 + 容器内端口**，不是宿主机映射端口）

### 3.4 创建共享网络 + 启动

```bash
docker network create harness-net

# 先启管理后台（AI Platform 依赖它）
cd /opt/agent-knowledge-base
docker compose up -d --build

# 等 mysql healthy 后再启 AI Platform
cd /opt/ai-platform
docker compose up -d --build
```

### 3.5 验证

```bash
curl -I http://127.0.0.1:8083   # 管理后台
curl -I http://127.0.0.1:8081   # AI Platform
curl http://127.0.0.1:8001/health  # 管理后台后端
docker ps --format "{{.Names}}\t{{.Status}}"
```

---

## 四、CI/CD 自动部署配置

### 4.1 阿里云 ACR（容器镜像服务）

1. https://cr.console.aliyun.com → 开通**个人版**（免费）
2. 创建命名空间 `uesr_harness`（私有）
3. 「访问凭证」→ 设置**固定密码**（记下）
4. 记下：Registry 地址、命名空间、用户名、密码

### 4.2 服务器 SSH 密钥

```bash
# 服务器上生成
ssh-keygen -t ed25519 -f ~/.ssh/deploy_key -N "" -C "github-actions"
cat ~/.ssh/deploy_key.pub >> ~/.ssh/authorized_keys
chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys
cat ~/.ssh/deploy_key   # 完整复制到 GitHub Secret
```

### 4.3 GitHub Secrets（两个仓库各 7 个）

| Secret | 值 |
|---|---|
| `ACR_REGISTRY` | `crpi-273wi8w6pyiod2og.cn-hangzhou.personal.cr.aliyuncs.com` |
| `ACR_NAMESPACE` | `uesr_harness` |
| `ACR_USERNAME` | `a274390816` |
| `ACR_PASSWORD` | ACR 固定密码 |
| `SSH_HOST` | `121.41.190.242` |
| `SSH_USERNAME` | `root` |
| `SSH_KEY` | `~/.ssh/deploy_key` 完整内容 |

### 4.4 服务器登录 ACR

```bash
docker login --username=a274390816 crpi-273wi8w6pyiod2og.cn-hangzhou.personal.cr.aliyuncs.com
# 输固定密码，看到 Login Succeeded
```

### 4.5 生产 compose

| 项目 | 生产 compose | 启动命令 |
|---|---|---|
| AI Platform | `docker-compose.prod.yml`（根目录） | `docker compose -f docker-compose.prod.yml up -d` |
| agent-kb | `deploy/docker-compose.prod.yml` | `docker compose -f deploy/docker-compose.prod.yml --env-file .env up -d` |

> **`--env-file .env` 是必须的**（见踩坑 #3）。

### 4.6 触发自动部署

```bash
git push origin main
```

GitHub Actions 自动：构建镜像 → 推 ACR → SSH 部署 → 网站更新。

---

## 五、踩坑记录（重点）

### 坑 #1：跨系统转发 500 —— 容器名不匹配

**现象**：AI Platform 转发到 agent-kb 报 500。

**原因**：agent-kb 容器名是 `ai-kb-backend`，但 AI Platform 的 `.env` 配的是 `agent-kb-backend`（多一个 `a`）。

**修复**：
```bash
cd /opt/ai-platform
sed -i 's/agent-kb-backend/ai-kb-backend/g' .env
docker compose up -d backend
```

### 坑 #2：跨系统转发 500 —— 端口用错

**现象**：容器名改对后仍 500。

**原因**：agent-kb 容器内监听 **8000**，宿主机映射 **8001**。**容器间通信必须用容器内端口 8000**，不能用宿主机映射端口 8001。

**修复**：
```bash
cd /opt/ai-platform
sed -i 's/ai-kb-backend:8001/ai-kb-backend:8000/g' .env
docker compose up -d backend
```

**验证连通性**：
```bash
docker exec ai-platform-backend python -c "import httpx; print(httpx.get('http://ai-kb-backend:8000/health', timeout=5).status_code)"
# 期望：200
```

### 坑 #3：CI 部署报 `invalid reference format`

**现象**：GitHub Actions 显示 success，但容器镜像还是本地 `deploy-backend`（没换成 ACR 镜像）。

**原因**：agent-kb 的 compose 在 `deploy/` 子目录，`docker compose -f deploy/docker-compose.prod.yml` 时 Docker Compose 把**项目目录当成 `deploy/`**，从 `deploy/.env` 读环境变量——但 `.env` 在项目根目录，读不到，`${ACR_REGISTRY}` 变成空串，镜像名变成 `//agent-kb-backend:latest` → `invalid reference format`。

**修复**：CI 脚本加 `--env-file .env`：

```yaml
script: |
  cd /opt/agent-knowledge-base
  docker compose -f deploy/docker-compose.prod.yml --env-file .env pull
  docker compose -f deploy/docker-compose.prod.yml --env-file .env up -d
```

**手动修复**（当时立即生效）：
```bash
cd /opt/agent-knowledge-base
docker compose -f deploy/docker-compose.prod.yml --env-file .env pull
docker compose -f deploy/docker-compose.prod.yml --env-file .env up -d
```

### 坑 #4：GitHub clone 失败

**现象**：`GnuTLS recv error (-110)` / `RPC failed; curl 16 Error in the HTTP2 framing layer`。

**原因**：国内服务器直连 GitHub 不稳。

**修复**：用镜像加速：
```bash
git clone https://ghfast.top/https://github.com/buyaodouzi/ai-platform.git
```

### 坑 #5：工作区改名后列表不刷新（前端 bug）

**原因**：`store.loadAll()` 有 `loaded` 缓存标志，操作后调用不重新拉数据。

**修复**：新增 `refresh()` 强制刷新，操作后调用 `refresh()`（已提交 `0914cf0`）。

### 坑 #6：登录 500 —— JWT_SECRET 为空

**现象**：登录接口返回 500，日志报 `jwt.exceptions.InvalidKeyError: HMAC key must not be empty`。

**原因**：compose 里写的是 `JWT_SECRET: ${JWT_SECRET:-}`，如果 `.env` 里没有 `JWT_SECRET`，会传入**空字符串**，覆盖代码里的默认值（`change-me-in-production`），导致 JWT 签发失败。

**修复**（本地和云端都必须做）：

```bash
# .env 补 JWT_SECRET（生成随机值）
echo "JWT_SECRET=$(openssl rand -hex 32)" >> .env

# 重建容器（restart 不会重新读 .env）
# agent-kb 的 compose 在 deploy/ 子目录，必须加 --env-file
docker compose -f deploy/docker-compose.yml --env-file .env up -d --force-recreate backend
```

**验证**：

```bash
docker exec ai-kb-backend printenv JWT_SECRET   # 应有值，不能为空
```

> 同理，AI Platform 的 `SECRET_KEY` 也不能为空。

### 坑 #7：容器重建后 API 502 —— nginx 缓存了旧 IP

**现象**：`http://localhost:8081/api/v1/auth/login` 返回 502，但 backend 日志显示请求 200 OK。

**原因**：nginx 在**启动时**解析 upstream 主机名（`proxy_pass http://backend:8000`）并缓存 IP。backend 容器重建后 IP 变了，nginx 还指向旧 IP → 502。

**修复**（重启 frontend 让 nginx 重新解析）：

```bash
docker restart ai-platform-frontend
# 或者
docker compose up -d --force-recreate frontend
```

**排查思路**：

```bash
# 1. 确认 backend 本身正常（看是否有 200 OK）
docker logs ai-platform-backend --tail 20

# 2. 确认 frontend 能访问 backend（能通则网络没问题）
docker exec ai-platform-frontend sh -c "wget -q -O- http://backend:8000/api/v1/health"

# 3. 如果第 2 步通但外部 502 → nginx 缓存问题 → 重启 frontend
```

### 坑 #8：Agent 调用 401 —— DeepSeek key 未注入容器

**现象**：工作区会话里 Agent 报 `Error code: 401 - Authentication Fails, Your api key: ****ured is invalid`。

**原因**：AI Platform 的 compose 只注入了 DashScope key（embedding 用），**漏了 DeepSeek key（Agent 调 LLM 用）**。本地开发靠挂载 `backend/.env` 读到 key，但生产镜像不挂载代码 → key 空 → 用占位值 "not-configured" 调 DeepSeek → 401。

**修复**：

1. compose 加 `DEEPSEEK_API_KEY` / `DEEPSEEK_BASE_URL` / `AGENT_MODEL` 注入（已提交 `e02de4b`）
2. 云端 `.env` 加 key
3. 服务器 `git pull` 拉最新 compose
4. 重建 backend

```bash
cd /opt/ai-platform
git pull   # 拉最新 compose（含 DEEPSEEK 注入）
grep DEEPSEEK docker-compose.prod.yml   # 确认有 3 行
docker compose -f docker-compose.prod.yml --env-file .env up -d --force-recreate backend
docker exec ai-platform-backend printenv DEEPSEEK_API_KEY   # 应有 sk-xxx，不能空
```

> **关键教训**：改 compose 后，服务器要 `git pull` 才能拿到新 compose（CI/CD 只更新 ACR 镜像，不更新服务器上的 compose 文件）。排查「.env 有 key 但容器空」时，先 `grep` 服务器上的 compose 文件确认注入行在不在。

### 坑 #9：CI 显示 success，但改动没上线 —— `up -d` 不重建容器

**现象**：GitHub Actions 全部 success（构建 + 推送 + SSH 部署都跑完），但线上行为还是旧代码（例如：修了鉴权漏洞，线上仍能无 token 访问）。

**原因**：镜像 tag 固定为 `:latest`，`docker compose up -d` **只比较容器配置**（镜像名、环境变量等），**不比较镜像内容**。tag 没变 → Compose 认为「无需变更」→ 跳过重建 → 容器仍跑旧镜像。

> 所以**第一次**部署能生效（镜像名从本地 `deploy-backend` 变成 `crpi-.../agent-kb-backend`，配置变了才重建），但**后续**每次 `:latest` 更新都不生效——这是个非常隐蔽的坑。

**修复**：部署脚本加 `--force-recreate`

```yaml
script: |
  cd /opt/agent-knowledge-base
  docker compose -f deploy/docker-compose.prod.yml --env-file .env pull
  docker compose -f deploy/docker-compose.prod.yml --env-file .env up -d --force-recreate
  docker image prune -f
```

**验证「新代码真的上线了」的两个办法**：

```bash
# 1. 看容器创建时间是否刚刚（说明重建了）
docker ps --filter "name=ai-kb-backend" --format "{{.Names}}  {{.Status}}\t{{.Image}}"

# 2. 用行为验证（最可靠）：改动的功能行为是否符合预期
curl -s -o /dev/null -w "%{http_code}\n" http://<IP>:8083/api/v1/users   # 无 token 应为 401
```

> **通用教训**：用 `:latest` 这类「可变 tag」做 CD 时，必须显式 `--force-recreate`（或用 `--pull always`）；否则「CI 绿了但线上没变」会让你长时间误判。更严谨的做法是部署时用 `<sha>` tag 并显式指定。

---

## 六、日常运维

### 6.1 更新代码（自动）

```bash
git add -A && git commit -m "xxx" && git push origin main
# 等 GitHub Actions 跑完（3-5 分钟），网站自动更新
```

### 6.2 排查命令

```bash
# 容器状态
docker ps --format "{{.Names}}\t{{.Status}}\t{{.Image}}"

# 看某个容器日志
docker logs ai-platform-backend --tail 50

# 网络连通性（容器间）
docker exec ai-platform-backend python -c "import httpx; print(httpx.get('http://ai-kb-backend:8000/health', timeout=5).status_code)"

# 网络里的容器
docker network inspect harness-net --format '{{range .Containers}}{{.Name}} {{end}}'
```

### 6.3 数据备份

```bash
# MySQL 备份
docker exec ai-platform-mysql mysqldump -uroot -p<密码> ai_platform > /root/backup_ai.sql
docker exec ai-kb-mysql mysqldump -uroot -p<密码> agent_kb > /root/backup_kb.sql

# Qdrant 快照
curl -X POST http://127.0.0.1:6333/collections/admin_documents/snapshots
```

### 6.4 试用期到期提醒

ECS 免费试用 300 元额度，2核4G 约 **789 小时（33 天）**。到期后按量扣费，需提前释放或转包年包月。

---

## 七、以后换服务器：照着做

1. 新服务器 → 安全组放行 22/8081/8083
2. 装 Docker + 镜像加速（3.1③）
3. 克隆两个项目（3.2，用 ghfast.top 镜像）
4. 配置 .env（3.3，改 IP 和密码）
5. `docker network create harness-net` + 启动（3.4）
6. 更新 GitHub Secrets 的 `SSH_HOST`（新 IP）
7. push 触发 CI/CD 或手动 `docker compose up -d --build`

---

## 八、当前访问信息

| 项目 | 地址 | 账号 |
|---|---|---|
| AI Platform | http://121.41.190.242:8081 | admin / admin123 |
| 管理后台 | http://121.41.190.242:8083 | admin / admin123 |

**演示数据**：「演示Skill」（已发布）+ rag_test.txt（已上传，可 RAG 检索）
