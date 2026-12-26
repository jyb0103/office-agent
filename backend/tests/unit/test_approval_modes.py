"""门控的判定矩阵：效果分档 × 档位 × 理解层结论。

这张表决定「这一步做不做」。判错的方向很不对称：多拦一次只是没做成，
少拦一次可能删掉他的文件——所以逐格断言，而且**放行的每一格都要能说清
凭什么**。
"""

from __future__ import annotations

from app.agents.policy import (
    MODE_BARS,
    REASON_ALL_ALLOW,
    REASON_AUTHORIZED,
    REASON_CONTINUING,
    REASON_DESTRUCTIVE,
    REASON_HOLD,
    REASON_LONG_MESSAGE,
    REASON_NOT_COMMITTED,
    REASON_RETRACTED,
    REASON_UNSURE,
    decide_write,
    policy_from_settings,
)
from types import SimpleNamespace
from app.agents.reading import (
    COMMIT_AUTHORIZED,
    COMMIT_NONE,
    COMMIT_PROPOSED,
    STANCE_DIRECT,
    TurnReading,
)

MSG = "把标题改成深蓝"


def _reading(commitment: str, *, stance: str = STANCE_DIRECT, confidence: float = 0.9):
    return TurnReading(
        stance=stance,
        commitment=commitment,
        goal="把标题改成深蓝",
        confidence=confidence,
        basis="test",
    )


def _gate(
    reading,
    *,
    effect: str = "output",
    mode: str = "risky",
    continuing: bool = False,
    message: str = MSG,
    risk: str = "high",
):
    return decide_write(
        risk, reading, message=message, effect=effect, mode=mode, continuing=continuing
    )


def test_low_risk_never_needs_authorization() -> None:
    """写任务计划这类不动用户文件，谁都不用问。"""
    decision = _gate(_reading(COMMIT_PROPOSED), risk="low")
    assert decision.allow is True


def test_clear_instruction_writes_output() -> None:
    """他说「把标题改成深蓝」，就是让改——不再弹卡、不再问一遍。"""
    decision = _gate(_reading(COMMIT_AUTHORIZED))
    assert decision.allow is True
    assert decision.reason == REASON_AUTHORIZED


def test_direct_instruction_without_commitment_still_writes() -> None:
    """理解层没判出 authorized，但句子是明确祈使句、把握够——照做。"""
    decision = _gate(
        TurnReading(stance=STANCE_DIRECT, commitment=COMMIT_NONE, goal="改标题", confidence=0.8)
    )
    assert decision.allow is True


def test_hesitation_blocks_output() -> None:
    """「我想弄成一份周报，你看行吗」——在问，不是在让做。"""
    decision = _gate(_reading(COMMIT_PROPOSED, confidence=0.5))
    assert decision.allow is False
    assert decision.reason == REASON_NOT_COMMITTED


def test_continuing_lets_him_keep_tweaking() -> None:
    """这一轮已经产出过产物，他再说「换成深墨蓝」——那是接着改，不是新商量。"""
    decision = _gate(_reading(COMMIT_PROPOSED, confidence=0.5), continuing=True)
    assert decision.allow is True
    assert decision.reason == REASON_CONTINUING


def test_destructive_needs_his_own_words() -> None:
    """删除 / 覆盖别人的文件：一句「你看着弄」不够，要把握度更高的明确授权。"""
    weak = _gate(_reading(COMMIT_AUTHORIZED, confidence=0.75), effect="destructive")
    assert weak.allow is False
    assert weak.reason == REASON_DESTRUCTIVE

    strong = _gate(_reading(COMMIT_AUTHORIZED, confidence=0.95), effect="destructive")
    assert strong.allow is True


def test_all_allow_does_not_open_destructive() -> None:
    """放手档只放开「写新产物」，删除/覆盖仍要他自己明确说。"""
    decision = _gate(
        _reading(COMMIT_PROPOSED, confidence=0.99),
        effect="destructive",
        mode="all_allow",
    )
    assert decision.allow is False
    assert decision.reason == REASON_DESTRUCTIVE
    assert decision.trace is not None
    assert decision.trace.destructive is True
    assert decision.trace.mode == "all_allow"
    assert decision.trace.blocked_reason == REASON_DESTRUCTIVE


def test_unknown_effect_falls_back_to_destructive() -> None:
    decision = _gate(_reading(COMMIT_AUTHORIZED, confidence=0.9), effect="unknown")
    assert decision.trace is not None
    assert decision.trace.effect == "destructive"


