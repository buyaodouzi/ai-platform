# 技术方案设计文档 —— 多租户 AI 助手平台

| 项 | 内容 |
|---|---|
| 文档版本 | v1.0 |
| 状态 | 已实现并上线（阿里云 ECS） |
| 系统组成 | `ai-platform`（助手平台） + `agent-knowledge-base`（管理后台） |
| 关联文档 | [部署归档](DEPLOY-ARCHIVE.md)、[面试准备](../docs/INTERVIEW.md)、两个仓库的 README |

---

## 1. 背景与目标

### 1.1 背景

业界 AI 应用常见形态是「一个聊天框 + 调 API」，缺少**内容管理、权限体系、知识库治理**的完整闭环。本方案的目标是把「多租户 AI 助手」的完整链路工程化落地：

- 运营侧要能**管理**用户、权限、能力目录（Skill/MCP/插件）、知识库文档
- 用户侧要能**使用**这些能力：对话、安装能力、基于知识库检索问答

### 1.2 项目目标

| # | 目标 | 验收标准 |
|---|---|---|
| G1 | 双系统架构，职责分离 | 运营功能与用户功能分属两个服务、两套数据库 |
| G2 | 数据单一来源，不分裂 | 内容只在管理后台落库，助手平台实时读取 |
| G3 | RAG 完整链路 | 上传文档 → 解析切分 → 向量化 → 检索 → 带出处回答 |
| G4 | Agent 工具调用 | LLM 自主决定调工具，工具可配置启停 |
| G5 | 可上线 | 容器化 + CI/CD + 公网可访问 |

### 1.3 明确不做（Non-goals）

| 不做 | 原因 |
|---|---|
| 多机高可用 / K8S | 单机 2C4G 场景，编排成本远大于收益 |
| 混合检索（sparse + RRF） | 需换支持 sparse 的 embedding 模型，收益/成本比低，列为后续 |
| 在线文档协同编辑 | 超出知识库场景 |
| 支付 / 计费 | 非本项目业务目标 |
| 完整单元测试体系 | **已识别为技术债**，见 §11 |

---

## 2. 需求分析

### 2.1 功能需求

**管理后台（agent-knowledge-base）**

| 编号 | 需求 | 说明 |
|---|---|---|
| F1 | 登录鉴权 | 账号密码登录，签发 JWT |
| F2 | 用户管理 | 查询、启用/禁用、改角色 |
| F3 | 角色管理 | 增删改查、启停、内置角色保护 |
| F4 | 权限管理 | 新增、启停；角色-权限关联 |
| F5 | 能力目录管理 | Skill / MCP / 插件：上传（草稿）→ 发布 → 卸载 → 删除 |
| F6 | RAG 文档管理 | 上传 → 解析 → 切分 → 向量化 → 入库；列表、删除 |
| F7 | 知识库管理 | 多知识库 CRUD；文档归属；库内非空禁止删除 |
| F8 | 检索服务 | 对外提供 `POST /retrieve`（供助手平台调用） |
| F9 | 工具注册表 | `agent_tool` 表 + `GET /tools`（供助手平台加载） |

**助手平台（ai-platform）**

| 编号 | 需求 | 说明 |
|---|---|---|
| F10 | 注册 / 登录 | JWT |
| F11 | 工作区 | 工作区 CRUD，会话按工作区分组 |
| F12 | 会话 | 会话 CRUD、复制、移动；消息持久化 |
| F13 | Agent 对话 | LangGraph 推理循环，SSE 流式输出，展示工具调用过程 |
| F14 | 能力广场 | Skill / MCP / 插件目录（读管理后台）+ 安装/启用（持久化） |
| F15 | RAG 检索问答 | Agent 调 `kb_search` 工具，回答带文档引用卡片 |

### 2.2 非功能需求

