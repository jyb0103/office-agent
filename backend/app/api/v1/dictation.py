"""听写接口：输入框录音 → 纯文本，本地 faster-whisper，音频不落盘。

和 `/threads/{id}/files` 的素材上传分开，是因为两者要求完全不同：

- 素材转写可以等几十秒、带时间戳、进「素材」列表；听写要的是一句话，录完就回填；
- 素材转写允许用户把模型调成 base 省时间；听写不能降级到听不清的档位；
- 听写不做持久化：不建 artifact、不写 uploads 目录，字节只在内存里过一遍。

所以这里单独一个端点，请求体是原始音频（multipart 的 file 字段），
前端用 MediaRecorder 录 webm/opus 直接 POST 过来。
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, File, HTTPException, Request, UploadFile, status

from ...services.media_service import MediaError
from ..deps import ContainerDep
from .schemas import DictationOut

router = APIRouter(tags=["dictation"])

#: 5 分钟 webm/opus 大约 2~3MB，25MB 是给「录得久但没到上限」留的余量，
#: 也顺手挡住误传的大文件把内存吃满。
MAX_DICTATION_BYTES = 25 * 1024 * 1024


@router.post(
    "/dictation",
    response_model=DictationOut,
    summary="录音转文字（本地 faster-whisper）",
    responses={
        413: {"description": "音频超过 25MB"},
        422: {"description": "空音频 / 时长超限 / 解码失败 / 没听清"},
        503: {"description": "听写被关闭或组件不可用"},
    },
)
async def dictation(
    request: Request,
    container: ContainerDep,
    file: UploadFile = File(..., description="webm/opus、wav、mp3 均可，建议 16kHz 单声道"),
) -> dict[str, object]:
    settings = container.settings
    if not bool(getattr(settings, "dictation_enabled", True)):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="听写功能已关闭（DICTATION_ENABLED=false）。可以改用浏览器识别，或在设置里重新打开",
        )
    media = container.artifacts.media
    if not media.capabilities().get("dictation"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="本机听写不可用：faster-whisper 没装好。装好后重启后端，或先用浏览器识别",
        )
    def _too_large(size: int | None = None) -> HTTPException:
        actual = f"{size / 1024 / 1024:.1f} MB，" if size is not None else ""
        return HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"这段录音 {actual}超过 25MB；单段上限 5 分钟，分几段录",
        )

    # 先看声明大小，再按上限分块读；避免误传大文件时一次性整包读进内存。
    declared = getattr(file, "size", None)
    if isinstance(declared, int) and declared > MAX_DICTATION_BYTES:
        raise _too_large(declared)
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_DICTATION_BYTES:
            raise _too_large(total)
        chunks.append(chunk)
    data = b"".join(chunks)
    if not data:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="没有收到录音内容，重录一次",
        )
    try:
        # 转写是纯 CPU/GPU 阻塞活，放线程里跑，别把事件循环（SSE）一起卡住
        result = await asyncio.to_thread(media.transcribe_dictation, data)
    except MediaError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=exc.message
        ) from exc
    finally:
        # 显式断开引用，让这块字节尽快被回收（音频本身没有落过盘）
        data = b""
    return {
        "trace_id": request.state.trace_id,
        "text": result.text,
        "meta": result.meta,
    }
