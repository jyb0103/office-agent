"""知网论文风格画像：规则加载、结构检查与引用别名。"""

from __future__ import annotations

import importlib.util
from pathlib import Path

from app.services.citation_formats import format_references, resolve_citation_style
from app.services.cnki_thesis import (
    load_profile,
    profile_summary,
    style_brief,
    translation_guidance,
    validate_thesis,
)


def test_seed_profile_loads_from_resource_when_data_missing() -> None:
    profile = load_profile()
    assert profile["profile_id"] == "cnki-thesis-zh"
    assert profile["version"]
    assert len(profile["sources"]) >= 3
    assert profile["rules"]["abstract"]["zh_chars_min"] == 300
    assert profile["rules"]["keywords"]["max"] == 8


def test_profile_summary_and_style_brief_are_model_sized() -> None:
    summary = profile_summary()
    assert summary["ok"] is True
    assert summary["source_count"] >= 3
    assert "GB/T 7714-2025" in summary["rules"]["citations"]["default_style"]
    brief = style_brief()
    assert "知网论文风格画像" in brief
    assert "300～1000" in brief
    assert "GB/T 7714-2025" in brief


def test_good_thesis_passes_structural_checks() -> None:
    result = validate_thesis(
        title="智慧能源系统优化调度研究",
        abstract="本文研究智慧能源系统的优化调度问题。" * 20,
        keywords="智慧能源；优化调度；需求响应；混合整数规划",
        body="## 1 绪论\n### 1.1 研究背景\n正文。\n## 2 方法\n### 2.1 模型构建\n正文。",
        references=["[1] 王琦. 某某研究[D]. 武汉：武汉大学，2022：87."],
        citation_style="GB/T 7714-2025",
    )
    assert result["status"] == "ok"
    assert result["checks"]["keywords"] == ["智慧能源", "优化调度", "需求响应", "混合整数规划"]
    assert result["checks"]["max_heading_level"] == 3
    assert result["issues"] == []


def test_incomplete_material_is_flagged_not_failed() -> None:
    result = validate_thesis(
        title="智慧能源",
        abstract="太短。",
        keywords="智慧能源；优化",
        body="## 1 绪论\n正文。",
        references=[],
        citation_style="GB/T 7714-2015",
    )
    codes = {item["code"] for item in result["issues"]}
    assert result["status"] == "review"
    assert "abstract_short" in codes
    assert "keywords_count" in codes
    assert "references_missing" in codes
    assert "citation_2015" in codes


def test_heading_jump_and_missing_reference_type_are_flagged() -> None:
    result = validate_thesis(
        title="智慧能源系统优化调度研究",
        abstract="本文研究智慧能源系统的优化调度问题。" * 20,
        keywords="智慧能源；优化调度；需求响应",
        body="## 1 绪论\n#### 1.1.1 研究背景\n正文。",
        references=["王小明. 智慧能源系统优化. 北京: 科学出版社, 2024."],
        citation_style="GB/T 7714-2025",
    )
    codes = {item["code"] for item in result["issues"]}
    assert "heading_skip" in codes
    assert "references_no_type" in codes
    assert "references_no_thesis" in codes


def test_citation_2025_alias_and_numbering() -> None:
    assert resolve_citation_style("GB/T 7714-2025") == "GB/T 7714-2025"
    lines = format_references(
        ["[1] 王琦. 某某研究[D]. 武汉：武汉大学，2022：87."],
        "GB/T 7714-2025",
    )
    assert lines == ["[1] 王琦. 某某研究[D]. 武汉：武汉大学，2022：87."]


def test_translation_guidance_mentions_academic_terms() -> None:
    text = translation_guidance()
    assert "知网论文翻译口径" in text
    assert "this paper / this study" in text
    assert "不编造作者" in text


def test_update_script_analyzes_without_persisting_full_text() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    spec = importlib.util.spec_from_file_location(
        "update_cnki_corpus", repo_root / "backend" / "scripts" / "update_cnki_corpus.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    analysis = module.analyze_text(
        "摘 要：本文研究智慧能源系统的优化调度问题，并通过算例验证方法的有效性。\n"
        "关键词：智慧能源；优化调度；需求响应；混合整数规划\n"
        "## 1 绪论\n### 1.1 研究背景\n结果表明该方法有效。\n"
        "参考文献\n[1] 王琦. 某某研究[D]. 武汉：武汉大学，2022：87.\n"
    )
    assert analysis["headings"] == 2
    assert analysis["keyword_count"] == 4
    assert analysis["references"] == 1
    assert analysis["citation_types"] == {"D": 1}
    assert analysis["phrase_hits"]["本文"] == 1