| 维度 | 要求 | 当前达成情况 |
|---|---|---|
| 性能 | 常规接口 P95 < 500ms；检索接口（含 rerank）P95 < 3s | 达成（检索含 2 次外部 API 调用） |
| 并发 | 单机支持 20~50 并发对话 | 异步架构支撑；未压测（缺口） |
| 安全 | 密钥不入库不入仓；密码不存明文；数据库不暴露公网 | 达成，见 §8.1 |
| 可用性 | 单机部署，接受分钟级不可用 | 达成（无高可用设计） |
| 可维护性 | 配置外置、日志可查、部署可重复 | 达成，见 §9 |
| 可观测性 | 指标 / 链路追踪 | **未达成**（缺口，见 §11） |

---

## 3. 总体架构

### 3.1 系统边界与组件

```
┌──────────────────────────────────────────────────────────────┐
│                        浏览器（SPA）                          │
└───────────┬──────────────────────────────┬───────────────────┘
            │ :8081                        │ :8083
┌───────────▼──────────────┐   ┌───────────▼──────────────────┐
│      AI Platform         │   │    agent-knowledge-base      │
│  容器：frontend(nginx)    │   │   容器：frontend(nginx)       │
│        backend(FastAPI)   │   │         backend(FastAPI)      │
│        mysql / qdrant     │   │         mysql                 │
│        adminer            │   │                               │
│                          │   │                               │
│  · LangGraph Agent        │──►│  · 权限 / 目录 / RAG 权威源     │
│  · 用户配置持久化          │HTTP│  · /retrieve 检索服务         │
│  · SSE 流式对话            │   │  · /tools 工具注册表          │
└───────────┬──────────────┘   └───────────┬──────────────────┘
            │                              │
            │      ┌──────────────────┐    │
            └─────►│ Qdrant（共享）    │◄───┘
                   │ admin_documents  │
                   └──────────────────┘
            共享 Docker 网络：harness-net
```

**组件职责**：

| 组件 | 职责 | 不负责 |
|---|---|---|
| 助手平台 backend | 鉴权、会话、Agent 编排、转发目录/检索 | 不存目录数据、不做 embedding、不做向量化 |
| 管理后台 backend | 权限、目录 CRUD、RAG 索引与检索、工具注册 | 不做 Agent 推理、不存用户会话 |
| Qdrant | 向量存储与相似度检索 | 不存业务元数据（放 MySQL） |
| nginx | 静态资源 + `/api` 反代 | 不做业务逻辑 |

### 3.2 部署拓扑

单台云服务器（阿里云 ECS 2C4G / Ubuntu 22.04），Docker Compose 编排：

| 项目 | 容器 | 宿主机端口 → 容器端口 |
|---|---|---|
| 助手平台 | ai-platform-frontend | 8081 → 80 |
| | ai-platform-backend | 8000 → 8000 |
| | ai-platform-mysql | 3307 → 3306 |
| | ai-platform-qdrant | 6333 → 6333 |
| | ai-platform-adminer | 8082 → 8080（可选，生产建议不部署） |
| 管理后台 | ai-kb-frontend | 8083 → 80 |
| | ai-kb-backend | 8001 → 8000 |
| | ai-kb-mysql | 3306 → 3306 |

> **安全组只放行 22 / 8081 / 8083**，数据库与 Qdrant 端口不对公网暴露。

### 3.3 三条跨系统数据流

| 流 | 方向 | 触发 | 一致性策略 |
|---|---|---|---|
| ① 能力目录 | 管理后台 → 助手平台（读） | 用户打开广场 | 实时转发，只返回 `status='published'` |
| ② 知识库 | 管理后台（写/存）→ 助手平台（检索） | Agent 调 `kb_search` | 单一权威源，无同步 |
| ③ 工具注册表 | 管理后台（配）→ 助手平台（加载） | 助手平台启动时 | 启动时拉一次，变更需重启（已知取舍） |

---

## 4. 数据模型设计

### 4.1 管理后台（25 张表，按域划分）

