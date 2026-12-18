"""把会话里的图片 / 视频变成模型可看的多模态内容。

以前媒体只走 OCR / 转写，模型拿到的是「文字版」：截图里的表格还能读，
一张设备照片、一张海报、视频里的画面就只能靠猜。这里把原图（视频取关键帧）
直接作为 OpenAI 兼容的 `image_url` content block 附到当前用户消息上，
让模型先看见，再决定是否调用工具处理。

边界：
- 只附当前轮的上传，不重放历史图片；最多 4 张，视频拼成一张最多 4 格的故事板。
- 图片先缩到最长边 1400 再转 JPEG，避免把 10MB 原图塞进上下文。
- 视频故事板只用于「看见画面」，完整音轨仍由 media_service 转写。
- 不把 base64 写进日志、事件或工具结果，只活在本次模型请求里。
"""

from __future__ import annotations

import base64
import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from ..domain.media import KIND_AUDIO, KIND_IMAGE, KIND_TRANSCRIPT, KIND_VIDEO, media_kind

_MAX_IMAGE_SIDE = 1400
_MAX_VIDEO_FRAMES = 4
_MAX_IMAGES = 4
_JPEG_QUALITY = 82
_TEXT_PREVIEW_CHARS = 900
_STORYBOARD_GRID = (2, 2)
_STORYBOARD_TILE_W = 640
_STORYBOARD_TILE_H = 360
_STORYBOARD_LABEL_H = 34


@dataclass
class MediaPayload:
    """本轮多模态附件：`notes` 拼进用户文字，`parts` 作为 content blocks。"""

    notes: str = ""
    parts: list[dict[str, Any]] = field(default_factory=list)
    has_visual: bool = False
    image_count: int = 0
    video_count: int = 0
    manifest: list[dict[str, Any]] = field(default_factory=list)
    """每个文件一条：来源、通道（画面/OCR/转写）、覆盖情况。

    跨模态理解最容易出的错不是「看不见」，而是「把 A 文件的结论安到 B 文件
    头上」。清单让模型在写「依据」时有确切的文件名与通道可用。"""

    def as_content(self, text: str) -> str | list[dict[str, Any]]:
        body = f"{text}\n\n{self.notes}" if self.notes else text
        if not self.parts:
            return body
        return [{"type": "text", "text": body}, *self.parts]


_TIMESTAMP_RE = re.compile(r"\[\d{1,2}:\d{2}(?::\d{2})?\]")

_CROSS_MODAL_RULES = (
    "# 跨模态对照规则\n"
    "1. 每个结论都要能指到具体文件与通道（画面 / OCR / 转写）；多个文件时不要合并成一个来源。\n"
    "2. 画面与 OCR 文本冲突时，以画面为准；画面看不清就说看不清，不要用 OCR 猜。\n"
    "3. 视频故事板按分格时间点从左到右、从上到下阅读；转写带 [mm:ss] 时按时间点取对应发言。\n"
    "4. 只有音频/转写、没有画面时，只依据文字回答，不要描述表情、场景或动作。\n"
    "5. 某个通道缺失（如转写还在跑）时，明确说「这部分暂无依据」，不要补编。"
)


def _manifest_note(payload: MediaPayload) -> str:
    if not payload.manifest:
        return ""
    lines = ["# 本轮多模态清单"]
    for item in payload.manifest:
        channels = "、".join(item.get("channels") or []) or "无"
        coverage = item.get("coverage") or ""
        extra = f"；{coverage}" if coverage else ""
        lines.append(f"- {item['file']}（{item['kind']}）：可用通道 {channels}{extra}")
    lines.append(_CROSS_MODAL_RULES)
    return "\n".join(lines)



def _read_text(upload: Any) -> str:
    path = str(getattr(upload, "text_path", "") or "")
    if not path:
        return ""
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _data_url(image: Image.Image) -> str:
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=_JPEG_QUALITY, optimize=True)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


def _image_block(path: str) -> tuple[str, str] | None:
    """单张图片 → (caption, data_url)。读不出就返回 None。"""
    try:
        with Image.open(path) as source:
            image = ImageOps.exif_transpose(source) or source
            if image.mode in ("RGBA", "LA", "PA") or (
                image.mode == "P" and "transparency" in image.info
            ):
                rgba = image.convert("RGBA")
                canvas = Image.new("RGB", rgba.size, (255, 255, 255))
                canvas.paste(rgba, mask=rgba.getchannel("A"))
                image = canvas
            elif image.mode != "RGB":
                image = image.convert("RGB")
            image.thumbnail((_MAX_IMAGE_SIDE, _MAX_IMAGE_SIDE), Image.Resampling.LANCZOS)
            return f"图片 {image.width}×{image.height}", _data_url(image)
    except Exception:
        return None


