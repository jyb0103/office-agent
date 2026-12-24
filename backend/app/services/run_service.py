"""运行服务：SSE 事件持久化、审批挂起、取消/重试、断线重放、审计导出。

架构：生产者任务（engine.run → 持久化 → 队列/广播）+ SSE 消费者生成器。
取消 = 取消生产者任务 → 生产者落库 run.cancelled 帧 → 队列收到该帧后结束流。
"""

from __future__ import annotations

import asyncio
import contextlib
import csv
import io
import json
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from ..agents.engine_protocol import (
    EngineEvent,
    RunContext,
    normalize_approval_mode,
    normalize_reasoning_effort,
)
from ..agents.model_router import ModelUnavailableError
from ..agents.runtime import AgentRuntime
from ..core import call_journal
from ..core.config import Settings
from ..core.errors import AppError, ErrorCode
from ..core.events import (
    CONTEXT_COMPACTED,
    MESSAGE_COMPLETED,
    MESSAGE_DELTA,
    RUN_CANCELLED,
    RUN_COMPLETED,
    RUN_FAILED,
    TERMINAL_EVENTS,
    THINKING_DELTA,
    build_event,
)

#: 只推流、不落库的事件。
#:
#: 为什么：这类事件是「逐句增量」，一轮几十上百条，每条一次事务。而
#: `message.completed` / `thinking.completed` 都带完整 content，前端收到完成帧
#: 直接整体覆盖（`run-events.ts` 里 delta 是 `content + delta`，completed 是
#: `content = event.content`）——重建、刷新、补发都不依赖中间帧。
#:
#: 用真实库量过：run_events 24375 行里 17764 行是 delta（73%），单轮最多 230 条。
#: 不落库后行数和事务数同步砍掉这 73%，SSE 推流路径上不再等磁盘。
#:
#: seq 仍然照常自增，所以库里的 seq 会跳号。前端去重用的是 `seq <= lastSeq`
#: （`useWorkbench.ts`），跳号无影响。
LIVE_ONLY_EVENTS = frozenset({MESSAGE_DELTA, THINKING_DELTA})

# 历史工具回放只带展示要用的字段：网页正文、代码输出不进会话详情。
_WEB_SEARCH_RESULT_LIMIT = 10  # 与 web.search 的 count 上限一致，实时/历史同口径
_WEB_RESULT_FIELDS = (
    "ref",
    "title",
    "url",
    "canonical_url",
    "domain",
    "snippet",
    "published_at",
    "source_tier",
    "source_label",
    "source_kind",
    "source_scope",
    "source_scope_label",
)
_WEB_FETCH_FIELDS = (
    "title",
    "url",
    "canonical_url",
    "domain",
    "published_at",
    "source_tier",
    "source_label",
    "source_kind",
    "source_scope",
    "source_scope_label",
    "format",
    "pages",
    "chars",
)


def _compact_tool_output(tool: str, output: Any) -> dict[str, Any]:
    """工具输出裁剪成历史展示所需的最小集合。"""
    if not isinstance(output, dict):
        return {}
    if tool in {"web.search", "web_search"}:
        results = output.get("results")
        compact_results = []
        if isinstance(results, list):
            for item in results[:_WEB_SEARCH_RESULT_LIMIT]:
                if isinstance(item, dict):
                    compact_results.append({k: item.get(k) for k in _WEB_RESULT_FIELDS if item.get(k) is not None})
        return {
            "query": output.get("query"),
            "engine": output.get("engine"),
            # 历史回放里每行要显示「官方 N 条」：这是判断来源质量最直接的一个数，
            # 两个整型字段的代价可以忽略，裁掉就再也补不回来。
            "total": output.get("total"),
            "authoritative_count": output.get("authoritative_count"),
            "results": compact_results,
        }
    if tool in {"web.fetch", "web_fetch"}:
        return {k: output.get(k) for k in _WEB_FETCH_FIELDS if output.get(k) is not None}
    if tool == "skill.open":
        # 右栏「技能」分组和历史回放要靠 name/title 识别当时用了哪个技能；
        # 正文（body）体积大且属于提示词内容，依旧不进历史。
        return {
            key: output.get(key)
            for key in ("name", "title", "already_opened")
            if output.get(key) is not None
        }
    if tool == "mcp.servers":
        # 只留「有没有配、哪几台」，命令与超时属于本机配置，不回传给前端。
        # 界面要靠 enabled 判断这一行值不值得显示：没配 MCP 时的空转不该占位。
        servers = output.get("servers")
        names = (
            [str(item.get("name")) for item in servers if isinstance(item, dict) and item.get("name")]
            if isinstance(servers, list)
            else []
        )
        return {"enabled": bool(output.get("enabled")), "servers": names}
    return {}
from ..core.logging import bind_log_context, get_logger, reset_log_context
from ..core.utils import new_id, now_iso
from ..domain.entities import Artifact, Run, RunEventEntity, Thread, UploadInfo
from ..domain.enums import MessageRole, RunStatus
from ..domain.media import KIND_IMAGE, KIND_VIDEO, media_kind
from ..domain.ports import (
    ApprovalRepository,
    ArtifactRepository,
    MessageRepository,
    RunEventRepository,
    RunRepository,
)
from .approval_service import ApprovalService
from .artifact_service import ArtifactService, UploadInput
from .conversation_service import ConversationService
from .project_service import MAX_STAGE_BYTES, ProjectService
from .prompt_packs import PromptPackService
from .settings_service import SettingsService
from .thread_service import ThreadService
from .title_suggester import suggest_title
from .usage_service import run_usage

logger = get_logger("app.services.run")


@dataclass(frozen=True)
class RetryTarget:
    """重试/重新生成要复原的现场：任务文本 + 当时带的附件（否则重试会多带一屋子旧素材）。"""

    thread_id: str
    message: str
    attachment_ids: list[str] = field(default_factory=list)


@dataclass
class RunChunk:
    seq: int | None
    event: str | None
    data: dict[str, Any] = field(default_factory=dict)
    comment: str | None = None


@dataclass
class _ActiveRun:
    """一次运行的生产者句柄。

    「用户显式按了停止」这个标记必须跟着这次运行的生产者走，而不是放进按 run_id
    索引的共享集合：否则断流触发的 cancel 与 API 的 cancel 交错时，后写入的
    集合成员会把一次已经跑完/正在按完成收尾的运行误判成用户取消。
    """

    task: asyncio.Task[None] | None = None
    explicit_cancel: bool = False