| 域 | 表 | 说明 |
|---|---|---|
| 登录与资料（4） | `user_login` / `user_credential` / `user_platform` / `user_info` | 登录标识与密码凭据**分表**（凭据单独加密/备份/限权） |
| 认证周边（3） | `user_token` / `user_login_log` / `verify_code` | 令牌、登录日志、验证码 |
| 权限体系（6） | `role` / `permission` / `user_role` / `role_permission` / `knowledge_base` / `user_knowledge_base` | RBAC + 知识库级授权 |
| 能力目录（3） | `skill` / `mcp` / `plugin` | 统一 `status: draft/published/uninstalled` 状态机 |
| 知识库内容（2） | `document` / `chunk` | 文档元数据 + 切片（`chunk` 冗余 `kb_id` 免 join） |
| 对话（4） | `chat_session` / `message` / `chat_feedback` / `retrieval_log` | 后台侧会话与检索日志 |
| Agent 与模型（3） | `agent_run` / `agent_tool` / `llm_provider` | 运行记录、**工具注册表**、模型供应商 |

**关键设计决策**：

1. **密码与账号分表**（`user_login` / `user_credential`）
   - 凭据是全库最敏感数据，独立成表后可单独限权、单独备份
   - `password_algo` 字段支持「登录时渐进升级哈希算法」（rehash on login）
2. **`chunk` 表冗余 `kb_id`**
   - 按知识库过滤是检索热路径，冗余一列可避免 join，属有意的反范式
3. **`document` 状态机**：`pending → parsing → indexing → ready / failed`，前端可展示进度
4. **`agent_tool` 表**：把「Agent 能调什么」变成数据（`code/name/description/enabled`），描述文案直接进提示词

### 4.2 助手平台（9 张表）

| 表 | 说明 |
|---|---|
| `users` | 账号（bcrypt 哈希） |
| `workspaces` | 工作区 |
| `conversations` | 会话（关联工作区、模型、推理等级） |
| `messages` | 消息（含 `reasoning_content` 思考链） |
| `user_skills` / `user_mcps` / `user_plugins` | **用户配置持久化**：`user_id + item_id + enabled`，唯一约束防重复 |
| `documents` / `document_chunks` | ⚠️ **遗留表**：RAG 已迁到管理后台，这两张表保留未用，计划清理 |

> **说明**：`user_skills.skill_id` 是**逻辑引用**（指向管理后台的 `skill.id`），不建跨库外键——跨库外键在 MySQL 中不可行，且会让两个系统的部署强耦合。

### 4.3 索引与唯一约束（关键项）

| 表 | 索引/约束 | 目的 |
|---|---|---|
| `document` | `UNIQUE(kb_id, file_hash)` | 同库内容去重 |
| `document` | `INDEX(kb_id, status)` | 列表按库+状态查询 |
| `chunk` | `INDEX(document_id, seq)` | 按文档取切片（上下文扩展） |
| `chunk` | `INDEX(kb_id)` | 按库过滤 |
| `user_skills` | `UNIQUE(user_id, skill_id)` | 幂等安装 |
| `agent_tool` | `UNIQUE(code)` | 工具编码唯一 |
| `conversations` | `INDEX(workspace_id)` | 按工作区取会话 |

---

## 5. 接口设计

### 5.1 协议约定

| 项 | 约定 |
|---|---|
| 风格 | REST + JSON |
| 前缀 | `/api/v1` |
| 鉴权 | `Authorization: Bearer <token>`，token 为 JWT 或服务间密钥 |
| 流式 | SSE（`text/event-stream`），事件类型见 §6.4 |
| 时间 | 服务端返回 ISO 时间串（UTC+8 展示） |
| 错误 | HTTP 状态码 + `{"detail": "中文可读信息"}` |

