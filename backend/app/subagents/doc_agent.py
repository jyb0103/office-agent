"""doc_agent：唯一实现的子智能体（读素材 → 按模板成文 → 生成 DOCX）。"""

from __future__ import annotations

from typing import Any

from ..tools.registry import REGISTRY, ToolContext
from .spec import subagent

PROMPT = (
    "你是文档专家。先读取用户上传的素材，按指定模板（weekly/meeting/summary）成文，"
    "必须生成 DOCX；引用材料时标注文件名与段落；不得编造材料中没有的信息。"
)


@subagent(
    "doc_agent",
    "读取素材、按模板成文并生成 DOCX（周报/纪要/摘要）",
    PROMPT,
    tools=["file.read", "doc.generate_report"],
    status="implemented",
)
def run(ctx: ToolContext, task: str = "") -> dict[str, Any]:
    read_tool = REGISTRY.get("file.read")
    doc_tool = REGISTRY.get("doc.generate_report")
    if read_tool is None or doc_tool is None:
        return {"ok": False, "error": {"code": "TOOL_ERROR", "message": "工具未注册"}}
    read_result = read_tool.handler(ctx)
    title = task.strip()[:60] if task.strip() else ""
    doc_result = doc_tool.handler(ctx, title=title, template="weekly")
    return {
        "ok": True,
        "agent": "doc_agent",
        "tool_results": [read_result, doc_result],
        "artifact_id": doc_result.get("artifact_id"),
        "summary": doc_result.get("_summary", "文档已生成"),
    }
