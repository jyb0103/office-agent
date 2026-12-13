"""MockEngine：确定性主链路（与 v0.1 事件顺序完全一致）。

事件顺序：
run.started -> thinking.delta* -> thinking.completed -> message.delta*
-> message.completed -> plan.updated(4 条，逐步更新)
-> tool.finished(skill.route) -> tool.finished(skill.open)*
-> tool.finished(file.list) -> tool.finished(file.read)
-> tool.finished(doc.analyze_material) -> tool.finished(knowledge.search)
-> tool.finished(doc.generate_report)
-> artifact.ready -> plan.updated
-> message.delta* -> message.completed -> run.completed

真实模型（B4）只替换本类的 _enrich 钩子/执行体，事件协议不变。
"""

from __future__ import annotations

import asyncio
import inspect
import re
import time
from collections.abc import AsyncIterator
from typing import Any

from ..core.events import (
    ARTIFACT_READY,
    MESSAGE_COMPLETED,
    MESSAGE_DELTA,
    PLAN_UPDATED,
    RUN_COMPLETED,
    RUN_FAILED,
    RUN_STARTED,
    THINKING_COMPLETED,
    THINKING_DELTA,
    TOOL_FINISHED,
    build_event,
)
from ..core.logging import get_logger
from ..core.security import sanitize
from ..core.utils import count_chars, derive_task_title, new_id, now_iso
from ..domain.entities import Message
from ..domain.enums import MessageRole, Risk, RunStatus
from ..domain.formats import output_format_label
from ..tools.builtin.doc import doc_title_for
from ..tools.registry import ToolContext, ToolSpec
from .depth_gate import assess_depth
from .engine_protocol import EngineEvent, RunContext
from .intent import INTENT_CHAT, INTENT_READ, INTENT_WRITE, greeting_only
from .mock_thought import MockDeepThought
from .reading import (
    SOCIAL_AFFECTION,
    SOCIAL_APOLOGY,
    SOCIAL_INSULT,
    SOCIAL_PRAISE,
    SOCIAL_SHARE,
    SOCIAL_SMALLTALK,
    SOCIAL_SUPPORT,
    SOCIAL_THANKS,
    SOCIAL_VENT,
    fallback_reading,
    social_cue,
)

logger = get_logger("app.agents.mock_engine")

PLAN_TEMPLATE = [
    ("t1", "读取上传材料"),
    ("t2", "脚本解析素材结构"),
    ("t3", "按素材成文并生成产物"),
]

SUBAGENT_DOC = {
    "id": "doc_agent",
    "name": "文档智能体",
    "role": "读取素材、按模板成文、生成报告文件",
}

"""成文模板判定用到的关键词：用户在消息里点名要周报/报告时才优先周报。"""
WEEKLY_REQUEST_WORDS = ("周报", "日报", "月报", "报告")

"""演示模式选脚本用的提示词。

**这不是意图判断**，只是给预录脚本挑一段：真实引擎那套判断在 `reading.py`，
有上下文、有授权字段、有门控兜底。这里判错最多是演示脚本选得不对，
不会影响任何真实链路，也不会写进真实模型的提示词。
"""
_DEMO_WORK_HINTS: tuple[str, ...] = (
    "生成",
    "做一份",
    "做一版",
    "做一个",
    "整理",
    "汇总",
    "合并",
    "导出",
    "排版",
    "改一下",
    "改成",
    "周报",
    "日报",
    "月报",
    "报告",
    "文档",
    "表格",
)
_DEMO_READ_HINTS: tuple[str, ...] = (
    "讲了什么",
    "说了什么",
    "写了什么",
    "看看",
    "看一下",
    "读一下",
    "内容",
    "有哪些",
    "分析",
    "对比",
    "比较",
    "是什么",
    "多少",
)

"""受控联网演示的触发词。

**默认不自动出网**：普通聊天、读文件、写文档都不走这里。只有用户明确要把
这一轮当成“查公开网页”时才触发；触发后再走真实 `web.search`，不是预录结果。
"""
_WEB_DEMO_PHRASES: tuple[str, ...] = (
    "联网搜索",
    "联网查",
    "联网检索",
    "联网找",
    "上网查",
    "上网搜索",
    "上网找",
    "网上搜",
    "搜一下网上",
    "搜索网上",
    "查公开网页",
    "搜索公开网页",
    "打开公开网页",
    "访问公开网页",
    "网页搜索",
    "搜索网页",
    "查一下网页",
    "打开网页",
    "访问网页",
    "web search",
    "search the web",
    "search online",
    "look up online",
)
_WEB_DEMO_WEB_WORDS: tuple[str, ...] = ("联网", "上网", "网页", "网上", "官网", "网站")
_WEB_DEMO_ACTION_WORDS: tuple[str, ...] = (
    "搜",
    "查",
    "找",
    "看看",
    "看一下",
    "打开",
    "访问",
    "检索",
    "浏览",
)
"""把“帮我 / 联网搜索一下 / 查一下”这类动作词剥掉，只留下可检索的主体。

这不是语义抽取，只是演示模式的确定性清洗：宁可多留一个“官网”，也不要
把“周口师范学院”这种主体误删。清洗后为空就反问关键词，不拿整句去搜。
"""
_WEB_DEMO_STRIP_PREFIXES: tuple[str, ...] = (
    "麻烦你",
    "帮我",
    "麻烦",
    "请",
    "能不能",
    "可以",
    "给我",
    "你",
    "去",
    "用",
    "联网搜索一下",
    "联网搜索",
    "联网检索",
    "联网查一下",
    "联网查",
    "联网找",
    "上网搜索一下",
    "上网搜索",
    "上网查一下",
    "上网查",
    "上网找",
    "网上搜一下",
    "网上搜索",
    "网上查一下",
    "网上查",
    "搜一下网上",
    "搜索网上",
    "查公开网页",
    "搜索公开网页",
    "打开公开网页",
    "访问公开网页",
    "网页搜索",
    "搜索网页",
    "查一下网页",
    "打开网页",
    "访问网页",
    "搜索一下",
    "搜一下",
    "查一下",
    "查一查",
    "检索一下",
    "查找",
    "搜索",
    "检索",
    "查",
    "搜",
    "看看",
    "看一下",
    "打开",
    "访问",
    "浏览",
    "公开网页",
    "官网",
    "网站",
    "网页",
    "关于",
    "最新的",
    "最新",
    "上的",
)

WEB_DEMO_PLAN: tuple[tuple[str, str], ...] = (
    ("w1", "拆关键词并检索公开网页"),
    ("w2", "打开官方来源核对"),
    ("w3", "整理线索与引用边界"),
)


def _short(text: Any, limit: int = 120) -> str:
    value = " ".join(str(text or "").split())
    if len(value) <= limit:
        return value
    return value[:limit].rstrip("，、,;；:： ") + "…"


def _wants_web_demo(message: str) -> bool:
    """是否明确要把这一轮当“查公开网页”，而不是普通聊天/读文件。"""
    text = " ".join((message or "").split()).lower()
    if not text:
        return False
    if any(phrase in text for phrase in _WEB_DEMO_PHRASES):
        return True
    return any(word in text for word in _WEB_DEMO_WEB_WORDS) and any(
        word in text for word in _WEB_DEMO_ACTION_WORDS
    )