### 5.2 管理后台接口清单

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/auth/login` | 登录，返回 JWT |
| GET / PATCH | `/users` `/users/{id}/status` `/users/{id}/roles` | 用户列表 / 启停 / 改角色 |
| GET / POST / PATCH / DELETE | `/roles`、`/roles/{id}`、`/roles/{id}/status` | 角色 CRUD + 启停 |
| GET / POST / PATCH | `/permissions`、`/permissions/{id}/status` | 权限列表 / 新增 / 启停 |
| GET / POST | `/skills`、`/mcps`、`/plugins` | 目录列表 / 上传 |
| PATCH | `/skills/{id}/publish`、`/uninstall` | 发布 / 卸载（mcp/plugin 同构） |
| DELETE | `/skills/{id}` | 删除 |
| GET / POST / DELETE | `/documents`、`/documents/{id}` | 文档列表 / 上传（含向量化）/ 删除 |
| GET / POST / PATCH / DELETE | `/knowledge-bases`、`/knowledge-bases/{id}` | 知识库 CRUD |
| POST | `/retrieve` | **检索服务**（供助手平台） |
| GET | `/tools` | **工具注册表**（供助手平台） |

### 5.3 助手平台接口清单

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/auth/register` `/auth/login` | 注册 / 登录 |
| GET | `/users/me` | 当前用户 |
| GET / POST / PATCH / DELETE | `/workspaces`、`/workspaces/{id}` | 工作区 CRUD |
| GET / POST / GET / PATCH / DELETE | `/conversations`、`/{id}` | 会话 CRUD（含复制、移动） |
| POST | `/conversations/{id}/chat` | **Agent 对话（SSE）** |
| POST | `/conversations/{id}/messages` | 纯对话（SSE，不带工具） |
| GET / POST / DELETE | `/documents`、`/documents/{id}` | 转发到管理后台 |
| GET / POST | `/skills`、`/skills/{id}/install|uninstall|toggle` | 目录 + 用户配置 |
| GET / POST | `/mcps`、`/plugins` 同构 | 同上 |

### 5.4 跨系统内部接口协议

助手平台 → 管理后台（容器网络内，**不走公网**）：

| 项 | 值 |
|---|---|
| Base URL | `http://ai-kb-backend:8000/api/v1`（**容器名 + 容器内端口**） |
| 鉴权 | `Authorization: Bearer <SERVICE_API_KEY>` |
| 使用方 | `/documents`、`/skills`、`/mcps`、`/plugins`、`/retrieve`、`/tools` |
| 超时 | 常规 30s；文档上传/检索 60~300s |

**`POST /retrieve` 契约**：

```jsonc
// 请求
{ "query": "什么是机器学习", "top_k": 5 }
// 响应
{ "chunks": [
    { "document_id": 1, "document_name": "rag_test.txt",
      "chunk_index": 0, "content": "...", "score": 0.6195 }
] }
```

> `document_name` 是引用出处的来源，由接口内**批量查文档表**得到（避免 N+1）。

---

## 6. 关键技术方案

### 6.1 鉴权方案（双轨）

```
用户请求 ──► Bearer <JWT>        ──► 解析 sub → 查 user → 放行
服务请求 ──► Bearer <SERVICE_KEY> ──► 比对配置密钥 → 映射为管理员 → 放行
无凭证   ──► 兼容期回落默认管理员（⚠️ 待收紧，见 §11）
```

| 轨 | 用途 | 实现 |
|---|---|---|
| 用户轨 | 前端调用 | bcrypt 存哈希 + PyJWT 签发，24h 过期 |
| 服务轨 | 助手平台转发 | 预共享密钥 `SERVICE_API_KEY`，两端配置一致 |

**设计理由**：服务间调用不该伪造用户身份，用独立密钥更清晰、可单独轮换。前端通过 axios 拦截器统一注入 token，401 时清 localStorage 并跳登录页。

### 6.2 RAG 索引链路（上传到可检索）

```
POST /documents (multipart)
  │
  ├─1 建 Document 记录 status=processing（先拿 id）
  ├─2 文件落盘 storage/uploads/{id}.{ext}
  ├─3 解析：loader（pdf→pypdf / docx→python-docx / md,txt→直接读）
  ├─4 切分：RecursiveCharacterTextSplitter
  │      chunk_size=600, overlap=60
  │      separators=["\n\n","\n","。","！","？","；","，"," ",""]
  ├─5 Chunk 批量写 MySQL（拿到自增 id）
  ├─6 向量化：text-embedding-v4，batch_size=16（分批提交）
  ├─7 Qdrant upsert：point_id = chunk.id
  │      payload = {document_id, chunk_index, content}
  └─8 更新 status=ready, chunk_count=N
```

**关键设计点**：

