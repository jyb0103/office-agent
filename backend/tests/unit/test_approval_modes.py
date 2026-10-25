"""审批策略（always_ask / risky / all_allow）的判定矩阵。

这三种档位是用户侧的信任开关，判错的方向很危险：
把 all_allow 判成要审批只是多问一句，把 risky 判成放行就可能静默跑代码 —— 所以逐格断言。
"""

from __future__ import annotations

from app.agents.engine_protocol import (
    APPROVAL_MODES,
    needs_approval,
    normalize_approval_mode,
)

DOC = "doc.generate_report"
CODE = "code.run_python"
READ = "file.read"


def _ask(mode: str, tool: str, risk: str, rules: list[str]) -> bool:
    return needs_approval(mode=mode, tool_name=tool, risk=risk, approval_tools=rules)


def test_modes_and_normalize() -> None:
    assert APPROVAL_MODES == ("always_ask", "risky", "all_allow")
    assert normalize_approval_mode("always_ask") == "always_ask"
    assert normalize_approval_mode("ALLOW".replace("ALLOW", "all_allow")) == "all_allow"
    # 空值 / 拼错 / 未知值一律回到默认档，不静默放行
    for bad in (None, "", "  ", "allow_all", "riskyy"):
        assert normalize_approval_mode(bad) == "risky"


def test_risky_mode_follows_configured_rules() -> None:
    rules = [CODE]
    assert _ask("risky", CODE, "high", rules) is True
    assert _ask("risky", DOC, "high", rules) is False  # 高风险但没点名 → 不问
    assert _ask("risky", READ, "low", rules) is False


def test_always_ask_covers_every_high_risk_tool() -> None:
    rules: list[str] = []  # 规则为空也要问
    assert _ask("always_ask", DOC, "high", rules) is True
    assert _ask("always_ask", CODE, "high", rules) is True
    # 只读工具不该打断
    assert _ask("always_ask", READ, "low", rules) is False


def test_all_allow_never_interrupts() -> None:
    rules = [CODE, DOC]
    assert _ask("all_allow", CODE, "high", rules) is False
    assert _ask("all_allow", DOC, "high", rules) is False
    assert _ask("all_allow", READ, "low", rules) is False


def test_unknown_mode_behaves_like_risky() -> None:
    rules = [CODE]
    assert _ask("typo-mode", CODE, "high", rules) is True
    assert _ask("typo-mode", DOC, "high", rules) is False
