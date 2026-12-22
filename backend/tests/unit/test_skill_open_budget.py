"""skill.open 的单轮预算：份数上限、字数上限、重复打开不重发。

真正贵的是**次数**：每 open 一份就多一次完整模型调用（几千 token 思考），而
正文本身 95% 命中缓存（实测全库命中率 91.4%，命中价只有未命中的十分之一）。
所以份数卡得紧（5 份），字数给得宽（60,000）—— 截断一份技能只会让模型读到
一半去猜，反而多跑几轮。

两道闸都留了「动手优先」的出口，不能把模型逼到读不到东西。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from app.domain.skill_router import SkillDoc
from app.tools.builtin import skill as skill_tool


def _doc(name: str, chars: int) -> SkillDoc:
    return SkillDoc(name=name, title=name, content="技" * chars, enabled=True)


def _ctx() -> SimpleNamespace:
    return SimpleNamespace(opened_skills=[], skill_open_chars=0)


@pytest.fixture()
def docs(monkeypatch: pytest.MonkeyPatch) -> dict[str, SkillDoc]:
    pool = {f"skill-{index}": _doc(f"skill-{index}", 6_000) for index in range(1, 9)}
    monkeypatch.setattr(skill_tool, "get_skill", lambda name: pool.get(str(name)))
    monkeypatch.setattr(
        skill_tool,
        "available_skills",
        lambda: list(pool.values()),
    )
    return pool


def test_open_five_then_refuse_but_tell_model_to_start(docs: dict[str, SkillDoc]) -> None:
    ctx = _ctx()
    for index in range(1, 6):
        result = skill_tool.skill_open(ctx, f"skill-{index}")
        assert result["ok"] is True, result
        assert result["content"]

    blocked = skill_tool.skill_open(ctx, "skill-6")
    assert blocked["ok"] is False
    # 文案要给出口：先动手，别在这儿反复试
    assert "先" in blocked["error"] and "上限" in blocked["error"]
    assert blocked["opened"] == [f"skill-{index}" for index in range(1, 6)]
    assert ctx.opened_skills == [f"skill-{index}" for index in range(1, 6)]


def test_total_chars_cap_refuses_when_budget_is_gone(docs: dict[str, SkillDoc]) -> None:
    ctx = _ctx()
    # 先塞满 30,000 字预算
    ctx.opened_skills = ["skill-1"]
    ctx.skill_open_chars = skill_tool._MAX_OPEN_CHARS

    blocked = skill_tool.skill_open(ctx, "skill-2")
    assert blocked["ok"] is False
    assert "上限" in blocked["error"]
    assert "skill-2" not in ctx.opened_skills


def test_last_slice_gets_a_usable_tail(docs: dict[str, SkillDoc]) -> None:
    """只剩几百字额度时给足尾巴，不该让模型读 200 字等于没读。"""
    long_doc = _doc("skill-9", 20_000)
    docs["skill-9"] = long_doc
    ctx = _ctx()
    ctx.opened_skills = ["skill-1"]
    ctx.skill_open_chars = skill_tool._MAX_OPEN_CHARS - 200

    result = skill_tool.skill_open(ctx, "skill-9")
    assert result["ok"] is True
    assert len(result["content"]) == skill_tool._TAIL_MIN_CHARS
    assert result["truncated"] is True
    assert ctx.skill_open_chars == skill_tool._MAX_OPEN_CHARS - 200 + skill_tool._TAIL_MIN_CHARS


def test_reopen_same_skill_does_not_resend_content(docs: dict[str, SkillDoc]) -> None:
    ctx = _ctx()
    first = skill_tool.skill_open(ctx, "skill-1")
    assert first["ok"] is True and first["content"]

    again = skill_tool.skill_open(ctx, "skill-1")
    assert again["ok"] is True
    assert again["already_opened"] is True
    # 正文不再重发，也不重复占预算
    assert again["content"] == ""
    assert ctx.skill_open_chars == 6_000
    assert ctx.opened_skills == ["skill-1"]


def test_reopen_with_larger_max_chars_continues_from_offset(docs: dict[str, SkillDoc]) -> None:
    """真实 s3 暴露：长技能被 max_chars 截断后，再次 open 传更大值应续传而不是空内容。"""
    docs["skill-9"] = _doc("skill-9", 20_000)
    ctx = _ctx()
    first = skill_tool.skill_open(ctx, "skill-9", max_chars=6_000)
    assert first["ok"] is True and len(first["content"]) == 6_000
    assert first["truncated"] is True
    again = skill_tool.skill_open(ctx, "skill-9", max_chars=14_000)
    assert again["ok"] is True and again["continued"] is True
    assert again["offset"] == 6_000
    assert len(again["content"]) == 8_000
    assert again["truncated"] is True
    assert ctx.skill_open_chars == 14_000
    # 再要同样的 max_chars 不会重发，只提示还差多少、建议调到多少
    hint = skill_tool.skill_open(ctx, "skill-9", max_chars=14_000)
    assert hint["content"] == "" and "max_chars" in hint["_summary"]


def test_budget_field_counts_down(docs: dict[str, SkillDoc]) -> None:
    ctx = _ctx()
    first = skill_tool.skill_open(ctx, "skill-1")
    assert "还能展开 4 份" in first["_budget"]
    assert "54000 字" in first["_budget"]
    second = skill_tool.skill_open(ctx, "skill-2")
    assert "还能展开 3 份" in second["_budget"]
    # 已在上下文里的两份都要扣掉，不是只扣这一份
    assert "48000 字" in second["_budget"]
