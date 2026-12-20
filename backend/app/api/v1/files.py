"""素材上传接口：单文件字段 file / 多文件字段 files，扩展名+MIME+magic bytes 校验。"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, File, Request, UploadFile, status

from ...core.errors import AppError, ErrorCode
from ...services.artifact_service import UploadInput
from ..deps import ContainerDep
from .schemas import DeleteOut, FileListOut, FileRecognizeOut, UploadResultOut

router = APIRouter(tags=["files"])
_MAX_FILES_PER_UPLOAD = 10
_READ_CHUNK_BYTES = 1024 * 1024


async def _read_upload_bounded(candidate: UploadFile, max_bytes: int, filename: str) -> bytes:
    """按上限流式读取上传内容：不把超限 / 大量文件整包读进内存再拒绝。"""
    declared = getattr(candidate, "size", None)
    if isinstance(declared, int) and declared > max_bytes:
        raise AppError(
            ErrorCode.PAYLOAD_TOO_LARGE,
            f"文件 {filename} 超过上传大小限制",
            details={"filename": filename},
        )
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await candidate.read(_READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise AppError(
                ErrorCode.PAYLOAD_TOO_LARGE,
                f"文件 {filename} 超过上传大小限制",
                details={"filename": filename},
            )
        chunks.append(chunk)
    return b"".join(chunks)


@router.post(
    "/threads/{thread_id}/files",
    response_model=UploadResultOut,
    status_code=status.HTTP_201_CREATED,
    summary="上传素材（单文件 file / 多文件 files）",
    responses={
        415: {"description": "扩展名 / MIME / magic bytes 校验失败"},
        422: {"description": "文件解析失败或内容为空"},
        413: {"description": "超过 max_upload_mb 限制"},
    },
)
async def upload_files(
    thread_id: str,
    request: Request,
    container: ContainerDep,
    file: UploadFile | None = File(default=None),
    files: list[UploadFile] | None = File(default=None),
) -> dict[str, Any]:
    candidates = ([file] if file is not None else []) + list(files or [])
    candidates = [item for item in candidates if item is not None and item.filename]
    if not candidates:
        raise AppError(ErrorCode.BAD_REQUEST, "请至少上传一个文件")
    if len(candidates) > _MAX_FILES_PER_UPLOAD:
        raise AppError(
            ErrorCode.BAD_REQUEST,
            f"单次最多上传 {_MAX_FILES_PER_UPLOAD} 个文件",
        )
    settings = container.artifacts.settings
    max_bytes = max(settings.max_upload_mb, settings.max_media_mb) * 1024 * 1024
    inputs: list[UploadInput] = []
    for candidate in candidates:
        inputs.append(
            UploadInput(
                filename=candidate.filename,
                content_type=candidate.content_type,
                data=await _read_upload_bounded(candidate, max_bytes, candidate.filename or "upload.bin"),
            )
        )
    # 校验（magic bytes / 解压炸弹 / PDF 页数）+ 解析 + 落盘都是同步重活，
    # 放线程池：一个 100 MB 的 PPTX 在事件循环里解析，期间 SSE 心跳会一起停。
    results = await asyncio.to_thread(container.artifacts.upload_many, thread_id, inputs)
    primary = results[0]
    return {
        "trace_id": request.state.trace_id,
        "files": results,
        **primary,
    }


@router.get("/threads/{thread_id}/files", response_model=FileListOut, summary="会话素材列表")
def list_files(thread_id: str, request: Request, container: ContainerDep) -> dict[str, Any]:
    return {
        "trace_id": request.state.trace_id,
        "thread_id": thread_id,
        "files": container.artifacts.list_files(thread_id),
    }


@router.post(
    "/files/{file_id}/recognize",
    response_model=FileRecognizeOut,
    status_code=status.HTTP_200_OK,
    summary="重试识别（图片 OCR / 音视频转写）",
    responses={400: {"description": "该素材不需要识别，或已经在识别中"}},
)
def recognize_file(file_id: str, request: Request, container: ContainerDep) -> dict[str, Any]:
    """识别失败后的重试入口：模型没下下来、机器临时忙不过来时，不必删了重传。"""
    result = container.artifacts.retry_recognition(file_id)
    return {"trace_id": request.state.trace_id, **result}


@router.delete(
    "/files/{file_id}",
    response_model=DeleteOut,
    status_code=status.HTTP_200_OK,
    summary="删除素材（软删 + 移入 data/trash）",
)
async def delete_file(file_id: str, request: Request, container: ContainerDep) -> dict[str, Any]:
    result = await asyncio.to_thread(container.artifacts.delete, file_id)
    return {"trace_id": request.state.trace_id, **result}
