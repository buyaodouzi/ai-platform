# AI Platform（助手平台）

仿 DeepSeek Harness 的个人全栈助手平台。提供「登录 → 会话 → Agent 推理 → 工具调用」完整闭环，并支持 Skill / MCP / 插件广场与 RAG 检索问答。

> 本系统与 [agent-knowledge-base](https://github.com/buyaodouzi/agent-knowledge-base)（管理后台）配套使用：**管理后台负责「上传 / 发布 / 管理」，本系统负责「展示 / 使用」**。

## 技术栈

| 层次 | 选型 |
| --- | --- |
| 前端 | Vue 3 + TypeScript + Vite + Element Plus + Pinia + Vue Router + Axios |
| 后端 | Python + FastAPI + SQLAlchemy 2.0（异步 aiomysql） |
| Agent 引擎 | LangGraph（推理循环 + 工具调用，OpenAI 兼容协议） |
| 数据库 | MySQL 8（ai_platform 库）+ Qdrant（向量，共享管理后台） |
| 部署 | Docker Compose（mysql / backend / frontend / qdrant / adminer） |

## 系统架构

```
┌─────────────┐   HTTP 转发   ┌──────────────────────┐
│  AI Platform │ ────────────► │ agent-knowledge-base │
│  （助手平台） │               │   （管理后台）         │
│              │               │                      │
│  登录/会话    │               │  用户/角色/权限管理     │
│  工作区      │               │  Skill/MCP/插件管理    │
│  Skill/MCP   │◄──────────────│  （上传/发布/卸载）     │
│  插件广场    │   目录 API     │                      │
│  RAG 问答    │               │  RAG 文档管理（上传）   │
└──────┬───────┘               └──────────┬───────────┘
       │                                  │
       │           共享 Qdrant（admin_documents）
       └──────────────┬───────────────────┘
                      ▼
              向量检索 + 重排序（qwen3-rerank）
```

**数据流**：
- 管理后台**发布** skill/mcp/插件 → 本系统目录实时展示（转发 `GET /skills` 等，过滤 published）
- 管理后台**上传** RAG 文档 → 本系统对话里**检索问答**（`kb_search` 工具）
- 用户**安装/启用** skill/mcp/插件 → 持久化到 `user_skills`/`user_mcps`/`user_plugins` 表

## 功能清单

| 模块 | 说明 |
| --- | --- |
| 登录 / 注册 | JWT 鉴权，默认账号 `admin / admin123` |
| 会话（Agent 模式） | LangGraph 推理循环，LLM 自动决定调用工具，SSE 流式返回 |
| 工作区 | 会话分组管理（复制 / 移动 / 重命名） |
| Skill 广场 | 从管理后台读已发布的 Skill，安装 / 启用 / 卸载（持久化） |
| MCP 广场 | 同上 |
| 插件广场 | 同上 |
| RAG 检索问答 | 对话中自动调用 `kb_search` 工具，回答带「📄 文档名 + 内容」引用卡片 |
| 工具调用 | 内置 `calculator`（计算）+ `kb_search`（知识库检索），从管理后台工具注册表动态加载 |

### Agent 工具

| 工具 | 说明 |
| --- | --- |
| `calculator` | 计算数学表达式（+ - * / // % ** 与括号） |
| `kb_search` | 检索知识库文档，返回相关片段及出处 |

工具列表从管理后台 `GET /tools` 动态读取（启用/禁用无需改代码）。

## 快速开始（Docker 一键部署）

```bash
cd D:\AI-Platform
copy .env.example .env        # 按需修改端口 / 密钥

docker compose up -d --build
```

启动完成后：

| 服务 | 地址 | 说明 |
| --- | --- | --- |
| 前端（Docker） | http://localhost:8081 | Nginx 托管 + 反代 /api |
| 前端（开发） | http://localhost:5173 | `npm run dev` |
| 后端 Swagger | http://localhost:8000/docs | FastAPI 接口文档 |
| Qdrant | http://localhost:6333 | 向量库 |
| Adminer | http://localhost:8082 | 数据库管理（可选） |

默认账号：`admin` / `admin123`

> 端口可通过根目录 `.env` 覆盖（`MYSQL_PORT` / `BACKEND_PORT` / `FRONTEND_PORT` 等）。

### 本地开发

```bash
# 后端
cd backend
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
python -m scripts.init_db
uvicorn app.main:app --reload --port 8000

# 前端
cd ..\frontend
npm install
npm run dev              # http://localhost:5173
```

## 目录结构

```
AI-Platform/
├── docker-compose.yml        # mysql + backend + frontend + qdrant + adminer
├── backend/
│   ├── app/
│   │   ├── api/v1/endpoints/ # auth / chat / conversations / workspaces /
│   │   │                     # documents / skills / mcps / plugins（转发）
│   │   ├── services/
│   │   │   ├── llm.py        # DeepSeek 调用（纯对话，支持 reasoning）
│   │   │   ├── harness/      # Agent 引擎（LangGraph）
│   │   │   │   ├── graph.py  #   推理循环 + 工具动态加载
│   │   │   │   ├── tools.py  #   calculator + kb_search
│   │   │   │   └── agent.py  #   消息转换 + 跑图
│   │   │   └── rag/          # （已由管理后台接管，保留转发）
│   │   ├── models/           # user / conversation / user_config 等
│   │   └── core/             # 配置 / 数据库 / 安全
│   └── scripts/init_db.py    # 建表 + 种子（admin）
└── frontend/
    └── src/
        ├── stores/           # auth / conversation / skill / mcp / plugin
        ├── api/              # axios + SSE 流式
        ├── components/       # 对话面板（含引用卡片）
        └── views/            # 登录 / 工作区 / Skill / MCP / 插件
```

## 关键接口

| 方法 | 路径 | 说明 | 鉴权 |
| --- | --- | --- | --- |
| POST | `/api/v1/auth/login` | 登录（返回 JWT） | 否 |
| GET | `/api/v1/conversations` | 会话列表 | 是 |
| POST | `/api/v1/conversations/{id}/chat` | Agent 模式发消息（SSE 流式） | 是 |
| GET | `/api/v1/skills` | Skill 目录（转发管理后台，含 installed/enabled） | 是 |
| POST | `/api/v1/skills/{id}/install` | 安装 Skill（持久化） | 是 |
| GET | `/api/v1/mcps` / `/plugins` | MCP / 插件目录 | 是 |
| GET/POST/DELETE | `/api/v1/documents` | 文档（转发管理后台） | 是 |

### SSE 事件类型

`user` / `tool_call`（工具被调用）/ `tool_result`（工具结果，kb_search 含引用）/ `delta`（答案 token）/ `done` / `error`

## 跨服务配置

本系统通过 HTTP 转发访问管理后台，相关环境变量：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `AGENT_KB_BASE_URL` | `http://host.docker.internal:8001/api/v1` | 管理后台后端地址 |
| `KB_SERVICE_API_KEY` | `kb-internal-9f8e7d6c5b4a` | 服务间密钥（与管理后台一致） |
| `KB_TOOLS_URL` | `http://host.docker.internal:8001/api/v1/tools` | 工具注册表接口 |

> 本地开发（非容器）时，把 `AGENT_KB_BASE_URL` 改为 `http://127.0.0.1:8001/api/v1`。

## 配置说明

- **Agent / LLM**（`app/core/config.py`）：`deepseek_api_key`、`deepseek_base_url`、`agent_model`、`agent_temperature`。
- **数据库**：根目录 `.env` 的 `MYSQL_PORT`（默认 3307）、数据库账号密码。
- **Qdrant**：共享管理后台的实例（collection `admin_documents`），本系统通过 `kb_search` 工具间接访问，不直接连。