| 设计 | 原因 |
|---|---|
| **point_id 复用 chunk 主键** | 向量与切片天然一一对应，删除/更新无需额外映射表 |
| **payload 冗余 content** | 检索命中后无需回表即可返回正文，降低检索延迟 |
| **分批 embedding（16）** | 单次请求过大易被服务端拒绝/限流 |
| **失败置 failed + error_msg** | 前端可展示可操作失败原因，不必翻服务端日志 |
| **删除文档同时删向量** | `delete_by_document` 按 `document_id` 过滤删除，避免孤儿向量 |

### 6.3 RAG 检索链路（两段式）

```
query
  ├─1 embedding：text-embedding-v4 → 1024 维向量
  ├─2 召回：Qdrant query_points(top_k=20)      # 宽召回
  ├─3 重排：qwen3-rerank(query, 20 条文档)      # 精排
  ├─4 取 top 5，按 index 回填 payload
  └─5 批量查 document 表 → 补 document_name
```

**为什么两段式**：

| 方案 | 问题 |
|---|---|
| 只用向量 top5 | 「相似」≠「相关」，精度不稳 |
| 只用向量 top20 | 噪声多，直接给 LLM 会稀释上下文 |
| **召回 20 + rerank 取 5** | 宽召回保召回率，重排保精度，额外成本仅 1 次 API 调用 |

**rerank 踩过的坑**：必须用阿里云**原生 DashScope 端点**（`/api/v1/services/rerank/text-rerank/text-rerank`），**不是** OpenAI 兼容端点——兼容端点不支持全部 rerank 模型，且 `gte-rerank` 已下线，应使用 `qwen3-rerank`。

### 6.4 Agent 工具调用循环

```
START → agent_node(LLM) ─┬─ 有 tool_calls → tools(ToolNode) → agent_node ─┐
                         └─ 无 tool_calls → END                          │
                              ▲──────────────────────────────────────────┘
```

**实现要点**：

| 点 | 说明 |
|---|---|
| 无状态 | 每次请求传入完整历史（历史唯一来源是 MySQL），不依赖 checkpointer |
| 工具绑定 | `llm.bind_tools(tools)` + `ToolNode(tools)`，条件边用 `tools_condition` |
| SSE 事件 | `user` / `tool_call` / `tool_result` / `delta` / `done` / `error` |
| 落库 | 只落 user + assistant 文本；工具调用过程不落库（前端流式期间临时保存） |

**工具实现**：

| 工具 | 实现 |
|---|---|
| `calculator` | AST 白名单解析（只允许数值与 `+ - * / // % **`），**杜绝任意代码执行** |
| `kb_search` | HTTP 调管理后台 `/retrieve`，把返回切片拼成 `【n】《文档名》：内容` |

> 工具输出刻意用「【n】《文档名》：内容」的**纯文本格式**：LLM 直接可读，前端又能用正则解析成结构化引用卡片——一份数据两种消费方式。

### 6.5 工具注册表（数据驱动）

```
管理后台 agent_tool 表 ──GET /tools──► 助手平台启动时
                                        ↓
                          tools = [t for t in TOOLS if t.name in enabled_codes]
                                        ↓
                              llm.bind_tools(tools)
```

| 设计 | 说明 |
|---|---|
| 表里存什么 | `code / name / description / enabled`，**不存实现**（不能执行数据库里的代码） |
| 加载时机 | 助手平台启动时读一次；变更需重启（已知取舍，见 §11） |
| 失败降级 | `/tools` 不可达时回退为「全部启用」，保证可用性优先 |

### 6.6 跨系统数据互通

| 决策 | 内容 |
|---|---|
| 单一写入口 | 只有管理后台能写目录/文档，助手平台只读 |
| 不做双向同步 | 没有同步就没有一致性问题（只有一份数据） |
| 实时而非缓存 | 助手平台每次请求都转发，牺牲延迟换一致性 |
| 服务间鉴权 | 预共享密钥，不走用户 JWT |
| 部署解耦 | 两个独立 compose，通过外部网络 `harness-net` 互联 |

**已知代价**（如实记录）：管理后台不可用时，助手平台的广场/检索功能不可用。降级方案见 §11。

### 6.7 前端状态管理（缓存与刷新）

**问题**：`loadAll()` 带 `loaded` 标志避免重复请求，导致「操作后调用 load 不生效」。

