# 生产部署指南

两个项目（AI Platform + agent-knowledge-base）部署到**同一台云服务器**，通过共享 Docker 网络 `harness-net` 互联。

## 前置条件

- 一台 Linux 服务器（Ubuntu 22.04 / Debian 12，建议 2核4G 起步）
- 已安装 Docker + Docker Compose
- 两个域名（`ai.example.com` + `kb.example.com`）已解析到服务器 IP

## 部署步骤

### 1. 克隆代码

```bash
git clone git@github.com:buyaodouzi/ai-platform.git
git clone git@github.com:buyaodouzi/agent-knowledge-base.git
```

### 2. 创建共享网络

```bash
docker network create harness-net
```

### 3. 配置环境变量（两个项目都要）

```bash
# AI Platform
cd ai-platform
cp .env.example .env
vim .env    # 改 MYSQL_* 密码、SECRET_KEY、DASHSCOPE_API_KEY、KB_SERVICE_API_KEY

# agent-knowledge-base
cd ../agent-knowledge-base
cp .env.example .env
vim .env    # 改 MYSQL_* 密码、DASHSCOPE_API_KEY、SERVICE_API_KEY（与上面一致）、JWT_SECRET
```

> ⚠️ **两个项目的 `KB_SERVICE_API_KEY` / `SERVICE_API_KEY` 必须完全一致**（服务间鉴权）。
> ⚠️ 所有密码用强随机值（`openssl rand -hex 32` 生成）。

### 4. 启动两个项目

```bash
# 先启动管理后台（AI Platform 依赖它的服务）
cd ../agent-knowledge-base
docker compose up -d --build

# 再启动 AI Platform
cd ../ai-platform
docker compose up -d --build
```

### 5. 配置 Nginx + HTTPS

```bash
sudo cp deploy/nginx.prod.conf /etc/nginx/conf.d/harness.conf
# 替换域名 + 证书路径
sudo nginx -t && sudo systemctl reload nginx
```

用 Let's Encrypt 申请证书：

```bash
sudo apt install certbot python3-certbot-nginx
sudo certbot --nginx -d ai.example.com -d kb.example.com
```

### 6. 验证

| 检查 | 地址 |
| --- | --- |
| AI Platform 前端 | https://ai.example.com |
| 管理后台前端 | https://kb.example.com |
| 登录 | admin / admin123（登录后立即改密码） |
| 数据互通 | 管理后台上传文档 → AI Platform 对话检索问答 |

## 安全清单

- [ ] 只开放 80/443 端口（防火墙），MySQL/Qdrant 不暴露公网
- [ ] 所有默认密码改为强随机值
- [ ] `JWT_SECRET` / `SECRET_KEY` / `SERVICE_API_KEY` 改为强随机值
- [ ] 修改默认账号 admin 的密码
- [ ] 生产不部署 Adminer（或加 IP 白名单）

## 数据备份

```bash
# MySQL 备份（crontab 每日）
docker exec ai-platform-mysql mysqldump -uroot -p$MYSQL_ROOT_PASSWORD ai_platform > backup_ai.sql
docker exec ai-kb-mysql mysqldump -uroot -p$MYSQL_ROOT_PASSWORD agent_kb > backup_kb.sql

# Qdrant 快照
curl -X POST http://127.0.0.1:6333/collections/admin_documents/snapshots
```

## 常见问题

| 现象 | 处理 |
| --- | --- |
| 两个项目不互通 | 确认 `docker network create harness-net` 已执行，两个 compose 都声明了该网络 |
| 转发 502 | 确认 `SERVICE_API_KEY` 两边一致，管理后台已先启动 |
| Qdrant 连不上 | 确认 AI Platform 的 qdrant 容器在 harness-net 网络，agent-kb 的 `QDRANT_HOST=qdrant` |
| 上传大文件失败 | Nginx `client_max_body_size` 调大，后端 `MAX_UPLOAD_MB` 对应调整 |

---

## CI/CD 自动化部署（推荐）

两个项目都内置了 GitHub Actions 工作流（`.github/workflows/deploy.yml`）：

```
push 到 main → 构建 backend/frontend 镜像 → 推送阿里云 ACR → SSH 到服务器 → docker compose pull + up
```

### 1. 配置 GitHub Secrets

每个仓库在 **GitHub → Settings → Secrets and variables → Actions** 配置：

| Secret | 说明 |
| --- | --- |
| `ACR_REGISTRY` | 镜像仓库地址，如 `registry.cn-hangzhou.aliyuncs.com` |
| `ACR_NAMESPACE` | ACR 命名空间（先在阿里云控制台创建） |
| `ACR_USERNAME` | 阿里云账号 |
| `ACR_PASSWORD` | 容器镜像服务密码（ACR 控制台「访问凭证」获取） |
| `SSH_HOST` | 服务器公网 IP |
| `SSH_USERNAME` | 服务器登录用户（如 root） |
| `SSH_KEY` | SSH 私钥（`~/.ssh/id_rsa` 内容） |

> 两个仓库的 ACR_* 和 SSH_* 是同一套（同一个 ACR + 同一台服务器）。

### 2. 服务器一次性初始化

```bash
# 1. 登录 ACR（让服务器能拉镜像）
docker login --username=<阿里云账号> registry.cn-hangzhou.aliyuncs.com

# 2. 创建共享网络
docker network create harness-net

# 3. 克隆代码 + 配置生产 .env
git clone git@github.com:buyaodouzi/ai-platform.git /opt/ai-platform
git clone git@github.com:buyaodouzi/agent-knowledge-base.git /opt/agent-knowledge-base

# 4. 配置 .env（含 ACR_REGISTRY / ACR_NAMESPACE 及密码密钥）
cd /opt/ai-platform && cp .env.example .env && vim .env
cd /opt/agent-knowledge-base && cp .env.example .env && vim .env
```

### 3. 之后每次发布

```bash
git push origin main    # 其余全自动
```

GitHub Actions 会自动：构建镜像 → 推 ACR → SSH 部署（`docker compose -f docker-compose.prod.yml pull && up -d`）。

### 部署路径约定

| 项目 | 服务器路径 | 生产 compose |
| --- | --- | --- |
| AI Platform | `/opt/ai-platform` | `docker-compose.prod.yml` |
| agent-knowledge-base | `/opt/agent-knowledge-base` | `deploy/docker-compose.prod.yml` |

> 路径已在工作流里写死，如需修改请同步改 `.github/workflows/deploy.yml`。
