"""MockEngine：确定性主链路（与 v0.1 事件顺序完全一致）。

事件顺序：
run.started -> thinking.delta* -> thinking.completed -> message.delta*
-> message.completed -> plan.updated(4 条，逐步更新)
-> tool.finished(file.list) -> tool.finished(file.read) -> tool.finished(doc.generate_report)
-> artifact.ready -> approval.required（挂起）-> 批准/拒绝 -> plan.updated
-> message.delta* -> message.completed -> run.completed

真实模型（B4）只替换本类的 _enrich 钩子/执行体，事件协议不变。
"""

from __future__ import annotations

import asyncio
import inspect
import time
from collections.abc import AsyncIterator
from typing import Any

from ..core.events import (
    APPROVAL_REQUIRED,
    ARTIFACT_READY,
    HEARTBEAT,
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
from ..core.utils import count_chars, new_id, now_iso, week_label
from ..domain.entities import Message
from ..domain.enums import Decision, MessageRole, Risk, RunStatus
from ..tools.registry import ToolContext, ToolSpec
from .engine_protocol import EngineEvent, RunContext, needs_approval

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

# 思考过程模板（v1.2 thinking.* 事件）：开工前只讲方法，不编交付物细节——
# 还没读素材就说「一份 600 字周报」是凭空承诺，用户一眼看出是套话。
THINKING_TEMPLATE = (
    "先把素材读出来，再决定用什么结构：不看内容直接套周报模板，写出来只会是空话。\n"
    "读的时候让脚本过一遍结构——多少段、多少字、有没有标题层级、图片和表格几张、图注写了什么；\n"
    "素材里有进展/数据/计划这类要素才按周报写，没有就如实给摘要，不硬凑。"
)

"""成文模板判定用到的关键词：用户在消息里点名要周报/报告时才优先周报。"""
WEEKLY_REQUEST_WORDS = ("周报", "日报", "月报", "报告")


def format_label(fmt: str) -> str:
    """产物格式展示名（docx -> DOCX）。"""
    from ..tools.builtin.doc import OUTPUT_FORMATS

    return OUTPUT_FORMATS.get(fmt, {}).get("label", fmt.upper())


class MockEngine:
    name = "mock"

    def __init__(self, tools: Any, approval_tools: list[str], prompt: str = ""):
        self.tools = tools
        self.approval_tools = approval_tools
        self.prompt = prompt

    # ---------- 可被子类覆盖的扩展钩子 ----------
    async def _enrich(self, ctx: RunContext, tool_ctx: ToolContext, title: str) -> None:
        """真实模型生成摘要正文；mock 不做事。"""

    # ---------- 主链路 ----------
    async def run(self, ctx: RunContext) -> AsyncIterator[EngineEvent]:
        started = time.perf_counter()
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
        )
        token_chars = 0

        def event(name: str, **data: Any) -> dict[str, Any]:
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

        # v1.2：先流思考过程，再流正文（与大模型对话产品的「先想后答」一致）
        async for think_event in self._stream_thinking(ctx, event, speed):
            yield think_event

        opening = (
            "我先把素材读出来、让脚本过一遍结构（段数、字数、标题层级、图片和表格），"
            "再看它适不适合套周报；"
            f"生成 {format_label(ctx.output_format)} 前会停下来，等你确认写入产物目录。"
        )
        if ctx.degraded:
            opening += "（模型不可用，已切换演示模式）"
        async for delta_event in self._stream_message(ctx, event, opening, speed, "m_open"):
            yield delta_event
        token_chars += count_chars(opening)
        ctx.messages.add(
            Message(
                id=new_id("m"),
                thread_id=ctx.thread_id,
                role=MessageRole.ASSISTANT.value,
                content=opening,
                run_id=ctx.run_id,
                created_at=now_iso(),
            )
        )

        yield EngineEvent(
            PLAN_UPDATED, event(PLAN_UPDATED, todos=self._plan(tool_ctx, {"t1": "in_progress"}))
        )
        await self._pause(speed, 2)

        list_data, _ = await self._call_tool(ctx, event, tool_ctx, "file.list", {})
        yield EngineEvent(TOOL_FINISHED, list_data)
        await self._pause(speed, 2)

        yield EngineEvent(
            PLAN_UPDATED,
            event(
                PLAN_UPDATED, todos=self._plan(tool_ctx, {"t1": "completed", "t2": "in_progress"})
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

        # 读到真实结构之后再想一次：这回讲的是「为什么用这个模板」，不是套话
        async for think_event in self._stream_thinking(
            ctx,
            event,
            speed,
            message_id="m_think_facts",
            thought=self._facts_thought(facts, template),
        ):
            yield think_event

        if facts:
            brief = self._facts_brief(facts, template)
            async for delta_event in self._stream_message(ctx, event, brief, speed, "m_facts"):
                yield delta_event
            token_chars += count_chars(brief)
            ctx.messages.add(
                Message(
                    id=new_id("m"),
                    thread_id=ctx.thread_id,
                    role=MessageRole.ASSISTANT.value,
                    content=brief,
                    run_id=ctx.run_id,
                    created_at=now_iso(),
                )
            )

        if ctx.mode == "real":
            await self._enrich(ctx, tool_ctx, title)

        yield EngineEvent(
            PLAN_UPDATED,
            event(
                PLAN_UPDATED,
                todos=self._plan(
                    tool_ctx, {"t1": "completed", "t2": "completed", "t3": "in_progress"}
                ),
            ),
        )

        doc_args = {"title": title, "template": template, "format": ctx.output_format}
        if facts:
            # 体检结果走上下文而不是入参：它只是给成文用的中间数据，
            # 灌进 tool 入参会把事件体积撑大好几倍（每个文件还带原文样例）
            tool_ctx.material_facts = facts
        if self._needs_approval(ctx, "doc.generate_report"):
            # ---- 生成前审批：写盘是有副作用的动作，命中审批规则时先暂停等人工确认 ----
            preview = {
                "title": title,
                "template": template,
                "format": format_label(ctx.output_format),
                "impact": f"将生成 {format_label(ctx.output_format)} 文件并写入产物目录",
            }
            approval = await ctx.approval_gate.create(
                ctx.thread_id, ctx.run_id, "doc.generate_report", preview, {"args": doc_args}
            )
            logger.info(
                "审批挂起 approval_id=%s run_id=%s",
                approval.id,
                ctx.run_id,
                extra={"event": "approval_required", "approval_id": approval.id},
            )
            yield EngineEvent(
                APPROVAL_REQUIRED,
                event(
                    APPROVAL_REQUIRED,
                    approval_id=approval.id,
                    tool="doc.generate_report",
                    risk=Risk.HIGH.value,
                    message="即将生成报告文件并写入产物目录，请确认",
                    preview=preview,
                ),
            )

            decision: Decision | None = None
            async for waited, is_heartbeat in self._wait_for_approval(ctx, approval.id):
                if is_heartbeat:
                    yield EngineEvent(HEARTBEAT, event(HEARTBEAT, heartbeat=True), comment="ping")
                else:
                    decision = waited

            elapsed_ms = int((time.perf_counter() - started) * 1000)
            if decision is None:
                yield EngineEvent(
                    RUN_FAILED,
                    event(
                        RUN_FAILED,
                        error={
                            "code": "APPROVAL_TIMEOUT",
                            "message": (
                                f"审批超过 {int(ctx.settings.approval_timeout_seconds)} 秒未处理，"
                                "运行已终止"
                            ),
                            "retryable": True,
                        },
                        degraded=ctx.degraded,
                        elapsed_ms=elapsed_ms,
                    ),
                )
                return

            approvals_record = [
                {
                    "approval_id": approval.id,
                    "tool": "doc.generate_report",
                    "decision": decision.value,
                }
            ]
        else:
            # 写产物目录属于常规动作：没被列进审批规则就直接执行，不再每次都拦一下
            decision = Decision.APPROVED
            approvals_record = []

        plan_statuses = {"t3": "completed"}

        if decision is Decision.APPROVED:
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
                            "message": "文档生成失败，无法继续",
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
                    # 右栏要说明「这份东西是从哪些素材来的」，同一天多份产物才分得清
                    sources=list((artifact.extra or {}).get("sources") or [])[:5],
                ),
            )
            conclusion = (
                f"{'摘要' if template == 'summary' else '周报'}已生成，可在产物中心下载。"
                f"产物：{artifact.filename}"
            )
            status = RunStatus.COMPLETED
        else:
            yield EngineEvent(
                TOOL_FINISHED,
                event(
                    TOOL_FINISHED,
                    tool="doc.generate_report",
                    ok=False,
                    risk=Risk.HIGH.value,
                    summary="已取消生成（用户拒绝），未写入任何文件",
                    duration_ms=0,
                    input=sanitize(doc_args),
                    output={"skipped": True, "reason": "approval_rejected"},
                    artifact_id=None,
                    error={"code": "TOOL_ERROR", "message": "用户拒绝生成，已取消"},
                ),
            )
            conclusion = "已按你的选择取消生成，没有产生新文件。"
            status = RunStatus.REJECTED
            plan_statuses = {"t3": "cancelled"}

        if ctx.degraded:
            conclusion += "（本次运行使用演示模式）"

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

        # 二次思考：审批结束后先核对执行结果，再给出收尾结论（更像真实智能体）
        async for think_event in self._stream_thinking(
            ctx,
            event,
            speed,
            message_id="m_think_done",
            thought="审批已结束：先核对工具执行结果与产物是否就绪，再整理收尾结论。",
        ):
            yield think_event

        async for delta_event in self._stream_message(ctx, event, conclusion, speed, "m_done"):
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
        cost = round(tokens / 1_000_000 * 7.5, 6)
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

    # ---------- 模板判定与「怎么想」 ----------
    def _decide_template(self, ctx: RunContext, facts: dict[str, Any]) -> tuple[str, str]:
        """素材里有周报要素才用周报骨架；没有就换摘要，别硬把散文凑成周报。"""
        if not facts:
            return "weekly", f"工作周报（{week_label()}）"
        if (facts.get("signals") or {}).get("weekly"):
            return "weekly", f"工作周报（{week_label()}）"
        return "summary", f"素材摘要（{now_iso()[:10]}）"

    def _facts_thought(self, facts: dict[str, Any], template: str) -> str:
        totals = facts.get("totals") or {}
        line = (
            f"脚本读完了：{int(totals.get('files') or 0)} 份素材、"
            f"正文 {int(totals.get('paragraphs') or 0)} 段、"
            f"{int(totals.get('chars') or 0):,} 字"
        )
        if totals.get("images"):
            line += f"，内嵌图片 {int(totals['images'])} 张"
        if totals.get("tables"):
            line += f"，表格 {int(totals['tables'])} 张"
        lines = [line + "。"]
        captions: list[str] = []
        for item in facts.get("files") or []:
            for caption in item.get("figures") or []:
                text = str(caption).strip()
                if text and text not in captions:
                    captions.append(text)
        if captions:
            lines.append(
                "图注是「" + "」「".join(captions[:4]) + "」，素材是图文混排，不是数据稿。"
            )
        if template == "summary":
            lines.append(
                "全文没有「本周进展 / 关键数据 / 风险 / 计划」这类周报要素，"
                "硬套周报只能编，改用「文件摘要」：摘要 → 要点 → 素材构成 → 来源引用。"
            )
        else:
            lines.append(
                "素材里有进展与计划线索，按周报骨架走：摘要 → 本周进展 → 关键数据 → 风险 → 下周计划。"
            )
        lines.append("成文只用素材里的句子和脚本统计出的数字；素材没写的，文档里就写没写。")
        return "\n".join(lines)

    def _facts_brief(self, facts: dict[str, Any], template: str) -> str:
        totals = facts.get("totals") or {}
        brief = (
            f"脚本解析完成：{int(totals.get('files') or 0)} 份素材、"
            f"{int(totals.get('paragraphs') or 0)} 段正文、{int(totals.get('chars') or 0):,} 字"
        )
        if totals.get("images"):
            brief += f"、{int(totals['images'])} 张内嵌图片"
        if totals.get("tables"):
            brief += f"、{int(totals['tables'])} 张表格"
        brief += "。"
        if template == "summary":
            brief += (
                "素材里没有周报要素（进展 / 数据 / 风险 / 计划），硬凑只会写空话，"
                "所以改用「文件摘要」模板，按原文段落和真实结构出稿。"
            )
        else:
            brief += "素材里有周报要素，按周报骨架成文，缺的章节会如实标注「素材未涉及」。"
        return brief

    # ---------- 内部工具 ----------
    async def _stream_thinking(
        self,
        ctx: RunContext,
        event: Any,
        speed: float,
        message_id: str = "m_think",
        thought: str | None = None,
    ) -> AsyncIterator[EngineEvent]:
        """思考过程流（v1.2）：先于正文下发，让用户看到「怎么想」再看到结果。"""
        if thought is None:
            thought = THINKING_TEMPLATE.format(
                uploads=len(ctx.uploads),
                fmt=format_label(ctx.output_format),
            )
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
                ),
            )
            # 节奏刻意放慢（约 1.4s）：太快会让用户看不到思考过程。
            if speed > 0:
                await asyncio.sleep(speed * 1.2)
        yield EngineEvent(
            THINKING_COMPLETED,
            event(
                THINKING_COMPLETED,
                message_id=message_id,
                content=thought,
                elapsed_ms=int((time.perf_counter() - started) * 1000),
            ),
        )

    async def _stream_message(
        self,
        ctx: RunContext,
        event: Any,
        text: str,
        speed: float,
        message_id: str,
    ) -> AsyncIterator[EngineEvent]:
        step = 7
        for index, start in enumerate(range(0, len(text), step)):
            yield EngineEvent(
                MESSAGE_DELTA,
                event(
                    MESSAGE_DELTA,
                    message_id=message_id,
                    delta=text[start : start + step],
                    index=index,
                ),
            )
            if speed > 0:
                await asyncio.sleep(speed * 0.6)
        yield EngineEvent(
            MESSAGE_COMPLETED, event(MESSAGE_COMPLETED, message_id=message_id, content=text)
        )

    def _plan(self, tool_ctx: ToolContext, statuses: dict[str, str]) -> list[dict[str, str]]:
        tool_ctx.todos = [
            {"id": tid, "content": content, "status": statuses.get(tid, "pending")}
            for tid, content in PLAN_TEMPLATE
        ]
        return tool_ctx.todos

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
                summary = str(result.get("_summary") or f"已执行 {name}")
            except Exception as exc:
                error = {"code": "TOOL_ERROR", "message": str(exc)[:500] or "工具执行异常"}
                summary = f"工具执行失败：{error['message']}"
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
        if subagent_status:
            data["subagent"] = {**SUBAGENT_DOC, "status": subagent_status}
        return data, result

    def _needs_approval(self, ctx: RunContext, tool_name: str) -> bool:
        """按本轮审批策略判断：mock 只催化生成动作，但仍要尊重 always_ask / all_allow。"""
        return needs_approval(
            mode=ctx.approval_mode,
            tool_name=tool_name,
            risk="high",
            approval_tools=self.approval_tools,
        )

    async def _wait_for_approval(
        self, ctx: RunContext, approval_id: str
    ) -> AsyncIterator[tuple[Decision | None, bool]]:
        """等待审批决议；每 15s 产出一个心跳标记，最终产出 (decision, False)。"""
        timeout = float(ctx.settings.approval_timeout_seconds)
        deadline = time.monotonic() + max(1.0, timeout)
        pending: asyncio.Task[Decision | None] = asyncio.create_task(
            ctx.approval_gate.wait(approval_id, timeout)
        )
        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    yield None, False
                    return
                done, _ = await asyncio.wait({pending}, timeout=min(15.0, remaining))
                if pending in done:
                    yield pending.result(), False
                    return
                yield None, True
        finally:
            if not pending.done():
                pending.cancel()

    @staticmethod
    async def _pause(speed: float, factor: float) -> None:
        if speed > 0:
            await asyncio.sleep(speed * factor)
