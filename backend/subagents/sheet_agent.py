"""sheet_agent：占位声明（仅声明 name/description/prompt，工具列表为空）。

预留：表格清洗与汇总。启用时补 tools=["file.read", "sheet.aggregate"] 并实现 runner，
无需修改 agent.py 装配代码。
"""

from .registry import subagent

PROMPT = "你是表格专家。读取上传的表格，清洗后按维度汇总，输出可复核的数据表。"


@subagent(
    "sheet_agent",
    "预留：表格清洗与汇总（占位，未实现）",
    status="placeholder",
    prompt=PROMPT,
    tools=[],
)
def run(ctx, task: str = "") -> dict:
    return {
        "ok": False,
        "agent": "sheet_agent",
        "error": {"code": "NOT_IMPLEMENTED", "message": "sheet_agent 为占位，V1.0 实现"},
    }
