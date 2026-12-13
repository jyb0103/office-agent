"""翻译内部件：占位符保护、术语替换、质检只抓机器能确定的事。"""

from __future__ import annotations

from app.agents.task_frame import TranslationSpec
from app.services.translation_utils import (
    apply_glossary,
    protect_text,
    restore_text,
    translation_prompt,
    translation_qa,
)


def test_protect_and_restore_round_trip() -> None:
    source = "联系 a@b.com 或访问 https://example.com，配置 {{name}} 后运行。"
    protected = protect_text(source)
    assert "a@b.com" not in protected.text
    assert restore_text(protected.text, protected) == source
    assert protected.counts == {"url": 1, "email": 1, "placeholder": 1}


def test_qa_flags_missing_placeholder() -> None:
    protected = protect_text("配置 {{name}} 后运行")
    result = translation_qa("配置 {{name}} 后运行", "Configure and run", protected)
    assert result["ok"] is False
    assert "[[OA_T0]]" in result["missing_tokens"]


def test_qa_ignores_placeholder_digits_when_comparing_numbers() -> None:
    protected = protect_text("金额 3,000 元，占位 {{name}}")
    translated = "Amount [[OA_T1]] yuan, placeholder [[OA_T0]]"
    result = translation_qa("金额 3,000 元，占位 {{name}}", translated, protected)
    assert result["source_numbers"] == ["3,000"]
    assert result["numbers_match"] is False


def test_glossary_longest_first() -> None:
    entries = {"人工": "artificial", "人工智能": "artificial intelligence"}
    assert apply_glossary("人工智能与人工", entries) == "artificial intelligence与artificial"


def test_qa_flags_iso_date_localization() -> None:
    result = translation_qa("2026-12-02 上线", "Launched on December 2, 2026")
    assert result["iso_dates_match"] is False
    assert result["source_iso_dates"] == ["2026-12-02"]
    assert result["translated_iso_dates"] == []


def test_academic_translation_prompt_uses_cnki_guidance() -> None:
    spec = TranslationSpec(target_lang="en", domain="academic", tone="formal")
    prompt = translation_prompt(spec)
    assert "知网论文翻译口径" in prompt
    assert "this paper / this study" in prompt
    assert "目的—方法—结果—结论" in prompt


def test_general_translation_prompt_stays_general() -> None:
    spec = TranslationSpec(target_lang="en", domain="contract", tone="formal")
    prompt = translation_prompt(spec)
    assert "知网论文翻译口径" not in prompt
    assert "合同" not in prompt
