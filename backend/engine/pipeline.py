"""确定性主链路管线（mock / 真实模型共用同一骨架）。

事件顺序严格按 docs/events.md：
run.started
  -> message.delta* -> message.completed
  -> plan.updated（4 条 todos，逐步更新）
  -> tool.finished(file.list)
  -> tool.finished(file.read)
  -> tool.finished(doc.generate_report)
  -> artifact.ready
  -> approval.required           # 挂起等待审批（SSE 连接保持打开）
     批准 -> tool.finished(mail.send, ok=true)
     拒绝 -> tool.finished(mail.send, ok=false, skipped=true)
     超时 -> run.failed(APPROVAL_TIMEOUT)
  -> plan.updated
  -> message.delta* -> message.completed（结论）
  -> run.completed(status=completed|rejected, tokens/cost_cny/elapsed_ms/artifact_ids/approvals)

真实模型只负责正文措辞；结构、审批与事件顺序仍由本管线确定性控制。
"""

from __future__ import annotations

import asyncio
import inspect
import time
from typing import Any, AsyncIterator

from ..utils import count_chars, now_iso, sanitize, week_label
from ..tools.registry import ToolContext, get_tool
from . import approvals as approval_hub

# 计划模板（4 条，前端按 id 更新状态）
PLAN_TEMPLATE = [
    ("t1", "读取上传材料"),
    ("t2", "提炼周报要点"),
    ("t3", "生成 DOCX 周报"),
    ("t4", "发送邮件草稿（需审批）"),
]


# 子智能体卡片（前端可选字段：契约允许追加字段，旧前端忽略）
SUBAGENT_DOC = {
    "id": "doc_agent",
    "name": "文档智能体",
    "role": "读取素材、按模板成文、生成 DOCX",
}


def _ev(ctx: ToolContext, **data: Any) -> dict:
    """SSE data 统一带 version + run_id（+ 可选 trace_id）。"""
    payload = {"version": 1, "run_id": ctx.run_id}
    if ctx.trace_id:
        payload["trace_id"] = ctx.trace_id
    payload.update(data)
    return payload


def _plan(ctx: ToolContext, statuses: dict[str, str]) -> list[dict]:
    ctx.todos = [
        {"id": tid, "content": content, "status": statuses.get(tid, "pending")}
        for tid, content in PLAN_TEMPLATE
    ]
    return ctx.todos


async def _pause(ctx: ToolContext, speed: float, factor: float = 1.0) -> None:
    if speed > 0:
        await asyncio.sleep(speed * factor)


async def _stream_message(
    ctx: ToolContext, text: str, speed: float, message_id: str
) -> AsyncIterator[dict]:
    """逐片推送 message.delta，最后补 message.completed。"""
    step = 7  # 每片字数：既能看到流式，又不至于事件过多
    index = 0
    for start in range(0, len(text), step):
        delta = text[start : start + step]
        yield {"event": "message.delta", "data": _ev(ctx, message_id=message_id, delta=delta, index=index)}
        index += 1
        await _pause(ctx, speed, 0.6)
    yield {"event": "message.completed", "data": _ev(ctx, message_id=message_id, content=text)}


async def _run_tool(
    ctx: ToolContext,
    name: str,
    args: dict | None = None,
    subagent_status: str | None = None,
) -> tuple[dict, dict]:
    """执行工具并返回 (事件 data, 原始结果)。异常转结构化错误，运行不中断。"""
    args = args or {}
    spec = get_tool(name)
    started = time.perf_counter()
    if spec is None:
        duration = 0
        error = {"code": "TOOL_ERROR", "message": f"工具未注册：{name}"}
        result: dict = {}
        ok = False
        summary = error["message"]
        risk = "low"
    else:
        risk = spec.risk
        try:
            result = spec.fn(ctx, **args)
            if inspect.isawaitable(result):
                result = await result
            if not isinstance(result, dict):
                result = {"value": result, "ok": True}
            ok = bool(result.get("ok", True))
            summary = str(result.get("_summary") or f"已执行 {name}")
            error = None
        except Exception as exc:  # noqa: BLE001 - 工具异常必须转为结构化错误
            ok = False
            result = {}
            error = {"code": "TOOL_ERROR", "message": str(exc)[:500] or "工具执行异常"}
            summary = f"工具执行失败：{error['message']}"
        duration = int((time.perf_counter() - started) * 1000)

    output = {
        k: sanitize(v) for k, v in result.items() if not str(k).startswith("_")
    }
    data = _ev(
        ctx,
        tool=name,
        ok=ok,
        risk=risk,
        summary=summary,
        duration_ms=duration,
        input=sanitize(args),
        output=output,
        artifact_id=output.get("artifact_id"),
    )
    if not ok and error:
        data["error"] = error
    if subagent_status:
        data["subagent"] = {**SUBAGENT_DOC, "status": subagent_status}
    return data, result


