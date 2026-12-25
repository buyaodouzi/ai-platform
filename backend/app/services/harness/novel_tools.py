"""services/harness/novel_tools.py —— 专业写小说 HTTP 工具（主编 Agent 专用）。

把管理后台的 /novels 台账 API 包装成 LangChain StructuredTool，供「专业写小说」
主编 Agent 调用。工具名与主编 system_prompt 一一对应：
novel_status / novel_create / novel_memory / novel_run_stage / novel_advance /
novel_reject / novel_chapters / novel_clues / novel_storyline。

协议（写进工具描述，靠 LLM 遵守）：
1. 每个环节先用 novel_run_stage 产出，把产出原文呈现给用户；
2. 用户确认后 novel_advance 推进到下一环节（人在环，纪律⑪）；
3. 用户不满意时 novel_reject 打回，状态机按原因自动路由重做环节。
"""
from __future__ import annotations

import asyncio
import json

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.services import novel_client


def _sync(coro):
    """在工具（同步函数）内跑异步客户端调用。"""
    return asyncio.run(coro)


def _dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


class _CreateArgs(BaseModel):
    name: str = Field(description="书名")
    theme: str = Field(default="", description="主题/核心冲突，一句话")
    genre: str = Field(default="", description="题材（如 玄幻/科幻/悬疑/言情），可留空")


class _ProjectArgs(BaseModel):
    project_id: int = Field(description="小说项目 ID（来自 novel_status 返回）")


class _MemoryArgs(BaseModel):
    project_id: int = Field(description="小说项目 ID")
    keys: str = Field(default="", description="逗号分隔的事实键过滤，缺省返回全部")


class _StageArgs(BaseModel):
    project_id: int = Field(description="小说项目 ID")
    stage: str = Field(description="环节名：构思/深化构思/人物种子/全书规划/章节框架/初稿/审查/定稿")
    instruction: str = Field(default="", description="用户对本次产出的附加要求，可留空")


class _RejectArgs(BaseModel):
    project_id: int = Field(description="小说项目 ID")
    reason: str = Field(description="打回原因，状态机据此路由到目标环节重做")