**方案**：区分两类加载语义

| 语义 | 函数 | 用于 |
|---|---|---|
| 初始化加载（可缓存） | `load()` → `loadAll()` | 组件挂载 |
| 操作后强制刷新 | `refresh()` → `fetchWorkspaces() + fetchConversations()` | 增/改/删/移动之后 |

**教训**：**「缓存」和「刷新」必须是两个明确的 API**，用一个带标志的函数兼顾两种语义，必然出错。

---

## 7. 技术选型与权衡

| 维度 | 最终选择 | 备选 | 否决理由 |
|---|---|---|---|
| 后端框架 | FastAPI | Flask / Django | Flask 缺类型与异步生态；Django 过重且 ORM 同步为主 |
| DB 驱动 | **aiomysql** | pymysql | 同步驱动在 async 接口中阻塞事件循环 |
| ORM | SQLAlchemy 2.0 async | Tortoise ORM | SQLAlchemy 生态/迁移工具更成熟 |
| 向量库 | **Qdrant** | FAISS / MySQL 存向量 / pgvector | FAISS 无服务化难共享；MySQL 检索能力弱；pgvector 引入新数据库 |
| Embedding | **text-embedding-v4**（云端） | 本地 bge-m3 | 免显存/免下载；缺点是外部依赖 |
| 重排 | **qwen3-rerank** | 本地 bge-reranker | 云端免部署；缺点同上 |
| Agent 编排 | **LangGraph** | 手写 while 循环 / LangChain AgentExecutor | 图结构可视、可控、易扩展条件边 |
| 切分 | LangChain Recursive splitter | 固定长度切分 | 递归按语义边界切，中文友好 |
| 部署 | **Docker Compose** | K8S / 裸机 | 单机场景 K8S 成本 > 收益 |
| CI/CD | **GitHub Actions + ACR** | Jenkins | 免维护 runner，GitHub 原生集成 |
| 前端 | Vue 3 + Element Plus | React + AntD | 团队/个人熟悉度 + 后台组件齐全 |

---

## 8. 非功能设计

### 8.1 安全

| 措施 | 实现 |
|---|---|
| 密码存储 | bcrypt（盐内嵌哈希串），绝不存明文 / 不用 MD5 |
| 令牌 | JWT HS256，24h 过期；密钥从环境变量注入 |
| 密钥管理 | 全部走 `.env`（已 gitignore）；已验证 git 历史无泄露（`git log --diff-filter=A -- "*.env"`） |
| 服务间鉴权 | 独立 `SERVICE_API_KEY`，不与用户 token 混用 |
| 网络隔离 | 安全组只放行 22/8081/8083；MySQL/Qdrant 不暴露公网 |
| 代码执行安全 | `calculator` 用 AST 白名单，禁止 `eval` |
| 越权 | 会话按 `user_id` 校验；文档操作校验 JWT 用户 |
| **鉴权强制** | **未提供凭证一律 401**（无「回落默认管理员」分支）；服务间密钥用 `hmac.compare_digest` 常量时间比较，防时序侧信道 |

### 8.2 性能

| 措施 | 说明 |
|---|---|
| 全链路异步 | 数据库/HTTP 均 async，避免阻塞 |
| 连接池 | SQLAlchemy 连接池（pool_size=5, max_overflow=10）+ `pool_pre_ping` |
| 检索宽召回+精排 | 平衡精度与成本（rerank 只在 20 条上做） |
| payload 冗余正文 | 检索命中免回表 |
| 批量查文档名 | 避免 N+1 查询 |
| embedding 分批 | 16 条/批，规避限流 |

### 8.3 可用性与降级

| 场景 | 当前行为 | 改进方向 |
|---|---|---|
| 管理后台不可用 | 广场/检索报错 | 加本地缓存 + 降级提示 |
| LLM 不可用 | 对话返回 error 事件 | 加重试/兜底模型 |
| `/tools` 不可达 | 回退全部工具启用 | 保持 |
| 向量库不可用 | 检索报错 | 降级为「仅关键词/无引用回答」 |

### 8.4 可观测性（**缺口，如实记录**）

