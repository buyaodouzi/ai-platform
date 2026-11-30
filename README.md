# AI Platform

仿 DeepSeek Harness 的个人全栈助手平台。当前处于 **P0 阶段**：已跑通「登录 → 会话 → Agent 推理 → 工具调用」完整闭环，并完成 Skill / MCP / 插件广场的前端框架。

## 技术栈

- **前端**：Vue 3 + TypeScript + Vite + Element Plus + Pinia + Vue Router + Axios
- **后端**：Python + FastAPI + SQLAlchemy 2.0（异步）+ PyJWT + bcrypt
- **Agent 引擎**：LangGraph（推理循环 + 工具调用，OpenAI 兼容协议，兼容 DeepSeek / OpenAI / Ollama）
- **数据库**：MySQL 8 + 初始化 SQL
- **部署**：Docker Compose 一键启动（4 个容器）

## 目录结构

```
AI-Platform/
├── docker-compose.yml        # MySQL + 后端 + 前端 + Adminer
├── .env.example              # Compose 环境变量示例
├── sql/
│   └── init.sql              # 建库建表 + 默认智能体种子数据
├── backend/                  # FastAPI 后端
│   ├── Dockerfile            # 后端镜像（python:3.12-slim）
│   ├── .dockerignore
│   ├── requirements.txt      # 含 langgraph / langchain-core / langchain-openai
│   ├── .env.example
│   ├── app/
│   │   ├── main.py           # 应用入口
│   │   ├── core/             # 配置 / 数据库 / 安全
│   │   ├── models/           # SQLAlchemy 数据模型
│   │   ├── schemas/          # Pydantic 请求/响应模型
│   │   ├── crud/             # 通用 CRUD 封装
│   │   ├── api/v1/           # 路由与端点（auth / chat / conversations / ...）
│   │   └── services/
│   │       ├── llm.py        # DeepSeek 调用服务（纯对话，支持 reasoning）
│   │       └── harness/      # Agent 引擎（LangGraph）
│   │           ├── graph.py  #   推理循环：agent → tools → agent → END
│   │           ├── tools.py  #   工具宿主（calculator 工具 + 注册表）
│   │           └── agent.py  #   历史消息 ↔ LangChain 消息转换 + 跑图
│   └── scripts/
│       └── init_db.py        # 建表 + 种子数据（admin / admin123）
└── frontend/                 # Vue 3 前端
    ├── Dockerfile            # 多阶段：node 构建 → nginx 托管
    ├── nginx.conf            # SPA 回退 + /api 反代到 backend
    ├── .dockerignore
    ├── package.json
    ├── vite.config.ts
    ├── tsconfig*.json
    └── src/
        ├── main.ts
        ├── router/           # 路由 + 登录守卫
        ├── stores/           # Pinia（auth / conversation / skill / mcp / plugin）
        ├── api/              # Axios 封装与接口（含 SSE 流式）
        ├── types/            # 类型定义
        ├── layouts/          # 主布局（左侧功能栏 + 右侧对话面板）
        ├── components/       # 对话面板 / 会话列表 / 新建会话弹窗
        └── views/            # 登录 / 工作区 / Skill / MCP / 插件 / 智能体 / 设置
```

## 容器说明

| 容器 | 作用 | 默认端口 | 镜像 |
| --- | --- | --- | --- |
| `mysql` | MySQL 8 数据库 | 3306 | `mysql:8.0` |
| `backend` | FastAPI 后端（启动时自动建表/种子，含 Agent 引擎） | 8000 | 自建 `python:3.12-slim` |
| `frontend` | 前端构建产物 + Nginx（静态托管 + 反代 `/api`） | 80 | 自建 `node:20 → nginx:1.27` |
| `adminer` | 数据库管理界面（可选） | 8080 | `adminer:4` |

> 端口均可通过根目录 `.env` 的 `MYSQL_PORT` / `BACKEND_PORT` / `FRONTEND_PORT` / `ADMINER_PORT` 覆盖。

## 快速开始

### 方式一：Docker 一键部署（推荐）

```bash
cd D:\AI-Platform
copy .env.example .env      # 可选：修改端口/密码等（macOS/Linux: cp .env.example .env）

docker compose up -d --build
```

启动完成后：

- 前端：http://localhost （默认 80 端口，Nginx 自动把 `/api` 转发到后端）
- 后端 Swagger 文档：http://localhost:8000/docs
- Adminer：http://localhost:8080
- 默认管理员：`admin` / `admin123`（由后端容器启动时自动创建）

常用命令：

```bash
docker compose ps              # 查看容器状态
docker compose logs -f backend # 查看后端日志
docker compose down            # 停止并删除容器（保留数据卷）
docker compose down -v         # 停止并删除容器 + 数据卷（清空数据库）
```