class RunService:
    #: 每个 SSE 订阅者 / 主消费者队列的上限。增量帧（delta / thinking / 注释）满了就丢，
    #: 关键帧（落库事件与终态）满了就挤掉最旧的一帧——慢客户端不能把生产者无限拖住，
    #: 更不能把终态帧弄丢；丢掉的持久化事件断线后用 Last-Event-ID 还能从库里重放。
    SSE_QUEUE_MAXSIZE = 256
    #: 断线续传时轮询 run_events 的间隔（秒）：跨 worker 收不到本地广播时靠它补齐。
    RESUME_POLL_INTERVAL = 0.5
    RESUME_PING_INTERVAL = 15.0

    def __init__(
        self,
        settings: Settings,
        runtime: AgentRuntime,
        threads: ThreadService,
        messages: MessageRepository,
        runs: RunRepository,
        events: RunEventRepository,
        artifacts: ArtifactRepository,
        approvals: ApprovalRepository,
        approval_service: ApprovalService,
        artifact_service: ArtifactService,
        settings_service: SettingsService,
        projects: ProjectService | None = None,
        prompt_packs: PromptPackService | None = None,
    ):
        self.settings = settings
        self.runtime = runtime
        self.threads = threads
        self.messages = messages
        self.runs = runs
        self.events = events
        self.artifacts = artifacts
        self.approvals = approvals
        self.approval_service = approval_service
        self.artifact_service = artifact_service
        self.settings_service = settings_service
        self.projects = projects
        self.prompt_packs = prompt_packs or PromptPackService()
        # 一轮请求的「规范化 → 附件归属 → 上下文计划」全在这一层，run 只负责编排
        self.conversation = ConversationService(settings, messages, artifacts)
        self._broker: dict[str, set[asyncio.Queue[RunChunk | None]]] = {}
        #: 活跃生产者句柄（run_id -> _ActiveRun）；由 _produce 的 finally 负责移除，
        #: 这样「运行已取消但生产者还在收尾」的窗口里 cancel() 仍能看到它。
        self._active: dict[str, _ActiveRun] = {}
        # 标题还是自动生成、可以再优化的会话（用户手动改过名的不在此列）
        self._auto_title_threads: set[str] = set()

    # ---------- 发起运行（SSE） ----------
    def ensure_model_ready(self, mode_override: str | None = None) -> None:
        """发送门禁：现在没有能用的模型（真实引擎下没 Key / 没地址）时直接拒。

        前端靠 /health 的 model_ready 先拦一道；这里是后端兜底——没有这条，
        没配 Key 也能跑出 mock 假数据，用户还以为真模型在工作。
        演示模式（model_ready 恒 True，或显式 mode=mock）不受影响。

        路由层必须在开 SSE 之前调它：start() 是异步生成器，等它跑到一半再抛
        AppError，响应头已经发出，只能以断流收场（连 400 都给不出来）。
        """
        if not self.settings.model_ready and mode_override != "mock":
            raise AppError(
                ErrorCode.BAD_REQUEST,
                "还没有可用的模型：先在「设置 → 模型与 Key」里添加 Key，或切换到演示模式",
            )

    async def start(
        self,
        thread_id: str,
        message: str,
        *,
        trace_id: str = "",
        mode_override: str | None = None,
        output_format: str | None = None,
        project_id: str | None = None,
        project_files: list[str] | None = None,
        approval_mode: str | None = None,
        attachment_ids: list[str] | None = None,
        doc_style: dict[str, Any] | None = None,
        locale: str | None = None,
        reasoning_effort: str | None = None,
    ) -> AsyncIterator[RunChunk]:
        thread = self.threads.get(thread_id)
        response_language = "en" if str(locale or "").strip().lower().startswith("en") else "zh"
        effort = normalize_reasoning_effort(reasoning_effort)
        approval_rules = self.settings_service.approval_rules()
        engine_pref = self.settings.engine_kind
        # 路由层开流前已查过；这里再查一次防的是绕过路由直调 start 的调用方
        self.ensure_model_ready(mode_override)
        selection = await self.runtime.prepare_engine(
            force_mock=(mode_override == "mock") or engine_pref == "mock",
            approval_tools=self.runtime.tools.approval_tools(approval_rules),
        )
        # 项目素材先入会话（会成为本轮 uploads 的一部分），再做上下文装配
        project, staged_note = self._stage_project(thread_id, project_id, project_files)
        turn = self.conversation.prepare(thread_id, message, attachment_ids=attachment_ids)
        if not turn.message:
            raise AppError(ErrorCode.BAD_REQUEST, "message 不能为空")
        if self.threads.ensure_title(thread_id, turn.message):
            self._auto_title_threads.add(thread_id)
        uploads = turn.uploads
        effective_format = self._resolve_output_format(output_format, uploads)
        prompt_extra = self.prompt_packs.render(turn.message)
        # R86：用户只写一句「做个…宣传PPT/视频」也能拿到完整制作 brief（页数/版式/图片去重/
        # 统一淡入淡出/事实核查/主题事实卡）；修改指令与长提示词不会被改题，长提示词仅补硬规则。
        auto_brief = ""
        try:
            from .prompt_enhancer import auto_brief_for_run

            auto_brief = auto_brief_for_run(
                turn.message,
                output_format=effective_format,
                context={"files": [str(getattr(item, "filename", "") or "") for item in uploads]},
            )
        except Exception as exc:  # noqa: BLE001 - 增强失败绝不阻断正常运行
            logger.warning("自动提示词增强失败，按原始提示词继续：%s", exc)
        if auto_brief:
            prompt_extra = f"{prompt_extra}\n\n{auto_brief}".strip()
        if staged_note:
            prompt_extra = f"{prompt_extra}\n\n{staged_note}".strip()
        run_id = new_id("r")
        ctx_tokens = bind_log_context(trace_id=trace_id, run_id=run_id)
        run = Run(
            id=run_id,
            thread_id=thread_id,
            status=RunStatus.RUNNING.value,
            mode=selection.mode,
            engine=selection.engine.name,
            provider=selection.provider,
            model=selection.model,
            started_at=now_iso(),
            extra={"reasoning_effort": effort, "auto_brief": bool(auto_brief)},
        )
        self.runs.add(run)
        # 用户消息带上本轮附件快照：重试、审计、历史回放都靠它还原现场
        self.conversation.record_user(turn, run_id, attachment_ids=attachment_ids)
        self.threads.touch(thread_id)
        queue: asyncio.Queue[RunChunk | None] = asyncio.Queue(maxsize=self.SSE_QUEUE_MAXSIZE)
        self._broker[run_id] = set()
        ctx = RunContext(
            thread_id=thread_id,
            run_id=run_id,
            trace_id=trace_id,
            message=turn.message,
            mode=selection.mode,
            model=selection.model,
            degraded=selection.degraded,
            settings=self.settings,
            messages=self.messages,
            artifacts=self.artifacts,
            approvals=self.approvals,
            storage=self.runtime.storage,
            approval_gate=self.approval_service,
            tools=self.runtime.tools,
            approval_tools=selection_approval_tools(selection, self.runtime),
            uploads=uploads,
            output_format=effective_format,
            prompt_extra=prompt_extra,
            project=project,
            approval_mode=normalize_approval_mode(approval_mode),
            reasoning_effort=effort,
            history=turn.plan.messages,
            context_summary=turn.plan.summary,
            context_meta=turn.plan.meta(),
            doc_style=dict(doc_style or {}),
            delivered=self._delivered_files(thread_id),
            response_language=response_language,
        )
        logger.info(
            "运行开始 mode=%s engine=%s thread=%s auto_brief=%s",
            selection.mode,
            selection.engine.name,
            thread_id,
            bool(auto_brief),
            extra={
                "event": "run_started",
                "thread_id": thread_id,
                "run_id": run_id,
                "auto_brief": bool(auto_brief),
            },
        )
        active = _ActiveRun()
        producer = asyncio.create_task(
            self._produce(run, ctx, selection, queue, active), name=f"run:{run_id}"
        )
        active.task = producer
        self._active[run_id] = active
        _ = thread  # 仅用于存在性校验
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                yield item
        finally:
            # 客户端断流（切到别的页面 / 刷新 / 关标签）只代表这一个订阅者走了，
            # 不是「用户点了停止」：生产者继续在后台把这一轮跑完并落库，用户回到
            # 会话时由 resume() 续上事件。真正取消只走 cancel() 显式接口。
            # 之前这里 producer.cancel() 会把 RUNNING 记成 cancelled，切个页面回来
            # 就看到「已中断 · 这一轮没有跑完」。
            # 这里也不能 _close_broker(run_id)：那会把其他订阅者（含 resume 补流）
            # 一并掐断；生产者收尾时自己会关闭 broker。
            # 无消费者期间 _push 写的是有界队列（SSE_QUEUE_MAXSIZE），增量帧会丢弃，
            # 不会无限堆积、也不会反过来阻塞生产者的模型调用。
            _ = producer
            reset_log_context(ctx_tokens)

    async def _produce(
        self,
        run: Run,
        ctx: RunContext,
        selection: Any,
        queue: asyncio.Queue[RunChunk | None],
        active: _ActiveRun,
    ) -> None:
        # 账本归口：这条 task 里发生的所有模型调用（理解层 + 主循环 + 收尾的
        # 自动标题）都记到这次运行名下。ContextVar 随 create_task 一起复制，
        # 并发跑两个会话也不会串账。
        scope_token = call_journal.bind_scope(run_id=run.id, thread_id=run.thread_id)
        seq = 0
        terminal = False
        answered = False
        # 引擎已经交出 run.completed（终态帧本身可能还在等自动标题这一步）
        completed_event_seen = False
        try:
            # 压缩过上下文就先报一声：前端可忽略，排障时要能看出「模型看到的历史被裁过」
            if ctx.context_meta.get("dropped_turns"):
                seq += 1
                compacted = EngineEvent(
                    CONTEXT_COMPACTED,
                    build_event(run.id, CONTEXT_COMPACTED, **ctx.context_meta),
                )
                self._persist_event(run.id, seq, compacted)
                chunk = RunChunk(seq, compacted.event, compacted.data)
                self._publish(run.id, chunk)
                self._push(queue, chunk)
            async for engine_event in selection.engine.run(ctx):
                if engine_event.comment:
                    chunk = RunChunk(None, None, comment=engine_event.comment)
                    self._push(queue, chunk)
                    continue
                if engine_event.event == RUN_COMPLETED:
                    completed_event_seen = True
                    # 先定标题再推终态帧：前端收到 run.completed 就会停读并刷新列表，
                    # 若放在推流后面，命名还没完成就断流，列表只能看到中文截断标题。
                    # 注意：这一步是 await，取消可能在这里插进来，所以上面先记下
                    # completed_event_seen，收尾时不能把已完成的一轮记成用户取消。
                    await self._retitle_if_auto(ctx)
                seq += 1
                entity = RunEventEntity(
                    run_id=run.id,
                    seq=seq,
                    event=engine_event.event,
                    data=engine_event.data,
                    created_at=now_iso(),
                )
                # 增量帧只走推流，不进 run_events（见 LIVE_ONLY_EVENTS 的说明）。
                if entity.event not in LIVE_ONLY_EVENTS:
                    self.events.append(entity)
                chunk = RunChunk(seq=seq, event=engine_event.event, data=engine_event.data)
                self._publish(run.id, chunk)
                self._push(queue, chunk)
                if (
                    engine_event.event == MESSAGE_COMPLETED
                    and str(engine_event.data.get("channel") or "") == "reply"
                ):
                    # 正式回复已经落库并推给前端：此后断流不算「没跑完」
                    answered = True
                if engine_event.event in TERMINAL_EVENTS:
                    terminal = True
                    self._finish_run(run, engine_event, selection.mode)
            if not terminal:
                failed = self._internal_failure(run, "运行意外结束")
                seq += 1
                self._persist_event(run.id, seq, failed)
                chunk = RunChunk(seq, failed.event, failed.data)
                self._publish(run.id, chunk)
                self._push(queue, chunk)
        except asyncio.CancelledError:
            task = asyncio.current_task()
            if task is not None:
                task.uncancel()
            # 先看库里的真实状态：如果这次运行已经是终态（例如终态帧刚落完库、
            # 或者已被启动恢复标记过），取消只是迟到的信号，不能覆盖已有结局。
            current = self.runs.get(run.id)
            if current is not None and current.status != RunStatus.RUNNING.value:
                logger.info(
                    "运行已处于终态，忽略迟到的取消信号 run_id=%s status=%s",
                    run.id,
                    current.status,
                    extra={"event": "run_cancel_ignored", "run_id": run.id},
                )
                return
            if answered and (not active.explicit_cancel or completed_event_seen):
                # 正式答复已经完整发出去了（或引擎已交出 run.completed，只差收尾），
                # 这次断流/取消只是页面关了或客户端收工，不能把一次跑完的运行记成
                # 「取消」——那会把它记成 0 tokens，审计对不上账。
                done = EngineEvent(
                    RUN_COMPLETED,
                    build_event(
                        run.id,
                        RUN_COMPLETED,
                        status=RunStatus.COMPLETED.value,
                        **self._engine_usage_fields(selection, ctx, run),
                    ),
                )
                seq = max(seq, self.events.max_seq(run.id)) + 1
                self._persist_event(run.id, seq, done)
                self._finish_run(run, done, selection.mode)
                logger.info(
                    "答复已发出，断流按完成收尾 run_id=%s",
                    run.id,
                    extra={"event": "run_closed_after_reply", "run_id": run.id},
                )
                return
            logger.info("运行被取消 run_id=%s", run.id, extra={"event": "run_cancelled"})
            seq = max(seq, self.events.max_seq(run.id)) + 1
            cancelled = EngineEvent(
                RUN_CANCELLED,
                build_event(
                    run.id,
                    RUN_CANCELLED,
                    reason="cancelled_by_user",
                    degraded=ctx.degraded,
                ),
            )
            self._persist_event(run.id, seq, cancelled)
            chunk = RunChunk(seq, cancelled.event, cancelled.data)
            self._publish(run.id, chunk)
            self._push(queue, chunk)
            self._finish_cancelled(run)
            self._cancel_pending_approvals(run)
        except Exception as exc:
            logger.exception("运行异常 run_id=%s", run.id)
            failed = self._failure_from_exception(run, exc)
            seq = max(seq, self.events.max_seq(run.id)) + 1
            self._persist_event(run.id, seq, failed)
            chunk = RunChunk(seq, failed.event, failed.data)
            self._publish(run.id, chunk)
            self._push(queue, chunk)
        finally:
            # 只移除属于自己的句柄：同一 run_id 的新句柄不能被旧生产者误删
            if self._active.get(run.id) is active:
                self._active.pop(run.id, None)
            call_journal.reset(scope_token)
            self._enqueue(queue, None)
            self._close_broker(run.id)

    async def _retitle_if_auto(self, ctx: RunContext) -> None:
        """首轮结束后用模型把自动标题换成更贴题的名字（失败就保留原样）。"""
        thread_id = ctx.thread_id
        if thread_id not in self._auto_title_threads:
            return
        self._auto_title_threads.discard(thread_id)
        try:
            title = await suggest_title(
                self.runtime.router,
                ctx.message,
                [upload.filename for upload in ctx.uploads],
                language=ctx.response_language,
            )
            if not title:
                return
            applied = self.threads.apply_auto_title(thread_id, title)
            if applied:
                logger.info(
                    "会话自动命名 thread=%s title=%s",
                    thread_id,
                    applied,
                    extra={"event": "thread_auto_renamed"},
                )
        except Exception:  # 命名失败不影响运行结果
            logger.warning("会话自动命名异常 thread=%s", thread_id, exc_info=True)

    # ---------- 取消 / 重试 ----------
    async def cancel(self, run_id: str, *, reason: str = "cancelled_by_user") -> dict[str, Any]:
        run = self.get_run(run_id)
        if run.status != RunStatus.RUNNING.value:
            return {
                "run_id": run_id,
                "cancelled": False,
                "status": run.status,
                "idempotent": True,
            }
        active = self._active.get(run_id)
        producer = active.task if active is not None else None
        if active is not None and producer is not None and not producer.done():
            # 记在本次运行的句柄上（不是全局集合）：「是用户按了停止」只影响这次
            # 生产者收尾，不会被另一次断流/重复取消的写入时机串改。
            active.explicit_cancel = True
            producer.cancel()
            await asyncio.wait({producer}, timeout=5.0)
        elif active is not None and producer is not None:
            # 句柄还在但生产者已结束（还没走到 finally 清理）：以它落库的终态为准，
            # 不要绕过它再写一条 run.cancelled 覆盖已经完成的结果。
            refreshed = self.runs.get(run_id)
            return {
                "run_id": run_id,
                "cancelled": bool(refreshed and refreshed.status == RunStatus.CANCELLED.value),
                "status": refreshed.status if refreshed else run.status,
                "idempotent": True,
            }
        else:
            # 进程内没有活跃生产者（例如服务重启后）：补一条 run.cancelled 事件
            seq = self.events.max_seq(run_id) + 1
            cancelled = EngineEvent(
                RUN_CANCELLED,
                build_event(run_id, RUN_CANCELLED, reason=reason, degraded=False),
            )
            self._persist_event(run_id, seq, cancelled)
            self._finish_cancelled(run)
            self._cancel_pending_approvals(run)
        refreshed = self.runs.get(run_id)
        is_cancelled = bool(refreshed and refreshed.status == RunStatus.CANCELLED.value)
        if is_cancelled and refreshed is not None:
            self._cancel_pending_approvals(refreshed)
        return {
            "run_id": run_id,
            # 若生产者收尾时按「已完成」落库（终态帧已发），就不能谎报取消成功
            "cancelled": is_cancelled,
            "status": refreshed.status if refreshed else RunStatus.CANCELLED.value,
            "idempotent": False,
        }

    def validate_attachments(self, thread_id: str, attachment_ids: list[str] | None) -> None:
        """发起前校验附件归属：拼错 id 直接 400，别让模型拿着空素材跑一整轮。"""
        missing = self.conversation.missing_attachments(thread_id, attachment_ids)
        if missing:
            raise AppError(
                ErrorCode.BAD_REQUEST,
                f"附件不属于该会话或已被删除：{'、'.join(missing[:3])}",
            )
        # 识别中的素材还不能用：此时它的文字是空的，放进去模型只能看到文件名，
        # 然后「凭空总结」。宁可让用户多等一会儿，也不要给一份编出来的纪要。
        #
        # 图片 / 视频是例外：视觉模型直接看原图或关键帧，不依赖 OCR / 转写。
        # 它们慢（首次加载模型要几十秒）不应该把「这张图是什么、这段画面怎么改」
        # 也卡住；识别完成后文字仍会补进素材文本。视频转写没就绪时，媒体提示会
        # 明确写「音轨转写暂无」，模型只能描述画面，不能编对话。
        pending = [
            upload.filename
            for upload in self.conversation.uploads_for(thread_id, attachment_ids)
            if upload.status == "processing"
            and media_kind(upload.ext) not in (KIND_IMAGE, KIND_VIDEO)
        ]
        if pending:
            raise AppError(
                ErrorCode.BAD_REQUEST,
                f"{'、'.join(pending[:3])} 还在识别中，识别完成后会自动出现在素材里，"
                "稍等一下再发（不用重新上传）",
                details={"pending": pending},
            )

    def retry_message(self, run_id: str) -> RetryTarget:
        """取原 run 的用户任务消息与当时附件，供 retry/regenerate 复原现场。"""
        run = self.get_run(run_id)
        messages = [
            message
            for message in self.messages.list_by_thread(run.thread_id)
            if message.run_id == run.id and message.role == MessageRole.USER.value
        ]
        if not messages:
            raise AppError(ErrorCode.BAD_REQUEST, "原始任务消息缺失，无法重试（请重新发起任务）")
        original = messages[-1]
        return RetryTarget(
            thread_id=run.thread_id,
            message=original.content,
            attachment_ids=self.conversation.attachments_of_run(run.id, run.thread_id),
        )

    def regenerate_source(self, artifact: Artifact) -> RetryTarget:
        if artifact.type == "upload":
            raise AppError(ErrorCode.BAD_REQUEST, "上传素材不支持重新生成")
        if not artifact.run_id:
            raise AppError(ErrorCode.BAD_REQUEST, "该产物没有关联运行，无法重新生成")
        return self.retry_message(artifact.run_id)

    # ---------- 查询 / 重放 ----------
    def get_run(self, run_id: str) -> Run:
        run = self.runs.get(run_id)
        if run is None:
            raise AppError(ErrorCode.NOT_FOUND, f"运行不存在：{run_id}")
        return run

    def list_runs(
        self,
        thread_id: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        page = max(1, page)
        page_size = max(1, min(page_size, 100))
        offset = (page - 1) * page_size
        # 分页下推到 SQL（含 status 过滤），不再 list_recent(2000) 后在内存切片
        total = self.runs.count(thread_id=thread_id, status=status)
        runs = (
            self.runs.list_by_thread(thread_id, limit=page_size, offset=offset, status=status)
            if thread_id
            else self.runs.list_recent(limit=page_size, offset=offset, status=status)
        )
        return {
            "runs": [self.usage_public(run) for run in runs],
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    def list_by_thread(self, thread_id: str) -> list[Run]:
        return self.runs.list_by_thread(thread_id)

    def thinking_by_thread(self, thread_id: str) -> list[dict[str, Any]]:
        """把本会话每一轮的思考事件捞回来，供刷新/切会话后重建。

        思考没有写进 messages 表——它本来就不是对话正文。但 run_events 是
        完整留存的，所以历史页只要按 run 读 `thinking.completed`，就能把
        深度思考原文和「思路」微输出原样还原，而不是刷新一次就消失。
        """
        entries: list[dict[str, Any]] = []
        for run in self.runs.list_by_thread(thread_id):
            for entity in self.events.list_after(run.id, limit=10000):
                if entity.event != "thinking.completed":
                    continue
                data = entity.data or {}
                kind = data.get("kind")
                if kind not in {"reasoning", "micro", "decision", "ask", "error"}:
                    continue
                content = str(data.get("content") or "").strip()
                if not content:
                    continue
                entries.append(
                    {
                        "run_id": run.id,
                        "message_id": data.get("message_id"),
                        "kind": kind,
                        "content": content,
                        "step_index": data.get("step_index"),
                        "started_at": data.get("started_at"),
                        "ended_at": data.get("ended_at"),
                        "created_at": entity.created_at,
                        "seq": entity.seq,
                    }
                )
        entries.sort(key=lambda item: (item["created_at"], item["seq"]))
        return entries

    def tools_by_thread(self, thread_id: str) -> list[dict[str, Any]]:
        """把本会话每一轮的工具调用捞回来，供刷新后还原明细与网页来源。

        与思考同一套思路：不另建表，直接读 run_events 里的 `tool.finished`。
        只裁剪出展示字段，网页正文/代码输出不随会话详情回传。
        """
        entries: list[dict[str, Any]] = []
        for run in self.runs.list_by_thread(thread_id):
            for entity in self.events.list_after(run.id, limit=10000):
                if entity.event != "tool.finished":
                    continue
                data = entity.data or {}
                tool = str(data.get("tool") or "").strip()
                if not tool:
                    continue
                output = _compact_tool_output(tool, data.get("output"))
                entries.append(
                    {
                        "run_id": run.id,
                        "tool": tool,
                        "ok": bool(data.get("ok")),
                        "skipped": bool(data.get("skipped")),
                        "risk": str(data.get("risk") or "low"),
                        "summary": str(data.get("summary") or ""),
                        "duration_ms": int(data.get("duration_ms") or 0),
                        "input": data.get("input") if isinstance(data.get("input"), dict) else {},
                        "output": output,
                        "artifact_id": data.get("artifact_id"),
                        "error": data.get("error") if isinstance(data.get("error"), dict) else None,
                        "step": data.get("step"),
                        "created_at": entity.created_at,
                        "seq": entity.seq,
                    }
                )
        entries.sort(key=lambda item: (item["created_at"], item["seq"]))
        for item in entries:
            item.pop("seq", None)
        return entries

    def events_json(self, run_id: str, after: int = 0) -> list[dict[str, Any]]:
        self.get_run(run_id)
        return [
            {
                "seq": event.seq,
                "event": event.event,
                "data": event.data,
                "created_at": event.created_at,
            }
            for event in self.events.list_after(run_id, after_seq=max(0, after))
        ]

    async def resume(self, run_id: str, after: int = 0) -> AsyncIterator[RunChunk]:
        """断线续传：先补库里的历史事件，再边等本地广播边轮询数据库。

        轮询这一路是为了跨 worker：run 可能在 worker A 上跑，SSE 连接却落在
        worker B（本地 `_broker` 里没有这个 run 的广播）。两者都按 seq 去重，
        所以本地广播及时到达时不会重复输出，慢半拍时也能在轮询间隔内补齐。
        """
        run = self.get_run(run_id)
        queue: asyncio.Queue[RunChunk | None] | None = None
        if run.status == RunStatus.RUNNING.value:
            queue = self._subscribe(run_id)
        last_seq = max(0, after)
        try:
            for event in self.events.list_after(run_id, after_seq=last_seq):
                last_seq = event.seq
                yield RunChunk(event.seq, event.event, event.data)
            if queue is None:
                return
            loop = asyncio.get_running_loop()
            last_ping = loop.time()
            while True:
                timed_out = False
                try:
                    item = await asyncio.wait_for(
                        queue.get(), timeout=self.RESUME_POLL_INTERVAL
                    )
                except TimeoutError:
                    timed_out = True
                    item = None
                if not timed_out:
                    if item is None:
                        # 本地生产者收尾：把最后可能还没轮询到的持久化事件补完再结束
                        for event in self.events.list_after(run_id, after_seq=last_seq):
                            last_seq = event.seq
                            yield RunChunk(event.seq, event.event, event.data)
                        return
                    if item.seq is not None and item.seq <= last_seq:
                        continue
                    if item.seq is not None:
                        last_seq = item.seq
                    last_ping = loop.time()
                    yield item
                    continue

                # 本地队列空闲 / 没有广播：从库里补事件（跨 worker 的唯一通道）
                fresh = self.events.list_after(run_id, after_seq=last_seq)
                for event in fresh:
                    last_seq = event.seq
                    yield RunChunk(event.seq, event.event, event.data)
                if fresh:
                    last_ping = loop.time()
                    continue
                state = self.runs.get(run_id)
                if state is None or state.status != RunStatus.RUNNING.value:
                    return
                now = loop.time()
                if now - last_ping >= self.RESUME_PING_INTERVAL:
                    yield RunChunk(None, None, comment="ping")
                    last_ping = now
        finally:
            self._unsubscribe(run_id, queue)

    # ---------- 审计 / 导出 ----------
    def audit(self, thread_id: str) -> dict[str, Any]:
        thread = self.threads.get(thread_id)
        runs = self.runs.list_by_thread(thread_id)
        approvals = self.approval_service.list_by_thread(thread_id)
        artifacts = self.artifacts.list(thread_id=thread_id)
        runs_payload = [self._audit_run(run, approvals, artifacts) for run in runs]
        return {
            "thread_id": thread.id,
            "thread_title": thread.title,
            "runs": runs_payload,
            "approvals": [self.approval_service.public(item) for item in approvals],
            "artifacts": [self.artifact_service.metadata(item) for item in artifacts],
        }

    def _audit_run(
        self,
        run: Run,
        approvals: list[Any],
        artifacts: list[Artifact],
    ) -> dict[str, Any]:
        extra = run.extra or {}
        return {
            "run_id": run.id,
            "started_at": run.started_at,
            "finished_at": run.finished_at,
            "status": run.status,
            "mode": run.mode,
            "engine": run.engine,
            "provider": run.provider,
            "model": run.model,
            "tokens": run.tokens,
            # 按现价重算：run 上存的是当时那版价格表算出来的钱，改价后会跟用量页对不上
            "cost_cny": run_usage(run)["cost_cny"],
            "elapsed_ms": int(extra.get("elapsed_ms", 0)),
            "error_code": run.error_code,
            "degraded": bool(extra.get("degraded", False)),
            # 调用回执：请求 id 是拿去向供应商控制台对账的凭据。
            # 只回传最近几条，审计列表不需要整份明细。
            "request_ids": _request_ids(extra),
            "calls": _usage_int(extra, "calls"),
            "verified_calls": _usage_int(extra, "verified_calls"),
            # 供应商实际跑的模型名。配置名（deepseek-chat）与官方回执
            # （deepseek-flash）可能不同，控制台按回执名归类账单，
            # 两边名字对不上常常被误读成「根本没调用」。
            "provider_model": _provider_model(extra),
            "approvals": [
                {
                    "approval_id": approval.id,
                    "tool": approval.tool,
                    "decision": approval.decision,
                    "decided_at": approval.decided_at,
                }
                for approval in approvals
                if approval.run_id == run.id
            ],
            "artifacts": [
                {
                    "artifact_id": artifact.id,
                    "type": artifact.type,
                    "filename": artifact.filename,
                }
                for artifact in artifacts
                if artifact.run_id == run.id
            ],
        }

    def export_audit(
        self, fmt: str = "json", thread_id: str | None = None
    ) -> tuple[bytes, str, str]:
        fmt = fmt.lower()
        if fmt not in ("json", "csv"):
            raise AppError(ErrorCode.BAD_REQUEST, "format 只能是 json 或 csv")
        records: list[dict[str, Any]] = []
        # 线程与 run 都分批取（每批 200），避免一次性把 1000×500 行读进内存
        for thread in self._iter_export_threads(thread_id):
            approvals = self.approval_service.list_by_thread(thread.id)
            artifacts = self.artifacts.list(thread_id=thread.id, limit=1000)
            for run in self._iter_thread_runs(thread.id):
                record = self._audit_run(run, approvals, artifacts)
                record["thread_id"] = thread.id
                record["thread_title"] = thread.title
                records.append(record)
        stamp = now_iso()[:19].replace(":", "").replace("-", "")
        if fmt == "json":
            payload = {
                "exported_at": now_iso(),
                "thread_id": thread_id,
                "runs": records,
            }
            content = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
            return content, f"audit_{stamp}.json", "application/json"
        buffer = io.StringIO()
        fields = [
            "run_id",
            "thread_id",
            "thread_title",
            "started_at",
            "finished_at",
            "status",
            "mode",
            "engine",
            "provider",
            "model",
            "provider_model",
            "tokens",
            "cost_cny",
            "elapsed_ms",
            "error_code",
            "approvals",
            "artifacts",
        ]
        writer = csv.DictWriter(buffer, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()

        def _csv_safe(value: Any) -> Any:
            # 防 CSV 公式注入：会话标题 / 文件名以 = + - @ 开头时 Excel 会当公式执行
            if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
                return "'" + value
            return value

        for record in records:
            row = {key: _csv_safe(value) for key, value in record.items() if key in fields}
            row["approvals"] = _csv_safe(
                "; ".join(f"{item['tool']}:{item['decision']}" for item in record["approvals"])
            )
            row["artifacts"] = _csv_safe("; ".join(item["filename"] for item in record["artifacts"]))
            writer.writerow(row)
        return (
            buffer.getvalue().encode("utf-8-sig"),
            f"audit_{stamp}.csv",
            "text/csv",
        )

    def usage_public(self, run: Run) -> dict[str, Any]:
        return {
            "run_id": run.id,
            "thread_id": run.thread_id,
            "status": run.status,
            "mode": run.mode,
            "engine": run.engine,
            "provider": run.provider,
            "model": run.model,
            "tokens": run.tokens,
            "cost_cny": run.cost_cny,
            "started_at": run.started_at,
            "finished_at": run.finished_at,
            "error_code": run.error_code,
            "extra": run.extra,
        }

    # ---------- 内部 ----------
    # 审计导出批次：线程与 run 都按页拉取，避免全量常驻内存
    _EXPORT_BATCH = 200

    def _iter_export_threads(self, thread_id: str | None) -> Iterator[Thread]:
        if thread_id:
            thread = self.threads.get(thread_id)
            if thread is not None:
                yield thread
            return
        offset = 0
        while True:
            batch = self.threads.threads.list(limit=self._EXPORT_BATCH, offset=offset)
            if not batch:
                return
            yield from batch
            if len(batch) < self._EXPORT_BATCH:
                return
            offset += len(batch)

    def _iter_thread_runs(self, thread_id: str) -> Iterator[Run]:
        offset = 0
        while True:
            batch = self.runs.list_by_thread(thread_id, limit=self._EXPORT_BATCH, offset=offset)
            if not batch:
                return
            yield from batch
            if len(batch) < self._EXPORT_BATCH:
                return
            offset += len(batch)

    def _persist_event(self, run_id: str, seq: int, event: EngineEvent) -> None:
        if event.event in LIVE_ONLY_EVENTS:
            return
        self.events.append(
            RunEventEntity(
                run_id=run_id,
                seq=seq,
                event=event.event,
                data=event.data,
                created_at=now_iso(),
            )
        )

    def _uploads(self, thread_id: str, attachment_ids: list[str] | None = None) -> list[UploadInfo]:
        """会话素材（保留了老签名：不传 attachment_ids 就是全量，行为与改造前一致）。"""
        return self.conversation.uploads_for(thread_id, attachment_ids)

    def _delivered_files(self, thread_id: str, limit: int = 8) -> list[dict[str, Any]]:
        """本会话最近交付过的产物（只给文件名，正文让模型自己 file.read）。

        用户说「你自己斟酌」「看着办」时，指的是在手上这版继续改；模型看不到这份清单，
        就会当成一次新任务从零再产一份，产物里于是多出一串 `X(2)`、`X(3)`。
        """
        try:
            # 仓储约定：列表按最近创建倒序。直接取 offset=0 的前 limit 条就是最近产物；
            # 以前先 count 再 offset=total-limit 会在倒序列表上取到最旧的那一批。
            rows = self.artifacts.list(
                thread_id=thread_id,
                exclude_type="upload",
                limit=limit,
                offset=0,
            )
        except Exception:
            return []
        return [
            {"filename": row.filename, "type": row.type, "created_at": row.created_at}
            for row in rows
        ]

    @staticmethod
    def _resolve_output_format(requested: str | None, uploads: list[UploadInfo]) -> str:
        """产物格式优先级：用户显式选择 > 首个上传素材格式 > docx。"""
        from ..tools.builtin.doc import DEFAULT_OUTPUT_FORMAT, OUTPUT_FORMATS

        if requested:
            normalized = requested.strip().lower()
            if normalized in OUTPUT_FORMATS:
                return normalized
        for upload in uploads:
            ext = (upload.ext or "").strip().lower().lstrip(".")
            if ext in OUTPUT_FORMATS:
                return ext
        return DEFAULT_OUTPUT_FORMAT

    def _stage_project(
        self, thread_id: str, project_id: str | None, project_files: list[str] | None
    ) -> tuple[dict[str, Any] | None, str]:
        """把选中项目的文档加进本次运行的素材，并给出一段提示词说明。

        为什么要暂存而不是让 Agent 直接读目录：file_read 只认会话素材（上传目录），
        直接放开任意路径读写等于把用户整块磁盘交给模型。这里由服务端做白名单搬运，
        Agent 仍然只看到「素材」，路径越界由 ProjectService 拦住。
        """
        if not project_id or self.projects is None:
            return None, ""
        project, paths = self.projects.staging_paths(project_id, project_files)
        existing = {item.filename for item in self._uploads(thread_id)}
        available: list[str] = []
        for path in paths:
            if path.name in existing:
                available.append(path.name)
                continue
            try:
                data = path.read_bytes()
            except OSError:
                continue
            if len(data) > MAX_STAGE_BYTES:
                logger.warning("项目文件过大，跳过 file=%s", path.name)
                continue
            try:
                self.artifact_service.upload_many(
                    thread_id, [UploadInput(filename=path.name, content_type=None, data=data)]
                )
            except AppError as exc:
                # 单个文件解析失败（加密 PDF / 损坏 xlsx）不该拖垮整轮任务
                logger.warning("项目文件加入素材失败 file=%s err=%s", path.name, exc.message)
                continue
            available.append(path.name)
        if available:
            detail = f"本轮已加入 {len(available)} 个文件作为素材：" + "、".join(available[:12])
            if len(available) > 12:
                detail += f" 等 {len(available)} 个"
        else:
            detail = "项目里暂时没有可用的文档素材。"
        note = (
            f"【当前项目】{project['name']}（{project['path']}）。{detail}。"
            "需要项目里的其它文件时先告诉用户要读哪个，不要遍历项目目录以外的位置。"
        )
        return project, note

    @staticmethod
    def _engine_usage_fields(
        selection: Any, ctx: RunContext, run: Run | None = None
    ) -> dict[str, Any]:
        """断流收尾补一份用量：路由器的累计快照还在，别把跑完的一次记成 0。"""
        router = getattr(selection.engine, "router", None)
        snapshot = getattr(router, "usage_snapshot", None)
        usage: dict[str, Any] = {}
        if callable(snapshot):
            with contextlib.suppress(Exception):
                usage = dict(snapshot())
        elapsed_ms = 0
        if run is not None and run.started_at:
            with contextlib.suppress(ValueError):
                started = datetime.fromisoformat(run.started_at)
                elapsed_ms = int((datetime.now(started.tzinfo) - started).total_seconds() * 1000)
        return {
            "tokens": int(usage.get("total_tokens") or 0),
            "cost_cny": float(usage.get("cost_cny") or 0.0),
            "elapsed_ms": elapsed_ms,
            "artifact_ids": [],
            "approvals": [],
            "degraded": ctx.degraded,
            "engine": selection.engine.name,
            "model": ctx.model,
            "stop_reason": "stream_closed",
            "usage": usage,
        }

    def _finish_run(self, run: Run, engine_event: EngineEvent, mode: str = "") -> None:
        data = engine_event.data
        tokens, cost = self._usage_metrics(data)
        if engine_event.event == RUN_COMPLETED:
            run.status = str(data.get("status") or RunStatus.COMPLETED.value)
            run.tokens = tokens
            run.cost_cny = cost
            # fallback 后记录"实际主要供应商"（run.started 语义不变，仍用启动探测值）
            run.provider = self._actual_provider(data, run.provider, mode)
        elif engine_event.event == RUN_FAILED:
            run.status = RunStatus.FAILED.value
            run.tokens = tokens
            run.cost_cny = cost
            run.error_code = str((data.get("error") or {}).get("code") or "INTERNAL")
        else:  # run.cancelled（v1.1）
            run.status = RunStatus.CANCELLED.value
        run.finished_at = now_iso()
        run.extra = {
            **run.extra,
            "elapsed_ms": int(data.get("elapsed_ms", 0)),
            "degraded": bool(data.get("degraded", False)),
            "artifact_ids": list(data.get("artifact_ids", [])),
            "approvals": list(data.get("approvals", [])),
            "usage": data.get("usage", {}),
        }
        self.runs.update(run)
        logger.info(
            "运行结束 status=%s tokens=%s elapsed_ms=%s",
            run.status,
            run.tokens,
            run.extra.get("elapsed_ms"),
            extra={"event": "run_finished", "run_id": run.id, "thread_id": run.thread_id},
        )

    def _finish_cancelled(self, run: Run) -> None:
        run.status = RunStatus.CANCELLED.value
        run.finished_at = now_iso()
        run.extra = {
            **run.extra,
            "elapsed_ms": 0,
            "degraded": False,
            "reason": "cancelled_by_user",
        }
        self.runs.update(run)
        logger.info("运行取消 run_id=%s", run.id, extra={"event": "run_cancelled"})

    def _cancel_pending_approvals(self, run: Run) -> None:
        for approval in self.approvals.list_by_thread(run.thread_id, run.id):
            if approval.decision is None:
                self.approvals.update_extra(approval.id, {"cancelled": True})

    @staticmethod
    def _usage_metrics(data: dict[str, Any]) -> tuple[int, float]:
        """tokens/cost 以 run 上下文 usage 为准，缺失时回退事件顶层字段。"""
        raw_usage = data.get("usage")
        usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
        tokens = int(usage.get("total_tokens") or data.get("tokens") or 0)
        raw_cost = usage.get("cost_cny", data.get("cost_cny"))
        cost = float(raw_cost or 0.0)
        return tokens, cost

    @staticmethod
    def _actual_provider(data: dict[str, Any], fallback: str, mode: str) -> str:
        """实际主要供应商：事件 provider > usage.by_provider token 最多者 > fallback。"""
        explicit = str(data.get("provider") or "")
        raw_usage = data.get("usage")
        usage: dict[str, Any] = raw_usage if isinstance(raw_usage, dict) else {}
        groups = usage.get("by_provider") or []
        best_provider = ""
        best_tokens = -1
        for group in groups:
            if not isinstance(group, dict):
                continue
            total = int(group.get("input_tokens") or 0) + int(group.get("output_tokens") or 0)
            if total > best_tokens:
                best_tokens = total
                best_provider = str(group.get("provider") or "")
        if best_provider:
            return best_provider
        if explicit:
            return explicit
        if mode == "mock":
            return "mock"
        return fallback

    def _internal_failure(
        self,
        run: Run,
        message: str,
        *,
        code: str = "INTERNAL",
        retryable: bool = True,
    ) -> EngineEvent:
        data = build_event(
            run.id,
            RUN_FAILED,
            error={"code": code, "message": message, "retryable": retryable},
            degraded=False,
        )
        self._finish_run(run, EngineEvent(RUN_FAILED, data))
        return EngineEvent(RUN_FAILED, data)

    def _failure_from_exception(self, run: Run, exc: BaseException) -> EngineEvent:
        """把异常翻译成「前端能分档、用户看得懂」的失败事件。

        以前不管什么异常都写成 `INTERNAL / 服务内部错误 / retryable=True`：
        余额不足也这么说，还默认让用户点「继续」，点几次都一样。这里按
        模型路由那边留下的 attempts 分类，给出人话文案和不重试的判断。
        """
        categories: list[str] = []
        if isinstance(exc, ModelUnavailableError):
            categories = [str(item.get("category") or "") for item in exc.attempts]

        from ..providers.base import ProviderError, looks_like_billing  # 局部导入：避免模块环

        text = f"{exc} {getattr(exc, 'message', '')}"
        billing = "billing" in categories or looks_like_billing(text)

        if billing:
            return self._internal_failure(
                run,
                "模型账户余额不足，充值后可继续（设置 · 用量与额度 里能看余额）",
                code="BILLING",
                retryable=False,
            )
        if "auth" in categories:
            return self._internal_failure(
                run,
                "模型密钥无效或没有访问权限，检查设置里的 Key 后重试",
                code="AUTH",
                retryable=False,
            )
        if "unconfigured" in categories and len(categories) == len(getattr(exc, "attempts", [])):
            return self._internal_failure(
                run,
                "还没有配置可用的模型密钥，去设置里填一个",
                code="UNCONFIGURED",
                retryable=False,
            )
        if "rate_limit" in categories:
            return self._internal_failure(run, "上游限流了，稍等一会儿再试", code="RATE_LIMIT")
        if "timeout" in categories or "network" in categories:
            return self._internal_failure(run, "连不上模型服务，检查网络后再试", code="NETWORK")
        if "server" in categories:
            return self._internal_failure(run, "模型服务端出错了，稍后再试", code="SERVER")
        if isinstance(exc, ProviderError):
            return self._internal_failure(run, exc.message[:300] or "模型调用失败", code="PROVIDER")

        return self._internal_failure(run, str(exc)[:300] or "服务内部错误")

    def recover_orphaned_runs(self) -> int:
        """启动时收尾：上次进程退出时还在 RUNNING 的 run 已经没人继续跑了。

        不处理的话这些 run 会永远停在「运行中」，前端刷新后一直转圈、重试按钮
        也不出现。这里给它们补一条 run.failed（INTERRUPTED，可重试）并结束掉。
        """
        try:
            orphans = self.runs.list_recent(limit=1000, status=RunStatus.RUNNING.value)
        except Exception:  # 启动恢复失败不能挡住服务起来
            logger.warning("启动恢复：读取未完成运行失败", exc_info=True)
            return 0
        recovered = 0
        for run in orphans:
            if run.id in self._active:
                continue
            try:
                seq = self.events.max_seq(run.id) + 1
                failed = EngineEvent(
                    RUN_FAILED,
                    build_event(
                        run.id,
                        RUN_FAILED,
                        error={
                            "code": "INTERRUPTED",
                            "message": "服务重启，这次运行已中断；点击重试可以继续",
                            "retryable": True,
                        },
                        degraded=False,
                    ),
                )
                self._persist_event(run.id, seq, failed)
                self._finish_run(run, failed)
                self._cancel_pending_approvals(run)
            except Exception:
                logger.warning("启动恢复：收尾 run 失败 run_id=%s", run.id, exc_info=True)
                continue
            recovered += 1
            logger.info(
                "启动恢复：未完成运行已标记为中断 run_id=%s",
                run.id,
                extra={"event": "run_recovered", "run_id": run.id, "thread_id": run.thread_id},
            )
        return recovered

    @staticmethod
    def _enqueue(
        queue: asyncio.Queue[RunChunk | None],
        item: RunChunk | None,
        *,
        droppable: bool = False,
    ) -> bool:
        """向有界队列放一帧。

        队列满时：可丢的增量帧 / 注释直接丢弃（下一帧或完成帧会带完整内容）；
        关键帧则挤掉队首最旧的一帧再放入，保证终态事件不会被慢消费者弄丢，
        也不会反过来阻塞生产者的模型调用。
        """
        try:
            queue.put_nowait(item)
            return True
        except asyncio.QueueFull:
            if droppable:
                return False
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:  # pragma: no cover - 并发下极小窗口
                pass
            try:
                queue.put_nowait(item)
                return True
            except asyncio.QueueFull:  # pragma: no cover
                return False

    @classmethod
    def _push(
        cls, queue: asyncio.Queue[RunChunk | None], chunk: RunChunk
    ) -> None:
        droppable = chunk.comment is not None or chunk.event in LIVE_ONLY_EVENTS
        cls._enqueue(queue, chunk, droppable=droppable)

    def _publish(self, run_id: str, chunk: RunChunk) -> None:
        for queue in list(self._broker.get(run_id, set())):
            self._push(queue, chunk)

    def _subscribe(self, run_id: str) -> asyncio.Queue[RunChunk | None]:
        # 本地没有这个 run 的广播（例如它跑在另一个 worker 上）也要能订阅：
        # resume 会靠 DB 轮询把事件补齐，这里只负责创建一个有界等待队列。
        subscribers = self._broker.setdefault(run_id, set())
        queue: asyncio.Queue[RunChunk | None] = asyncio.Queue(
            maxsize=self.SSE_QUEUE_MAXSIZE
        )
        subscribers.add(queue)
        return queue

    def _unsubscribe(self, run_id: str, queue: asyncio.Queue[RunChunk | None] | None) -> None:
        if queue is None:
            return
        subscribers = self._broker.get(run_id)
        if subscribers is not None:
            subscribers.discard(queue)
            if not subscribers:
                self._broker.pop(run_id, None)

    def _close_broker(self, run_id: str) -> None:
        subscribers = self._broker.pop(run_id, set())
        for queue in subscribers:
            self._enqueue(queue, None)


def selection_approval_tools(selection: Any, runtime: AgentRuntime) -> list[str]:
    """当前选择的引擎使用的审批工具集合（与引擎构造时保持一致）。"""
    engine = selection.engine
    configured = getattr(engine, "approval_tools", None)
    if isinstance(configured, list):
        return list(configured)
    return list(runtime.approval_tools)


def _usage_of(extra: dict[str, Any]) -> dict[str, Any]:
    usage = extra.get("usage")
    return usage if isinstance(usage, dict) else {}


def _usage_int(extra: dict[str, Any], key: str) -> int:
    try:
        return int(_usage_of(extra).get(key) or 0)
    except (TypeError, ValueError):
        return 0


def _provider_model(extra: dict[str, Any]) -> str | None:
    """供应商回执里的真实模型名；没有回执就没有这个名字。"""
    by_provider = _usage_of(extra).get("by_provider")
    if isinstance(by_provider, list):
        for item in by_provider:
            if isinstance(item, dict) and item.get("model"):
                return str(item["model"])
    return None


def _request_ids(extra: dict[str, Any], limit: int = 3) -> list[str]:
    """最近几条外部调用的请求 id（新的在后）。没有回执的老数据返回空列表。"""
    detail = _usage_of(extra).get("calls_detail")
    if not isinstance(detail, list):
        return []
    ids = [
        str(item.get("request_id"))
        for item in detail
        if isinstance(item, dict) and item.get("request_id")
    ]
    return ids[-limit:]
