# 多 Agent 协作编排设计文档

> 面向现有栈：**agent-knowledge-base（控制面）** + **AI-Platform（运行面）**。
> 目标：在已有单 Agent 能力之上，落地「主管编排多 Agent」，复用已有的 tool / skill / mcp / kb / 额度 / 评估，并保证可观测、可归因、成本可控。

---

## 0. 现状盘点（已有积木）

### 控制面（agent-knowledge-base 管理后台）

| 资产 | 表/接口 | 在多 Agent 中的作用 |
| --- | --- | --- |
| Agent 定义 | `agent`（name/model/system_prompt/temperature/tool_ids/skill_ids/mcp_ids/kb_ids/enabled） | 每个 worker 的执行配置 |
| 工具 | `agent_tool` + `POST /tools/{code}/call` | worker 可调用的能力 |
| 技能 | `skill`（catalog） | 可复用的专项技能 |
| MCP | `mcp`（catalog + runtime） | 外部工具/上下文 |
| 知识库 | `knowledge_base` / `document` / `chunk` / Qdrant + `GET /retrieve` | worker 共享的检索能力 |
| 模型 | `llm_provider` / `user_model` | worker 的模型选择 |
| 额度 | `user_quota`（积分制） | 成本控制与扣费 |
| 评估 | `eval_question` / `eval_report` / `eval_case` | 多 Agent 质量基线 |

### 运行面（AI-Platform）

- FastAPI + LangGraph + ChatOpenAI。
- 本地 `Agent` 模型（name/description/model/system_prompt/temperature/is_active）。
- 会话已有 `mode`（model / agent）。

> ⚠️ 待确认：AI-Platform 当前的 LangGraph 会话图与 conversation 接口细节，落地时以实际代码为准。

---

## 1. 目标与范围

**目标**：让一次对话可由「1 个主管 Agent + N 个成员 Agent」协作完成，主管负责拆解与路由，成员负责执行，复用已有能力与治理。

**本期范围（MVP）**：
- 只做 **Supervisor（主管编排）** 一种模式。
- 成员 = 已有 `agent`，各自绑定 tool/skill/mcp/kb。
- 同步或 SSE 流式返回均可（见 §8 决策点）。

**不做（二期）**：
- Handoff / Swarm 动态路由、对等网络、辩论。

---

## 2. 编排模式选型

| 候选 | 结论 |
| --- | --- |
| Supervisor（主管） | ✅ **本期采用**：可控、可归因、易观测 |
| Handoff（交接） | 二期：客服路由类场景 |
| Swarm（扁平动态） | 二期：需要高灵活度时 |
| Group chat / 辩论 | 暂不做 |

