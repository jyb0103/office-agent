"""research_agent：占位声明（仅声明 name/description/prompt，工具列表为空）。

预留：联网检索与事实核对。启用时补 tools=["web.search", "web.fetch"]。
"""

from .registry import subagent

PROMPT = "你是检索专家。只引用可核查的来源，区分事实与推断，输出带链接的要点。"


@subagent(
    "research_agent",
    "预留：联网检索与事实核对（占位，未实现）",
    status="placeholder",
    prompt=PROMPT,
    tools=[],
)
def run(ctx, task: str = "") -> dict:
    return {
        "ok": False,
        "agent": "research_agent",
        "error": {"code": "NOT_IMPLEMENTED", "message": "research_agent 为占位，V1.0 实现"},
    }
