"""产物接口：分页列表、元数据、下载、预览、软删、重新生成。"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query, Request, status
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse

from ...core.events import sse_comment, sse_frame
from ...domain.formats import ARTIFACT_TYPE_HINT
from ..deps import ContainerDep
from .schemas import (
    ArtifactBatchDeleteIn,
    ArtifactBatchDeleteOut,
    ArtifactEnvelope,
    ArtifactListOut,
    ArtifactTrashListOut,
    DeleteOut,
)

router = APIRouter(tags=["artifacts"])


@router.get("/artifacts", response_model=ArtifactListOut, summary="产物列表（分页/筛选）")
def list_artifacts(
    request: Request,
    container: ContainerDep,
    thread_id: str | None = Query(default=None),
    run_id: str | None = Query(default=None),
    type: str | None = Query(default=None, description=ARTIFACT_TYPE_HINT),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    include_uploads: bool = Query(
        default=False, description="是否把上传的素材也列出来（产物中心默认只列生成的产物）"
    ),
) -> dict[str, Any]:
    result = container.artifacts.list_artifacts(
        thread_id=thread_id,
        run_id=run_id,
        type_filter=type,
        page=page,
        page_size=page_size,
        include_uploads=include_uploads,
    )
    return {"trace_id": request.state.trace_id, **result}


@router.get(
    "/artifacts/trash",
    response_model=ArtifactTrashListOut,
    summary="回收站列表（已软删的产物，可恢复 / 彻底删除）",
)
def list_trash(
    request: Request,
    container: ContainerDep,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    include_uploads: bool = Query(
        default=False, description="是否把上传素材也算进来（默认只列生成的产物）"
    ),
) -> dict[str, Any]:
    result = container.artifacts.list_trash(
        page=page, page_size=page_size, include_uploads=include_uploads
    )
    return {"trace_id": request.state.trace_id, **result}


@router.post(
    "/artifacts/{artifact_id}/restore",
    response_model=None,
    summary="从回收站恢复（文件挪回原目录）",
)
async def restore_artifact(
    artifact_id: str, request: Request, container: ContainerDep
) -> dict[str, Any]:
    result = await asyncio.to_thread(container.artifacts.restore, artifact_id)
    return {"trace_id": request.state.trace_id, **result}


@router.delete(
    "/artifacts/{artifact_id}/purge",
    response_model=None,
    summary="彻底删除（清掉回收站文件与记录，不可恢复）",
)
async def purge_artifact(
    artifact_id: str, request: Request, container: ContainerDep
) -> dict[str, Any]:
    result = await asyncio.to_thread(container.artifacts.purge, artifact_id)
    return {"trace_id": request.state.trace_id, **result}


@router.get(
    "/artifacts/{artifact_id}/open-apps",
    response_model=None,
    summary="当前产物可用于打开的本机程序",
)
async def artifact_open_apps(
    artifact_id: str, request: Request, container: ContainerDep
) -> dict[str, Any]:
    result = await asyncio.to_thread(container.artifacts.open_apps, artifact_id)
    return {"trace_id": request.state.trace_id, **result}


@router.post(
    "/artifacts/{artifact_id}/open",
    response_model=None,
    summary="用系统程序打开（默认程序 / 已检测程序 / 打开方式选择器）",
)
async def open_artifact(
    artifact_id: str,
    request: Request,
    container: ContainerDep,
    app_id: str | None = Query(
        default=None,
        description="目标程序 id：不传或 system 用系统文件关联；choose 打开系统「打开方式」窗口",
    ),
) -> dict[str, Any]:
    result = await asyncio.to_thread(container.artifacts.open_file, artifact_id, app_id)
    return {"trace_id": request.state.trace_id, **result}


@router.post(
    "/artifacts/batch-delete",
    response_model=ArtifactBatchDeleteOut,
    status_code=status.HTTP_200_OK,
    summary="批量软删产物（部分成功语义，逐条返回结果）",
)
async def batch_delete_artifacts(
    payload: ArtifactBatchDeleteIn,
    request: Request,
    container: ContainerDep,
) -> dict[str, Any]:
    result = await asyncio.to_thread(container.artifacts.delete_many, payload.artifact_ids)
    return {"trace_id": request.state.trace_id, **result}


@router.get("/artifacts/{artifact_id}", response_model=ArtifactEnvelope, summary="产物元数据")
def get_artifact(
    artifact_id: str, request: Request, container: ContainerDep
) -> dict[str, Any]:
    artifact = container.artifacts.get(artifact_id)
    return {"trace_id": request.state.trace_id, **container.artifacts.metadata(artifact)}


def _inline_allowed(filename: str, media_type: str) -> bool:
    """只有浏览器安全的静态媒体才允许 inline 打开。

    上传文件的 Content-Type 可由客户端伪造，不能只信 media_type；扩展名命中
    html/svg/xml/js 等可执行内容时一律强制 attachment。其余未知类型也按附件处理。
    """
    ext = Path(filename or "").suffix.lower()
    if ext in {".html", ".htm", ".xhtml", ".svg", ".xml", ".js", ".mjs", ".mhtml"}:
        return False
    mime = (media_type or "").split(";")[0].strip().lower()
    if "html" in mime or "svg" in mime or "xml" in mime or "javascript" in mime:
        return False
    return (
        mime == "application/pdf"
        or mime.startswith(("image/", "audio/", "video/"))
        or mime in {"text/plain", "text/csv", "text/markdown"}
    )


@router.get(
    "/artifacts/{artifact_id}/download",
    response_model=None,
    status_code=status.HTTP_200_OK,
    summary="产物下载（软删后 404）；inline=1 时浏览器内联打开（PDF 预览用）",
)
def download_artifact(
    artifact_id: str,
    container: ContainerDep,
    inline: bool = Query(
        default=False,
        description="true 时 Content-Disposition 用 inline：PDF 交给浏览器内置阅读器，不当附件下载",
    ),
) -> FileResponse:
    path, filename, media_type = container.artifacts.download_target(artifact_id)
    allow_inline = bool(inline and _inline_allowed(filename, media_type))
    # 预览 iframe 拉的就是这个地址：全局中间件默认给所有响应补 `X-Frame-Options: DENY`，
    # 会把同源 iframe 一起拦掉（浏览器显示「127.0.0.1 拒绝连接」）。inline 是专门给
    # 预览用的，这里显式放开同源嵌套（中间件发现响应已带该头就不再覆盖）。
    # 只有真正放行 inline 的安全类型才放开；其余类型强制 attachment，并保留 nosniff。
    headers = {"X-Content-Type-Options": "nosniff"}
    if allow_inline:
        headers["X-Frame-Options"] = "SAMEORIGIN"
        headers["Content-Security-Policy"] = "frame-ancestors 'self'"
    return FileResponse(
        path=str(path),
        filename=filename,
        media_type=media_type,
        # 默认 attachment 是「下载」该有的行为；但预览 iframe 拉同一个地址时，
        # attachment 会让浏览器直接落盘（点预览变成自动下载），所以安全类型才 inline。
        content_disposition_type="inline" if allow_inline else "attachment",
        headers=headers,
    )


@router.get(
    "/artifacts/{artifact_id}/thumbnail",
    response_model=None,
    status_code=status.HTTP_200_OK,
    summary="视频封面（抽第 1 帧，磁盘缓存）",
    responses={400: {"description": "该产物不是视频"}, 404: {"description": "文件或 ffmpeg 不可用"}},
)
async def artifact_thumbnail(artifact_id: str, container: ContainerDep) -> FileResponse:
    """右栏媒体格用它当封面。

    抽帧是同步阻塞（起 ffmpeg 进程），放线程池：一个 4K 视频解码一帧要几百毫秒，
    在事件循环里做会把 SSE 心跳一起卡住。
    """
    path = await asyncio.to_thread(container.artifacts.thumbnail, artifact_id)
    return FileResponse(
        path=str(path),
        media_type="image/jpeg",
        # 同一产物的封面不会变：让浏览器直接吃缓存，切会话回来不闪。
        headers={"Cache-Control": "public, max-age=86400"},
    )


@router.get(
    "/artifacts/{artifact_id}/preview",
    response_model=None,
    status_code=status.HTTP_200_OK,
    summary="产物预览（HTML 片段）",
    responses={200: {"content": {"text/html": {}}}},
)
async def preview_artifact(artifact_id: str, container: ContainerDep) -> HTMLResponse:
    return HTMLResponse(
        content=await asyncio.to_thread(container.artifacts.preview, artifact_id),
        media_type="text/html; charset=utf-8",
        # 预览与主站同源：即使生成/解析出的 HTML 片段里混入脚本，也用 CSP sandbox
        # 禁掉脚本执行与表单/弹窗能力，避免存储型 XSS 读取本机接口数据。
        headers={"Content-Security-Policy": "sandbox"},
    )


@router.delete(
    "/artifacts/{artifact_id}",
    response_model=DeleteOut,
    status_code=status.HTTP_200_OK,
    summary="软删产物（文件移入 data/trash，下载/预览返回 404）",
)
async def delete_artifact(
    artifact_id: str, request: Request, container: ContainerDep
) -> dict[str, Any]:
    result = await asyncio.to_thread(container.artifacts.delete, artifact_id)
    return {"trace_id": request.state.trace_id, **result}


@router.post(
    "/artifacts/{artifact_id}/regenerate",
    response_model=None,
    status_code=status.HTTP_200_OK,
    summary="基于原 run 的任务消息重新生成（SSE 返回新 run）",
    responses={200: {"content": {"text/event-stream": {}}}},
)
def regenerate_artifact(
    artifact_id: str, request: Request, container: ContainerDep
) -> StreamingResponse:
    # 必须在开流前查门禁：否则报错发生在响应头已发出之后，前端只看到断流
    container.runs.ensure_model_ready()
    artifact = container.artifacts.get(artifact_id)
    target = container.runs.regenerate_source(artifact)
    chunks = container.runs.start(
        target.thread_id,
        target.message,
        trace_id=request.state.trace_id,
        attachment_ids=target.attachment_ids or None,
    )

    async def event_stream() -> AsyncIterator[str]:
        try:
            async for chunk in chunks:
                if chunk.comment:
                    yield sse_comment(chunk.comment)
                elif chunk.event is not None:
                    yield sse_frame(chunk.seq or 0, chunk.event, chunk.data)

        finally:
            aclose = getattr(chunks, "aclose", None)
            if aclose is not None:
                await aclose()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "X-Trace-ID": request.state.trace_id,
        },
    )