选型理由：多 Agent 的首要风险是「不可归因 + 成本失控」，中央主管 + 完整 trace 能最小化这两个风险（与 [AWS「评估先行」](https://aws.amazon.com/cn/blogs/china/part-1-enterprise-intelligent-why-evaluation/) 一致）。

---

## 3. 数据模型（控制面新增，3 张表）

> 落地在 `agent-knowledge-base` 后端，走现有 `init_db.py` 的 `auto_migrate` 自动建表。

### 3.1 `agent_orchestration`（编排定义）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | BIGINT PK | |
| name | String(128) | 编排名称 |
| description | String(512) | 描述 |
| supervisor_agent_id | BIGINT FK→agent.id | 主管 Agent |
| mode | String(16) | `supervisor`（预留 `handoff`） |
| budget_points | Integer | 单次运行预算上限（积分，0=不限） |
| human_review | TINYINT | 是否开启人机审批节点 |
| enabled | TINYINT | 是否启用 |
| created_at / updated_at | DateTime | |

### 3.2 `orchestration_member`（成员关系）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | BIGINT PK | |
| orchestration_id | BIGINT FK | 所属编排 |
| agent_id | BIGINT FK→agent.id | 成员 Agent |
| role | String(16) | `worker` / `reviewer` |
| order_seq | Integer | 路由优先级（数字小者优先） |
| enabled | TINYINT | |

### 3.3 `orchestration_run`（运行记录，可观测核心）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| id | BIGINT PK | |
| orchestration_id | BIGINT FK | 所属编排 |
| conversation_id | BIGINT | 关联会话（AI-Platform 侧） |
| trace_id | String(64) | 全链路追踪 ID |
| input | Text | 用户输入 |
| output | Text | 最终答案 |
| plan | JSON | 主管的拆解结果 |
| status | String(16) | `running` / `success` / `failed` / `interrupted` |
| latency_ms | Integer | 总耗时 |
| total_points | Integer | 本次消耗积分 |
| error_msg | String(512) | 失败原因 |
| created_at | DateTime | |

> 建议再加一张 `orchestration_step`（每步 trace：step_no / agent_id / role / input / output / tokens / latency / points），否则「归因」落不了地。MVP 可先用 `plan` JSON 存主管拆解 + 每个 worker 的输出，避免过多表。

---

## 4. 运行面设计（AI-Platform LangGraph）

### 4.1 State 定义

```python
from typing import Annotated, TypedDict
from langgraph.graph.message import add_messages

class OrchestrationState(TypedDict):
    messages: Annotated[list, add_messages]   # 全局消息流
    user_request: str                          # 原始需求
    plan: list[dict]                           # 主管拆解: [{step, agent_id, instruction}]
    step_index: int                            # 当前步骤
    worker_outputs: dict[int, str]             # {step -> 输出}
    final_answer: str                          # 汇总结果
    next: str                                  # 路由: supervisor/worker/aggregator/human/end
    human_approval: bool | None                # 人机审批结果
```

### 4.2 图结构（Supervisor）

```
START
  → supervisor   （读 user_request → 拆解成 plan，写入 plan/step_index）
  → route        （有剩余步骤 → worker；无 → aggregator）
  → worker       （按 plan[step_index] 加载 agent，执行，写 worker_outputs，step_index+1）
  → route        （循环）
  → aggregator   （主管汇总 worker_outputs → final_answer）
  → human_review?（若 human_review=1：interrupt 等待人工确认）
  → END
```

### 4.3 关键代码草图（LangGraph）

```python
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import MemorySaver

def supervisor_node(state):
    # 主管：读 user_request + worker 能力清单（agent 名/描述），输出 plan
    plan = llm_plan(agent=supervisor, user=state["user_request"], members=member_catalog)
    return {"plan": plan, "step_index": 0, "next": "route"}

def route(state):
    return "worker" if state["step_index"] < len(state["plan"]) else "aggregator"

def worker_node(state):
    step = state["plan"][state["step_index"]]
    agent = load_agent(step["agent_id"])          # 从控制面取 system_prompt/model/温度
    tools = bind_tools(agent.tool_ids)            # 绑定 tool/skill/mcp/kb
    out = run_agent(agent, step["instruction"], tools, state["messages"])
    outputs = dict(state["worker_outputs"]); outputs[state["step_index"]] = out
    return {"worker_outputs": outputs, "step_index": state["step_index"] + 1, "messages": [out]}

def aggregator_node(state):
    final = llm_summarize(supervisor, state["worker_outputs"], state["user_request"])
    return {"final_answer": final, "next": "human" if human_review else "end"}

g = StateGraph(OrchestrationState)
g.add_node("supervisor", supervisor_node)
g.add_node("worker", worker_node)
g.add_node("aggregator", aggregator_node)
g.add_conditional_edges("supervisor", lambda s: s["next"])  # → route
g.add_conditional_edges("worker", lambda s: "route")
g.add_conditional_edges("aggregator", lambda s: s["next"])  # → human / end
g.add_edge("route", "worker")  # 用条件函数 route 分流（此处简化）
g.set_entry_point("supervisor")
app = g.compile(checkpointer=MemorySaver())
```

> 人机审批：`human_review` 用 `interrupt()` 挂起，等前端确认后 `Command(resume=...)` 继续（LangGraph 原生支持 checkpoint + interrupt）。

### 4.4 能力复用（不重复造轮子）

| 能力 | 复用方式 |
| --- | --- |
| 工具调用 | worker 绑定 `tool_ids` → 走控制面 `POST /tools/{code}/call` |
| 知识检索 | worker 绑定 `kb_ids` → 走 `GET /retrieve` |
| 技能/MCP | 走控制面 skill/mcp runtime |
| 模型 | worker 用 `agent.model`，模型路由走 `llm_provider` |
| 额度 | 每个 worker 调用后按 `user_quota` 扣积分；超预算 → 提前终止 |

---

## 5. API 设计

### 5.1 控制面（agent-knowledge-base）

```
GET    /orchestrations              # 编排列表
POST   /orchestrations              # 创建编排
PATCH  /orchestrations/{id}         # 更新编排/成员
DELETE /orchestrations/{id}
GET    /orchestrations/{id}         # 详情（含成员）
GET    /orchestrations/{id}/runs    # 运行记录
GET    /orchestrations/runs/{id}    # 单次运行 trace（含 plan + 每步输出）
```

### 5.2 运行面（AI-Platform）

```
POST /conversations                 # 现有，扩展 body: { mode: "orchestration", orchestration_id, message }
     → 返回 conversation_id + SSE 流（每个 worker 完成推一条事件）
GET  /conversations/{id}/events     # 拉取运行事件（可选）
```

SSE 事件建议：`plan`（主管拆解）、`step_start`、`step_done`、`final`、`error`、`approval_request`。

---

## 6. 前端改动

| 端 | 改动 |
| --- | --- |
| 管理后台 | 新增「编排管理」页：编排列表 + 成员配置（选主管、加 worker、设顺序/预算/人审） |
| AI-Platform 对话页 | `mode` 下拉增加「多 Agent 编排」；选择后出现编排下拉；流式展示「主管规划 → 各 worker 执行 → 汇总」步骤 |

---

## 7. 可观测与评估

1. **每次运行**：落 `orchestration_run` + 每步 `orchestration_step`，含 agent_id / tokens / 耗时 / 积分。
2. **评估复用**：在控制面「评估与优化」新增多 Agent 用例：
   - 主管路由准确率（是否把子任务分给正确成员）
   - 成员正确率、最终答案忠实度
   - 平均耗时 / 平均积分（成本）
3. **trace_id 贯穿**：AI-Platform 与控制面共享 `trace_id`，出错可两端联查。

---

## 8. 关键决策点（需你拍板）

1. **编排定义放哪**：放控制面 `agent_orchestration`（推荐，与 agent/tool 同库同治理）。
2. **主管是谁**：复用 `agent` 表（supervisor_agent_id 指向一个普通 agent），还是编排里内嵌独立 prompt？——**推荐复用 agent 表**。
3. **同步 vs 流式**：MVP 用 SSE 流式（体验好），或先同步（简单）。
4. **人机审批**：MVP 是否要 `interrupt` 审批节点？——建议**先不要**，二期再加。
5. **预算策略**：按「积分上限」还是「步数上限」？——**推荐积分上限**（复用现有 user_quota）。

---

## 9. 分阶段落地计划

| 阶段 | 内容 | 验收 |
| --- | --- | --- |
| **Phase 1（MVP）** | 控制面 3 张表 + 编排 CRUD；运行面 Supervisor 图（主管 + 2 worker：检索 Agent + 工具 Agent）；落 run 记录 | 一个「查资料→整理→调用工具」的多 Agent 会话跑通 |
| **Phase 2** | 完整 trace（每步）+ 预算/扣费 + 人机审批 interrupt | 能下钻每一步、超预算提前终止 |
| **Phase 3** | Handoff/Swarm 动态路由 + 多 Agent 评估基线自动化 | 客服路由 / 动态协作跑通，评估可回归 |

---

## 10. 风险与取舍

| 风险 | 缓解 |
| --- | --- |
| 成本放大（多轮多模型） | 预算上限 + 每步扣费 + 步数上限 |
| 延迟增加 | 无依赖 worker 可并行（二期）；先串行保正确 |
| 不可归因 | 每步 trace + 评估基线 |
| 上下文膨胀 | 主管只下发「子任务指令」，不回灌全部中间结果；worker 只拿必要上下文 |
| 幻觉在中间步骤放大 | 关键步骤 + 人机审批；评估覆盖中间产物 |

## 11. 后续任务记录（TODO / Roadmap）

> 状态：MVP 已实现并验证（控制面定义 → 运行面主管编排 → 流式 + 人机审批 → 运行记录落库）。以下为待办。

| # | 任务 | 说明 | 优先级 |
| --- | --- | --- | --- |
| 1 | 运行记录可视化 | ✅ 已完成：编排页「运行历史 + 每步 trace」视图（`GET /orchestrations/runs/{id}`） | 高 |
| 2 | approve 后更新 run 状态 | 审批通过把 run 从 `interrupted` → `success`（需加 `PATCH /orchestrations/runs/{id}`） | 中 |
| 3 | 按步精确扣费 + 预算强制 | ✅ 已完成：每步 `consume`，超 `budget_points` 提前终止（`budget_exceeded`） | 高 |
| 4 | 成员按 tool_ids 过滤工具 | ✅ 已完成：harness `build_builtin_tools(tool_ids)` + `run_with_usage(..., tool_ids)`，`_run_member` 传 `agent.tool_ids` | 中 |
| 5 | 并行执行无依赖 worker | ✅ 已完成（无依赖并行，`asyncio.gather`）；有依赖 DAG 仍待做 | 中 |
| 6 | 人机审批草稿持久化 | `_PENDING` 进程内字典 → Redis/DB（重启不丢、多实例） | 中 |
| 7 | 多 Agent 评估基线 | 复用评估模块，新增「主管路由准确率 / 成员正确率 / 成本 / 延迟」用例 | 中 |
| 8 | 成员失败降级 | ✅ 已完成：重试 2 次 → 主管补位（`MEMBER_MAX_RETRIES=2`，step 带 `failed` 标志） | 中 |
| 9 | 上下文压缩 | 多轮历史过长时摘要压缩，避免 token 膨胀 | 低 |
| 10 | Handoff / Swarm 动态路由 | Phase 3：客服路由、动态协作 | 低 |

## 12. 生产化优化清单（联网调研补充）

> 来源：[Blaxel 多 Agent 基础设施七层](https://blaxel.ai/blog/multi-agent-ai-infrastructure)、[MAST 失败模式分类](https://arxiv.org/abs/2503.13657)、[Anthropic 多 Agent 研究系统](https://www.anthropic.com/research/multi-agent-research-system)。

### 12.1 从单 Agent 扩展到多 Agent，基础设施要补的七层

| 层 | 作用 | 本项目现状 |
| --- | --- | --- |
| 编排 | 分解/路由/排序 | ✅ supervisor 已实现 |
| 执行环境隔离 | 每个 worker 独立沙箱，防错误扩散 | ❌ 未做（成员都在进程内跑） |
| 共享状态/记忆 | 单写者、交接带类型化 schema | ⚠️ 只有 messages，无文件/记忆 |
| 消息/交接协议 | typed schema（任务/输入/期望输出/状态） | ⚠️ 计划是 JSON，但无 schema 校验 |
| 身份/密钥/权限 | per-agent 凭据 + egress 白名单 + 审批门 | ⚠️ 只有审批门，凭据未隔离 |
| 可观测/追踪 | OpenTelemetry `invoke_agent`/`execute_tool` span，可回放 | ⚠️ 有 run/step 表，无 OTEL |
| 成本控制/限流 | 每 Agent turn cap + token budget | ❌ 仅入口额度 check |

### 12.2 常见失败模式（MAST 14 种，重点 6 种）

| 失败模式 | 后果 | 缓解 |
| --- | --- | --- |
| 错误级联 | 上游小错成为下游输入，逐级放大 | 每步交接验证 + 全链路 trace |
| 交接丢上下文 | 下一个 Agent 看不到历史 | typed handoff schema（带输入/期望输出） |
| 无限循环 | 重试/工具迭代无界 | turn cap + `recursion_limit` + token budget |
| 并行写冲突 | 多写者 last-write-wins | 单写者规则（每份产物一个写入者） |
| 权限过大（confused deputy） | 被劫持 worker 用自身凭据越权 | per-agent 凭据 + egress 白名单 + 审批门 |
| 提前终止 | Agent 未达标就结束 | 加「目标完整性/验证」节点（mission keeper） |

### 12.3 成本事实

- 多 Agent 系统 ≈ **15 倍 token**（相对单轮聊天，Anthropic 实测）。
- 无限重试/工具迭代/多 Agent 群聊占了 agentic loop 问题 **69.1%**；API 成本耗尽占 95.6%。
- **结论**：不要依赖框架默认值，每个 Agent 显式设 turn cap + token budget。

### 12.4 落地优先级建议（结合本项目）

1. **先补成本控制**（#3 预算强制 + turn cap）——多 Agent 成本是单 Agent 的 15 倍，最容易失控。
2. **再补失败降级 + 验证节点**（#8 + mission keeper）——防错误级联与提前终止。
3. **然后并行 + 上下文压缩**（#5/#9）——降延迟、控 token。
4. **长期：隔离 + 凭据**（七层里执行/身份两层）——有生成代码或高权限工具时再上。

## 13. 通信与状态管理（实际实现说明）

> 实际落地与 §4 的 LangGraph `StateGraph` 草图不同：运行面用手工编排（`run_supervisor` 异步生成器），没有用 LangGraph 的共享 State 对象。本节说明真实实现。

### 13.1 主 Agent 与子 Agent 如何通信

**结论：通过编排器中转的「文本消息传递」，不是 Agent 之间直接对话。** 单向两轮：

```
用户需求
  │
  ▼
① 主管(LLM) ──输出 JSON 计划──▶ 编排器
     [{"agent_id":5,"instruction":"检索退款政策"},
      {"agent_id":6,"instruction":"写客服话术"}]
  │
  ▼
② 编排器 ──把 instruction 文本发给对应成员──▶ 子 Agent
     （成员拿到 [system_prompt, instruction]，自己跑 LangGraph）
  │
  ▼
③ 子 Agent ──返回 output 文本──▶ 编排器
  │
  ▼
④ 主管(LLM) ──汇总所有 output──▶ 最终答案
```

| 环节 | 代码位置 | 通信内容 |
| --- | --- | --- |
| 主管拆解 | `services/orchestration.py::_plan`（`_PLAN_PROMPT`） | 主管收到「成员清单(id/名称/简介) + 用户需求」，输出 JSON 计划（每步 `{agent_id, instruction}`） |
| 下发任务 | `services/orchestration.py::_run_member` | 编排器把 `instruction` 拼成 `[SystemMessage(成员人设), HumanMessage(指令)]` 传给成员 |
| 成员返回 | `_run_member` 返回值 | 成员输出一段文本 |
| 主管汇总 | `services/orchestration.py::_aggregate`（`_AGG_PROMPT`） | 主管收到「用户需求 + 各成员结果」，输出最终答案 |

要点：
- **子 Agent 之间不直接通信**，都只跟编排器/主管打交道（中央编排「agents as tools」模式）。
- **通信契约是隐式纯文本**：计划 `instruction` 是纯文本，结果也是纯文本，无类型化 schema（对应 §12.2「交接丢上下文」）。
- **成员上下文隔离**：每个成员只拿自己的 `[system_prompt, instruction]`，看不到其它成员输出，避免上下文膨胀与错误级联。

### 13.2 状态如何管理

**结论：状态 = 编排器函数里的进程内局部变量，每个 Agent 本身无状态（一次无状态 LLM 调用）。**

| 类别 | 位置 | 内容 |
| --- | --- | --- |
| 运行时状态 | `run_supervisor` 局部变量 | `plan`（计划步骤列表）、`results`（成员结果）、`total_points`（累计积分）、`budget`（预算上限） |
| 会话历史 | `conversation` / `message` | 用户/助手消息（跨轮次） |
| 运行 trace | `orchestration_run` | plan / input / output / status / latency_ms / total_points / trace_id |
| 每步 trace | `orchestration_step` | 每步 agent / instruction / output / tokens / points / latency_ms |
| 审批草稿 | `_PENDING`（进程内字典） | 待人工审批草稿（未持久化，TODO #6） |

要点：
- **无 LangGraph 共享 State 对象**：§4.1 的 `OrchestrationState` 是设计草图，实际改用手工编排（`async for` 生成器 + `asyncio.gather`），更简单直接。
- **每个 Agent 调用无状态**：输入（`system_prompt + instruction`）→ 输出（文本），不保存任何东西。
- **成员上下文隔离**：好处是上下文不随成员数膨胀、单个成员出错不污染其它成员；代价是「成员依赖上游结果」需要改造（带依赖标记的分组并行 + 共享上下文；#5 已做无依赖并行，有依赖仍待做）。

### 13.3 演进方向（更强通信/状态）

| 方向 | 说明 |
| --- | --- |
| 类型化交接 | plan/result 从纯文本 → typed schema（任务/输入/期望输出/状态），可校验（对应 §12.2「交接丢上下文」） |
| Agent 间直接通信 | A2A 协议（Agent Cards + 消息）或共享 blackboard（多写者单读者） |
| LangGraph 共享 State | 用真正的 `StateGraph` 持 messages/plan/worker_outputs，支持 checkpoint 恢复 |
| 依赖型并行 | plan 加依赖字段，DAG 拓扑排序分批并行（当前 #5 只做了无依赖并行） |

---

*参考：[LLM 多 Agent 编排综述 (Future Internet 2026)](https://scholar.google.com/scholar_lookup?title=LLM-Based+Multi-Agent+Orchestration:+A+Survey+of+Frameworks,+Communication+Protocols,+and+Emerging+Patterns&author=Zhu,+Y.&publication_year=2026&journal=Future+Internet&volume=18&pages=326&doi=10.3390/fi18060326)、[Atlan 多 Agent 协作模式](https://atlan.com/know/multi-agent-coordination-patterns/)、[Arize 框架对比](https://arize.com/ai-agents/agent-frameworks/)、[OpenAI 编排与交接](https://developers.openai.com/api/docs/guides/agents/orchestration)、[AWS 评估先行](https://aws.amazon.com/cn/blogs/china/part-1-enterprise-intelligent-why-evaluation/)、[Blaxel 多 Agent 基础设施七层](https://blaxel.ai/blog/multi-agent-ai-infrastructure)、[MAST 失败模式](https://arxiv.org/abs/2503.13657)、[Anthropic 多 Agent 研究](https://www.anthropic.com/research/multi-agent-research-system)。*