| 项 | 现状 |
|---|---|
| 日志 | 容器 stdout（`docker logs`），无结构化/集中采集 |
| 指标 | 无 Prometheus / 无 QPS、延迟、错误率面板 |
| 链路追踪 | 无 trace_id 贯穿 |
| 告警 | 无 |

> 改进方案见 §11.2。

---

## 9. 部署方案

### 9.1 环境

| 项 | 值 |
|---|---|
| 云 | 阿里云 ECS，2 vCPU / 4 GiB，Ubuntu 22.04 |
| 容器 | Docker 29.x + Compose v5.x |
| 镜像仓库 | 阿里云 ACR 个人版 |
| 网络 | 外部网络 `harness-net` 互联两项目 |

### 9.2 配置管理

| 层级 | 载体 | 内容 |
|---|---|---|
| Compose 变量 | 各项目根 `.env` | MySQL 密码、JWT/SERVICE 密钥、端口、ACR 地址 |
| 后端配置 | `app/core/config.py`（pydantic-settings） | 从环境变量/`.env` 读取，集中声明 |
| 模板 | `.env.example` | 提交仓库，只含占位符 |

**强制约定**：

1. 两个项目的 `SERVICE_API_KEY` / `KB_SERVICE_API_KEY` **必须一致**
2. `JWT_SECRET` / `SECRET_KEY` / `DEEPSEEK_API_KEY` / `DASHSCOPE_API_KEY` **不能为空**（compose 的 `${VAR:-}` 会传空字符串覆盖代码默认值）
3. 助手平台访问管理后台用 **容器名 + 容器内端口**（`ai-kb-backend:8000`），不是宿主机映射端口

### 9.3 CI/CD 流水线

```
git push main
   │
   ├─ GitHub Actions（两个仓库各一套）
   │    1. checkout
   │    2. docker login ACR
   │    3. build & push backend  (tag: latest + <sha>)
   │    4. build & push frontend (tag: latest + <sha>)
   │    5. SSH 到服务器：
   │         docker compose -f <prod>.yml --env-file .env pull
   │         docker compose -f <prod>.yml --env-file .env up -d --force-recreate
   │         docker image prune -f
   └─ 完成（约 3~5 分钟）
```

**关键细节**：

| 细节 | 原因 |
|---|---|
| 打 `latest` + `<sha>` 双 tag | 回滚时 `image: xxx:<sha>` 即可 |
| `--env-file .env` | 管理后台 compose 在 `deploy/` 子目录，否则读不到根目录 `.env` |
| **`up -d --force-recreate`** | **可变 tag（`:latest`）场景必须显式重建**：否则 Compose 只比较容器配置、不看镜像内容，tag 没变就跳过重建 → 「CI 绿了但线上还是旧代码」 |
| `docker image prune -f` | 控制磁盘占用 |

### 9.4 发布与回滚

| 操作 | 步骤 |
|---|---|
| 常规发布 | `git push main`（自动） |
| 手动发布 | Actions 页面 → Run workflow |
| 回滚 | 服务器 `docker compose` 里把 image tag 改为上一个 `<sha>` → `up -d` |
| 数据库变更 | 当前用 `create_all` + 幂等迁移函数；**未引入 Alembic（缺口）** |

---

## 10. 风险与应对

| # | 风险 | 影响 | 概率 | 应对 |
|---|---|---|---|---|
| R1 | 管理后台单点，助手平台强依赖 | 广场/检索不可用 | 中 | 加本地缓存 + 降级；后续拆只读副本 |
| R2 | ~~接口鉴权为可选模式~~ | 越权风险 | — | ✅ **已修复**：无凭证一律 401，兼容分支已删除（见 §11.1） |
| R3 | LLM / Embedding 供应商限流或涨价 | 功能不可用 / 成本上升 | 中 | 加队列 + 缓存 + 多供应商适配（接口已抽象） |
| R4 | 单机部署 | 宕机即全站不可用 | 中 | 接受（成本权衡）；数据每日备份 |
| R5 | 孤儿向量（绕过接口直改库时） | 检索返回已删除文档 | 低 | 统一走接口删除；加定期对账脚本 |
| R6 | 无单元测试 | 回归风险 | 高 | 优先补检索排序、权限校验、状态机单测 |
| R7 | 无监控告警 | 故障发现滞后 | 高 | 接 Prometheus + 结构化日志 |
| R8 | 试用服务器到期 | 演示中断 | 中 | 到期前转包年包月或迁移 |

