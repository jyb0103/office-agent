"""FastAPI 入口：接口契约见 docs/api.md，SSE 事件契约见 docs/events.md。

主链路：
POST /api/threads -> 上传 -> POST /runs/stream（SSE）-> approval.required 挂起
-> POST /approvals/{aid} -> 流继续 -> run.completed -> 下载/预览产物。

约定：所有 JSON 响应带 trace_id；错误体 {"trace_id","error":{"code","message"}}；
SSE 每帧 id/event/data/空行，data 带 version 与 run_id。
"""

from __future__ import annotations

import asyncio
import html
import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from .agent import AgentRuntime, build_agent
from .config import Settings
from .config import settings as default_settings
from .engine import approvals as approval_hub
from .engine.parsing import SUPPORTED_EXTS, ParseError, parse_bytes
from .engine.pipeline import run_pipeline
from .store.repo import Repo
from .utils import (
    count_chars,
    derive_thread_title,
    is_default_thread_title,
    new_id,
    now_iso,
    safe_filename,
    sha256_bytes,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("oav.api")

ERROR_CODES_BY_STATUS = {
    400: "BAD_REQUEST",
    404: "NOT_FOUND",
    409: "APPROVAL_ALREADY_DECIDED",
    415: "UNSUPPORTED_FILE_TYPE",
    422: "FILE_PARSE_ERROR",
    500: "INTERNAL",
}


class ApiError(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def _trace(request: Request) -> str:
    return getattr(request.state, "trace_id", "") or new_id("tr")


def _json(request: Request, data: dict, status_code: int = 200) -> JSONResponse:
    payload = {"trace_id": _trace(request), **data}
    return JSONResponse(payload, status_code=status_code)


def _error(request: Request, status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        {"trace_id": _trace(request), "error": {"code": code, "message": message}},
        status_code=status_code,
    )


# ---------------- 请求体 ----------------
class ThreadCreate(BaseModel):
    title: str | None = None


class RunRequest(BaseModel):
    message: str = ""
    mode: str | None = None


class ApprovalRequest(BaseModel):
    decision: str = ""
    comment: str | None = None


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or default_settings

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        settings.ensure_dirs()
        repo = Repo(settings)
        repo.init_db()
        agent = build_agent(settings, repo)
        app.state.settings = settings
        app.state.repo = repo
        app.state.agent = agent
        logger.info(
            "启动完成：mode=%s model=%s 审批工具=%s",
            agent.mode,
            agent.model_name,
            ",".join(agent.approval_tools) or "无",
        )
        yield
        logger.info("服务关闭")

    app = FastAPI(
        title="office-agent-mvp",
        version=settings.version,
        description="办公助理 MVP：确定性 mock 管线 + SSE 事件 + DOCX 产物 + 审批",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Trace-ID"],
    )

    # ---------------- 中间件 / 异常处理 ----------------
    @app.middleware("http")
    async def trace_middleware(request: Request, call_next):
        trace_id = request.headers.get("X-Trace-ID") or new_id("tr")
        request.state.trace_id = trace_id
        response = await call_next(request)
        response.headers["X-Trace-ID"] = trace_id
        return response

    @app.exception_handler(ApiError)
    async def api_error_handler(request: Request, exc: ApiError):
        return _error(request, exc.status_code, exc.code, exc.message)

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(request: Request, exc: StarletteHTTPException):
        code = ERROR_CODES_BY_STATUS.get(exc.status_code, "BAD_REQUEST")
        return _error(request, exc.status_code, code, str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError):
        return _error(request, 400, "BAD_REQUEST", f"参数校验失败：{exc.errors()[:2]}")

    @app.exception_handler(Exception)
    async def internal_error_handler(request: Request, exc: Exception):
        logger.exception("未预期异常：%s", exc)
        return _error(request, 500, "INTERNAL", "服务内部错误")

    # ---------------- 依赖快捷方式 ----------------
    def repo_of(request: Request) -> Repo:
        return request.app.state.repo

    def agent_of(request: Request) -> AgentRuntime:
        return request.app.state.agent

    def thread_or_404(request: Request, thread_id: str):
        thread = repo_of(request).get_thread(thread_id)
        if thread is None:
            raise ApiError(404, "NOT_FOUND", f"会话不存在：{thread_id}")
        return thread

    def artifact_or_404(request: Request, artifact_id: str):
        artifact = repo_of(request).get_artifact(artifact_id)
        if artifact is None:
            raise ApiError(404, "NOT_FOUND", f"产物不存在：{artifact_id}")
        return artifact

    # ---------------- 健康检查 ----------------
    @app.get("/api/health")
    async def health(request: Request):
        agent = agent_of(request)
        return _json(request, agent.health())

    # ---------------- 会话 ----------------
    @app.post("/api/threads")
    async def create_thread(request: Request, body: ThreadCreate | None = None):
        title = (body.title if body else None) or "新会话"
        thread = repo_of(request).create_thread(title)
        logger.info("新建会话 %s", thread.id)
        return _json(request, thread.to_dict(), status_code=201)

    @app.get("/api/threads")
    async def list_threads(request: Request):
        return _json(request, {"threads": repo_of(request).list_threads()})

    @app.get("/api/threads/{thread_id}")
    async def get_thread(request: Request, thread_id: str):
        thread = thread_or_404(request, thread_id)
        repo = repo_of(request)
        messages = [
            m.to_dict() for m in repo.list_messages(thread_id, include_run_summary=False)
        ]
        artifacts = [
            _artifact_meta(a.to_dict()) for a in repo.list_artifacts(thread_id)
        ]
        approvals = [a.to_dict() for a in repo.list_approvals(thread_id)]
        info = thread.to_dict(
            message_count=len(messages), artifact_count=len(artifacts)
        )
        return _json(
            request,
            {
                **info,
                "messages": messages,
                "artifacts": artifacts,
                "approvals": approvals,
            },
        )

    # ---------------- 文件上传 ----------------
    @app.post("/api/threads/{thread_id}/files")
    async def upload_file(
        request: Request, thread_id: str, file: UploadFile = File(...)
    ):
        thread_or_404(request, thread_id)
        repo = repo_of(request)
        settings_ = request.app.state.settings

        filename = safe_filename(file.filename or "upload.bin")
        ext = Path(filename).suffix.lower()
        if ext not in SUPPORTED_EXTS:
            raise ApiError(
                415,
                "UNSUPPORTED_FILE_TYPE",
                f"不支持的文件类型 {ext or '（无扩展名）'}，支持：{', '.join(sorted(SUPPORTED_EXTS))}",
            )
        data = await file.read()
        max_bytes = settings_.max_upload_mb * 1024 * 1024
        if len(data) > max_bytes:
            raise ApiError(400, "BAD_REQUEST", f"文件超过 {settings_.max_upload_mb}MB 限制")
        if not data:
            raise ApiError(422, "FILE_PARSE_ERROR", "文件内容为空")

        # 解析成功后才落盘登记；失败返回结构化错误，不中断会话
        try:
            text = parse_bytes(data, ext)
        except ParseError as exc:
            raise ApiError(
                422,
                "FILE_PARSE_ERROR",
                f"{exc.message}；支持类型：{', '.join(sorted(SUPPORTED_EXTS))}",
            ) from exc

        upload_dir = settings_.uploads_path
        upload_dir.mkdir(parents=True, exist_ok=True)
        stored = upload_dir / f"{new_id('f')}{ext}"
        stored.write_bytes(data)
        text_path = upload_dir / f"{stored.stem}.txt"
        text_path.write_text(text, encoding="utf-8")

        chars = count_chars(text)
        artifact = repo.create_artifact(
            thread_id=thread_id,
            run_id=None,
            type="upload",
            filename=filename,
            path=str(stored),
            size=len(data),
            sha256=sha256_bytes(data),
            content_type=file.content_type or "application/octet-stream",
            extra={
                "chars": chars,
                "parsed": True,
                "ext": ext.lstrip("."),
                "text_path": str(text_path),
            },
        )
        logger.info("上传 %s -> %s（%d 字节，%d 字）", filename, artifact.id, len(data), chars)
        return _json(
            request,
            {
                "file_id": artifact.id,
                "filename": filename,
                "size": len(data),
                "type": ext.lstrip("."),
                "chars": chars,
                "parsed": True,
                "ext": ext.lstrip("."),
            },
            status_code=201,
        )

    @app.get("/api/threads/{thread_id}/files")
    async def list_files(request: Request, thread_id: str):
        thread_or_404(request, thread_id)
        uploads = repo_of(request).list_artifacts(thread_id, type="upload")
        files = []
        for a in uploads:
            extra = a.extra or {}
            files.append(
                {
                    "file_id": a.id,
                    "filename": a.filename,
                    "size": a.size,
                    "type": extra.get("ext", ""),
                    "ext": extra.get("ext", ""),
                    "chars": int(extra.get("chars", 0)),
                    "parsed": bool(extra.get("parsed", False)),
                    "created_at": a.created_at,
                }
            )
        return _json(request, {"thread_id": thread_id, "files": files})

    # ---------------- 运行（SSE） ----------------
    @app.post("/api/threads/{thread_id}/runs/stream")
    async def run_stream(request: Request, thread_id: str, body: RunRequest):
        thread = thread_or_404(request, thread_id)
        message = (body.message or "").strip()
        if not message:
            raise ApiError(400, "BAD_REQUEST", "message 不能为空")
        if body.mode is not None and body.mode not in ("mock", "real"):
            raise ApiError(400, "BAD_REQUEST", "mode 只能是 mock 或 real")

        repo = repo_of(request)

        # 首条消息回填默认标题（不覆盖用户自定义标题）；rename 同时刷新 updated_at
        if is_default_thread_title(thread.title):
            derived = derive_thread_title(message)
            if derived and derived != thread.title:
                repo.rename_thread(thread_id, derived)
                logger.info("会话标题回填 %s -> %s", thread_id, derived)

        agent = agent_of(request)
        settings_ = request.app.state.settings
        run_id = new_id("r")
        trace_id = _trace(request)

        uploads = []
        for a in repo.list_artifacts(thread_id, type="upload"):
            extra = a.extra or {}
            uploads.append(
                {
                    "artifact_id": a.id,
                    "filename": a.filename,
                    "path": a.path,
                    "chars": int(extra.get("chars", 0)),
                    "ext": extra.get("ext", ""),
                    "text_path": extra.get("text_path", ""),
                    "parsed": bool(extra.get("parsed", False)),
                }
            )
        ctx = agent.new_context(thread_id, run_id, trace_id=trace_id, uploads=uploads)
        repo.add_message(thread_id, "user", message, run_id)
        logger.info("运行开始 run=%s thread=%s mode=%s", run_id, thread_id, body.mode or "auto")

        async def event_stream():
            seq = 0
            try:
                async for item in run_pipeline(
                    ctx, agent, message, force_mock=(body.mode == "mock")
                ):
                    if "comment" in item:
                        # SSE 注释帧：心跳，保持审批挂起期间连接不断开
                        yield f": {item['comment']}\n\n"
                        continue
                    seq += 1
                    yield (
                        f"id: {seq}\nevent: {item['event']}\n"
                        f"data: {json.dumps(item['data'], ensure_ascii=False)}\n\n"
                    )
            except asyncio.CancelledError:  # 客户端断开
                logger.info("客户端断开 run=%s", run_id)
                raise
            except Exception as exc:  # noqa: BLE001 - 兜底，已推送内容保留
                logger.exception("运行异常 run=%s：%s", run_id, exc)
                seq += 1
                payload = {
                    "version": 1,
                    "run_id": run_id,
                    "trace_id": trace_id,
                    "error": {
                        "code": "INTERNAL",
                        "message": "服务内部错误，已终止本次运行",
                        "retryable": True,
                    },
                    "degraded": False,
                }
                yield (
                    f"id: {seq}\nevent: run.failed\n"
                    f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
                )

        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache, no-transform",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
                "X-Trace-ID": trace_id,
            },
        )

    # ---------------- 审批 ----------------
    @app.post("/api/threads/{thread_id}/approvals/{approval_id}")
    async def decide_approval(
        request: Request, thread_id: str, approval_id: str, body: ApprovalRequest
    ):
        thread_or_404(request, thread_id)
        repo = repo_of(request)
        approval = repo.get_approval(approval_id)
        if approval is None or approval.thread_id != thread_id:
            raise ApiError(404, "NOT_FOUND", f"审批不存在：{approval_id}")
        if body.decision not in ("approved", "rejected"):
            raise ApiError(400, "BAD_REQUEST", "decision 只能是 approved 或 rejected")
        if approval.decision is not None or (approval.extra or {}).get("timed_out"):
            raise ApiError(409, "APPROVAL_ALREADY_DECIDED", "该审批已处理，不能重复提交")

        decided = repo.decide_approval(approval_id, body.decision, body.comment)
        if not decided:
            raise ApiError(409, "APPROVAL_ALREADY_DECIDED", "该审批已处理，不能重复提交")

        waiter = approval_hub.resolve(approval_id, body.decision, body.comment)
        logger.info(
            "审批决议 approval=%s decision=%s resumed=%s",
            approval_id,
            body.decision,
            waiter is not None,
        )
        return _json(
            request,
            {
                "approval_id": approval_id,
                "decision": body.decision,
                "decided_at": now_iso(),
                "resumed": waiter is not None,
            },
        )

    # ---------------- 审计 ----------------
    @app.get("/api/threads/{thread_id}/audit")
    async def audit(request: Request, thread_id: str):
        thread_or_404(request, thread_id)
        repo = repo_of(request)
        approvals = [a.to_dict() for a in repo.list_approvals(thread_id)]
        artifacts = [a.to_dict() for a in repo.list_artifacts(thread_id)]
        runs = repo.list_run_summaries(thread_id)
        for run in runs:
            run.setdefault("approvals", [])
            run.setdefault("artifacts", [])
        return _json(
            request,
            {
                "thread_id": thread_id,
                "runs": runs,
                "approvals": approvals,
                "artifacts": artifacts,
            },
        )

    # ---------------- 产物 ----------------
    @app.get("/api/artifacts/{artifact_id}")
    async def artifact_meta(request: Request, artifact_id: str):
        artifact = artifact_or_404(request, artifact_id)
        return _json(request, _artifact_meta(artifact.to_dict()))

    @app.get("/api/artifacts/{artifact_id}/download")
    async def artifact_download(request: Request, artifact_id: str):
        artifact = artifact_or_404(request, artifact_id)
        path = Path(artifact.path)
        if not path.exists():
            raise ApiError(404, "NOT_FOUND", "产物文件不存在（可能已被清理）")
        logger.info("下载产物 %s -> %s", artifact_id, path.name)
        return FileResponse(
            path=str(path),
            filename=artifact.filename,
            media_type=artifact.content_type or "application/octet-stream",
        )

    @app.get("/api/artifacts/{artifact_id}/preview")
    async def artifact_preview(request: Request, artifact_id: str):
        artifact = artifact_or_404(request, artifact_id)
        fragment = _render_preview(artifact)
        if fragment is None:
            raise ApiError(404, "NOT_FOUND", "产物预览不可用（文件缺失）")
        return HTMLResponse(content=fragment, media_type="text/html; charset=utf-8")

    return app


