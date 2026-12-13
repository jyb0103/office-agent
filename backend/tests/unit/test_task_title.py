"""主对话进度卡的短任务标题：只做稳定的规则压缩，不臆造新任务。"""
from app.core.utils import derive_task_title


def test_summary_goal_becomes_task_title() -> None:
    assert derive_task_title("把这份材料整理成一份摘要，突出主要观点、结构和结论。") == "整理摘要"


def test_weekly_report_goal_becomes_task_title() -> None:
    assert derive_task_title("把这四份周报汇总成一份周报") == "整理周报"


def test_format_goal_becomes_task_title() -> None:
    assert derive_task_title("把论文的格式统一一下") == "调整版式"


def test_long_goal_falls_back_to_first_clause() -> None:
    title = derive_task_title("把这三份合同逐条核对，列出不一致的地方")
    assert title.startswith("三份合同逐条核对")
    assert len(title) <= 21
