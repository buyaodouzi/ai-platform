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
