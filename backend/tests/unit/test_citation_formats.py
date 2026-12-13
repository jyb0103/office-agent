"""参考文献格式：一套输入，四种输出，不能互相串味。"""

from __future__ import annotations

from app.services.citation_formats import (
    format_reference,
    format_references,
    resolve_citation_style,
)

REF = {
    "authors": ["王小明", "李华"],
    "title": "智慧能源系统优化",
    "source": "电力系统自动化",
    "year": "2024",
    "volume": "48",
    "issue": "6",
    "pages": "12-20",
    "kind": "journal",
}


def test_style_aliases() -> None:
    assert resolve_citation_style("GB/T 7714-2015") == "GB/T 7714-2015"
    assert resolve_citation_style("apa") == "APA 7"
    assert resolve_citation_style("MLA 9") == "MLA 9"
    assert resolve_citation_style("ieee") == "IEEE"


def test_gb_is_numbered_and_keeps_journal_marker() -> None:
    lines = format_references([REF], "GB/T 7714-2015")
    assert lines[0].startswith("[1] ")
    assert "[J]" in lines[0]
    assert "2024" in lines[0] and "12-20" in lines[0]


def test_apa_has_year_in_parentheses() -> None:
    text = format_reference(REF, "APA 7")
    assert "(2024)." in text
    assert "48(6)" in text


def test_mla_quotes_title() -> None:
    assert '"智慧能源系统优化."' in format_reference(REF, "MLA 9")


def test_ieee_uses_bracketed_number_and_quotes() -> None:
    lines = format_references([REF], "IEEE")
    assert lines[0].startswith("[1] ")
    assert '"智慧能源系统优化,"' in lines[0]
