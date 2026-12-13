"""TaskFrame 的派生规则：模型给了就尊重，没给才按原话兜底。"""

from __future__ import annotations

from app.agents.reading import TurnReading
from app.agents.task_frame import build_task_frame, detect_target_language, normalize_language


def _reading(**kwargs) -> TurnReading:
    base = {
        "stance": "direct",
        "commitment": "authorized",
        "goal": "把这份材料处理一下",
        "confidence": 0.9,
        "source": "model",
    }
    base.update(kwargs)
    return TurnReading(**base)


def test_translation_frame_keeps_language_and_layout() -> None:
    frame = build_task_frame(
        _reading(goal="翻译成英文并保留格式"),
        "把这份论文翻译成英文，保留格式，参考文献用 APA",
    )
    assert frame.task_family == "translation"
    assert frame.deliverable_kind == "translation"
    assert frame.translation.target_lang == "en"
    assert frame.translation.preserve_layout is True
    assert frame.academic.is_thesis is True
    assert frame.citation_style == "APA 7"
    assert frame.knowledge_need == "required"


def test_thesis_frame_defaults_to_gb7714() -> None:
    frame = build_task_frame(_reading(goal="写毕业论文"), "帮我按学校要求写毕业论文")
    assert frame.deliverable_kind == "thesis"
    assert frame.academic.is_thesis is True
    assert frame.citation_style == "GB/T 7714-2015"


def test_explicit_knowledge_need_wins() -> None:
    frame = build_task_frame(
        _reading(knowledge_need="none", task_family="document"),
        "把周报模板改一下",
    )
    assert frame.knowledge_need == "none"


def test_language_aliases() -> None:
    assert normalize_language("English") == "en"
    assert normalize_language("zh-CN") == "zh-CN"
    assert detect_target_language("中译日，保留表格") == "ja"