def _draft_mail(ctx: ToolContext) -> dict:
    """邮件草稿（也是审批卡 preview）。收件人固定为占位地址，不写死真实个人信息。"""
    title = f"工作周报（{week_label()}）"
    artifact_name = ""
    for aid in ctx.artifact_ids:
        art = ctx.repo.get_artifact(aid) if ctx.repo else None
        if art:
            artifact_name = art.filename
            title = f"本周周报（{week_label()}）"
            break
    body = (
        "你好：\n\n"
        f"本周进展与关键数据见附件《{artifact_name or '周报.docx'}》。"
        "摘要如下：\n"
        f"{(ctx.llm_text or ctx.material_text or '材料未提供具体进展。')[:120]}\n\n"
        "如需调整请回复。\n"
    )
    return {
        "to": getattr(ctx.settings, "mail_to", "me@example.com"),
        "subject": title,
        "body": body,
    }


async def run_pipeline(
    ctx: ToolContext, agent: Any, user_message: str, force_mock: bool = False
) -> AsyncIterator[dict]:
    """主链路。yield {"event": name, "data": {...}}；心跳 yield {"comment": "ping"}。"""
    started = time.perf_counter()
    speed = float(getattr(ctx.settings, "mock_model_speed", 0.0))

    # ---- 0. 真实模型探测（仅配置了真实模型才探测；失败即降级，不影响主链路） ----
    if not force_mock and agent.llm.configured:
        available, _reason = await agent.llm.probe()
        if available:
            ctx.mode = "real"
            agent.degraded = False
        else:
            ctx.mode = "mock"
            ctx.degraded = True
            agent.degraded = True  # 让 /api/health 反映降级状态
    else:
        ctx.mode = "mock"
        ctx.degraded = False

    # ---- 1. run.started ----
    yield {
        "event": "run.started",
        "data": _ev(
            ctx,
            thread_id=ctx.thread_id,
            mode=ctx.mode,
            model=agent.llm.model_name if ctx.mode == "real" else "mock-scripted",
            started_at=now_iso(),
            degraded=ctx.degraded,
        ),
    }

    # ---- 2. 开场说明（流式） ----
    opening = "我先读取你上传的素材，然后按周报模板成文；生成 DOCX 后会停下来，等你确认邮件发送。"
    if ctx.degraded:
        opening += "（模型不可用，已切换演示模式）"
    async for event in _stream_message(ctx, opening, speed, "m_open"):
        yield event
    ctx.repo.add_message(ctx.thread_id, "assistant", opening, ctx.run_id)

    # ---- 3. 初始计划（4 条） ----
    todos = _plan(ctx, {"t1": "in_progress"})
    yield {"event": "plan.updated", "data": _ev(ctx, todos=todos)}
    await _pause(ctx, speed, 2)

    # ---- 4. file.list ----
    list_data, list_result = await _run_tool(ctx, "file.list", {})
    yield {"event": "tool.finished", "data": list_data}
    await _pause(ctx, speed, 2)

    # ---- 5. 计划：t1 完成 / t2 进行中 ----
    todos = _plan(ctx, {"t1": "completed", "t2": "in_progress"})
    yield {"event": "plan.updated", "data": _ev(ctx, todos=todos)}

    # ---- 6. file.read ----
    read_data, read_result = await _run_tool(
        ctx, "file.read", {}, subagent_status="running"
    )
    yield {"event": "tool.finished", "data": read_data}
    await _pause(ctx, speed, 2)

    # ---- 6.1 真实模型：生成摘要正文（失败则降级 mock 文案） ----
    title = f"工作周报（{week_label()}）"
    if ctx.mode == "real":
        try:
            ctx.llm_text = await agent.llm.generate_report_body(
                ctx.material_text or user_message, title
            )
        except Exception:  # noqa: BLE001 - 模型失败只降级
            ctx.llm_text = ""
            ctx.degraded = True

    # ---- 7. 计划：t2 完成 / t3 进行中 ----
    todos = _plan(ctx, {"t1": "completed", "t2": "completed", "t3": "in_progress"})
    yield {"event": "plan.updated", "data": _ev(ctx, todos=todos)}

    # ---- 8. doc.generate_report ----
    doc_data, doc_result = await _run_tool(
        ctx,
        "doc.generate_report",
        {"title": title, "template": "weekly"},
        subagent_status="done",
    )
    yield {"event": "tool.finished", "data": doc_data}

    # ---- 9. artifact.ready ----
    artifact = None
    if doc_result.get("artifact_id"):
        artifact = ctx.repo.get_artifact(str(doc_result["artifact_id"]))
    if artifact is None:
        # 工具失败：不中断主流程，但后续没有产物可发；直接走失败收尾
        yield {
            "event": "run.failed",
            "data": _ev(
                ctx,
                error={
                    "code": "TOOL_ERROR",
                    "message": "文档生成失败，无法继续",
                    "retryable": True,
                },
                degraded=ctx.degraded,
                elapsed_ms=int((time.perf_counter() - started) * 1000),
            ),
        }
        _persist_summary(
            ctx, status="failed", tokens=0, cost=0.0,
            elapsed_ms=int((time.perf_counter() - started) * 1000), approvals=[],
        )
        return

    yield {
        "event": "artifact.ready",
        "data": _ev(
            ctx,
            artifact_id=artifact.id,
            type=artifact.type,
            filename=artifact.filename,
            size=artifact.size,
            download_url=f"/api/artifacts/{artifact.id}/download",
            preview_url=f"/api/artifacts/{artifact.id}/preview",
        ),
    }
    await _pause(ctx, speed, 2)

    # ---- 10. 计划：t3 完成 / t4 进行中 ----
    todos = _plan(ctx, {"t1": "completed", "t2": "completed", "t3": "completed", "t4": "in_progress"})
    yield {"event": "plan.updated", "data": _ev(ctx, todos=todos)}

    # ---- 11. 审批：mail.send 高风险，挂起等待 ----
    draft = _draft_mail(ctx)
    preview = {
        "to": draft["to"],
        "subject": draft["subject"],
        "body_preview": draft["body"][:120],
        "impact": "将写入 mock 发件箱，不会真实外发",
    }
    approval = ctx.repo.create_approval(
        thread_id=ctx.thread_id,
        run_id=ctx.run_id,
        tool="mail.send",
        payload=preview,
        extra={"args": draft},
    )
    waiter = approval_hub.register(approval.id, ctx.thread_id, ctx.run_id, "mail.send")
    yield {
        "event": "approval.required",
        "data": _ev(
            ctx,
            approval_id=approval.id,
            tool="mail.send",
            risk="high",
            message="即将发送邮件，请确认（mock 模式不会真实外发）",
            preview=preview,
        ),
    }

    decision: str | None = None
    try:
        deadline = time.monotonic() + max(
            1.0, float(agent.settings.approval_timeout_seconds)
        )
        while not waiter.event.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                decision = None
                break
            try:
                # 分段等待：每 15s 发一次 SSE 注释心跳，防止反代/浏览器断开长连接
                await asyncio.wait_for(waiter.event.wait(), timeout=min(15.0, remaining))
            except asyncio.TimeoutError:
                yield {"comment": "ping"}
        if waiter.event.is_set():
            decision = waiter.decision
    finally:
        # 客户端断线/取消时也清理等待器，避免内存泄漏
        approval_hub.unregister(approval.id)

    base_elapsed = int((time.perf_counter() - started) * 1000)

    # ---- 12. 审批超时 ----
    if decision is None:
        ctx.repo.mark_approval_extra(approval.id, {"timed_out": True})
        tokens, cost = _usage(ctx)
        yield {
            "event": "run.failed",
            "data": _ev(
                ctx,
                error={
                    "code": "APPROVAL_TIMEOUT",
                    "message": (
                        f"审批超过 {int(agent.settings.approval_timeout_seconds)} 秒未处理，"
                        "运行已终止"
                    ),
                    "retryable": True,
                },
                degraded=ctx.degraded,
                elapsed_ms=base_elapsed,
            ),
        }
        _persist_summary(ctx, "failed", tokens, cost, base_elapsed, [], decision=None)
        return

    approvals_record = [
        {"approval_id": approval.id, "tool": "mail.send", "decision": decision}
    ]

    # ---- 13. 审批结果落地 ----
    if decision == "approved":
        mail_args = {
            "to": draft["to"],
            "subject": draft["subject"],
            "body": draft["body"],
            "attachment": artifact.path,
        }
        mail_data, _ = await _run_tool(ctx, "mail.send", mail_args)
        yield {"event": "tool.finished", "data": mail_data}
        conclusion = (
            f"周报已生成并完成审批，邮件已写入 mock 发件箱（未真实外发）。"
            f"产物：{artifact.filename}"
        )
        status = "completed"
        plan_statuses = {"t4": "completed"}
    else:
        yield {
            "event": "tool.finished",
            "data": _ev(
                ctx,
                tool="mail.send",
                ok=False,
                risk="high",
                summary="已跳过邮件发送（用户拒绝），运行正常结束",
                duration_ms=0,
                input=sanitize(
                    {"to": draft["to"], "subject": draft["subject"], "attachment": artifact.filename}
                ),
                output={"skipped": True, "reason": "approval_rejected", "external_send": False},
                artifact_id=None,
                error={"code": "TOOL_ERROR", "message": "用户拒绝发送，已跳过"},
            ),
        }
        conclusion = f"已按你的选择取消发送，周报草稿已保存。产物：{artifact.filename}"
        status = "rejected"
        plan_statuses = {"t4": "cancelled"}
    if ctx.degraded:
        conclusion += "（本次运行使用演示模式）"

    # ---- 14. 计划收尾 ----
    todos = _plan(
        ctx,
        {
            "t1": "completed",
            "t2": "completed",
            "t3": "completed",
            **plan_statuses,
        },
    )
    yield {"event": "plan.updated", "data": _ev(ctx, todos=todos)}

    # ---- 15. 结论（流式）+ 运行完成 ----
    async for event in _stream_message(ctx, conclusion, speed, "m_done"):
        yield event
    ctx.repo.add_message(ctx.thread_id, "assistant", conclusion, ctx.run_id)

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    tokens, cost = _usage(ctx)
    yield {
        "event": "run.completed",
        "data": _ev(
            ctx,
            status=status,
            tokens=tokens,
            cost_cny=cost,
            elapsed_ms=elapsed_ms,
            artifact_ids=list(ctx.artifact_ids),
            approvals=approvals_record,
            degraded=ctx.degraded,
        ),
    }
    _persist_summary(ctx, status, tokens, cost, elapsed_ms, approvals_record, decision)


