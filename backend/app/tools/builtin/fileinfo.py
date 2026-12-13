"""只读体检工具：PDF / 图片的真实文件信息。

用户要的是「先看清楚再决定怎么处理」，不是让模型凭文件名猜。两个工具都
只读上传目录，不写盘、不改原文件；来源分别是 pypdf 与 Pillow 两个开源
项目的公开接口，许可证在插件详情里可追溯。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..spec import ToolContext, tool


def _uploads(ctx: ToolContext, files: list[str] | None) -> list[Any]:
    """按文件名筛本轮上传；没有指定就返回全部。"""
    if files:
        wanted = {str(name) for name in files}
        return [upload for upload in ctx.uploads if upload.filename in wanted]
    return list(ctx.uploads)


@tool(
    "pdf.inspect",
    "读取 PDF 的真实结构：页数、是否加密、文件大小、可提取文字量与首页开头；只读，不写文件。",
    risk="low",
)
def inspect_pdf(ctx: ToolContext, files: list[str] | None = None) -> dict[str, Any]:
    targets = [upload for upload in _uploads(ctx, files) if upload.filename.lower().endswith(".pdf")]
    if not targets:
        return {
            "ok": False,
            "files": [],
            "_summary": "本轮没有 PDF 素材；先上传一份 PDF 再体检",
        }
    try:
        from pypdf import PdfReader
    except Exception as exc:  # pragma: no cover - 依赖缺失时如实报错，不假装读过
        return {"ok": False, "error": f"pypdf 不可用：{exc}", "_summary": "PDF 体检失败"}

    reports: list[dict[str, Any]] = []
    for upload in targets:
        path = Path(str(upload.path))
        if not path.is_file():
            reports.append({"filename": upload.filename, "ok": False, "error": "文件不存在"})
            continue
        try:
            reader = PdfReader(str(path))
            pages = len(reader.pages)
            encrypted = bool(reader.is_encrypted)
            excerpt = ""
            text_chars = 0
            if not encrypted:
                for page in reader.pages[:2]:
                    text = (page.extract_text() or "").strip()
                    text_chars += len(text)
                    if not excerpt and text:
                        excerpt = " ".join(text.split())[:180]
            reports.append(
                {
                    "filename": upload.filename,
                    "ok": True,
                    "pages": pages,
                    "encrypted": encrypted,
                    "bytes": path.stat().st_size,
                    "first_two_pages_chars": text_chars,
                    "excerpt": excerpt,
                }
            )
        except Exception as exc:
            reports.append({"filename": upload.filename, "ok": False, "error": str(exc)})

    ok_count = sum(1 for item in reports if item.get("ok"))
    return {
        "ok": ok_count > 0,
        "files": reports,
        "count": len(reports),
        "_summary": f"PDF 体检完成：{ok_count}/{len(reports)} 份可读",
    }


@tool(
    "image.inspect",
    "读取图片的真实信息：格式、像素尺寸、色彩模式、文件大小与 EXIF 项数；只读，不写文件。",
    risk="low",
)
def inspect_image(ctx: ToolContext, files: list[str] | None = None) -> dict[str, Any]:
    suffixes = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff"}
    targets = [
        upload for upload in _uploads(ctx, files) if Path(upload.filename).suffix.lower() in suffixes
    ]
    if not targets:
        return {
            "ok": False,
            "files": [],
            "_summary": "本轮没有图片素材；先上传一张图片再体检",
        }
    try:
        from PIL import Image
    except Exception as exc:  # pragma: no cover
        return {"ok": False, "error": f"Pillow 不可用：{exc}", "_summary": "图片体检失败"}

    reports: list[dict[str, Any]] = []
    for upload in targets:
        path = Path(str(upload.path))
        if not path.is_file():
            reports.append({"filename": upload.filename, "ok": False, "error": "文件不存在"})
            continue
        try:
            with Image.open(path) as image:
                exif = getattr(image, "getexif", lambda: {})()
                reports.append(
                    {
                        "filename": upload.filename,
                        "ok": True,
                        "format": image.format or path.suffix.lstrip(".").upper(),
                        "width": image.width,
                        "height": image.height,
                        "mode": image.mode,
                        "bytes": path.stat().st_size,
                        "exif_items": len(exif) if exif else 0,
                    }
                )
        except Exception as exc:
            reports.append({"filename": upload.filename, "ok": False, "error": str(exc)})

    ok_count = sum(1 for item in reports if item.get("ok"))
    return {
        "ok": ok_count > 0,
        "files": reports,
        "count": len(reports),
        "_summary": f"图片体检完成：{ok_count}/{len(reports)} 份可读",
    }
