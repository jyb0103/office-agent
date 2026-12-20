"""图片 / 视频工具：看懂画面，再按用户的要求改一版。

为什么要有这一组：`file.read` 只返回识别出来的文字，图片里没有字时模型只能
看到「没有可读文字」；用户说「把这张图调亮、裁掉右边」时，模型手里既没有
尺寸也没有可编辑的入口。这里补两件事：

- `media.inspect`：给出尺寸、亮度、主色、OCR 摘要，视频再给时长、帧率与关键帧；
- `media.edit_image` / `media.edit_video`：把「调亮、裁剪、旋转、缩放、加水印、
  裁时间段、静音、抽帧」落成确定性的本地文件，**只往产物目录写新文件**。

画面理解不在这里做——`services.media_context` 已经把图片与视频关键帧作为
多模态输入交给模型；这一层只负责「模型决定要改什么」之后的执行。
"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from ...core.subprocess_utils import run_with_tree_kill
from ...core.utils import new_id, now_iso, sha256_file
from ...domain.entities import Artifact, UploadInfo
from ...domain.enums import ArtifactType
from ...domain.media import KIND_IMAGE, KIND_VIDEO, media_kind
from ..spec import EFFECT_OUTPUT, ToolContext, tool

_IMAGE_CONTENT_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
}
_VIDEO_CONTENT_TYPES = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".webm": "video/webm",
    ".mkv": "video/x-matroska",
    ".avi": "video/x-msvideo",
}

#: 文件名里带这些词的抽帧结果，是模型自己用来「核对画面」的检查帧，不是给用户的产物。
#:
#: 2026-12-18 的真实事故：模型为了确认片尾抽了 5 张帧，全部登记成用户可见产物，
#: 最后预算耗尽时还回复「做好了，《_probe_c_2s_frame.png》已经放进产物仓库」——
#: 用户收到的是一张调试帧。检查帧一律不登记、不交付，最终回复里也不许提。
_DEBUG_NAME_MARKS = (
    "probe",
    "debug",
    "check",
    "verify",
    "inspect",
    "tmp",
    "temp",
    "检查",
    "核对",
    "调试",
    "验证用",
)


def _is_debug_frame(name: str) -> bool:
    """这个抽帧结果是不是模型自用的检查帧（不是给用户的产物）。"""
    stem = Path(name).stem.strip().lower()
    if not stem:
        return False
    if stem.startswith("_"):
        return True
    return any(mark in stem for mark in _DEBUG_NAME_MARKS)


def _resolve_upload(ctx: ToolContext, source: str, *, kinds: set[str]) -> UploadInfo:
    """按文件名或 artifact_id 找当前会话的图片/视频；空 source 取第一个。

    先找上传素材，再找本会话已经产出的图片/视频：模型改完图常会回头
    「再看一眼新图」，如果只能解析上传素材，它会以为产物不存在、转去写脚本。
    """
    wanted = (source or "").strip()
    candidates = [
        upload
        for upload in ctx.uploads
        if media_kind(upload.ext) in kinds and Path(upload.path).exists()
    ]
    if candidates:
        if not wanted:
            return candidates[0]
        for upload in candidates:
            if upload.filename == wanted or upload.artifact_id == wanted:
                return upload
        for upload in candidates:
            if Path(upload.filename).stem == wanted:
                return upload

    # 产物里的图片/视频：找得到就当成只读素材，供 inspect 复核。
    try:
        artifacts = ctx.artifacts.list(thread_id=ctx.thread_id, limit=200)
    except Exception:
        artifacts = []
    for artifact in artifacts:
        if artifact.type not in (ArtifactType.IMAGE.value, ArtifactType.VIDEO.value):
            continue
        if not Path(artifact.path).exists():
            continue
        if (
            wanted
            and artifact.filename != wanted
            and artifact.id != wanted
            and Path(artifact.filename).stem != wanted
        ):
            continue
        return UploadInfo(
            artifact_id=artifact.id,
            filename=artifact.filename,
            path=artifact.path,
            ext=Path(artifact.filename).suffix.lower().lstrip("."),
            chars=0,
            parsed=True,
        )

    if not candidates:
        raise ValueError("当前会话没有可用的图片/视频素材，请先上传")
    raise ValueError(f"没找到素材「{wanted}」，当前可用：{'、'.join(u.filename for u in candidates)}")


def _read_ocr(upload: UploadInfo, limit: int = 900) -> str:
    """OCR / 转写文本只是辅助：画面本身已经在模型上下文里。"""
    if not upload.text_path:
        return ""
    path = Path(upload.text_path)
    if not path.exists():
        return ""
    try:
        return path.read_text(encoding="utf-8", errors="ignore").strip()[:limit]
    except OSError:
        return ""


def _hex_color(rgb: tuple[int, int, int]) -> str:
    return "#{:02x}{:02x}{:02x}".format(*rgb)


def _image_stats(path: Path) -> dict[str, Any]:
    from PIL import Image, ImageStat

    with Image.open(path) as image:
        image = image.convert("RGB")
        width, height = image.size
        stat = ImageStat.Stat(image.convert("L"))
        brightness = round((stat.mean[0] / 255) * 100, 1)
        small = image.resize((64, 64))
        colors = small.getcolors(64 * 64) or []
        top = sorted(colors, key=lambda item: item[0], reverse=True)[:5]
        palette = [_hex_color(rgb) for _count, rgb in top]
        # 方差越大，边缘越多；给模型一个「这张图是不是糊/是不是纯色」的抓手
        try:
            gray = image.convert("L")
            histogram = gray.histogram()
            total = sum(histogram)
            mean = sum(i * n for i, n in enumerate(histogram)) / max(total, 1)
            variance = sum(((i - mean) ** 2) * n for i, n in enumerate(histogram)) / max(total, 1)
            contrast = round(math.sqrt(variance), 1)
        except Exception:
            contrast = 0.0
        return {
            "kind": KIND_IMAGE,
            "width": width,
            "height": height,
            "mode": image.mode,
            "format": (image.format or path.suffix.lstrip(".")).upper(),
            "brightness": brightness,
            "contrast": contrast,
            "palette": palette,
        }


def _video_stats(path: Path) -> dict[str, Any]:
    import av

    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        duration = 0.0
        if stream.duration is not None and stream.time_base is not None:
            duration = float(stream.duration * stream.time_base)
        elif container.duration is not None:
            duration = float(container.duration / av.time_base)
        rate = float(stream.average_rate) if stream.average_rate is not None else 0.0
        return {
            "kind": KIND_VIDEO,
            "width": int(stream.codec_context.width or 0),
            "height": int(stream.codec_context.height or 0),
            "duration_seconds": round(duration, 2),
            "fps": round(rate, 2),
            "codec": stream.codec_context.name,
            "has_audio": any(stream.type == "audio" for stream in container.streams),
        }


def _save_artifact(
    ctx: ToolContext,
    *,
    path: Path,
    artifact_type: ArtifactType,
    filename: str,
    content_type: str,
    extra: dict[str, Any],
) -> Artifact:
    artifact = Artifact(
        id=new_id("art"),
        thread_id=ctx.thread_id,
        run_id=ctx.run_id,
        type=artifact_type,
        filename=filename,
        path=str(path),
        size=path.stat().st_size,
        sha256=sha256_file(path),
        content_type=content_type,
        created_at=now_iso(),
        extra=extra,
    )
    ctx.artifacts.add(artifact)
    ctx.register_artifact(artifact)
    return artifact


@tool(
    "media.inspect",
    "检查当前会话里的图片或视频：图片给尺寸、亮度、对比度、主色和 OCR 摘要；"
    "视频给时长、帧率、分辨率、编码与是否有音轨。改图 / 剪视频前先调用它拿尺寸。"
    "source 可传文件名或 artifact_id，不传则取第一个图片/视频。",
    risk="low",
)
def inspect_media(ctx: ToolContext, source: str = "") -> dict[str, Any]:
    upload = _resolve_upload(ctx, source, kinds={KIND_IMAGE, KIND_VIDEO})
    path = Path(upload.path)
    kind = media_kind(upload.ext)
    try:
        stats = _image_stats(path) if kind == KIND_IMAGE else _video_stats(path)
    except Exception as exc:
        return {
            "ok": False,
            "error": f"读不出这个素材的画面信息：{exc}",
            "_summary": f"{upload.filename} 的画面信息读取失败",
        }
    ocr = _read_ocr(upload)
    if ocr:
        stats["ocr_excerpt"] = ocr
    stats.update(
        {
            "ok": True,
            "filename": upload.filename,
            "artifact_id": upload.artifact_id,
            "size": path.stat().st_size,
        }
    )
    label = "图片" if kind == KIND_IMAGE else "视频"
    if kind == KIND_IMAGE:
        summary = (
            f"{upload.filename}：{stats['width']}×{stats['height']}，"
            f"亮度 {stats['brightness']}/100，主色 {'、'.join(stats['palette'][:3])}"
        )
    else:
        summary = (
            f"{upload.filename}：{stats['width']}×{stats['height']}，"
            f"时长 {stats['duration_seconds']} 秒，{stats['fps']} fps"
        )
    stats["_summary"] = f"{label} {summary}"
    return stats


def _parse_crop(crop: str, width: int, height: int) -> tuple[int, int, int, int] | None:
    """`left,top,right,bottom`：0-100 视为百分比，带 px 视为像素，0-1 视为比例。"""
    raw = (crop or "").strip()
    if not raw:
        return None
    parts = [part.strip() for part in raw.replace("，", ",").split(",")]
    if len(parts) != 4:
        raise ValueError("crop 需要四个数：left,top,right,bottom")
    values: list[float] = []
    percent = False
    for part in parts:
        text = part.lower().replace("px", "").strip()
        try:
            value = float(text)
        except ValueError as exc:
            raise ValueError(f"crop 里的「{part}」不是数字") from exc
        if "%" in part:
            percent = True
        values.append(value)
    if percent or any(value > 1 for value in values):
        left = int(width * values[0] / 100)
        top = int(height * values[1] / 100)
        right = int(width * values[2] / 100)
        bottom = int(height * values[3] / 100)
    else:
        left = int(width * values[0])
        top = int(height * values[1])
        right = int(width * values[2])
        bottom = int(height * values[3])
    left, top = max(0, left), max(0, top)
    right, bottom = min(width, right), min(height, bottom)
    if right - left < 8 or bottom - top < 8:
        raise ValueError("裁剪后宽高太小，检查 crop 四个数")
    return left, top, right, bottom


def _load_font(size: int):
    from PIL import ImageFont

    for name in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(str(Path("C:/Windows/Fonts") / name), size)
        except OSError:
            continue
    return ImageFont.load_default()


def _add_watermark(image, text: str, position: str):
    from PIL import ImageDraw

    overlay = image.convert("RGBA")
    draw = ImageDraw.Draw(overlay)
    font = _load_font(max(16, int(image.width * 0.035)))
    bbox = draw.textbbox((0, 0), text, font=font)
    text_w, text_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    margin = max(12, int(image.width * 0.02))
    positions = {
        "top-left": (margin, margin),
        "top-right": (image.width - text_w - margin, margin),
        "bottom-left": (margin, image.height - text_h - margin),
        "center": ((image.width - text_w) // 2, (image.height - text_h) // 2),
        "bottom-right": (image.width - text_w - margin, image.height - text_h - margin),
    }
    x, y = positions.get(position, positions["bottom-right"])
    pad = max(6, int(font.size * 0.3))
    draw.rounded_rectangle(
        (x - pad, y - pad, x + text_w + pad, y + text_h + pad),
        radius=max(4, pad),
        fill=(0, 0, 0, 110),
    )
    draw.text((x, y), text, font=font, fill=(255, 255, 255, 235))
    return overlay.convert(image.mode)


# ---------------------------------------------------------------------------
# 自然语言风格编辑（本地近似）
# ---------------------------------------------------------------------------

#: 这些要求属于「语义重绘」：换背景、删人、换脸、生成新主体。
#: 本地 PIL/OpenCV 做不到，硬做只会把原图涂坏。明确拒绝并指向可插拔的大模型编辑器。
_SEMANTIC_REWRITE_TERMS = (
    "换背景",
    "背景替换",
    "换人物",
    "换脸",
    "换衣服",
    "删除人物",
    "去掉人物",
    "移除人物",
    "删除路人",
    "去掉路人",
    "抠图",
    "去背景",
    "生成一张",
    "重新生成",
    "重绘",
    "扩图",
)


def _style_ops(instruction: str) -> list[str]:
    text = (instruction or "").strip().lower()
    if not text:
        raise ValueError("instruction 不能为空：用一句话说明想改成的风格、色调或质感")
    hits = [term for term in _SEMANTIC_REWRITE_TERMS if term in text]
    if hits:
        raise ValueError(
            "这条要求属于换背景/删人物/重绘等语义编辑，本地风格引擎做不到，"
            "请调用 media.edit_image_ai（需配置图像编辑模型）；不会用滤镜冒充重绘结果"
        )
    ops: list[str] = []
    rules = (
        ("pencil", ("素描", "铅笔画", "线稿")),
        ("watercolor", ("水彩", "水彩画")),
        ("oil", ("油画", "厚涂")),
        ("cartoon", ("卡通", "动漫", "漫画")),
        ("grayscale", ("黑白", "灰度", "单色")),
        ("vintage", ("复古", "怀旧", "胶片", "老照片")),
        ("fresh", ("清新", "日系", "明亮", "通透", "干净")),
        ("cyber", ("赛博", "霓虹", "未来感", "科技感")),
        ("warm", ("暖色", "暖调", "夕阳", "暖光")),
        ("cool", ("冷色", "冷调", "蓝调", "冷光")),
        ("soft", ("柔光", "朦胧", "梦幻", "柔焦")),
        ("vignette", ("暗角", "晕影")),
        ("border", ("边框", "白边", "留白边")),
        ("blur_bg", ("背景虚化", "虚化背景", "景深")),
        ("sharpen", ("清晰", "锐化", "更清楚")),
        ("contrast", ("高对比", "增强对比", "对比度")),
        ("bright", ("调亮", "提亮", "亮一点")),
        ("dark", ("调暗", "压暗", "暗一点")),
    )
    for op, words in rules:
        if any(word in text for word in words):
            ops.append(op)
    # 饱和度是一对反向词，不能同时命中“饱和度”和“降低饱和度”。先判降低，
    # 再判提高；否则一句“降低饱和度”会先后执行两次，颜色被拉回去。
    if any(word in text for word in ("降低饱和度", "低饱和", "褪色", "淡雅", "去色")):
        ops.append("desaturate")
    elif any(word in text for word in ("饱和度", "鲜艳", "色彩浓")):
        ops.append("saturate")
    # 对比度同理：明确“降低/减弱”时不要走增强分支。
    if any(word in text for word in ("降低对比", "减弱对比", "低对比")):
        ops = [op for op in ops if op != "contrast"]
        ops.append("soft_contrast")
    if not ops:
        raise ValueError(
            "没识别出可执行的风格。可写：黑白、复古胶片、清新日系、赛博霓虹、水彩、"
            "素描、油画、卡通、暖色、冷色、柔光、暗角、白边、背景虚化、锐化等"
        )
    return ops


def _apply_local_style(image, ops: list[str], strength: float):
    """按风格词做本地近似；strength 控制与原图的混合比例。"""
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

    amount = max(0.0, min(1.0, float(strength)))
    actions: list[str] = []
    work = image.convert("RGB")
    original = work.copy()

    def _cv2():
        try:
            import cv2  # type: ignore
            import numpy as np  # type: ignore

            return cv2, np
        except Exception:
            return None, None

    for op in ops:
        if op == "grayscale":
            work = ImageOps.grayscale(work).convert("RGB")
            actions.append("黑白")
        elif op == "pencil":
            cv2, np = _cv2()
            if cv2 is not None:
                gray, _ = cv2.pencilSketch(np.array(work), sigma_s=60, sigma_r=0.07, shade_factor=0.05)
                work = Image.fromarray(gray)
            else:
                work = ImageOps.grayscale(work).filter(ImageFilter.CONTOUR).convert("RGB")
            actions.append("素描")
        elif op == "watercolor":
            cv2, np = _cv2()
            if cv2 is not None:
                work = Image.fromarray(cv2.stylization(np.array(work), sigma_s=60, sigma_r=0.45))
            else:
                work = work.filter(ImageFilter.SMOOTH_MORE)
            work = ImageEnhance.Color(work).enhance(1.12)
            actions.append("水彩")
        elif op == "oil":
            cv2, np = _cv2()
            if cv2 is not None:
                work = Image.fromarray(
                    cv2.edgePreservingFilter(np.array(work), flags=1, sigma_s=60, sigma_r=0.4)
                )
            else:
                work = work.filter(ImageFilter.SMOOTH_MORE)
            actions.append("油画")
        elif op == "cartoon":
            cv2, np = _cv2()
            if cv2 is not None:
                work = Image.fromarray(cv2.stylization(np.array(work), sigma_s=80, sigma_r=0.35))
            work = ImageEnhance.Color(work).enhance(1.2)
            work = ImageEnhance.Contrast(work).enhance(1.08)
            actions.append("卡通")
        elif op == "vintage":
            sepia = ImageOps.colorize(ImageOps.grayscale(work), "#3b2a1a", "#f0d9b5")
            work = Image.blend(work, sepia, 0.55)
            work = ImageEnhance.Contrast(work).enhance(1.06)
            work = ImageEnhance.Color(work).enhance(0.82)
            actions.append("复古胶片")
        elif op == "fresh":
            work = ImageEnhance.Brightness(work).enhance(1.08)
            work = ImageEnhance.Contrast(work).enhance(0.96)
            work = ImageEnhance.Color(work).enhance(0.92)
            actions.append("清新日系")
        elif op == "cyber":
            r, g, b = work.split()
            r = r.point(lambda value: min(255, int(value * 1.06 + 4)))
            g = g.point(lambda value: min(255, int(value * 0.96)))
            b = b.point(lambda value: min(255, int(value * 1.16 + 8)))
            work = Image.merge("RGB", (r, g, b))
            work = ImageEnhance.Contrast(work).enhance(1.14)
            work = ImageEnhance.Color(work).enhance(1.2)
            actions.append("赛博霓虹")
        elif op in ("warm", "cool"):
            r, g, b = work.split()
            factor = 1.08 if op == "warm" else 0.94
            inverse = 0.94 if op == "warm" else 1.08
            # 默认参数把当前值绑死在函数上：直接闭包捕获 factor/inverse 时，
            # ruff 的 B023 会告警，将来若 point() 改成延迟执行就会用到最后一次的值。
            r = r.point(lambda value, factor=factor: min(255, int(value * factor)))
            b = b.point(lambda value, inverse=inverse: min(255, int(value * inverse)))
            work = Image.merge("RGB", (r, g, b))
            actions.append("暖色" if op == "warm" else "冷色")
        elif op == "soft":
            glow = work.filter(ImageFilter.GaussianBlur(radius=max(2, min(work.size) * 0.018)))
            work = Image.blend(work, glow, 0.22)
            actions.append("柔光")
        elif op == "vignette":
            width, height = work.size
            mask = Image.new("L", (width, height), 0)
            draw = ImageDraw.Draw(mask)
            inset = int(min(width, height) * 0.08)
            draw.ellipse((inset, inset, width - inset, height - inset), fill=255)
            mask = mask.filter(ImageFilter.GaussianBlur(max(8, min(width, height) * 0.12)))
            dark = ImageEnhance.Brightness(work).enhance(0.55)
            work = Image.composite(work, dark, mask)
            actions.append("暗角")
        elif op == "border":
            width, height = work.size
            pad = max(8, int(min(width, height) * 0.035))
            canvas = Image.new("RGB", (width + pad * 2, height + pad * 2), "white")
            canvas.paste(work, (pad, pad))
            work = canvas
            actions.append("白边")
        elif op == "blur_bg":
            width, height = work.size
            blurred = work.filter(ImageFilter.GaussianBlur(radius=max(3, min(width, height) * 0.012)))
            mask = Image.new("L", (width, height), 255)
            draw = ImageDraw.Draw(mask)
            draw.ellipse(
                (width * 0.18, height * 0.12, width * 0.82, height * 0.88),
                fill=0,
            )
            mask = mask.filter(ImageFilter.GaussianBlur(max(6, min(width, height) * 0.06)))
            work = Image.composite(work, blurred, mask)
            actions.append("背景虚化")
        elif op == "sharpen":
            work = ImageEnhance.Sharpness(work).enhance(1.35)
            actions.append("锐化")
        elif op == "contrast":
            work = ImageEnhance.Contrast(work).enhance(1.15)
            actions.append("增强对比")
        elif op == "soft_contrast":
            work = ImageEnhance.Contrast(work).enhance(0.86)
            actions.append("降低对比")
        elif op == "bright":
            work = ImageEnhance.Brightness(work).enhance(1.12)
            actions.append("提亮")
        elif op == "dark":
            work = ImageEnhance.Brightness(work).enhance(0.88)
            actions.append("压暗")
        elif op == "saturate":
            work = ImageEnhance.Color(work).enhance(1.18)
            actions.append("提高饱和度")
        elif op == "desaturate":
            work = ImageEnhance.Color(work).enhance(0.78)
            actions.append("降低饱和度")

    if amount < 0.999:
        work = Image.blend(original, work, amount)
        actions.append(f"强度 {amount:.0%}")
    return work, actions


def _save_pil_image(
    ctx: ToolContext,
    *,
    image,
    source_path: Path,
    output_name: str,
    upload: UploadInfo,
    extra: dict[str, Any],
) -> tuple[Path, Artifact]:
    from PIL import Image as PILImage

    ext = Path(output_name).suffix.lower() if output_name else source_path.suffix.lower()
    if ext not in _IMAGE_CONTENT_TYPES:
        ext = ".png"
    stem = Path(output_name).stem if output_name else f"{source_path.stem}_edited"
    target = ctx.storage.new_artifact_path(f"{stem or 'edited'}{ext}")
    save_image = image
    if ext in (".jpg", ".jpeg") and save_image.mode == "RGBA":
        backdrop = PILImage.new("RGB", save_image.size, "white")
        backdrop.paste(save_image, mask=save_image.getchannel("A"))
        save_image = backdrop
    save_image.save(target, format="JPEG" if ext in (".jpg", ".jpeg") else None, quality=92)
    artifact = _save_artifact(
        ctx,
        path=target,
        artifact_type=ArtifactType.IMAGE,
        filename=target.name,
        content_type=_IMAGE_CONTENT_TYPES[ext],
        extra={"source": upload.filename, "source_artifact_id": upload.artifact_id, **extra},
    )
    return target, artifact


@tool(
    "media.edit_image_nl",
    "按自然语言修改图片的风格、色调与质感（本地近似）：黑白、复古胶片、清新日系、"
    "赛博霓虹、水彩、素描、油画、卡通、暖色、冷色、柔光、暗角、白边、背景虚化、锐化等。"
    "只做风格/色彩/质感，不做换背景、删人物、换脸、重绘；这类语义编辑请用 media.edit_image_ai。"
    "instruction 是用户原话，strength 0-1 控制效果强弱；产物是新文件，原图不动。",
    risk="high",
    effect=lambda _args: EFFECT_OUTPUT,
)
def edit_image_nl(
    ctx: ToolContext,
    instruction: str,
    source: str = "",
    strength: float = 0.75,
    output_name: str = "",
) -> dict[str, Any]:
    from PIL import Image, ImageOps

    try:
        ops = _style_ops(instruction)
    except ValueError as exc:
        return {
            "ok": False,
            "code": "unsupported_instruction",
            "error": str(exc),
            "fallback": "media.edit_image_ai",
            "_summary": "这条图片要求需要语义编辑，本地风格引擎没有执行",
        }
    try:
        upload = _resolve_upload(ctx, source, kinds={KIND_IMAGE})
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "_summary": "没有可修改的图片"}
    source_path = Path(upload.path)
    try:
        with Image.open(source_path) as opened:
            image = ImageOps.exif_transpose(opened)
            image.load()
    except Exception as exc:
        return {"ok": False, "error": f"打不开这张图：{exc}", "_summary": "图片读取失败"}
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
    try:
        result, actions = _apply_local_style(image, ops, strength)
        target, artifact = _save_pil_image(
            ctx,
            image=result,
            source_path=source_path,
            output_name=output_name,
            upload=upload,
            extra={
                "width": result.width,
                "height": result.height,
                "operations": actions,
                "instruction": instruction[:300],
                "engine": "local_style",
            },
        )
    except Exception as exc:
        return {"ok": False, "error": f"风格处理失败：{exc}", "_summary": "图片风格处理失败"}
    return {
        "ok": True,
        "artifact_id": artifact.id,
        "filename": artifact.filename,
        "path": str(target),
        "width": result.width,
        "height": result.height,
        "size": artifact.size,
        "operations": actions,
        "engine": "local_style",
        "_summary": f"已按「{instruction[:40]}」生成图片《{artifact.filename}》，"
        f"{result.width}×{result.height}，本地风格：{'、'.join(actions)}",
    }


@tool(
    "media.edit_image_ai",
    "按自然语言做语义级图片编辑：换背景、删/加元素、改风格、按描述重绘。"
    "按 IMAGE_EDIT_PROVIDER 选择适配器：openai（OpenAI 兼容 /images/edits）、"
    "volcengine（火山方舟 Seedream/SeedEdit）、gemini（Gemini 图像编辑）；"
    "需要配置 IMAGE_EDIT_API_KEY 与 IMAGE_EDIT_MODEL（openai 还需 IMAGE_EDIT_BASE_URL）。"
    "未配置会明确报错，不会用滤镜冒充。"
    "只改用户点名的内容，未提到的区域、文字和人物身份尽量保持；产物是新文件。",
    risk="high",
    effect=lambda _args: EFFECT_OUTPUT,
)
def edit_image_ai(
    ctx: ToolContext,
    instruction: str,
    source: str = "",
    size: str = "1024x1024",
    output_name: str = "",
) -> dict[str, Any]:
    from PIL import Image, ImageOps

    if not (instruction or "").strip():
        return {"ok": False, "error": "instruction 不能为空", "_summary": "没有图片编辑指令"}
    try:
        upload = _resolve_upload(ctx, source, kinds={KIND_IMAGE})
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "_summary": "没有可修改的图片"}
    source_path = Path(upload.path)
    try:
        from ...services.image_edit_provider import edit_image_bytes, provider_status

        status = provider_status()
        if not status["configured"]:
            return {
                "ok": False,
                "code": "image_edit_provider_unavailable",
                "error": "未配置语义图像编辑模型。请设置 IMAGE_EDIT_API_KEY、IMAGE_EDIT_MODEL，"
                "按需设置 IMAGE_EDIT_PROVIDER（openai/volcengine/gemini）与 IMAGE_EDIT_BASE_URL；"
                "本地风格编辑可用 media.edit_image_nl。",
                "fallback": "media.edit_image_nl",
                "_summary": "语义图片编辑未配置模型，未生成图片",
            }
        prompt = (
            "Edit the provided image. Apply only the requested change: "
            f"{instruction.strip()}. Preserve the identity, composition, text, and all "
            "unmentioned details. Do not add watermarks, captions, or extra objects. "
            "Return one edited image."
        )
        payload = edit_image_bytes(source_path, prompt=prompt, size=size)
    except Exception as exc:
        return {
            "ok": False,
            "code": "image_edit_provider_error",
            "error": f"语义图像编辑失败：{exc}",
            "fallback": "media.edit_image_nl",
            "_summary": "语义图片编辑失败，未生成图片",
        }
    try:
        import io

        with Image.open(io.BytesIO(payload)) as opened:
            result = ImageOps.exif_transpose(opened)
            result.load()
            result = result.convert("RGB")
    except Exception as exc:
        return {"ok": False, "error": f"模型返回的不是可读图片：{exc}", "_summary": "图片解码失败"}
    try:
        target, artifact = _save_pil_image(
            ctx,
            image=result,
            source_path=source_path,
            output_name=output_name or f"{source_path.stem}_ai.png",
            upload=upload,
            extra={
                "width": result.width,
                "height": result.height,
                "operations": ["语义编辑"],
                "instruction": instruction[:300],
                "engine": "image_edit_provider",
                "provider": status.get("provider", ""),
                "model": status.get("model", ""),
            },
        )
    except Exception as exc:
        return {"ok": False, "error": f"保存图片失败：{exc}", "_summary": "图片保存失败"}
    return {
        "ok": True,
        "artifact_id": artifact.id,
        "filename": artifact.filename,
        "path": str(target),
        "width": result.width,
        "height": result.height,
        "size": artifact.size,
        "engine": "image_edit_provider",
        "_summary": f"已按「{instruction[:40]}」做语义图片编辑，生成《{artifact.filename}》",
    }


@tool(
    "media.edit_image",
    "按用户的要求修改当前会话里的图片，产出新的图片文件（不改原图）。"
    "常用参数：crop='left,top,right,bottom'（0-100 百分比，如 '10,0,90,100' 表示裁掉左右各 10%）；"
    "resize_width / resize_height；rotate 角度；flip=horizontal|vertical；"
    "brightness / contrast / saturation / sharpness（1 为原样，1.15 表示提高 15%）；"
    "blur 半径；grayscale=true；watermark 文字。改之前先用 media.inspect 看尺寸。",
    risk="high",
    effect=lambda _args: EFFECT_OUTPUT,
)
def edit_image(
    ctx: ToolContext,
    source: str = "",
    crop: str = "",
    resize_width: int = 0,
    resize_height: int = 0,
    rotate: float = 0,
    flip: str = "",
    brightness: float = 1.0,
    contrast: float = 1.0,
    saturation: float = 1.0,
    sharpness: float = 1.0,
    blur: float = 0.0,
    grayscale: bool = False,
    watermark: str = "",
    watermark_position: str = "bottom-right",
    output_name: str = "",
) -> dict[str, Any]:
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps

    try:
        upload = _resolve_upload(ctx, source, kinds={KIND_IMAGE})
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "_summary": "没有可修改的图片"}
    source_path = Path(upload.path)
    try:
        with Image.open(source_path) as opened:
            image = ImageOps.exif_transpose(opened)
            image.load()
    except Exception as exc:
        return {"ok": False, "error": f"打不开这张图：{exc}", "_summary": "图片读取失败"}

    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA" if "A" in image.getbands() else "RGB")
    actions: list[str] = []

    try:
        box = _parse_crop(crop, image.width, image.height)
        if box:
            image = image.crop(box)
            actions.append(f"裁剪 {box[2] - box[0]}×{box[3] - box[1]}")
        if rotate:
            image = image.rotate(float(rotate), expand=True, resample=Image.Resampling.BICUBIC)
            actions.append(f"旋转 {rotate:g}°")
        if flip:
            key = flip.strip().lower()
            if key in ("horizontal", "h", "左右"):
                image = ImageOps.mirror(image)
                actions.append("水平翻转")
            elif key in ("vertical", "v", "上下"):
                image = ImageOps.flip(image)
                actions.append("垂直翻转")
            elif key in ("both", "全部"):
                image = ImageOps.mirror(ImageOps.flip(image))
                actions.append("水平+垂直翻转")
        if resize_width or resize_height:
            width = int(resize_width) if resize_width else round(
                image.width * int(resize_height) / max(image.height, 1)
            )
            height = int(resize_height) if resize_height else round(
                image.height * int(resize_width) / max(image.width, 1)
            )
            image = image.resize((max(1, width), max(1, height)), Image.Resampling.LANCZOS)
            actions.append(f"缩放到 {width}×{height}")
        if brightness != 1.0:
            image = ImageEnhance.Brightness(image).enhance(max(0.0, float(brightness)))
            actions.append(f"亮度 ×{brightness:g}")
        if contrast != 1.0:
            image = ImageEnhance.Contrast(image).enhance(max(0.0, float(contrast)))
            actions.append(f"对比度 ×{contrast:g}")
        if saturation != 1.0:
            image = ImageEnhance.Color(image).enhance(max(0.0, float(saturation)))
            actions.append(f"饱和度 ×{saturation:g}")
        if sharpness != 1.0:
            image = ImageEnhance.Sharpness(image).enhance(max(0.0, float(sharpness)))
            actions.append(f"锐度 ×{sharpness:g}")
        if blur and float(blur) > 0:
            image = image.filter(ImageFilter.GaussianBlur(radius=float(blur)))
            actions.append(f"高斯模糊 r={blur:g}")
        if grayscale:
            image = ImageOps.grayscale(image).convert("RGB")
            actions.append("转灰度")
        if watermark.strip():
            image = _add_watermark(image, watermark.strip()[:40], watermark_position)
            actions.append("加水印")
    except (ValueError, OSError) as exc:
        return {"ok": False, "error": f"修改图片失败：{exc}", "_summary": "图片修改失败"}

    if not actions:
        return {
            "ok": False,
            "error": "没有给出任何修改项：至少指定 crop / resize / rotate / brightness 等一项",
            "_summary": "没有修改项，未生成图片",
        }

    ext = Path(output_name).suffix.lower() if output_name else source_path.suffix.lower()
    if ext not in _IMAGE_CONTENT_TYPES:
        ext = ".png"
    stem = Path(output_name).stem if output_name else f"{source_path.stem}_edited"
    target_name = f"{stem or 'edited'}{ext}"
    target = ctx.storage.new_artifact_path(target_name)
    try:
        save_image = image
        if ext in (".jpg", ".jpeg") and save_image.mode == "RGBA":
            from PIL import Image as PILImage

            backdrop = PILImage.new("RGB", save_image.size, "white")
            backdrop.paste(save_image, mask=save_image.getchannel("A"))
            save_image = backdrop
        save_image.save(target, format="JPEG" if ext in (".jpg", ".jpeg") else None, quality=92)
    except Exception as exc:
        return {"ok": False, "error": f"保存图片失败：{exc}", "_summary": "图片保存失败"}

    artifact = _save_artifact(
        ctx,
        path=target,
        artifact_type=ArtifactType.IMAGE,
        filename=target.name,
        content_type=_IMAGE_CONTENT_TYPES[ext],
        extra={
            "source": upload.filename,
            "source_artifact_id": upload.artifact_id,
            "width": image.width,
            "height": image.height,
            "operations": actions,
        },
    )
    return {
        "ok": True,
        "artifact_id": artifact.id,
        "filename": artifact.filename,
        "path": str(target),
        "width": image.width,
        "height": image.height,
        "size": artifact.size,
        "operations": actions,
        "_summary": f"已生成图片《{artifact.filename}》，{image.width}×{image.height}，"
        f"做了 {'、'.join(actions)}",
    }


def _ffmpeg_exe() -> str:
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return shutil.which("ffmpeg") or ""


def _ffmpeg_missing_reason() -> str:
    """说清「为什么找不到 ffmpeg」——两种情况原因完全不同，不能混成一句。"""
    try:
        import imageio_ffmpeg  # noqa: F401

        return (
            "imageio-ffmpeg 已安装但取不到可执行文件，可能是本机权限或文件被占用；"
            "若同一进程里脚本也起不来，请重启 Office Agent 后端服务再试。"
        )
    except Exception as exc:
        return (
            f"imageio-ffmpeg 没能导入（{type(exc).__name__}），系统 PATH 里也没有 ffmpeg；"
            "若同一进程里脚本也起不来，请重启 Office Agent 后端服务再试。"
        )


def _detect_silences(
    ffmpeg: str, source_path: Path, *, noise_db: float, min_silence: float
) -> list[dict[str, float]]:
    """用 ffmpeg silencedetect 找静音段；只用于首尾粗剪，不做逐句切分。"""
    import re

    command = [
        ffmpeg,
        "-hide_banner",
        "-i",
        str(source_path),
        "-af",
        f"silencedetect=noise={float(noise_db):g}dB:d={max(0.1, float(min_silence)):g}",
        "-f",
        "null",
        "-",
    ]
    result = run_with_tree_kill(  # noqa: S603 - 参数均为本机路径，无 shell
        command, capture_output=True, text=True, timeout=180
    )
    silences: list[dict[str, float]] = []
    current: dict[str, float] = {}
    for line in result.stderr.splitlines():
        start = re.search(r"silence_start:\s*([0-9.]+)", line)
        if start:
            current = {"start": float(start.group(1))}
            continue
        end = re.search(r"silence_end:\s*([0-9.]+)", line)
        if end and current:
            current["end"] = float(end.group(1))
            silences.append(current)
            current = {}
    return silences


def _external_video_editor(
    source_path: Path, target: Path, plan: dict[str, Any]
) -> tuple[bool, str]:
    """可选外部剪辑 adapter：VIDEO_EDITOR_COMMAND 里的 {input}/{output}/{plan} 会被替换。

    命令由部署方配置，不接受用户输入；{plan} 是落盘的 JSON 文件路径（不是把整段
    JSON 拼进命令行，避免空格/引号把参数拆坏）。外部工具退出码非 0 或没生成文件
    时返回失败，不覆盖原视频。
    """
    import json
    import shlex

    template = os.environ.get("VIDEO_EDITOR_COMMAND", "").strip()
    if not template:
        return False, "未配置 VIDEO_EDITOR_COMMAND；把 editor 改成 ffmpeg，或先配置外部剪辑命令"
    plan_path = target.with_suffix(".plan.json")
    plan_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    parts = [
        part.replace("{input}", str(source_path))
        .replace("{output}", str(target))
        .replace("{plan}", str(plan_path))
        for part in shlex.split(template, posix=False)
    ]
    try:
        result = run_with_tree_kill(  # noqa: S603 - 命令来自部署配置，无 shell
            parts, capture_output=True, text=True, timeout=300
        )
    except Exception as exc:
        return False, f"外部剪辑命令启动失败：{exc}"
    if result.returncode != 0:
        return False, f"外部剪辑命令失败（退出码 {result.returncode}）：{result.stderr[-500:]}"
    if not target.exists() or target.stat().st_size == 0:
        return False, "外部剪辑命令没有生成输出文件"
    return True, ""


@tool(
    "media.auto_edit_video",
    "基础自动剪辑：检测首尾静音并自动剪掉，输出新 MP4；先传 dry_run=true 可只返回剪辑计划，"
    "人工确认后再用 start_override/end_override 调整。video 编辑后端默认 ffmpeg；"
    "editor='external' 时调用部署方配置的 VIDEO_EDITOR_COMMAND（约定 {input}/{output}/{plan}，"
    "其中 {plan} 是 JSON 计划文件路径）。"
    "原视频始终保留，产物带 source_artifact_id 可回退重做。",
    risk="high",
    effect=lambda _args: EFFECT_OUTPUT,
)
def auto_edit_video(
    ctx: ToolContext,
    source: str = "",
    mode: str = "trim_silence",
    noise_db: float = -35.0,
    min_silence: float = 0.6,
    padding: float = 0.15,
    start_override: float = 0.0,
    end_override: float = 0.0,
    dry_run: bool = False,
    editor: str = "ffmpeg",
    output_name: str = "",
) -> dict[str, Any]:
    if mode != "trim_silence":
        return {
            "ok": False,
            "code": "unsupported_mode",
            "error": f"暂不支持自动剪辑模式「{mode}」；当前支持 trim_silence（剪掉首尾静音）",
            "_summary": "自动剪辑模式不支持",
        }
    try:
        upload = _resolve_upload(ctx, source, kinds={KIND_VIDEO})
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "_summary": "没有可剪辑的视频"}
    source_path = Path(upload.path)
    try:
        stats = _video_stats(source_path)
    except Exception as exc:
        return {"ok": False, "error": f"读不出视频信息：{exc}", "_summary": "视频信息读取失败"}
    duration = float(stats.get("duration_seconds") or 0.0)
    if not stats.get("has_audio"):
        return {
            "ok": False,
            "code": "no_audio",
            "error": "这个视频没有音轨，无法按静音自动粗剪；可改用 media.edit_video 按秒裁剪",
            "plan": {"duration_seconds": duration, "mode": mode},
            "_summary": "视频无音轨，未自动剪辑",
        }
    ffmpeg = _ffmpeg_exe()
    if not ffmpeg:
        reason = _ffmpeg_missing_reason()
        return {
            "ok": False,
            "error": f"未找到 ffmpeg：{reason}",
            "_summary": "视频处理组件探测失败",
        }
    try:
        silences = _detect_silences(
            ffmpeg, source_path, noise_db=noise_db, min_silence=min_silence
        )
    except Exception as exc:
        return {"ok": False, "error": f"静音检测失败：{exc}", "_summary": "静音检测失败"}

    start = 0.0
    end = duration
    head = silences[0] if silences else None
    tail = silences[-1] if silences else None
    if head and head.get("start", 99) <= 0.12 and "end" in head:
        start = max(0.0, float(head["end"]) - max(0.0, float(padding)))
    if tail and tail.get("end", 0) >= duration - 0.2 and "start" in tail:
        end = min(duration, float(tail["start"]) + max(0.0, float(padding)))
    if start_override > 0:
        start = max(0.0, min(float(start_override), duration))
    if end_override > 0:
        end = max(start + 0.2, min(float(end_override), duration))
    if end - start < 0.5:
        return {
            "ok": False,
            "code": "empty_result",
            "error": "自动剪辑后不足 0.5 秒，检查噪声阈值 / padding / override",
            "_summary": "自动剪辑结果过短",
        }
    plan = {
        "source": upload.filename,
        "source_artifact_id": upload.artifact_id,
        "mode": mode,
        "duration_seconds": round(duration, 2),
        "kept": [round(start, 2), round(end, 2)],
        "removed_seconds": round(max(0.0, duration - (end - start)), 2),
        "silences": [
            {"start": round(item.get("start", 0), 2), "end": round(item.get("end", 0), 2)}
            for item in silences
        ],
        "noise_db": noise_db,
        "min_silence": min_silence,
        "padding": padding,
    }
    if dry_run:
        return {
            "ok": True,
            "changed": end - start < duration - 0.05,
            "dry_run": True,
            "plan": plan,
            "_summary": f"自动剪辑计划：保留 {start:.2f}-{end:.2f} 秒，"
            f"剪掉 {plan['removed_seconds']:.2f} 秒（未生成文件）",
        }
    if end - start >= duration - 0.05:
        return {
            "ok": True,
            "changed": False,
            "plan": plan,
            "message": "没有检测到需要剪掉的首尾静音",
            "_summary": "未检测到首尾静音，原视频保持不变",
        }

    target = ctx.storage.new_artifact_path(
        f"{Path(output_name).stem if output_name else source_path.stem}_auto.mp4"
    )
    if editor == "external":
        ok, error = _external_video_editor(source_path, target, plan)
        if not ok:
            return {"ok": False, "code": "external_editor_failed", "error": error, "_summary": "外部剪辑失败"}
    elif editor == "ffmpeg":
        command = [
            ffmpeg,
            "-y",
            "-ss",
            f"{start:.3f}",
            "-i",
            str(source_path),
            "-t",
            f"{end - start:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "20",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart",
            str(target),
        ]
        try:
            result = run_with_tree_kill(  # noqa: S603 - 参数均为本机路径，无 shell
                command, capture_output=True, text=True, timeout=300
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "自动剪辑超时（超过 5 分钟）", "_summary": "自动剪辑超时"}
        if result.returncode != 0 or not target.exists() or target.stat().st_size == 0:
            return {
                "ok": False,
                "error": f"自动剪辑失败：{result.stderr[-600:]}",
                "_summary": "自动剪辑失败",
            }
    else:
        return {
            "ok": False,
            "code": "unknown_editor",
            "error": f"未知 editor「{editor}」；可用 ffmpeg / external",
            "_summary": "剪辑后端不支持",
        }

    artifact = _save_artifact(
        ctx,
        path=target,
        artifact_type=ArtifactType.VIDEO,
        filename=target.name,
        content_type="video/mp4",
        extra={
            "source": upload.filename,
            "source_artifact_id": upload.artifact_id,
            "operations": ["自动剪掉首尾静音"],
            "plan": plan,
            "editor": editor,
            "rollback": {"artifact_id": upload.artifact_id, "path": str(source_path)},
        },
    )
    try:
        out_stats = _video_stats(target)
    except Exception:
        out_stats = {}
    return {
        "ok": True,
        "changed": True,
        "artifact_id": artifact.id,
        "filename": artifact.filename,
        "path": str(target),
        "size": artifact.size,
        "plan": plan,
        "editor": editor,
        "rollback": {"artifact_id": upload.artifact_id, "path": str(source_path)},
        **{key: out_stats[key] for key in ("width", "height", "duration_seconds", "fps") if key in out_stats},
        "_summary": f"已生成自动剪辑视频《{artifact.filename}》，保留 {start:.2f}-{end:.2f} 秒，"
        f"剪掉 {plan['removed_seconds']:.2f} 秒；原视频未改动，可用 start/end 重做",
    }


@tool(
    "media.edit_video",
    "按用户的要求处理当前会话里的视频，产出新的 MP4（或抽一帧 PNG）。"
    "start / end 为秒（end=0 表示到结尾）；scale_width 等比缩放；crop='left,top,right,bottom' 百分比；"
    "rotate 角度；grayscale=true；brightness 倍数（1.1 表示提亮 10%）；mute=true 去音轨；"
    "extract_frame_at 大于 0 时只抽该秒的一帧成 PNG，不生成视频。"
    "**不要为了「核对画面」去抽帧**：工具结果不会把图片交给你看，抽出来你也核对不了，"
    "只会往产物仓库里塞调试图；output_name 带 _ 前缀或 probe / debug / check / 检查 这类词时本工具直接拒绝。"
    "核对成片用 media.inspect；用户明确要某一帧的画面时，把 output_name 写成正式名字再抽。",
    risk="high",
    effect=lambda _args: EFFECT_OUTPUT,
)
def edit_video(
    ctx: ToolContext,
    source: str = "",
    start: float = 0.0,
    end: float = 0.0,
    scale_width: int = 0,
    crop: str = "",
    rotate: float = 0,
    grayscale: bool = False,
    brightness: float = 1.0,
    mute: bool = False,
    extract_frame_at: float = 0.0,
    output_name: str = "",
) -> dict[str, Any]:
    try:
        upload = _resolve_upload(ctx, source, kinds={KIND_VIDEO})
    except ValueError as exc:
        return {"ok": False, "error": str(exc), "_summary": "没有可处理的视频"}
    ffmpeg = _ffmpeg_exe()
    if not ffmpeg:
        return {
            "ok": False,
            "error": f"未找到 ffmpeg：{_ffmpeg_missing_reason()}",
            "_summary": "视频处理组件探测失败",
        }
    source_path = Path(upload.path)
    actions: list[str] = []

    if extract_frame_at and extract_frame_at > 0:
        frame_name = f"{Path(output_name).stem if output_name else source_path.stem}_frame.png"
        if _is_debug_frame(frame_name):
            # 检查帧不落盘、不登记：抽了模型自己也看不到（工具结果不会把图片交给模型），
            # 只会往产物仓库里塞一堆用户用不上的调试图。
            return {
                "ok": False,
                "code": "debug_frame_refused",
                "error": (
                    "这个名字看着像自用的检查帧（_ 开头 / probe / debug / check / 检查…），"
                    "没有抽帧：工具结果不会把图片交给你看，抽出来你也核对不了，"
                    "只会往产物仓库里塞用户用不上的调试图。"
                    "要核对成片请用 media.inspect（返回尺寸、亮度、时长、是否有音轨、OCR）；"
                    "片尾和时长看 media.create_video 返回的 duration_sec 与 scenes 就行。"
                    "如果用户就是要这一帧的画面，把 output_name 改成正式名字（例如「第3秒画面」）再调。"
                ),
                "_summary": "自用检查帧不抽帧，也不登记产物",
            }
        target = ctx.storage.new_artifact_path(frame_name)
        command = [
            ffmpeg, "-y", "-ss", f"{float(extract_frame_at):.3f}", "-i", str(source_path),
            "-frames:v", "1", "-q:v", "2", str(target),
        ]
        result = run_with_tree_kill(  # noqa: S603 - 参数均为本机路径，无 shell
            command, capture_output=True, text=True, timeout=180
        )
        if result.returncode != 0 or not target.exists():
            return {
                "ok": False,
                "error": f"抽帧失败：{result.stderr[-400:]}",
                "_summary": "视频抽帧失败",
            }
        artifact = _save_artifact(
            ctx,
            path=target,
            artifact_type=ArtifactType.IMAGE,
            filename=target.name,
            content_type="image/png",
            extra={"source": upload.filename, "frame_at": float(extract_frame_at)},
        )
        return {
            "ok": True,
            "artifact_id": artifact.id,
            "filename": artifact.filename,
            "path": str(target),
            "frame_at": float(extract_frame_at),
            "size": artifact.size,
            "_summary": f"已抽取 {extract_frame_at:g} 秒处的画面：{artifact.filename}",
        }

    filters: list[str] = []
    if crop.strip():
        try:
            values = [float(part.strip().replace("%", "")) for part in crop.replace("，", ",").split(",")]
        except ValueError:
            return {"ok": False, "error": "crop 需要四个数字", "_summary": "裁剪参数不正确"}
        if len(values) != 4:
            return {"ok": False, "error": "crop 需要四个数：left,top,right,bottom", "_summary": "裁剪参数不正确"}
        left, top, right, bottom = values
        if any(value > 1 for value in values):
            left, top, right, bottom = (value / 100 for value in values)
        filters.append(f"crop=iw*{right - left:.4f}:ih*{bottom - top:.4f}:iw*{left:.4f}:ih*{top:.4f}")
        actions.append("裁剪")
    if scale_width and int(scale_width) > 0:
        filters.append(f"scale={int(scale_width)}:-2")
        actions.append(f"宽度缩放到 {int(scale_width)}")
    if rotate:
        angle = float(rotate)
        if abs(angle - 90) < 0.01:
            filters.append("transpose=1")
        elif abs(angle + 90) < 0.01:
            filters.append("transpose=2")
        else:
            filters.append(f"rotate={angle}*PI/180")
        actions.append(f"旋转 {angle:g}°")
    if grayscale:
        filters.append("hue=s=0")
        actions.append("转灰度")
    if brightness != 1.0:
        offset = max(-0.9, min(0.9, (float(brightness) - 1.0) * 0.5))
        filters.append(f"eq=brightness={offset:.3f}")
        actions.append(f"亮度 ×{brightness:g}")
    if filters:
        # H.264 + yuv420p 要求宽高为偶数；裁 10% 后 641×360 这类尺寸会直接失败。
        filters.append("scale=trunc(iw/2)*2:trunc(ih/2)*2")

    target = ctx.storage.new_artifact_path(
        f"{Path(output_name).stem if output_name else source_path.stem}_edited.mp4"
    )
    command = [ffmpeg, "-y"]
    if start and start > 0:
        command += ["-ss", f"{float(start):.3f}"]
    command += ["-i", str(source_path)]
    if end and end > start:
        command += ["-t", f"{float(end - start):.3f}"]
        actions.append(f"截取 {start:g}-{end:g} 秒")
    elif start and start > 0:
        actions.append(f"从 {start:g} 秒开始")
    if filters:
        command += ["-vf", ",".join(filters)]
    command += ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p"]
    if mute:
        command += ["-an"]
        actions.append("去掉音轨")
    else:
        command += ["-c:a", "aac", "-b:a", "128k"]
    command += ["-movflags", "+faststart", str(target)]
    try:
        result = run_with_tree_kill(  # noqa: S603 - 参数均为本机路径，无 shell
            command, capture_output=True, text=True, timeout=300
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "视频处理超时（超过 5 分钟）", "_summary": "视频处理超时"}
    if result.returncode != 0 or not target.exists() or target.stat().st_size == 0:
        return {
            "ok": False,
            "error": f"视频处理失败：{result.stderr[-600:]}",
            "_summary": "视频处理失败",
        }

    artifact = _save_artifact(
        ctx,
        path=target,
        artifact_type=ArtifactType.VIDEO,
        filename=target.name,
        content_type="video/mp4",
        extra={"source": upload.filename, "operations": actions},
    )
    try:
        stats = _video_stats(target)
    except Exception:
        stats = {}
    return {
        "ok": True,
        "artifact_id": artifact.id,
        "filename": artifact.filename,
        "path": str(target),
        "size": artifact.size,
        "operations": actions,
        **{key: stats[key] for key in ("width", "height", "duration_seconds", "fps") if key in stats},
        "_summary": f"已生成视频《{artifact.filename}》"
        + (f"，做了 {'、'.join(actions)}" if actions else "，原样转码"),
    }


__all__ = [
    "auto_edit_video",
    "edit_image",
    "edit_image_ai",
    "edit_image_nl",
    "edit_video",
    "inspect_media",
]