def _format_seconds(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    return f"{total // 60:02d}:{total % 60:02d}"


def _fit_tile(image: Image.Image, width: int, height: int) -> Image.Image:
    canvas = Image.new("RGB", (width, height), (18, 20, 26))
    fitted = ImageOps.contain(image.convert("RGB"), (width, height), Image.Resampling.LANCZOS)
    canvas.paste(fitted, ((width - fitted.width) // 2, (height - fitted.height) // 2))
    return canvas


def _contact_sheet(frames: list[tuple[float, Image.Image]]) -> Image.Image:
    """把多张关键帧拼成一张带时间码的故事板，模型一眼能看清视频的镜头变化。"""
    count = len(frames)
    cols = 2 if count > 1 else 1
    rows = (count + cols - 1) // cols
    gap = 8
    label_h = _STORYBOARD_LABEL_H
    width = cols * _STORYBOARD_TILE_W + (cols + 1) * gap
    height = rows * (_STORYBOARD_TILE_H + label_h) + (rows + 1) * gap
    sheet = Image.new("RGB", (width, height), (10, 11, 15))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("arial.ttf", 20)
    except Exception:
        font = ImageFont.load_default()
    for index, (seconds, frame) in enumerate(frames[: _STORYBOARD_GRID[0] * _STORYBOARD_GRID[1]]):
        row, col = divmod(index, cols)
        x = gap + col * (_STORYBOARD_TILE_W + gap)
        y = gap + row * (_STORYBOARD_TILE_H + label_h + gap)
        tile = _fit_tile(frame, _STORYBOARD_TILE_W, _STORYBOARD_TILE_H)
        sheet.paste(tile, (x, y + label_h))
        draw.rectangle((x, y, x + _STORYBOARD_TILE_W, y + label_h), fill=(28, 31, 42))
        draw.text((x + 12, y + 6), f"{_format_seconds(seconds)}  (#{index + 1})", fill=(235, 238, 245), font=font)
    return sheet


def _video_frames(path: str) -> tuple[list[tuple[float, Image.Image]], dict[str, Any]]:
    """均匀抽 1~4 张关键帧；没有 av / 解码失败时返回空列表，不阻断文本链路。"""
    try:
        import av
    except Exception:
        return [], {"error": "未安装 PyAV，无法读取视频画面"}

    frames: list[tuple[float, Image.Image]] = []
    meta: dict[str, Any] = {}
    try:
        with av.open(path, metadata_errors="ignore") as container:
            stream = next((item for item in container.streams if item.type == "video"), None)
            if stream is None:
                return [], {"error": "视频没有画面轨"}
            duration = (
                float(container.duration / av.time_base) if container.duration else 0.0
            )
            fps = float(stream.average_rate) if stream.average_rate else 0.0
            meta = {
                "duration": round(duration, 1),
                "fps": round(fps, 1),
                "width": int(stream.width or 0),
                "height": int(stream.height or 0),
                "has_audio": any(item.type == "audio" for item in container.streams),
            }
            if duration <= 1:
                targets = [0.0]
            elif duration <= 4:
                targets = [duration * 0.15, duration * 0.7]
            else:
                targets = [duration * 0.08, duration * 0.34, duration * 0.62, duration * 0.88]
            seen_buckets: set[int] = set()
            for target in targets[:_MAX_VIDEO_FRAMES]:
                try:
                    container.seek(int(target * av.time_base), backward=True)
                    frame = next(container.decode(stream))
                    actual = float(frame.time) if frame.time is not None else target
                    bucket = int(round(actual))
                    if bucket in seen_buckets:
                        continue
                    seen_buckets.add(bucket)
                    image = frame.to_image()
                    if image.mode != "RGB":
                        image = image.convert("RGB")
                    image.thumbnail((_MAX_IMAGE_SIDE, _MAX_IMAGE_SIDE), Image.Resampling.LANCZOS)
                    frames.append((actual, image))
                except Exception:  # noqa: S112 - 单帧解码失败就跳过，别让整个视频不可用
                    continue
    except Exception as exc:
        meta = {"error": f"视频解码失败：{type(exc).__name__}"}
    return frames, meta


def build_media_payload(uploads: list[Any]) -> MediaPayload:
    """为当前轮上传构建多模态附件。"""
    payload = MediaPayload()
    image_budget = _MAX_IMAGES
    notes: list[str] = []
    for upload in uploads:
        filename = str(getattr(upload, "filename", "") or "素材")
        kind = media_kind(str(getattr(upload, "ext", "") or ""))
        if kind not in (KIND_IMAGE, KIND_VIDEO, KIND_AUDIO, KIND_TRANSCRIPT):
            continue

        if kind == KIND_IMAGE:
            if image_budget <= 0:
                text = _read_text(upload).strip()
                notes.append(
                    f"- {filename}：图片超出本轮画面预算（最多 {_MAX_IMAGES} 张），未附画面；"
                    f"{'仍可参考 OCR 文本。' if text else '无 OCR 文本可用。'}"
                )
                payload.manifest.append(
                    {
                        "file": filename,
                        "kind": "图片",
                        "channels": ["OCR"] if text else [],
                        "coverage": (
                            f"超出画面预算（{_MAX_IMAGES} 张），仅有文字识别"
                            if text
                            else f"超出画面预算（{_MAX_IMAGES} 张），无可用通道"
                        ),
                    }
                )
                continue
            result = _image_block(str(getattr(upload, "path", "") or ""))
            if result is None:
                notes.append(f"- {filename}：图片读取失败，只能使用 OCR 文本。")
                payload.manifest.append(
                    {
                        "file": filename,
                        "kind": "图片",
                        "channels": ["OCR"] if _read_text(upload).strip() else [],
                        "coverage": "画面不可用，仅有文字识别" if _read_text(upload).strip() else "无可用通道",
                    }
                )
                continue
            caption, data_url = result
            text = _read_text(upload).strip()
            payload.parts.append({"type": "text", "text": f"【{filename}｜{caption}】"})
            payload.parts.append({"type": "image_url", "image_url": {"url": data_url}})
            if text:
                payload.parts.append(
                    {
                        "type": "text",
                        "text": f"【{filename} 的 OCR 文本，仅作辅助】\n{text[:_TEXT_PREVIEW_CHARS]}",
                    }
                )
            payload.image_count += 1
            payload.has_visual = True
            image_budget -= 1
            payload.manifest.append(
                {
                    "file": filename,
                    "kind": "图片",
                    "channels": ["画面", "OCR"] if text else ["画面"],
                    "coverage": "画面与文字识别均可对照" if text else "仅有画面，无文字识别",
                }
            )
            continue

        if kind == KIND_VIDEO:
            frames, meta = _video_frames(str(getattr(upload, "path", "") or ""))
            transcript = _read_text(upload).strip()
            frame_times: list[str] = []
            if frames:
                sheet = _contact_sheet(frames)
                frame_times = [_format_seconds(item[0]) for item in frames]
                caption = (
                    f"【{filename}｜视频故事板：{len(frames)} 格，"
                    f"按时间顺序（从左到右、从上到下）为 {'、'.join(frame_times)}】"
                )
                payload.parts.append({"type": "text", "text": caption})
                payload.parts.append({"type": "image_url", "image_url": {"url": _data_url(sheet)}})
                payload.video_count += 1
                payload.has_visual = True
            summary_parts = []
            if meta.get("duration"):
                summary_parts.append(f"{meta.get('duration', 0):.0f}s")
            if meta.get("width") and meta.get("height"):
                summary_parts.append(f"{meta.get('width')}×{meta.get('height')}")
            if meta.get("fps"):
                summary_parts.append(f"{meta.get('fps', 0):.1f}fps")
            if meta.get("has_audio") is not None:
                summary_parts.append("含音轨" if meta.get("has_audio") else "无音轨")
            if meta.get("error"):
                summary_parts.append(str(meta.get("error")))
            summary = "、".join(summary_parts)
            status = str(getattr(upload, "status", "ready") or "ready")
            notes.append(
                f"- {filename}：视频{('（' + summary + '）') if summary else ''}；"
                f"已附 {len(frames)} 格故事板（关键帧时间 {'、'.join(frame_times) or '无'}），"
                f"音轨转写{'已附在素材文本中' if transcript else '暂无'}。"
            )
            if status == "processing":
                notes.append("  转写还在后台跑：现在只能依据画面回答，不要编造对话内容。")
            if transcript:
                notes.append(f"  转写开头：{transcript[:300]}")
            channels = []
            if frames:
                channels.append("画面")
            if transcript:
                channels.append("转写")
            payload.manifest.append(
                {
                    "file": filename,
                    "kind": "视频",
                    "channels": channels,
                    "coverage": (
                        f"故事板 {len(frames)} 格（{'、'.join(frame_times)}）可与转写对齐"
                        if transcript and _TIMESTAMP_RE.search(transcript) and frames
                        else (
                            "转写无时间戳，只能按内容大致对应"
                            if transcript
                            else (f"仅有故事板 {len(frames)} 格画面" if frames else "无可用通道")
                        )
                    ),
                }
            )
            continue

        if kind in (KIND_AUDIO, KIND_TRANSCRIPT):
            transcript = _read_text(upload).strip()
            notes.append(
                f"- {filename}：音频/转写素材，未附画面；"
                f"{'转写文本已在素材中' if transcript else '暂无可用转写'}。"
            )
            payload.manifest.append(
                {
                    "file": filename,
                    "kind": "音频/转写",
                    "channels": ["转写"] if transcript else [],
                    "coverage": (
                        "可按时间戳定位"
                        if transcript and _TIMESTAMP_RE.search(transcript)
                        else ("仅有文字，无时间戳" if transcript else "无可用转写")
                    ),
                }
            )

    if payload.has_visual:
        header = (
            "# 本轮视觉素材\n"
            "用户上传的图片/视频关键帧已直接附在下面。先看画面，再回答或修改；"
            "看不清的细节要明说，不要用 OCR 文本猜画面里没有的东西。"
        )
        payload.notes = "\n".join(
            part for part in [header, *notes, _manifest_note(payload)] if part
        )
    elif notes:
        payload.notes = "\n".join(
            part for part in ["# 本轮媒体素材", *notes, _manifest_note(payload)] if part
        )
    return payload


__all__ = ["MediaPayload", "build_media_payload"]