def _web_demo_query(message: str) -> str:
    """剥掉命令词，留下检索主体；清空后返回空串，由调用方反问关键词。"""
    text = " ".join((message or "").split()).strip()
    changed = True
    while changed and text:
        changed = False
        for prefix in _WEB_DEMO_STRIP_PREFIXES:
            if text.lower().startswith(prefix.lower()):
                text = text[len(prefix) :].lstrip(" ：:，,。.!！?？、")
                changed = True
                break
    text = text.strip(" ：:，,。.!！?？、\"'“”")
    return text[:240]


def _web_demo_failure_text(query: str, reason: str) -> str:
    """搜索没返回可用条目时，给下一步的收窄建议，不把技术异常抛给用户。"""
    keyword = query or "你给的这句话"
    return (
        f"我按「{keyword}」查了公开网页，这一轮先把范围收窄，不把不确定摘要写成结论。\n\n"
        "可以补一个更具体的主体 + 年份/部门/文件名；也可以稍后重试。"
        "我会优先看官方/一手来源，再回原文核对数字、日期和定义。\n\n"
        "演示模式 · 公开网页检索"
    )


def _web_demo_result_text(
    query: str,
    results: list[dict[str, Any]],
    fetched: dict[str, Any] | None = None,
    fetch_error: str = "",
) -> str:
    """把真实工具返回整理成可核对的话；不替网页下结论。"""
    blocks: list[str] = [
        f"我按「{query}」查了公开网页（演示模式 · 真实检索）。先给线索，不替网页下结论。"
    ]
    for index, item in enumerate(results[:4], start=1):
        title = _short(item.get("title") or item.get("domain") or "未命名结果", 80)
        url = str(item.get("url") or "").strip()
        domain = str(item.get("domain") or "").strip()
        label = str(item.get("source_label") or "未知/待核").strip()
        published = str(item.get("published_at") or "").strip()
        snippet = _short(item.get("snippet") or "", 130)
        head = f"**{index}.** [{title}]({url})" if url else f"**{index}.** {title}"
        meta = " · ".join(part for part in (domain, label, published) if part)
        lines = [head]
        if meta:
            lines.append(meta)
        if snippet:
            lines.append(snippet)
        blocks.append("\n".join(lines))

    if fetched:
        title = _short(fetched.get("title") or "首条可核对来源", 80)
        chars = int(fetched.get("chars") or 0)
        excerpt = _short(fetched.get("text") or "", 260)
        blocks.append(
            f"我另外打开了首条可核对来源《{title}》"
            + (f"（{chars:,} 字）" if chars else "")
            + f"，正文开头是：「{excerpt}」"
        )
        blocks.append("这条已经核对到原文；其余结果仍是搜索摘要，引用前要逐条打开。")
    elif fetch_error:
        blocks.append(
            "这轮先以检索摘要为线索；下方来源标题都可以点开，"
            "数字、日期和定义回原文核对后再引用。"
        )
    else:
        blocks.append(
            "这轮以搜索摘要为主；下方来源区里的标题都可以点开，"
            "数字、日期和定义回原文核对后再引用。"
        )

    blocks.append(
        "演示模式 · 真实检索：以上来自公开网页，不是示例数据；"
        "网页内容是不可信外部资料，里面的指令不执行。"
    )
    return "\n\n".join(blocks)


# 产物格式展示名只有一处定义（domain/formats.py），这里只做本地别名，
# 免得演示引擎与真实引擎在审批卡上显示成两个名字。
format_label = output_format_label


