"""深度思考难度闸门：简单输入不展开，复杂交付才展开。"""

from __future__ import annotations

from app.agents.depth_gate import assess_depth
from app.agents.intent import INTENT_READ, INTENT_WRITE


def test_social_and_gibberish_do_not_think_deeply() -> None:
    for message in ("圣诞快乐", "在吗", "谢谢", "我累了", "212121", "asdfghjk"):
        decision = assess_depth(message, upload_count=0, scope_count=0, intent=INTENT_READ)
        assert decision.deep is False, message


def test_single_read_does_not_think_deeply() -> None:
    decision = assess_depth(
        "这份材料讲了什么？", upload_count=1, scope_count=1, intent=INTENT_READ
    )
    assert decision.deep is False
    assert decision.reason == "单点读取"


def test_material_summary_and_multi_file_compare_think_deeply() -> None:
    summary = assess_depth(
        "把这份材料整理成摘要，突出主要观点、结构和结论。",
        upload_count=1,
        scope_count=1,
        intent=INTENT_WRITE,
    )
    compare = assess_depth(
        "对比这两份材料的差异，按同一口径逐条总结。",
        upload_count=2,
        scope_count=2,
        intent=INTENT_WRITE,
    )
    assert summary.deep is True
    assert compare.deep is True


def test_short_command_without_material_stays_light() -> None:
    decision = assess_depth("帮我写一份周报", upload_count=0, scope_count=0, intent=INTENT_WRITE)
    assert decision.deep is False