def test_overwrite_is_treated_as_destructive() -> None:
    decision = decide_write(
        "high",
        _reading(COMMIT_PROPOSED, confidence=0.99),
        message="把原文件覆盖掉",
        effect="output",
        mode="all_allow",
        overwrite=True,
    )
    assert decision.allow is False
    assert decision.reason == REASON_DESTRUCTIVE
    assert decision.trace is not None
    assert decision.trace.overwrite is True


def test_hold_and_retraction_veto_everything() -> None:
    """「先别动」「算了」是自足的否决，压过理解层，也压过「接着改」。"""
    for text in ("先别动，我还没想好", "算了不用了"):
        decision = _gate(_reading(COMMIT_AUTHORIZED), continuing=True, message=text)
        assert decision.allow is False
        assert decision.reason in (REASON_HOLD, REASON_RETRACTED)


def test_all_allow_only_keeps_the_vetoes() -> None:
    decision = _gate(_reading(COMMIT_PROPOSED, confidence=0.1), mode="all_allow")
    assert decision.allow is True
    assert decision.reason == REASON_ALL_ALLOW

    vetoed = _gate(_reading(COMMIT_AUTHORIZED), mode="all_allow", message="先别动")
    assert vetoed.allow is False


def test_cautious_mode_raises_the_bar() -> None:
    """「谨慎」档：同样一句 authorized，把握 0.75 在标准档能做，在谨慎档不做。"""
    reading = _reading(COMMIT_AUTHORIZED, confidence=0.75)
    assert _gate(reading, mode="risky").allow is True
    cautious = _gate(reading, mode="always_ask")
    assert cautious.allow is False


def test_unknown_mode_falls_back_to_standard() -> None:
    assert MODE_BARS["risky"] == (0.72, 0.75)
    reading = _reading(COMMIT_AUTHORIZED, confidence=0.8)
    assert _gate(reading, mode="放行吧").allow is True


def test_cautious_mode_short_message_denied_as_unsure_not_long() -> None:
    """谨慎档下短消息没过 0.85 线，是把握不足，不能误报「超过拍板分析窗口」。"""
    decision = _gate(_reading(COMMIT_AUTHORIZED, confidence=0.8), mode="always_ask")
    assert decision.allow is False
    assert decision.reason == REASON_UNSURE
    assert "拍板分析窗口" not in (decision.hint or "")


def test_long_message_elevation_reason_only_when_threshold_raised() -> None:
    long_message = "把标题改成深蓝 " + ("补充材料" * 560)  # > 拍板分析窗口 2000 字
    decision = _gate(
        _reading(COMMIT_AUTHORIZED, confidence=0.8),
        mode="risky",
        message=long_message,
    )
    assert decision.allow is False
    assert decision.reason == REASON_LONG_MESSAGE
    assert "拍板分析窗口" in (decision.hint or "")


def test_policy_from_settings_tunes_gate_thresholds_without_code_change() -> None:
    """门控阈值走 Settings.gate_*：默认值不变，调高后同一句话被拦。"""
    reading = _reading(COMMIT_AUTHORIZED, confidence=0.8)
    assert _gate(reading, mode="risky").allow is True

    settings = SimpleNamespace(
        gate_always_ask_authorized_confidence=0.9,
        gate_always_ask_direct_confidence=0.9,
        gate_min_authorized_confidence=0.85,
        gate_min_direct_confidence=0.85,
        gate_min_destructive_confidence=0.95,
        gate_fallback_destructive_confidence=0.95,
        gate_min_long_message_confidence=0.9,
        gate_max_blocks_per_run=4,
    )
    policy = policy_from_settings(settings)
    assert policy.max_blocks_per_run == 4
    decision = _gate(reading, mode="risky")
    assert decision.allow is True  # _gate 未传 policy → 默认阈值

    tuned = decide_write(
        "high",
        reading,
        message=MSG,
        effect="output",
        mode="risky",
        policy=policy,
    )
    assert tuned.allow is False
    assert tuned.reason == REASON_UNSURE

    destructive = decide_write(
        "high",
        _reading(COMMIT_AUTHORIZED, confidence=0.9),
        message="删掉旧稿",
        effect="destructive",
        mode="risky",
        policy=policy,
    )
    assert destructive.allow is False
    assert destructive.reason == REASON_DESTRUCTIVE