# ---------------- 辅助 ----------------
def _artifact_meta(meta: dict) -> dict:
    artifact_id = meta.get("artifact_id") or meta.get("id", "")
    return {
        **meta,
        "download_url": f"/api/artifacts/{artifact_id}/download",
        "preview_url": f"/api/artifacts/{artifact_id}/preview",
    }


_PREVIEW_STYLE = (
    "font-family:-apple-system,'Microsoft YaHei',sans-serif;line-height:1.7;"
    "color:#1f2937;padding:16px;max-width:780px;"
)


def _render_preview(artifact) -> str | None:
    """产物预览：DOCX 优先读生成时落下的 .preview.html，其次从 docx 重渲染；
    上传的文本类直接 <pre> 展示。"""
    from .store.models import Artifact

    assert isinstance(artifact, Artifact)
    extra = artifact.extra or {}
    if artifact.type == "docx":
        preview_path = Path(extra.get("preview_path", "")) if extra.get("preview_path") else None
        if preview_path and preview_path.exists():
            return preview_path.read_text(encoding="utf-8")
        path = Path(artifact.path)
        if not path.exists():
            return None
        try:
            from docx import Document

            doc = Document(str(path))
        except Exception:  # noqa: BLE001
            return None
        parts = [f'<article style="{_PREVIEW_STYLE}">']
        for para in doc.paragraphs:
            text = (para.text or "").strip()
            if not text:
                continue
            style = (para.style.name or "").lower()
            if style.startswith("title") or style == "heading 0":
                tag = "h1"
            elif style.startswith("heading"):
                tag = "h2"
            else:
                tag = "p"
            parts.append(f"<{tag}>{html.escape(text)}</{tag}>")
        parts.append("</article>")
        return "\n".join(parts)

    # 上传素材：直接显示解析后的文本
    text_path = extra.get("text_path")
    if text_path and Path(text_path).exists():
        text = Path(text_path).read_text(encoding="utf-8", errors="replace")
    elif Path(artifact.path).exists():
        try:
            text = Path(artifact.path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None
    else:
        return None
    return (
        f'<article style="{_PREVIEW_STYLE}">'
        f"<h1>{html.escape(artifact.filename)}</h1>"
        f'<pre style="white-space:pre-wrap;word-break:break-word;">{html.escape(text[:20000])}</pre>'
        "</article>"
    )


# 模块级 app：`uvicorn backend.main:app`
app = create_app()