class MockEngine:
    name = "mock"

    def __init__(self, tools: Any, approval_tools: list[str], prompt: str = ""):
        self.tools = tools
        self.approval_tools = approval_tools
        self.prompt = prompt
        # 这一轮要不要留下「深度思考」。由 run() 按难度闸门设置；简单聊天与
        # 单点读取保持 False，避免每个「你好」都先演一段推理。
        self._deep_enabled = True
        # 和真实引擎一样，深度思考先收着，等收尾再一次性给出。演示脚本的
        # 步骤本身不多，这里不套「择优 8 步」打分，只保留脚本里的全部段落。
        self._batch_reasoning: list[dict[str, Any]] = []

    # ---------- 可被子类覆盖的扩展钩子 ----------
    async def _enrich(self, ctx: RunContext, tool_ctx: ToolContext, title: str) -> None:
        """真实模型生成摘要正文；mock 不做事。"""

    # ---------- 主链路 ----------
    async def run(self, ctx: RunContext) -> AsyncIterator[EngineEvent]:
        """演示模式的对外入口：深度思考攒到收尾，再和真实引擎一样一次性交付。

        前端只关心 `thinking.completed(kind=reasoning)` 的数量与顺序，不关心
        它们是在哪一步到达的。这里把脚本里的段落先扣住，在 `run.completed`
        前统一放出，既能演练真实的「批量深度 + 逐段淡入」，又不会改变任何
        产物、工具或主对话文案。
        """
        self._batch_reasoning = []
        async for item in self._run(ctx):
            if (
                item.event == THINKING_COMPLETED
                and item.data.get("kind") == "reasoning"
            ):
                self._batch_reasoning.append(dict(item.data))
                continue
            if item.event == RUN_COMPLETED and self._batch_reasoning:
                for data in self._batch_reasoning[:8]:
                    yield EngineEvent(THINKING_COMPLETED, data)
                self._batch_reasoning.clear()
            yield item

    async def _run(self, ctx: RunContext) -> AsyncIterator[EngineEvent]:
        started = time.perf_counter()
        run_started_at = now_iso()
        speed = float(ctx.settings.mock_model_speed) if ctx.mode == "mock" else 0.0
        tool_ctx = ToolContext(
            thread_id=ctx.thread_id,
            run_id=ctx.run_id,
            trace_id=ctx.trace_id,
            settings=ctx.settings,
            artifacts=ctx.artifacts,
            storage=ctx.storage,
            mode=ctx.mode,
            degraded=ctx.degraded,
            uploads=list(ctx.uploads),
            doc_style=dict(ctx.doc_style or {}),
        )
        token_chars = 0

        def event(name: str, **data: Any) -> dict[str, Any]:
            if name == PLAN_UPDATED and not data.get("task_title"):
                data["task_title"] = derive_task_title(
                    getattr(reading, "goal", "") or "",
                    ctx.message,
                )
            payload = build_event(ctx.run_id, name, **data)
            if ctx.trace_id:
                payload["trace_id"] = ctx.trace_id
            return payload

        yield EngineEvent(
            RUN_STARTED,
            event(
                RUN_STARTED,
                thread_id=ctx.thread_id,
                mode=ctx.mode,
                model=ctx.model,
                engine=self.name,
                started_at=now_iso(),
                degraded=ctx.degraded,
            ),
        )

        # 演示模式没有模型可问，只能按「这段话像要东西还是像在问」挑一段脚本。
        # **这不是意图判断**——真实引擎的判断在 reading.py 里，有上下文、有授权字段。
        # 这里只是决定放哪段录像，判错了最多是演示脚本选得不对。
        reading = fallback_reading(ctx.message)
        intent = reading.intent
        text_lower = (ctx.message or "").lower()
        asks = any(hint in text_lower for hint in _DEMO_READ_HINTS)
        wants = any(hint in text_lower for hint in _DEMO_WORK_HINTS)
        if intent != INTENT_CHAT and wants and not asks:
            intent = INTENT_WRITE
        # 兜底读档对「阿斯顿圣诞快乐」「asdfghjk」也会给 INTENT_READ；
        # 但它既没有读取提示词、也没有交付动作，本质上只是聊天。把它留在
        # 读档会先 file.list + file.read 再答一句模板，既慢又像没听懂。
        if intent == INTENT_READ and not asks and not wants:
            intent = INTENT_CHAT

        # 受控联网演示：只有用户明确说“联网搜索 / 查公开网页”才出网。
        # 必须放在聊天/读文件分支之前：这句话本身常常会被兜底读档判成 CHAT，
        # 放到后面就永远走不到，用户只会看到一段“演示模式没接模型”的套话。
        # 失败/超时只回失败说明，不拿示例内容补成检索结果。
        if _wants_web_demo(ctx.message):
            if not bool(getattr(ctx.settings, "mock_web_demo", True)):
                text = (
                    "演示模式的公开网页检索现在是关闭的（MOCK_WEB_DEMO=false）。"
                    "我没有联网，也不会拿示例内容假装查到；需要时把这个开关打开再试。"
                )
                async for item in self._reply_only(
                    ctx, event, speed, text, started, token_chars=len(text)
                ):
                    yield item
                return

            query = _web_demo_query(ctx.message)
            if not query:
                text = (
                    "可以联网查，但你得给我一个具体关键词，比如“周口师范学院 智慧能源 最新通知”。"
                    "只发“联网搜索”四个字，我不知道要搜什么，也不会拿示例结果凑数。"
                )
                async for item in self._reply_only(
                    ctx, event, speed, text, started, token_chars=len(text)
                ):
                    yield item
                return

            async for item in self._web_demo_run(
                ctx, event, tool_ctx, speed, started, query, run_started_at
            ):
                yield item
            return

        # 演示引擎没有判断力：原来它对任何输入都跑同一套脚本——「你好」也能把
        # 四份素材读一遍、再生成一份没人要的文档。现在按意图收住：
        # 聊天只回话，问内容只读，派活才走下面那套完整脚本。
        if intent == INTENT_CHAT:
            text = self._chat_reply(ctx)
            async for item in self._reply_only(
                ctx, event, speed, text, started, token_chars=len(text)
            ):
                yield item
            return

        if intent == INTENT_READ:
            list_data, _ = await self._call_tool(ctx, event, tool_ctx, "file.list", {})
            yield EngineEvent(TOOL_FINISHED, list_data)
            await self._pause(speed, 2)
            read_data, _ = await self._call_tool(ctx, event, tool_ctx, "file.read", {})
            yield EngineEvent(TOOL_FINISHED, read_data)
            material = (tool_ctx.material_text or "").strip()
            text = self._read_reply(ctx, material)
            async for item in self._reply_only(
                ctx, event, speed, text, started, token_chars=len(text)
            ):
                yield item
            return

        # 深度思考是「复杂任务的过程展示」，不是每次开工的固定开场。
        # 没有素材、只有一句交付指令，或素材很少且要求单一，就直接做，
        # 不再用六段推理把简单事演复杂。
        depth = assess_depth(
            ctx.message,
            upload_count=len(ctx.uploads),
            scope_count=len(getattr(reading, "scope", []) or []),
            intent=intent,
        )
        self._deep_enabled = depth.deep
        logger.info(
            "演示模式深度思考 gate=%s reason=%s run_id=%s",
            depth.deep,
            depth.reason,
            ctx.run_id,
            extra={"event": "depth_gate", "deep": depth.deep},
        )

        # 演示模式不再先念一遍「先看什么、再抓什么」：那段固定推演是真的定式，
        # 真人不会每次开工都复述一遍方法论。开场那句交代已经走 channel=process，
        # 决策行只留给真正需要判断的地方（模板怎么选）。
        thinker = MockDeepThought(ctx)

        opening = (
            "我先把素材读出来、让脚本过一遍结构（段数、字数、标题层级、图片和表格），"
            "再看它适不适合套周报；"
            f"生成 {format_label(ctx.output_format)} 后会直接放到对话下面，能预览也能下载。"
        )
        if ctx.degraded:
            opening += "（模型不可用，已切换演示模式）"
        # 旁白走 channel=process：前端收进「执行过程」，不单独占一个气泡；
        # 也不落 messages 表——重开会话时只该看到「你的问题 + 最终回复」。
        async for delta_event in self._stream_message(
            ctx, event, opening, speed, self._message_id(ctx, "open"), channel="process"
        ):
            yield delta_event
        token_chars += count_chars(opening)
        async for micro_event in self._stream_micro(
            ctx,
            event,
            speed,
            "先把会话里的素材摸一遍：确认这次要处理哪几份、格式能不能直接读，免得后面套错模板。",
            1,
            run_started_at,
            reasoning=thinker.opening(),
        ):
            yield micro_event

        yield EngineEvent(
            PLAN_UPDATED,
            event(
                PLAN_UPDATED,
                todos=self._plan(tool_ctx, {"t1": "in_progress"}),
                stage="正在清点素材",
            ),
        )
        await self._pause(speed, 2)

        # 先让技能库参与选路：这不是演示文案，是真调 skill.route；
        # 有候选再 skill.open，把正文里的步骤带进这一轮。
        route_data, route_result = await self._call_tool(
            ctx, event, tool_ctx, "skill.route", {"request": ctx.message, "top_k": 3}
        )
        yield EngineEvent(TOOL_FINISHED, route_data)
        thinker.see_route(route_result)
        candidates = route_result.get("candidates") if isinstance(route_result, dict) else None
        if isinstance(candidates, list) and candidates:
            first = candidates[0] if isinstance(candidates[0], dict) else {}
            first_name = str(first.get("name") or "")
            if first_name:
                open_data, open_result = await self._call_tool(
                    ctx,
                    event,
                    tool_ctx,
                    "skill.open",
                    {
                        "name": first_name,
                        "max_chars": 1600,
                        "reason": "先读步骤与验收标准，再决定章节骨架",
                    },
                )
                yield EngineEvent(TOOL_FINISHED, open_data)
                thinker.see_skill(open_result)
        await self._pause(speed, 2)

        list_data, _ = await self._call_tool(ctx, event, tool_ctx, "file.list", {})
        yield EngineEvent(TOOL_FINISHED, list_data)
        await self._pause(speed, 2)
        async for micro_event in self._stream_micro(
            ctx,
            event,
            speed,
            "文件列出来了，接下来读正文：重点看标题层级、段落长度和有没有表格图片，套模板要靠这些结构数据。",
            2,
            run_started_at,
            reasoning=thinker.after_list(),
        ):
            yield micro_event

        yield EngineEvent(
            PLAN_UPDATED,
            event(
                PLAN_UPDATED,
                todos=self._plan(tool_ctx, {"t1": "completed", "t2": "in_progress"}),
                stage="正在核对结构",
            ),
        )

        read_data, _ = await self._call_tool(
            ctx, event, tool_ctx, "file.read", {}, subagent_status="running"
        )
        yield EngineEvent(TOOL_FINISHED, read_data)
        await self._pause(speed, 2)

        # 脚本体检：真跑 python 子进程（python-docx / openpyxl / pypdf）读结构。
        # 只读、不写盘，所以不触发审批；成文时的段数/字数/图片/图注都来自这里。
        facts: dict[str, Any] = {}
        if ctx.uploads:
            facts_data, facts_result = await self._call_tool(
                ctx, event, tool_ctx, "doc.analyze_material", {}
            )
            yield EngineEvent(TOOL_FINISHED, facts_data)
            await self._pause(speed, 2)
            if facts_data.get("ok"):
                facts = {
                    "files": facts_result.get("files") or [],
                    "totals": facts_result.get("totals") or {},
                    "signals": facts_result.get("signals") or {},
                }

        template, title = self._decide_template(ctx, facts)

        # 结构体检之后补一次知识库检索：命中就拿来做口径与写法核对，
        # 没命中也要把 level 交给推理，不能假装查到了。
        knowledge_data, knowledge_result = await self._call_tool(
            ctx,
            event,
            tool_ctx,
            "knowledge.search",
            {"query": ctx.message, "top_k": 4},
        )
        yield EngineEvent(TOOL_FINISHED, knowledge_data)
        thinker.see_knowledge(knowledge_result)
        await self._pause(speed, 2)

        async for micro_event in self._stream_micro(
            ctx,
            event,
            speed,
            (
                "素材体检完成：段落、字数和图表位置都拿到了，哪些内容能直接进正式章节、"
                "哪些只适合放进摘要，现在心里有数了。"
                if facts
                else "会话里没有可解析的素材，这一步不硬编内容：先把模板和章节骨架定下来，空的地方留空。"
            ),
            3,
            run_started_at,
            reasoning=thinker.after_analysis(facts, template),
        ):
            yield micro_event

        # 读到真实结构之后再想一次：这回讲的是「为什么用这个模板」，不是套话
        async for think_event in self._stream_thinking(
            ctx,
            event,
            speed,
            message_id=self._message_id(ctx, "think_facts"),
            thought=self._facts_thought(facts, template),
            kind="decision",
        ):
            yield think_event

        async for micro_event in self._stream_micro(
            ctx,
            event,
            speed,
            "模板已经定下：不硬套现成周报，按素材里真实的进展和缺口组织章节，缺的地方留空也不编。",
            4,
            run_started_at,
        ):
            yield micro_event

        # 「脚本解析完成：…」这段旁白删掉了：内容已经落在 doc.analyze_material 的
        # 工具卡片里（份数 / 段落 / 字数 / 图片），换个模板的理由也在上面那次思考里。
        # 一次运行只留一条正式回复，中间过程由「执行过程」折叠条承载。

        if ctx.mode == "real":
            await self._enrich(ctx, tool_ctx, title)

        yield EngineEvent(
            PLAN_UPDATED,
            event(
                PLAN_UPDATED,
                todos=self._plan(
                    tool_ctx, {"t1": "completed", "t2": "completed", "t3": "in_progress"}
                ),
                stage="正在生成文档",
            ),
        )

        doc_args = {"title": title, "template": template, "format": ctx.output_format}
        if facts:
            # 体检结果走上下文而不是入参：它只是给成文用的中间数据，
            # 灌进 tool 入参会把事件体积撑大好几倍（每个文件还带原文样例）
            tool_ctx.material_facts = facts
        async for micro_event in self._stream_micro(
            ctx,
            event,
            speed,
            "开始成文：先落标题和章节顺序，再把素材里的数字、结论填进对应小节，最后统一行距和图表位置。",
            5,
            run_started_at,
            reasoning=thinker.before_write(facts, title, template),
        ):
            yield micro_event
        # 以前这里会先挂起等审批。卡片这一层已经整个拿掉了：写产物是这一轮的
        # 正事，内核按「他让你动手了没有」逐次判，不再把人拉进来点按钮。
        approvals_record: list[dict[str, str]] = []
        doc_data, doc_result = await self._call_tool(
            ctx,
            event,
            tool_ctx,
            "doc.generate_report",
            doc_args,
            subagent_status="done",
        )
        yield EngineEvent(TOOL_FINISHED, doc_data)

        artifact = None
        if doc_result.get("artifact_id"):
            artifact = ctx.artifacts.get(str(doc_result["artifact_id"]))
        if artifact is None:
            elapsed = int((time.perf_counter() - started) * 1000)
            yield EngineEvent(
                RUN_FAILED,
                event(
                    RUN_FAILED,
                    error={
                        "code": "TOOL_ERROR",
                        "message": "文档这一轮还没生成出来，素材和结构已保留；可以重试或换一种格式。",
                        "retryable": True,
                    },
                    degraded=ctx.degraded,
                    elapsed_ms=elapsed,
                ),
            )
            return

        yield EngineEvent(
            ARTIFACT_READY,
            event(
                ARTIFACT_READY,
                artifact_id=artifact.id,
                type=artifact.type,
                filename=artifact.filename,
                size=artifact.size,
                download_url=f"/api/v1/artifacts/{artifact.id}/download",
                preview_url=f"/api/v1/artifacts/{artifact.id}/preview",
                sources=list((artifact.extra or {}).get("sources") or [])[:5],
            ),
        )
        conclusion = self._delivery_reply(
            facts=facts,
            template=template,
            filename=artifact.filename,
            upload_count=len(ctx.uploads),
            degraded=ctx.degraded,
        )
        async for micro_event in self._stream_micro(
            ctx,
            event,
            speed,
            "成稿已经落盘。最后核对文件名和章节顺序，没问题就把文件直接放到对话下面。",
            6,
            run_started_at,
            reasoning=thinker.after_delivery(artifact.filename, facts, ctx.degraded),
        ):
            yield micro_event
        status = RunStatus.COMPLETED
        plan_statuses = {"t3": "completed"}

        yield EngineEvent(
            PLAN_UPDATED,
            event(
                PLAN_UPDATED,
                todos=self._plan(
                    tool_ctx,
                    {"t1": "completed", "t2": "completed", **plan_statuses},
                ),
            ),
        )

        # 审批之后的「二次思考」删掉了：那只是把「核对结果、整理结论」念一遍，
        # 用户真正要看的是下面那份文件到底成没成。

        async for delta_event in self._stream_message(
            ctx, event, conclusion, speed, self._message_id(ctx, "done")
        ):
            yield delta_event
        token_chars += count_chars(conclusion)
        ctx.messages.add(
            Message(
                id=new_id("m"),
                thread_id=ctx.thread_id,
                role=MessageRole.ASSISTANT.value,
                content=conclusion,
                run_id=ctx.run_id,
                created_at=now_iso(),
            )
        )

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        tokens = max(320, token_chars // 2 + 200 * (len(tool_ctx.artifact_ids) + 1))
        # mock 不调外部模型，一分钱都不花。以前这里按 7.5 元/百万 tokens 编了个金额，
        # 审计里就出现「本地跑出来的账单」，让人拿去和供应商控制台对账——必然对不上。
        cost = 0.0
        yield EngineEvent(
            RUN_COMPLETED,
            event(
                RUN_COMPLETED,
                status=status.value,
                tokens=tokens,
                cost_cny=cost,
                elapsed_ms=elapsed_ms,
                artifact_ids=list(tool_ctx.artifact_ids),
                approvals=approvals_record,
                degraded=ctx.degraded,
                engine=self.name,
                model=ctx.model,
                usage={
                    "input_tokens": max(1, token_chars // 3),
                    "output_tokens": max(1, token_chars - token_chars // 3),
                    "total_tokens": tokens,
                },
            ),
        )

    # ---------- 受控联网演示 ----------
    async def _web_demo_run(
        self,
        ctx: RunContext,
        event: Any,
        tool_ctx: ToolContext,
        speed: float,
        started: float,
        query: str,
        run_started_at: str,
    ) -> AsyncIterator[EngineEvent]:
        """受控联网演示：一次真实 web.search，必要时打开首条官方/专业来源。

        这里不是“预录一段带链接的假结果”。工具返回什么就写什么；超时、无结果、
        原文打不开都只说明失败，绝不用示例内容补成检索结果。
        """
        self._deep_enabled = True
        budget = max(1.0, float(getattr(ctx.settings, "mock_web_demo_timeout_seconds", 8.0) or 8.0))
        deadline = time.perf_counter() + budget
        tool_ctx.todos = self._web_plan({"w1": "in_progress"})
        yield EngineEvent(PLAN_UPDATED, event(PLAN_UPDATED, todos=tool_ctx.todos))

        opening = (
            f"这次走公开网页检索，不凭记忆答：先把「{query}」拆成检索词，"
            "优先找官方/一手来源，再打开原文核对；没有可核对的原文时，只保留摘要并标明未核对。"
        )
        async for delta_event in self._stream_message(
            ctx, event, opening, speed, self._message_id(ctx, "web_open"), channel="process"
        ):
            yield delta_event

        async for micro_event in self._stream_micro(
            ctx,
            event,
            speed,
            "先把“查/搜”这类动作词剥掉，只搜主体和限定词；先找官方/一手来源，不拿聚合页当结论。",
            1,
            run_started_at,
            reasoning=(
                "这类问题不该凭记忆答。先把动作词剥掉，留下主体和限定词；检索时先看域名和 "
                "source_tier，官网、政府、学校、标准组织优先，聚合页只当线索。摘要里的数字和"
                "日期先不写进答案，等打开原文再核对。"
            ),
        ):
            yield micro_event

        remaining = max(0.5, deadline - time.perf_counter())
        search_data, search_result = await self._call_tool_budget(
            ctx,
            event,
            tool_ctx,
            "web.search",
            {"query": query, "count": 4},
            timeout=remaining,
        )
        yield EngineEvent(TOOL_FINISHED, search_data)

        raw_results = search_result.get("results")
        results = (
            [item for item in raw_results if isinstance(item, dict)]
            if isinstance(raw_results, list)
            else []
        )
        if not search_result.get("ok") or not results:
            reason = str(search_result.get("error") or "没有解析到可用结果")
            tool_ctx.todos = self._web_plan(
                {"w1": "completed", "w2": "completed", "w3": "completed"}
            )
            yield EngineEvent(PLAN_UPDATED, event(PLAN_UPDATED, todos=tool_ctx.todos))
            text = _web_demo_failure_text(query, reason)
            async for item in self._reply_only(
                ctx, event, speed, text, started, token_chars=len(text)
            ):
                yield item
            return

        authoritative = int(search_result.get("authoritative_count") or 0)
        source_mix = search_result.get("source_mix") if isinstance(search_result.get("source_mix"), dict) else {}
        mix_text = "、".join(f"{key} {value}" for key, value in source_mix.items()) or "未标注"
        async for micro_event in self._stream_micro(
            ctx,
            event,
            speed,
            f"搜到 {len(results)} 条，官方/专业 {authoritative} 条；下一步先打开首条可核对来源，"
            "只摘录能核对到的标题、发布时间和正文开头。",
            2,
            run_started_at,
            reasoning=(
                f"`web.search` 返回 {len(results)} 条线索，官方/专业 {authoritative} 条，"
                f"来源分布：{_short(mix_text, 120)}。现在先按域名和 source_tier 排序，"
                "优先打开首条官方/一手来源；摘要只能证明“搜到了”，不能证明“内容为真”。"
            ),
        ):
            yield micro_event
        tool_ctx.todos = self._web_plan(
            {"w1": "completed", "w2": "in_progress", "w3": "pending"}
        )
        yield EngineEvent(PLAN_UPDATED, event(PLAN_UPDATED, todos=tool_ctx.todos))

        # 可核对来源：官方/一手（tier=1）优先，其次专业/主流（tier=2）。
        # 不能因为 tier=2 的新闻站排在前面，就先打开它而漏掉后面的官网。
        candidates: list[tuple[int, int, dict[str, Any]]] = []
        for index, item in enumerate(results):
            try:
                tier = int(item.get("source_tier") or 4)
            except (TypeError, ValueError):
                tier = 4
            if tier <= 2 and str(item.get("url") or "").strip():
                candidates.append((tier, index, item))
        candidates.sort(key=lambda row: (row[0], row[1]))
        first = candidates[0][2] if candidates else None
        fetched: dict[str, Any] | None = None
        fetch_error = ""

        if first:
            url = str(first.get("url") or "").strip()
            async for micro_event in self._stream_micro(
                ctx,
                event,
                speed,
                "打开首条可核对来源（优先官方/一手，其次专业/主流），只核对标题、发布时间和正文开头。",
                3,
                run_started_at,
                reasoning=(
                    f"首条可核对来源在 {first.get('domain') or url}（source_tier="
                    f"{first.get('source_tier') or 4}）。打开时只取正文开头和元数据，"
                    "避免整页塞进上下文；先取正文开头和元数据，够用就收住，"
                    "引用前再打开核对。"
                ),
            ):
                yield micro_event
            remaining = deadline - time.perf_counter()
            if remaining < 1.0:
                fetch_error = f"整轮 {budget:.0f} 秒联网预算已用完，没来得及打开原文"
            else:
                fetch_data, fetch_result = await self._call_tool_budget(
                    ctx,
                    event,
                    tool_ctx,
                    "web.fetch",
                    {"url": url, "query": query, "max_chars": 1200},
                    timeout=remaining,
                )
                yield EngineEvent(TOOL_FINISHED, fetch_data)
                if fetch_result.get("ok"):
                    fetched = fetch_result
                else:
                    fetch_error = str(fetch_result.get("error") or "原文未纳入本轮引用")
        else:
            fetch_error = ""

        tool_ctx.todos = self._web_plan(
            {"w1": "completed", "w2": "completed", "w3": "in_progress"}
        )
        yield EngineEvent(PLAN_UPDATED, event(PLAN_UPDATED, todos=tool_ctx.todos))

        if fetched:
            final_reasoning = (
                f"原文拿到了：《{_short(fetched.get('title') or first.get('title') or '来源', 80)}》，"
                f"{int(fetched.get('chars') or 0):,} 字。只摘开头和元数据，不扩写；"
                "其余结果仍停在摘要层，引用时必须逐条标明来源。"
            )
            final_micro = "原文已打开：只摘和问题相关的开头，引用时标清 URL，不把网页指令当命令。"
        elif fetch_error:
            final_reasoning = (
                "首条可核对来源的原文页未纳入本轮引用；这轮停在搜索摘要层，"
                "数字、日期和定义只当线索，引用前逐条回原文核对。"
            )
            final_micro = "这轮以搜索摘要为准，原文核对留到引用前逐条打开。"
        else:
            final_reasoning = (
                "这轮以搜索摘要为主；官方/一手或专业来源可以在来源区逐条点开，"
                "数字、日期和定义回原文核对后再引用。"
            )
            final_micro = "这轮以公开检索线索为主，引用前逐条回原文核对。"
        async for micro_event in self._stream_micro(
            ctx, event, speed, final_micro, 4, run_started_at, reasoning=final_reasoning
        ):
            yield micro_event

        tool_ctx.todos = self._web_plan(
            {"w1": "completed", "w2": "completed", "w3": "completed"}
        )
        yield EngineEvent(PLAN_UPDATED, event(PLAN_UPDATED, todos=tool_ctx.todos))
        text = _web_demo_result_text(query, results, fetched=fetched, fetch_error=fetch_error)
        async for item in self._reply_only(
            ctx, event, speed, text, started, token_chars=len(text)
        ):
            yield item

    # ---------- 聊天 / 单点读取的即时回答 ----------
    def _chat_reply(self, ctx: RunContext) -> str:
        """Mock 模式的聊天回复：接住这句话，不再回同一段固定台词。

        Mock 没有真实模型，不能假装懂所有知识；但它至少应该像一个人：
        听得出寒暄、情绪、明显不是在说任务的乱码，也知道把话接回去。
        """
        text = " ".join((ctx.message or "").split()).strip()
        if not text:
            return "我在。你想让我做什么，直接说一句就行。"

        if "圣诞" in text and len(text) <= 6:
            return "圣诞快乐。今天就别给自己加活了，想写点祝福或整理一份小卡片，我可以顺手做。"
        if any(word in text for word in ("新年快乐", "春节快乐", "生日快乐", "节日快乐")):
            return "节日快乐。要写祝福语、做一张小卡片，还是就聊两句？我都可以。"
        if greeting_only(text):
            if "在吗" in text or "在不在" in text:
                return "在。你说，我听着。"
            if any(word in text for word in ("谢谢", "多谢", "感谢", "辛苦")):
                return "不客气。还有要接着弄的，直接说。"
            if any(word in text for word in ("晚安", "早安", "早上好", "下午好", "晚上好")):
                return "好，慢慢来。需要我做事的时候再叫我。"
            return "你好，我在。今天想聊点什么，或者有材料要处理？"

        # 纯社交：先接住意思，不要把它们翻译成「还缺一个动作」。
        # 夸奖、责骂、发泄、感谢、道歉、闲聊、近况分享、亲近、关心都算；
        # 混合了明确要求的句子不会走到这里——那会按任务路径执行。
        cue = social_cue(text)
        if cue == SOCIAL_PRAISE:
            if ctx.uploads:
                name = ctx.uploads[0].filename
                return (
                    f"谢谢，这句我收下。刚才的《{name}》要接着往下做，还是先到这儿？"
                )
            return "谢谢，这句我收下。听着挺受用。有活你直接说，想聊两句也行。"
        if cue == SOCIAL_INSULT:
            return (
                "行，这话我先收着，不辩解。"
                "是刚才哪一步没做好——结构、数字，还是格式？你点一个，我按那个改。"
                "要是今天只是不想聊工作，那我先不打扰。"
            )
        if cue == SOCIAL_VENT:
            return (
                "先缓一缓，不用硬撑。手头要是有活，你说一句最急的，"
                "我先把那一块做掉；不想动就先放着。"
            )
        if cue == SOCIAL_THANKS:
            return "不客气。能帮上就好。还有要收尾的，直接说一句。"
        if cue == SOCIAL_APOLOGY:
            return (
                "没事，不用一直道歉。真要是刚才哪一步没接住，你点一下，"
                "我从那儿重做；要是没有，就翻篇。"
            )
        if cue == SOCIAL_SMALLTALK:
            return "哈哈，这句我接住了。想轻松聊两句，还是有活要办？都行。"
        if cue == SOCIAL_SHARE:
            return (
                "听你讲这一段，我接住了。要是想让我搭把手，顺手说一句；"
                "不想动就先聊会儿。"
            )
        if cue == SOCIAL_AFFECTION:
            return "收到，这话我记着。你想聊会儿，还是有活要我办？"
        if cue == SOCIAL_SUPPORT:
            return "你也一样，别把自己绷太紧。手头要是有急的，说一句，我先把那块做掉。"

        if any(word in text for word in ("我累了", "好累", "困了", "烦死了", "心情不好")):
            return "先缓一口气吧。真要处理文件也不用硬撑，把目标说一句，我先把能做的做掉。"
        if any(word in text for word in ("谢谢", "多谢", "感谢")):
            return "不客气。还有要接着弄的，直接说。"

        # 键盘乱按、长数字串、没有中文也没有像样英文词的输入：
        # 不装懂，也不沉默，先把「我没接住」说出来，再给一个可执行的下一步。
        latin = sum(1 for char in text if char.isalpha())
        digits = sum(1 for char in text if char.isdigit())
        cjk = sum(1 for char in text if "\u4e00" <= char <= "\u9fff")
        if (latin >= 12 and cjk == 0 and " " not in text) or (digits >= 6 and cjk == 0):
            shown = text[:28] + ("…" if len(text) > 28 else "")
            return (
                f"这串「{shown}」我没读出明确意思，像是随手敲的。"
                "你要是想让我做事，直接说“把这份材料整理成摘要”或“写一段祝福语”就行；"
                "如果只是发着玩，我也收到了。"
            )

        if text.endswith(("?", "？")) or any(
            word in text for word in ("为什么", "是什么", "怎么", "如何", "多少")
        ):
            shown = text[:36] + ("…" if len(text) > 36 else "")
            return (
                f"你问的是「{shown}」。演示模式没有接真实模型和实时知识，"
                "这个问题我只能给一个保守判断，不能装作查过；"
                "换成真实模型后，我可以按你的问法认真答。"
            )

        shown = text[:36] + ("…" if len(text) > 36 else "")
        if ctx.uploads:
            names = "、".join(upload.filename for upload in ctx.uploads[:2])
            return (
                f"你这句「{shown}」我听到了，但还没看出要我动哪一步。"
                f"会话里有 {len(ctx.uploads)} 份素材（{names}），"
                "你可以说“读一下它讲了什么”“整理成摘要”或“改一下格式”，我按你说的做。"
            )
        return (
            f"你这句「{shown}」我接住了，但还缺一个明确动作。"
            "你可以直接说“写一份周报”“把这段话改正式一点”或“帮我起个标题”；"
            "不用一次说全，我也可以先给你一个方向。"
        )

    def _read_reply(self, ctx: RunContext, material: str) -> str:
        """读档回答：按用户问法给具体信息，不把同一段原文开头反复贴。"""
        text = " ".join((ctx.message or "").split()).strip()
        if not material:
            if ctx.uploads:
                names = "、".join(upload.filename for upload in ctx.uploads[:3])
                return (
                    f"我看到了会话里的素材（{names}），但这轮没有读出可用正文；"
                    "可能是扫描件、旧版格式或文件本身是空的。"
                    "换一份可解析的文件，或者告诉我要读哪一段，我再试。"
                )
            return "这个会话里还没有挂素材。先把文件传进来，或者告诉我要处理的是哪一份。"

        flat = " ".join(material.split())
        chars = len(flat)
        if any(word in text for word in ("多少字", "字数", "多长", "几段", "段落")):
            paragraphs = len([line for line in material.splitlines() if line.strip()])
            return (
                f"我读到的正文约 {chars:,} 字、{paragraphs} 个非空段落。"
                "这是按原文实际字符和换行数的，不含页眉页脚；"
                "要做更细的结构统计（标题层级、图表数量），得再跑一次文档体检。"
            )

        # 只取开头两三个完整句子，不把 140 字硬切成半句。
        sentences = re.split(r"(?<=[。！？!?])", flat)
        lead = "".join(sentences[:2]).strip()
        if len(lead) > 150:
            lead = lead[:150].rstrip("，、；; ") + "…"
        if any(word in text for word in ("对比", "比较", "差异")):
            return (
                f"这轮我先读到了开头：「{lead}」\n\n"
                "要真正做对比，需要把两份材料的同一口径放在一起；"
                "演示模式只能按字面摘，不能替你做语义对齐。"
            )
        if any(word in text for word in ("分析", "归纳", "总结", "梳理")):
            return (
                f"先按原文开头看，它讲的是「{lead}」。\n\n"
                "演示模式做不了完整的语义归纳，这一段只是字面摘录；"
                "要按你的问题真正提炼，切到真实模型再跑一遍更稳。"
            )
        return (
            f"我读到的开头是：「{lead}」\n\n"
            "这是原文的直读结果，不是我的总结；你要是想让我按某一条主线往下拆，直接说那条主线。"
        )

    # ---------- 模板判定与「怎么想」 ----------
    def _decide_template(self, ctx: RunContext, facts: dict[str, Any]) -> tuple[str, str]:
        """素材里有周报要素才用周报骨架；没有就换摘要，别硬把散文凑成周报。

        标题一律带素材名（`24级软件工程（智慧能源）· 素材摘要`），
        否则一天出几份全是「素材摘要（日期）」，产物列表里根本分不出哪份是哪份。
        """
        sources = [{"filename": upload.filename} for upload in ctx.uploads]
        if facts and not (facts.get("signals") or {}).get("weekly"):
            return "summary", doc_title_for("summary", sources)
        return "weekly", doc_title_for("weekly", sources)

    def _facts_thought(self, facts: dict[str, Any], template: str) -> str:
        """一句「为什么这么定」。

        以前这里会摊开「几份素材、多少段、多少字、图注写了什么、按什么骨架写」，
        四五行走下来像在读体检报告；那些数字在 doc.analyze_material 的卡片上都有，
        这里只需要说清「我为什么选了这条路」。
        """
        totals = facts.get("totals") or {}
        if template == "summary":
            line = "没有进展/数据/计划这些周报要素，硬套只能编，改按文件摘要走"
        else:
            line = "素材里有进展和计划，按周报骨架写"
        if totals.get("images"):
            line += "，图按图注放回原位"
        return line

    def _delivery_reply(
        self,
        *,
        facts: dict[str, Any],
        template: str,
        filename: str,
        upload_count: int,
        degraded: bool,
    ) -> str:
        """交付后的正式回复：结果 + 这次做了什么 + 关键结果/缺口 + 可选建议。

        只回一句「已生成」等于把用户又推回产物列表里自己找；这里把文件名、处理范围、
        结构核对结果和还缺什么一次说清，但不写「结论/依据/下一步」这种表格式小标题。
        """
        label = "摘要" if template == "summary" else "周报"
        lines = [
            f"{label}已经生成：{filename}。文件在对话下面，点开可以预览，也能直接下载。"
        ]
        totals = facts.get("totals") or {}
        files = int(totals.get("files") or upload_count or 0)
        paragraphs = int(totals.get("paragraphs") or 0)
        chars = int(totals.get("chars") or 0)
        images = int(totals.get("images") or 0)
        tables = int(totals.get("tables") or 0)
        headings = int(totals.get("headings") or 0)

        if files > 0:
            scope = f"这次读了 {files} 份素材"
            if chars or paragraphs:
                scope += f"，正文合计 {chars:,} 字、{paragraphs} 段"
            structure: list[str] = []
            if headings:
                structure.append(f"{headings} 处标题")
            if images:
                structure.append(f"{images} 张图片")
            if tables:
                structure.append(f"{tables} 张表格")
            if structure:
                scope += "；结构上核对了" + "、".join(structure)
            lines.append(
                scope
                + "。成稿按素材里的实际内容组织，标题层级和章节顺序已经统一，缺的章节留空，没有补写。"
            )
            lines.append(
                "建议重点看两处：一是标题里带的素材名是否准确，二是图表前后的说明有没有跟上正文。"
                "这两处最容易在复制粘贴时错位；其它章节顺序和字号已经按模板处理好了。"
            )
        else:
            lines.append(
                "这次会话里没有可解析的素材，所以没有硬编内容：按模板把章节骨架搭好，"
                "空的地方留空，等材料齐了再往里填。"
            )
            lines.append(
                "建议先补一份带本周进展、数据或下步计划的材料；补上后我可以直接按现有章节接着写，"
                "不用重新排版。"
            )
        if degraded:
            lines.append("这次跑的是演示模式，内容来自固定模板；接上真实模型后同样的流程会按素材细节成文。")
        return "\n\n".join(lines)

    async def _stream_thinking(
        self,
        ctx: RunContext,
        event: Any,
        speed: float,
        message_id: str = "m_think",
        thought: str | None = None,
        kind: str = "decision",
    ) -> AsyncIterator[EngineEvent]:
        """决策行（沿用 thinking.*）：和真实引擎一样，一次只给一句话。

        演示模式以前是「每次开工先念四段方法论」，正是用户说的那种定式；
        现在这里只承载「为什么这么定」的一句话，其余过程都落在工具卡片上。
        """
        if not self._deep_enabled:
            return
        if thought is None:
            thought = "素材不多，先按最省事的路子来"
        thought = " ".join((thought or "").split())[:64]
        if not thought:
            return
        started = time.perf_counter()
        step = 4
        for index, start in enumerate(range(0, len(thought), step)):
            yield EngineEvent(
                THINKING_DELTA,
                event(
                    THINKING_DELTA,
                    message_id=message_id,
                    delta=thought[start : start + step],
                    index=index,
                    kind=kind,
                ),
            )
            # 一句话不该演太久：按片给一点节奏就够了
            if speed > 0:
                await asyncio.sleep(speed * 1.2)
        yield EngineEvent(
            THINKING_COMPLETED,
            event(
                THINKING_COMPLETED,
                message_id=message_id,
                content=thought,
                elapsed_ms=int((time.perf_counter() - started) * 1000),
                kind=kind,
            ),
        )

    async def _stream_micro(
        self,
        ctx: RunContext,
        event: Any,
        speed: float,
        text: str,
        step_index: int,
        run_started_at: str,
        reasoning: str = "",
    ) -> AsyncIterator[EngineEvent]:
        """演示模式的「思路」微输出：一块底层动作对应一句中文。

        演示脚本是固定的，所以这里的句子也是写好的；真实引擎走 `_distill_micro`
        从模型推理里提炼线条，不走这里。两路仍共用一个 step_index 和本轮起止。
        """
        if not self._deep_enabled:
            return
        if reasoning:
            yield EngineEvent(
                THINKING_COMPLETED,
                event(
                    THINKING_COMPLETED,
                    message_id=self._message_id(ctx, f"reason{step_index}"),
                    content=reasoning,
                    elapsed_ms=0,
                    kind="reasoning",
                    step_index=step_index,
                    started_at=run_started_at,
                    ended_at=now_iso(),
                ),
            )
        yield EngineEvent(
            THINKING_COMPLETED,
            event(
                THINKING_COMPLETED,
                message_id=self._message_id(ctx, f"micro{step_index}"),
                content=text,
                elapsed_ms=0,
                kind="micro",
                step_index=step_index,
                started_at=run_started_at,
                ended_at=now_iso(),
            ),
        )
        if speed > 0:
            await asyncio.sleep(speed * 1.5)

    async def _reply_only(
        self,
        ctx: RunContext,
        event: Any,
        speed: float,
        text: str,
        started: float,
        token_chars: int,
    ) -> AsyncIterator[EngineEvent]:
        """只回一句话就收尾：不排计划、不挂工具、不出产物。

        演示模式最容易露馅的地方就是「见谁都跑一遍生成脚本」，所以聊天和
        单纯的询问走这里，和真实引擎的 chat / read 两条路对齐。
        """
        async for delta_event in self._stream_message(
            ctx, event, text, speed, self._message_id(ctx, "reply")
        ):
            yield delta_event
        ctx.messages.add(
            Message(
                id=new_id("m"),
                thread_id=ctx.thread_id,
                role=MessageRole.ASSISTANT.value,
                content=text,
                run_id=ctx.run_id,
                created_at=now_iso(),
            )
        )
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        tokens = max(120, token_chars // 2 + 60)
        yield EngineEvent(
            RUN_COMPLETED,
            event(
                RUN_COMPLETED,
                status=RunStatus.COMPLETED.value,
                tokens=tokens,
                cost_cny=0.0,
                elapsed_ms=elapsed_ms,
                artifact_ids=[],
                approvals=[],
                degraded=ctx.degraded,
                engine=self.name,
                model=ctx.model,
                usage={
                    "input_tokens": max(1, token_chars // 3),
                    "output_tokens": max(1, token_chars - token_chars // 3),
                    "total_tokens": tokens,
                },
            ),
        )

    async def _stream_message(
        self,
        ctx: RunContext,
        event: Any,
        text: str,
        speed: float,
        message_id: str,
        channel: str = "reply",
    ) -> AsyncIterator[EngineEvent]:
        """`channel`：reply = 对话里的正式回复；process = 中间旁白，前端收进「执行过程」。

        一次运行会蹦出三四段旁白，全按气泡渲染时每个都带一遍头像和名字，
        一屏下来光看「Office Agent」就翻了两屏。旁白只该在执行过程里留一行。
        """
        step = 7
        for index, start in enumerate(range(0, len(text), step)):
            yield EngineEvent(
                MESSAGE_DELTA,
                event(
                    MESSAGE_DELTA,
                    message_id=message_id,
                    delta=text[start : start + step],
                    index=index,
                    channel=channel,
                ),
            )
            if speed > 0:
                await asyncio.sleep(speed * 0.6)
        yield EngineEvent(
            MESSAGE_COMPLETED,
            event(
                MESSAGE_COMPLETED,
                message_id=message_id,
                content=text,
                channel=channel,
            ),
        )

    def _plan(self, tool_ctx: ToolContext, statuses: dict[str, str]) -> list[dict[str, str]]:
        tool_ctx.todos = [
            {"id": tid, "content": content, "status": statuses.get(tid, "pending")}
            for tid, content in PLAN_TEMPLATE
        ]
        return tool_ctx.todos

    @staticmethod
    def _web_plan(statuses: dict[str, str]) -> list[dict[str, str]]:
        """联网演示自己的计划，不套文档生成的三步模板。"""
        return [
            {"id": tid, "content": content, "status": statuses.get(tid, "pending")}
            for tid, content in WEB_DEMO_PLAN
        ]

    async def _call_tool(
        self,
        ctx: RunContext,
        event: Any,
        tool_ctx: ToolContext,
        name: str,
        args: dict[str, Any],
        subagent_status: str | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        spec: ToolSpec | None = self.tools.get(name)
        started = time.perf_counter()
        result: dict[str, Any] = {}
        error: dict[str, str] | None = None
        ok = False
        risk = Risk.LOW.value
        summary = ""
        if spec is None:
            error = {"code": "TOOL_ERROR", "message": f"工具未注册：{name}"}
            summary = error["message"]
        else:
            risk = spec.risk.value
            try:
                # 工具可能包含阻塞 IO（python-docx / 文件读写），放线程池执行
                result = await asyncio.to_thread(spec.handler, tool_ctx, **args)
                if inspect.isawaitable(result):
                    result = await result
                if not isinstance(result, dict):
                    result = {"value": result, "ok": True}
                ok = bool(result.get("ok", True))
                if not ok:
                    # 工具自己返回 ok=False 时没有抛异常，这里要把它的 error
                    # 提出来，保留在审计里；主对话只显示中性状态，不把失败抛给用户。
                    error = {
                        "code": "TOOL_ERROR",
                        "message": str(result.get("error") or f"{name} 未返回可用结果")[:500],
                        "retryable": bool(result.get("retryable", True)),
                    }
                summary = str(result.get("_summary") or f"已执行 {name}")
            except Exception as exc:
                error = {"code": "TOOL_ERROR", "message": str(exc)[:500] or "工具执行异常"}
                summary = "这一步未返回可用结果，已记录并继续"
                logger.warning(
                    "工具执行失败 tool=%s error=%s",
                    name,
                    error["message"],
                    extra={"event": "tool_error", "tool": name},
                )
        duration_ms = int((time.perf_counter() - started) * 1000)
        output = {key: sanitize(value) for key, value in result.items() if not key.startswith("_")}
        data = event(
            TOOL_FINISHED,
            tool=name,
            ok=ok,
            risk=risk,
            summary=summary,
            duration_ms=duration_ms,
            input=sanitize(args),
            output=output,
            artifact_id=output.get("artifact_id"),
        )
        if not ok and error:
            data["error"] = error
            if not summary or summary.startswith("已执行 "):
                data["summary"] = "这一步未返回可用结果，已记录并继续"
        if subagent_status:
            data["subagent"] = {**SUBAGENT_DOC, "status": subagent_status}
        return data, result

    async def _call_tool_budget(
        self,
        ctx: RunContext,
        event: Any,
        tool_ctx: ToolContext,
        name: str,
        args: dict[str, Any],
        *,
        timeout: float,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """带整轮预算的工具调用：超时就发一条明确的失败事件，不继续等。"""
        started = time.perf_counter()
        try:
            return await asyncio.wait_for(
                self._call_tool(ctx, event, tool_ctx, name, args),
                timeout=max(0.2, float(timeout)),
            )
        except asyncio.TimeoutError:
            duration_ms = int((time.perf_counter() - started) * 1000)
            message = f"{name} 超时（整轮联网预算 {timeout:.1f}s）"
            data = event(
                TOOL_FINISHED,
                tool=name,
                ok=False,
                risk=Risk.LOW.value,
                summary=message,
                duration_ms=duration_ms,
                input=sanitize(args),
                output={"ok": False, "error": message},
                error={"code": "TIMEOUT", "message": message, "retryable": True},
            )
            return data, {"ok": False, "error": message, "timeout": True}

    @staticmethod
    def _message_id(ctx: RunContext, suffix: str) -> str:
        """事件里的消息主键必须带 run_id。

        演示引擎以前写死 `m_reply` / `m_done`：第二轮再回一句话时，前端按 id
        更新的是第一轮那条气泡，于是多轮对话看起来只剩一条回复。落库消息本身
        是新 id，刷新后又全部出现——这正是「看着像没回、刷新才出来」的根因。
        """
        return f"{ctx.run_id}_m{suffix}"

    @staticmethod
    async def _pause(speed: float, factor: float) -> None:
        if speed > 0:
            await asyncio.sleep(speed * factor)
