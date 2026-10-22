"""doc_agent：唯一实现子智能体（读素材 → 按模板成文 → 生成 DOCX）。

主流程默认不委派（mock 管线直接调用工具），但本函数可被真实模型模式或测试调用：
它复用工具注册表里的 file.read / doc.generate_report，不重复实现能力。
"""

from __future__ import annotations

from ..tools.registry import ToolContext, get_tool
from .registry import subagent

PROMPT = (
    "你是文档专家。先读取用户上传的素材，按指定模板（weekly/meeting/summary）成文，"
    "必须生成 DOCX；引用材料时标注文件名与段落；不得编造材料中没有的信息。"
)


@subagent(
    "doc_agent",
    "读取素材、按模板成文并生成 DOCX（周报/纪要/摘要）",
    status="implemented",
    prompt=PROMPT,
    tools=["file.read", "doc.generate_report"],
)
def run(ctx: ToolContext, task: str = "") -> dict:
    read = get_tool("file.read")
    gen = get_tool("doc.generate_report")
    if not read or not gen:
        return {"ok": False, "error": {"code": "TOOL_ERROR", "message": "工具未注册"}}
    read_result = read.fn(ctx)
    title = task.strip()[:60] if task.strip() else ""
    gen_result = gen.fn(ctx, title=title, template="weekly")
    return {
        "ok": True,
        "agent": "doc_agent",
        "tool_results": [read_result, gen_result],
        "artifact_id": gen_result.get("artifact_id"),
        "summary": gen_result.get("_summary", "文档已生成"),
    }
