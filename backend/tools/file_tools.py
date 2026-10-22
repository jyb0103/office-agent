"""文件工具：file.list / file.read（低风险，不需审批）。

工具只依赖 ToolContext，不依赖 FastAPI，可被单测直接调用。
"""

from __future__ import annotations

from ..utils import count_chars
from .registry import ToolContext, tool


def _uploads(ctx: ToolContext, names: list[str] | None = None) -> list[dict]:
    """优先用运行上下文里的素材快照（上传时已解析），避免每轮重查。"""
    if ctx.uploads:
        return ctx.find_uploads(names)
    # 兜底：从仓储读取本会话的 upload artifacts
    rows = ctx.repo.list_artifacts(ctx.thread_id, type="upload")
    uploads = []
    for row in rows:
        extra = row.extra or {}
        uploads.append(
            {
                "artifact_id": row.id,
                "filename": row.filename,
                "path": row.path,
                "chars": int(extra.get("chars", 0)),
                "ext": extra.get("ext", ""),
                "text_path": extra.get("text_path", ""),
                "parsed": bool(extra.get("parsed", False)),
            }
        )
    ctx.uploads = uploads
    return ctx.find_uploads(names)


def _read_text(upload: dict) -> str:
    from pathlib import Path

    text_path = upload.get("text_path") or ""
    if text_path:
        p = Path(text_path)
        if p.exists():
            return p.read_text(encoding="utf-8", errors="replace")
    return ""


@tool(
    "file.list",
    "列出当前会话已上传的素材文件（文件名、字数、解析状态）",
    risk="low",
)
def list_files(ctx: ToolContext, files: list[str] | None = None) -> dict:
    uploads = _uploads(ctx, files)
    items = [
        {
            "filename": u["filename"],
            "chars": int(u.get("chars", 0)),
            "ext": u.get("ext", ""),
            "parsed": bool(u.get("parsed", True)),
        }
        for u in uploads
    ]
    total = sum(i["chars"] for i in items)
    if items:
        summary = f"共 {len(items)} 个素材文件，合计 {total:,} 字"
    else:
        summary = "当前会话没有上传素材，将按默认模板生成"
    return {"files": items, "count": len(items), "chars": total, "_summary": summary}


@tool(
    "file.read",
    "读取当前会话素材的正文，返回文件列表、字数与全文（供后续成文）",
    risk="low",
)
def read_files(ctx: ToolContext, files: list[str] | None = None) -> dict:
    uploads = _uploads(ctx, files)
    if not uploads:
        ctx.material_text = ""
        ctx.material_sources = []
        return {
            "files": [],
            "chars": 0,
            "_material": "",
            "_summary": "未找到可读取的素材文件",
        }

    texts: list[dict] = []
    sources: list[dict] = []
    total = 0
    for u in uploads:
        text = _read_text(u)
        chars = count_chars(text) if text else int(u.get("chars", 0))
        total += chars
        texts.append({"filename": u["filename"], "chars": chars})
        if text:
            sources.append({"filename": u["filename"], "text": text, "chars": chars})

    material = "\n\n".join(f"【{s['filename']}】\n{s['text']}" for s in sources)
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
