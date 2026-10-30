"""文件工具：file.list / file.read（低风险）+ file.delete（高风险，需审批）。"""

from __future__ import annotations

from typing import Any

from ...core.utils import count_chars, now_iso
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
            # path 是给下游「搬运配图」用的（doc.generate_report 要把源 docx 里的照片嵌进摘要），
            # 只在本进程内传递，不写进材料正文、也不返回给模型
            sources.append(
                {
                    "filename": upload.filename,
                    "text": text,
                    "chars": chars,
                    "path": upload.path,
                }
            )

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


@tool(
    "file.delete",
    "删除当前会话的产物文件（软删：文件移入回收站，记录保留供审计），高风险需审批",
    risk="high",
)
def delete_files(ctx: ToolContext, files: list[str] | None = None) -> dict[str, Any]:
    """删除本会话产物；高危操作，命中审批规则时先暂停等待人工确认。

    作用域严格限制在当前会话（thread_id）内，且不允许删除会话素材（上传文件）。
    """
    candidates = ctx.artifacts.list(thread_id=ctx.thread_id, include_deleted=False, limit=500)
    wanted = {name.strip() for name in (files or []) if name and name.strip()}
    if wanted:
        targets = [item for item in candidates if item.filename in wanted]
        missing = sorted(wanted - {item.filename for item in targets})
    else:
        # 未指定文件名时只删本次运行刚产生的产物，避免误删历史产物
        run_ids = {ctx.run_id}
        targets = [item for item in candidates if item.run_id in run_ids]
        missing = []

    if not targets:
        return {
            "deleted": [],
            "count": 0,
            "missing": missing,
            "_summary": "没有可删除的产物（未匹配到当前会话的产物文件）",
        }

    deleted: list[dict[str, Any]] = []
    trashed: list[str] = []
    for artifact in targets:
        moved = ctx.storage.trash(artifact.path)
        if moved:
            trashed.append(moved)
        extra = artifact.extra or {}
        for key in ("text_path", "preview_path"):
            candidate = extra.get(key)
            if candidate and ctx.storage.exists(str(candidate)):
                moved = ctx.storage.trash(str(candidate))
                if moved:
                    trashed.append(moved)
        ctx.artifacts.soft_delete(artifact.id, now_iso())
        if artifact.id in ctx.artifact_ids:
            ctx.artifact_ids.remove(artifact.id)
        deleted.append({"artifact_id": artifact.id, "filename": artifact.filename})

    summary = f"已删除 {len(deleted)} 个产物（文件已移入回收站）"
    if missing:
        summary += f"；未找到：{', '.join(missing[:5])}"
    return {
        "deleted": deleted,
        "count": len(deleted),
        "missing": missing,
        "trashed": trashed,
        "_summary": summary,
    }