async def _wait_for_decision(
    ctx: ToolContext, waiter: approval_hub.ApprovalWaiter, timeout_seconds: float
) -> str | None:
    """保留的工具函数：纯等待决议（不带心跳），供非 SSE 场景复用。"""
    deadline = time.monotonic() + max(1.0, float(timeout_seconds))
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        if waiter.event.is_set():
            return waiter.decision
        try:
            await asyncio.wait_for(waiter.event.wait(), timeout=min(15.0, remaining))
        except asyncio.TimeoutError:
            continue
        if waiter.event.is_set():
            return waiter.decision


def _usage(ctx: ToolContext) -> tuple[int, float]:
    """mock 用量估算：按文本量折算 token，成本按 7.5 元/百万 token。"""
    chars = sum(count_chars(m.content) for m in ctx.repo.list_messages(ctx.thread_id, False))
    if ctx.material_text:
        chars += count_chars(ctx.material_text)
    tokens = max(320, int(chars / 1.2) + 200 * (len(ctx.artifact_ids) + 1))
    cost = round(tokens / 1_000_000 * 7.5, 4)
    return tokens, cost


def _persist_summary(
    ctx: ToolContext,
    status: str,
    tokens: int,
    cost: float,
    elapsed_ms: int,
    approvals: list[dict],
    decision: str | None = None,
) -> None:
    """run 摘要写入 messages.role='run_summary'，供 /audit 汇总。"""
    summary = {
        "run_id": ctx.run_id,
        "started_at": ctx.started_at,
        "finished_at": now_iso(),
        "status": status,
        "tokens": tokens,
        "cost_cny": cost,
        "elapsed_ms": elapsed_ms,
        "approvals": approvals,
        "artifacts": [
            {
                "artifact_id": a.id,
                "type": a.type,
                "filename": a.filename,
            }
            for a in ctx.repo.list_artifacts(ctx.thread_id, run_id=ctx.run_id)
        ],
        "degraded": ctx.degraded,
        "mode": ctx.mode,
        "message": (ctx.repo.list_messages(ctx.thread_id, False) or [None])[-1].content[:120]
        if ctx.repo.list_messages(ctx.thread_id, False)
        else "",
    }
    ctx.repo.add_message(
        ctx.thread_id,
        "run_summary",
        json_dumps_safe(summary),
        ctx.run_id,
        extra=summary,
    )


def json_dumps_safe(data: dict) -> str:
    import json

    return json.dumps(data, ensure_ascii=False)
