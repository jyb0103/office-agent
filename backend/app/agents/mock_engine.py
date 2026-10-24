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
from .engine_protocol import EngineEvent, RunContext

logger = get_logger("app.agents.mock_engine")

PLAN_TEMPLATE = [
    ("t1", "读取上传材料"),
    ("t2", "提炼周报要点"),
    ("t3", "生成报告产物"),
    ("t4", "发送邮件草稿（需审批）"),
]

SUBAGENT_DOC = {
    "id": "doc_agent",
    "name": "文档智能体",
    "role": "读取素材、按模板成文、生成报告文件",
}

# 思考过程模板（v1.2 thinking.* 事件）：按素材数与产物格式生成一段「怎么想」
THINKING_TEMPLATE = (
    "我先理解任务目标与约束；"
    "检测到 {uploads} 份上传素材，先读取并提炼关键信息；"
    "再按周报结构（摘要/进展/数据/风险/计划）组织内容；"
    "最后生成 {fmt} 文件，邮件草稿会停下来等你确认。"
)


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
            mail=ctx.mail,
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
            "我先读取你上传的素材，然后按周报模板成文；"
            f"生成 {format_label(ctx.output_format)} 后会停下来，等你确认邮件发送。"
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

        title = f"工作周报（{week_label()}）"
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

        doc_data, doc_result = await self._call_tool(
            ctx,
            event,
            tool_ctx,
            "doc.generate_report",
            {"title": title, "template": "weekly", "format": ctx.output_format},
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
            ),
        )
        await self._pause(speed, 2)

        yield EngineEvent(
            PLAN_UPDATED,
            event(
                PLAN_UPDATED,
                todos=self._plan(
                    tool_ctx,
                    {"t1": "completed", "t2": "completed", "t3": "completed", "t4": "in_progress"},
                ),
            ),
        )

        draft = self._draft_mail(tool_ctx, artifact.filename)
        preview = {
            "to": draft["to"],
            "subject": draft["subject"],
            "body_preview": draft["body"][:120],
            "impact": "将写入 mock 发件箱，不会真实外发",
        }
        approval = await ctx.approval_gate.create(
            ctx.thread_id, ctx.run_id, "mail.send", preview, {"args": draft}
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
                tool="mail.send",
                risk=Risk.HIGH.value,
                message="即将发送邮件，请确认（mock 模式不会真实外发）",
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
            {"approval_id": approval.id, "tool": "mail.send", "decision": decision.value}
        ]

        if decision is Decision.APPROVED:
            mail_args = {
                "to": draft["to"],
                "subject": draft["subject"],
                "body": draft["body"],
                "attachment": artifact.path,
            }
            mail_data, _ = await self._call_tool(ctx, event, tool_ctx, "mail.send", mail_args)
            yield EngineEvent(TOOL_FINISHED, mail_data)
            conclusion = (
                "周报已生成并完成审批，邮件已写入 mock 发件箱（未真实外发）。"
                f"产物：{artifact.filename}"
            )
            status = RunStatus.COMPLETED
            plan_statuses = {"t4": "completed"}
        else:
            yield EngineEvent(
                TOOL_FINISHED,
                event(
                    TOOL_FINISHED,
                    tool="mail.send",
                    ok=False,
                    risk=Risk.HIGH.value,
                    summary="已跳过邮件发送（用户拒绝），运行正常结束",
                    duration_ms=0,
                    input=sanitize(
                        {
                            "to": draft["to"],
                            "subject": draft["subject"],
                            "attachment": artifact.filename,
                        }
                    ),
                    output={"skipped": True, "reason": "approval_rejected", "external_send": False},
                    artifact_id=None,
                    error={"code": "TOOL_ERROR", "message": "用户拒绝发送，已跳过"},
                ),
            )
            conclusion = f"已按你的选择取消发送，周报草稿已保存。产物：{artifact.filename}"
            status = RunStatus.REJECTED
            plan_statuses = {"t4": "cancelled"}
        if ctx.degraded:
            conclusion += "（本次运行使用演示模式）"

        yield EngineEvent(
            PLAN_UPDATED,
            event(
                PLAN_UPDATED,
                todos=self._plan(
                    tool_ctx,
                    {
                        "t1": "completed",
                        "t2": "completed",
                        "t3": "completed",
                        **plan_statuses,
                    },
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
            THINKING_COMPLETED, event(THINKING_COMPLETED, message_id=message_id, content=thought)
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

    def _draft_mail(self, tool_ctx: ToolContext, artifact_name: str) -> dict[str, str]:
        title = f"本周周报（{week_label()}）"
        body = (
            "你好：\n\n"
            f"本周进展与关键数据见附件《{artifact_name}》。摘要如下：\n"
            f"{(tool_ctx.llm_text or tool_ctx.material_text or '材料未提供具体进展。')[:120]}\n\n"
            "如需调整请回复。\n"
        )
        return {"to": tool_ctx.settings.mail_to, "subject": title, "body": body}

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
