"""MockDeepThought 的行为约束。

演示模式没有真实模型，但展开「深度思考」不能只给一句英文进度。这里的测试
固定三个最低要求：中文第一人称、分阶段成段、能把素材数字和选择代价说出来。
"""

from __future__ import annotations

from types import SimpleNamespace

from app.agents.mock_thought import MockDeepThought


def _ctx(message: str = "把这份材料整理成一份摘要，突出主要观点、结构和结论。") -> SimpleNamespace:
    return SimpleNamespace(
        message=message,
        uploads=[SimpleNamespace(filename="智慧能源系统研究_专业整理版.docx")],
        task_frame=SimpleNamespace(knowledge_need="optional", deliverable_kind="report"),
    )


def test_opening_is_multi_paragraph_and_task_specific_without_quoting_template() -> None:
    text = MockDeepThought(_ctx()).opening()

    assert "摘要" in text
    assert "知识库" in text
    assert text.count("\n\n") >= 2
    assert len(text) > 280
    assert "。”。" not in text
    assert "User wants" not in text
    # 不能每次先复述用户原话再盘点素材；这两句是旧固定模板的标志。
    assert "用户这次的原话" not in text
    assert "这一轮不靠空想开局" not in text


def test_after_analysis_explains_template_choice_with_real_metrics() -> None:
    facts = {
        "totals": {
            "files": 1,
            "chars": 1295,
            "paragraphs": 56,
            "headings": 13,
            "images": 0,
            "tables": 0,
        },
        "signals": {"weekly": False},
    }

    text = MockDeepThought(_ctx()).after_analysis(facts, "summary")

    assert "1,295 字" in text
    assert "56 段" in text
    assert "13 处标题" in text
    assert "周报" in text
    assert "摘要" in text
    assert text.count("\n\n") >= 2


def test_delivery_review_names_file_and_keeps_demo_limit_visible() -> None:
    text = MockDeepThought(_ctx()).after_delivery(
        "智慧能源系统研究_专业整理版_文件摘要_2026-12-08.docx",
        {"totals": {"files": 1, "chars": 1295}},
        degraded=True,
    )

    assert "智慧能源系统研究_专业整理版_文件摘要_2026-12-08.docx" in text
    assert "演示模式" in text
    assert text.count("\n\n") >= 1


def test_different_task_types_get_different_reasoning() -> None:
    summary = MockDeepThought(_ctx()).opening()
    weekly = MockDeepThought(_ctx("把本周进展整理成周报，突出风险和下周计划。")).opening()
    translation = MockDeepThought(_ctx("把这份摘要翻译成英文，术语要统一。")).opening()

    assert summary != weekly
    assert "周报" in weekly and "时间轴" in weekly
    assert "翻译" in translation and "术语" in translation
    assert "用户这次的原话" not in weekly
    assert "不靠空想开局" not in translation