---

## 11. 演进路线

### 11.1 已识别缺口（按优先级）

| 优先级 | 项 | 说明 |
|---|---|---|
| ~~P0~~ | ~~鉴权收紧~~ | ✅ **已完成**：无凭证一律 401，去掉「回落默认管理员」；服务间密钥改用 `hmac.compare_digest` 常量时间比较；前端 401 区分「登录失败」与「会话过期」 |
| P0 | 测试补齐 | 后端：检索排序、权限、状态机；前端：store 刷新逻辑 |
| P1 | 资源级 RBAC | 当前仅「登录即可访问全部管理接口」，未做「角色 → 接口/数据」的细粒度校验 |
| P1 | 可观测性 | Prometheus 指标 + 结构化日志 + trace_id |
| P1 | 管理后台不可用降级 | 目录缓存 + 检索降级提示 |
| P2 | 混合检索 | sparse（BM25）+ dense + RRF，需换 bge-m3 等支持 sparse 的模型 |
| P2 | 权限体系打通 | 管理后台角色 ↔ 助手平台，做到资源级授权 |
| P2 | Alembic 迁移 | 替代 `create_all` + 手写迁移函数 |
| P3 | 清理遗留表 | 助手平台 `documents` / `document_chunks` 已迁移，删除 |
| P3 | 工具热加载 | `/tools` 变更无需重启（定时刷新或推送） |

### 11.2 演进路径建议

```
第一阶段（稳定性）：鉴权收紧 + 单测 + 监控
第二阶段（体验）  ：降级缓存 + 工具热加载 + 遗留表清理
第三阶段（效果）  ：混合检索 + 权限打通 + Alembic
第四阶段（规模）  ：前后端水平扩展 + MySQL/Qdrant 独立部署 + 备份自动化
```

---

## 12. 附录

### 12.1 关键参数速查

| 参数 | 值 | 位置 |
|---|---|---|
| 切片大小 / 重叠 | 600 / 60 字符 | `rag/splitter/recursive_splitter.py` |
| Embedding 模型 / 维度 | text-embedding-v4 / 1024 | `core/config.py` |
| Embedding 批大小 | 16 | 同上 |
| 召回数 / 重排后返回数 | 20 / 5 | `retrieve_top_n` / `rerank_top_n` |
| 重排模型 | qwen3-rerank | `rerank_model` |
| Qdrant collection | `admin_documents` | `qdrant_collection` |
| JWT 有效期 | 24h | `jwt_expire_minutes` |
| 连接的池 | pool_size=5 / max_overflow=10 | `db/session.py` |
| 表数量 | 管理后台 25 / 助手平台 9 | — |

### 12.2 异常约定

| 场景 | HTTP | 返回 |
|---|---|---|
| 参数/格式错误 | 400 | `{"detail": "仅支持 pdf/docx/md/txt 格式"}` |
| 未认证 | 401 | `{"detail": "令牌无效或已过期"}` |
| 越权 | 403 | `{"detail": "..."}` |
| 资源不存在 | 404 | `{"detail": "文档不存在"}` |
| 索引/检索失败 | 500 | `{"detail": "文档处理失败：<原因>"}` |

### 12.3 术语表

| 术语 | 解释 |
|---|---|
| Chunk（切片） | 文档切分后的最小检索单元，对应 `chunk` 表一行 + Qdrant 一个 point |
| 召回（Recall） | 向量检索出的候选集（本方案 20 条） |
| 重排（Rerank） | 用交叉编码器对候选重新打分（本方案 qwen3-rerank） |
| 工具注册表 | 描述「Agent 可调用哪些工具」的数据表，支持启停 |
| 服务间密钥 | `SERVICE_API_KEY`，用于助手平台→管理后台的内部调用鉴权 |
| RAG | Retrieval-Augmented Generation，检索增强生成 |