def _build_novel_tools(username: str) -> list[StructuredTool]:
    """为指定平台用户构建小说工具集（username 闭包进每个工具）。"""

    def novel_status() -> str:
        """查看我的小说项目列表与状态（当前环节/当前章/章数），每个项目带 project_id。开新书前先查重名。"""
        projects = _sync(novel_client.list_projects(username))
        return _dump(projects)

    def novel_create(name: str, theme: str = "", genre: str = "") -> str:
        """开一本新小说并自动完成「构思」环节。返回项目（含 project_id、当前环节）。用户在会话中先要求创建再用。"""
        project = _sync(
            novel_client.create_project(username, name, genre=genre, theme=theme)
        )
        return _dump(project) if project else '{"ok": false, "error": "创建失败（管理后台不可用）"}'

    def novel_memory(project_id: int, keys: str = "") -> str:
        """读取指定项目的事实台账（角色/世界事实/伏笔状态/信念）。写作与修订前必须调用，保证设定一致。"""
        facts = _sync(novel_client.get_memory(username, project_id, keys=keys or None))
        return _dump(facts)

    def novel_run_stage(project_id: int, stage: str, instruction: str = "") -> str:
        """执行指定环节（构思/深化构思/人物种子/全书规划/章节框架/审查/定稿返回 JSON；初稿返回流式聚合的正文）。
        产出必须原样呈现给用户，等用户确认。"""
        if stage == "初稿":
            parts: list[str] = []
            error: str | None = None

            async def _consume():
                nonlocal error
                async for ev in novel_client.run_draft_stream(username, project_id, instruction):
                    t = ev.get("type")
                    if t == "delta":
                        parts.append(ev.get("content") or "")
                    elif t == "error":
                        error = ev.get("content") or "初稿流失败"

            _sync(_consume())
            if error:
                return json.dumps({"ok": False, "error": error, "content": "".join(parts)}, ensure_ascii=False)
            return json.dumps({"ok": True, "stage": "初稿", "content": "".join(parts)}, ensure_ascii=False)
        result = _sync(novel_client.run_stage(username, project_id, stage, instruction))
        return _dump(result) if result else '{"ok": false, "error": "执行失败（管理后台不可用）"}'

    def novel_advance(project_id: int, force: bool = False) -> str:
        """用户确认当前环节产出后调用：推进状态机到下一环节（缺必需产出会拒绝推进并说明原因）。
        仅当用户明确说「通过/接受/定稿」但审查结论是返修时，传 force=True 强制执行用户裁决（人在环）。"""
        result = _sync(novel_client.advance(username, project_id, force=force))
        return _dump(result) if result else '{"ok": false, "error": "推进失败（管理后台不可用）"}'

    def novel_reject(project_id: int, reason: str) -> str:
        """用户对当前产出不满意时调用：按原因回退到对应环节重做（如 改设定→全书规划、改人物→人物种子）。"""
        result = _sync(novel_client.reject(username, project_id, reason))
        return _dump(result) if result else '{"ok": false, "error": "打回失败（管理后台不可用）"}'

    def novel_chapters(project_id: int) -> str:
        """列出指定项目的章节（章号/标题/字数/状态），用于向用户汇报进度。"""
        chapters = _sync(novel_client.list_chapters(username, project_id))
        return _dump(chapters)

    def novel_clues(project_id: int) -> str:
        """查询开放线索与角色信念矛盾（M2 三视图）：未回收伏笔（防伏笔断线）+ 私有信念矛盾组（防信息差剧情穿帮）。续写与规划章节前建议调用。"""
        clues = _sync(novel_client.get_clues(username, project_id))
        beliefs = _sync(novel_client.get_beliefs(username, project_id))
        return _dump(
            {
                "open_foreshadows": (clues or {}).get("open", []),
                "recycled_foreshadows": (clues or {}).get("recycled", []),
                "belief_topics": (beliefs or {}).get("topics", []),
            }
        )

    def novel_storyline(project_id: int) -> str:
        """查看全书情节流与聚合结论（M3）：逐章字数/情感值/审查结论/伏笔埋收 + 卷摘要/闭包警告/返修记录。向用户汇报全书进度、检查长篇一致性时调用。"""
        storyline = _sync(novel_client.get_storyline(username, project_id))
        aggregates = _sync(novel_client.get_aggregates(username, project_id))
        return _dump(
            {
                "chapters": (storyline or {}).get("chapters", []),
                "finished": (storyline or {}).get("finished", 0),
                "aggregate_nodes": (aggregates or {}).get("nodes", []),
            }
        )

    return [
        StructuredTool.from_function(novel_status, name="novel_status", description=novel_status.__doc__ or ""),
        StructuredTool.from_function(novel_create, name="novel_create", description=novel_create.__doc__ or "", args_schema=_CreateArgs),
        StructuredTool.from_function(novel_memory, name="novel_memory", description=novel_memory.__doc__ or "", args_schema=_MemoryArgs),
        StructuredTool.from_function(novel_run_stage, name="novel_run_stage", description=novel_run_stage.__doc__ or "", args_schema=_StageArgs),
        StructuredTool.from_function(novel_advance, name="novel_advance", description=novel_advance.__doc__ or "", args_schema=_ProjectArgs),
        StructuredTool.from_function(novel_reject, name="novel_reject", description=novel_reject.__doc__ or "", args_schema=_RejectArgs),
        StructuredTool.from_function(novel_chapters, name="novel_chapters", description=novel_chapters.__doc__ or "", args_schema=_ProjectArgs),
        StructuredTool.from_function(novel_clues, name="novel_clues", description=novel_clues.__doc__ or "", args_schema=_ProjectArgs),
        StructuredTool.from_function(novel_storyline, name="novel_storyline", description=novel_storyline.__doc__ or "", args_schema=_ProjectArgs),
    ]
