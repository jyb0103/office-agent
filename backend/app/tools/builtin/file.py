"""文件工具：file.list / file.read（低风险，不需审批）。"""

from __future__ import annotations

from typing import Any

from ...core.utils import count_chars
from ..spec import ToolContext, tool


@tool("file.list", "列出当前会话已上传的素材文件（文件名、字数、解析状态）", risk="low")
def list_files(ctx: ToolContext, files: list[str] | None = None) -> dict[str, Any]:
    uploads = ctx.find_uploads(files)
    items: list[dict[str, Any]] = [
        {
            "filename": upload.filename,
            "chars": upload.chars,
            "ext": upload.ext,
            "parsed": upload.parsed,
        }
        for upload in uploads
    ]
    total = sum(item["chars"] for item in items)
    summary = (
        f"共 {len(items)} 个素材文件，合计 {total:,} 字"
        if items
        else "当前会话没有上传素材，将按默认模板生成"
    )
    return {"files": items, "count": len(items), "chars": total, "_summary": summary}


@tool("file.read", "读取当前会话素材正文，返回文件列表、字数与全文（供后续成文）", risk="low")
def read_files(ctx: ToolContext, files: list[str] | None = None) -> dict[str, Any]:
    uploads = ctx.find_uploads(files)
    if not uploads:
        ctx.material_text = ""
        ctx.material_sources = []
        return {"files": [], "chars": 0, "_material": "", "_summary": "未找到可读取的素材文件"}

    texts: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    total = 0
    for upload in uploads:
        text = ""
        if upload.text_path and ctx.storage.exists(upload.text_path):
            text = ctx.storage.read_text(upload.text_path)
        chars = count_chars(text) if text else upload.chars
        total += chars
        texts.append({"filename": upload.filename, "chars": chars})
        if text:
            sources.append({"filename": upload.filename, "text": text, "chars": chars})

    material = "\n\n".join(f"【{source['filename']}】\n{source['text']}" for source in sources)
    ctx.material_text = material
    ctx.material_sources = sources
    summary = f"已读取 {len(texts)} 个文件，共 {total:,} 字"
    return {
        "files": texts,
        "chars": total,
        "_material": material,
        "_sources": sources,
        "_summary": summary,
    }