> 首次 `up` 时，MySQL 会执行 `sql/init.sql` 建库建表；后端容器会等 MySQL 健康后再运行 `scripts/init_db.py` 补齐种子数据（幂等，可重复执行）。

### 方式二：本地开发（前后端跑宿主机，仅 MySQL 用 Docker）

```bash
# 1. 只启动数据库
docker compose up -d mysql

# 2. 后端
cd backend
python -m venv .venv && .venv\Scripts\activate      # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env                              # macOS/Linux: cp .env.example .env
python -m scripts.init_db
uvicorn app.main:app --reload --port 8000

# 3. 前端
cd ..\frontend
npm install
copy .env.example .env
npm run dev                                         # http://localhost:5173
```

> 本地开发时，前端 Vite 会将 `/api` 代理到 `http://127.0.0.1:8000`（见 `vite.config.ts`）。

## 功能模块

### 对话（Agent 模式，默认）

- 对话面板默认走 **Agent 模式**：LangGraph 推理循环，LLM 可调用注册的工具（当前内置 `calculator`）。
- SSE 流式返回，前端实时展示「工具调用过程」卡片（🔧 调用工具 → 结果）与最终回答。
- 纯对话能力仍保留在 `services/llm.py`（`/messages` 端点，支持 DeepSeek reasoning 思考链）。

### Skill / MCP / 插件广场

三个模块布局一致（当前为静态数据模拟交互）：

- **左侧「已安装」列表**：名称 / 简介 / 启用禁用开关
- **右侧「全部」卡片**：名称 / 简介 / 启用开关（未安装的显示「安装」按钮）
- 点击任意项进入**详情页**，可启用/安装，返回回广场

| 模块 | 菜单路径 | 数据源 |
| --- | --- | --- |
| Skill | `/skill` | `stores/skill.ts`（静态） |
| MCP | `/mcp` | `stores/mcp.ts`（静态） |
| 插件 | `/plugins` | `stores/plugin.ts`（静态） |

> 后续 P3 阶段会把静态数据替换为「管理后台发布 → 目录 API」的真实数据流。

## 已有接口

| 方法 | 路径 | 说明 | 鉴权 |
| --- | --- | --- | --- |
| GET | `/api/v1/health` | 健康检查 | 否 |
| POST | `/api/v1/auth/register` | 注册 | 否 |
| POST | `/api/v1/auth/login` | 登录（返回 JWT） | 否 |
| GET | `/api/v1/users/me` | 当前用户信息 | 是 |
| GET/POST | `/api/v1/agents` | 智能体列表 / 新建 | 是 |
| GET/PATCH/DELETE | `/api/v1/agents/{id}` | 智能体详情 / 更新 / 删除 | 是 |
| GET/POST | `/api/v1/conversations` | 会话列表 / 新建 | 是 |
| GET/DELETE | `/api/v1/conversations/{id}` | 会话详情（含消息）/ 删除 | 是 |
| POST | `/api/v1/conversations/{id}/messages` | 追加消息（纯对话，SSE 流式） | 是 |
| POST | `/api/v1/conversations/{id}/chat` | Agent 模式发消息（LangGraph + 工具调用，SSE 流式） | 是 |

### Agent 模式 SSE 事件类型

`user` / `tool_call`（工具被调用）/ `tool_result`（工具结果）/ `delta`（答案 token）/ `done` / `error`

## 配置说明

- **Docker Compose** 环境变量见根目录 `.env.example`（端口、数据库账号密码、JWT 密钥）。
- **后端** 环境变量见 `backend/.env.example`（本地开发用；容器内由 compose 注入 `DB_HOST=mysql` 等）。
- **Agent / LLM 配置**（`app/core/config.py`）：`deepseek_api_key`、`deepseek_base_url`、`agent_model`（默认 `deepseek-chat`）、`agent_temperature`，均可通过环境变量覆盖。
- **前端** 环境变量见 `frontend/.env.example`（生产环境默认相对路径 `/api/v1`，由 Nginx 反代）。

## 下一步

- **P1 拆分**：需要「每用户独立容器」时，把 `services/harness/` 抽成独立 harness-runtime 镜像，接入 orchestrator + ws-gateway。
- **P3 skill/mcp/插件**：静态数据替换为管理后台真实目录 API（上传/发布/卸载）。
- **RAG 知识库**：接入向量检索（复用 `agent-knowledge-base` 项目的 RAG 链路）。
- **数据库迁移**：引入 Alembic 管理 schema 变更。
- **权限细化**：扩展 `is_superuser` 的角色与资源级权限。
- **CI/CD**：GitHub Actions 自动构建镜像 + 部署到 k3s。
