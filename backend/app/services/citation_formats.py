"""参考文献著录格式：GB/T 7714-2015 / APA 7 / MLA 9 / IEEE。

只做「格式」，不做「文献真实性核验」。作者、题名、年份、来源由调用方提供；
缺字段时按该格式的惯例留空，不编造 DOI、卷期或页码。

为什么单独一层：论文工具、知识库引用和未来的开题报告都要用同一套格式，
把字符串拼在 `thesis_render.py` 里，第二处调用就会各写一套。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

CITATION_STYLES: dict[str, str] = {
    "gb7714": "GB/T 7714-2015",
    "gb/t 7714-2015": "GB/T 7714-2015",
    "gb/t7714-2015": "GB/T 7714-2015",
    "gb7714-2025": "GB/T 7714-2025",
    "gb/t 7714-2025": "GB/T 7714-2025",
    "gb/t7714-2025": "GB/T 7714-2025",
    "gb": "GB/T 7714-2015",
    "国标": "GB/T 7714-2015",
    "apa": "APA 7",
    "apa7": "APA 7",
    "apa 7": "APA 7",
    "mla": "MLA 9",
    "mla9": "MLA 9",
    "mla 9": "MLA 9",
    "ieee": "IEEE",
}

DEFAULT_CITATION_STYLE = "GB/T 7714-2015"


def resolve_citation_style(value: str | None) -> str:
    key = str(value or "").strip().lower()
    if key in CITATION_STYLES:
        return CITATION_STYLES[key]
    for alias, label in CITATION_STYLES.items():
        if alias and alias in key:
            return label
    return DEFAULT_CITATION_STYLE


@dataclass
class Reference:
    authors: list[str] = field(default_factory=list)
    title: str = ""
    source: str = ""
    year: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    publisher: str = ""
    place: str = ""
    doi: str = ""
    url: str = ""
    kind: str = "journal"  # journal / book / thesis / conference / web / standard
    raw: str = ""

    @classmethod
    def from_any(cls, value: Any) -> Reference:
        if isinstance(value, Reference):
            return value
        if isinstance(value, str):
            return cls(raw=value.strip(), title=value.strip())
        if not isinstance(value, dict):
            return cls()
        authors = value.get("authors") or value.get("author") or []
        if isinstance(authors, str):
            authors = [part.strip() for part in re.split(r"[;；,，、]", authors) if part.strip()]
        return cls(
            authors=[str(item).strip() for item in authors if str(item).strip()],
            title=str(value.get("title") or "").strip(),
            source=str(value.get("source") or value.get("journal") or "").strip(),
            year=str(value.get("year") or "").strip(),
            volume=str(value.get("volume") or "").strip(),
            issue=str(value.get("issue") or value.get("number") or "").strip(),
            pages=str(value.get("pages") or "").strip(),
            publisher=str(value.get("publisher") or "").strip(),
            place=str(value.get("place") or value.get("address") or "").strip(),
            doi=str(value.get("doi") or "").strip(),
            url=str(value.get("url") or "").strip(),
            kind=str(value.get("kind") or value.get("type") or "journal").strip().lower(),
            raw=str(value.get("raw") or "").strip(),
        )


def parse_references(value: Any) -> list[Reference]:
    if not value:
        return []
    if isinstance(value, str):
        lines = [line.strip() for line in value.splitlines() if line.strip()]
        return [Reference(raw=line, title=line) for line in lines]
    if isinstance(value, dict):
        return [Reference.from_any(value)]
    if isinstance(value, (list, tuple)):
        return [Reference.from_any(item) for item in value if item]
    return []


def _authors_gb(authors: list[str]) -> str:
    if not authors:
        return ""
    if len(authors) <= 3:
        return ", ".join(authors)
    return ", ".join(authors[:3]) + ", 等"


def _authors_apa(authors: list[str]) -> str:
    if not authors:
        return ""
    if len(authors) == 1:
        return authors[0]
    if len(authors) <= 20:
        return ", ".join(authors[:-1]) + ", & " + authors[-1]
    return ", ".join(authors[:19]) + ", ... " + authors[-1]


def _authors_ieee(authors: list[str]) -> str:
    if not authors:
        return ""
    if len(authors) == 1:
        return authors[0]
    if len(authors) == 2:
        return f"{authors[0]} and {authors[1]}"
    return ", ".join(authors[:-1]) + ", and " + authors[-1]


def _kind_tag(kind: str) -> str:
    return {
        "journal": "[J]",
        "book": "[M]",
        "thesis": "[D]",
        "conference": "[C]",
        "web": "[EB/OL]",
        "standard": "[S]",
    }.get(kind, "[J]")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().strip(".").strip()


def _gb(reference: Reference) -> str:
    if reference.raw and not reference.source and not reference.publisher:
        return reference.raw
    parts: list[str] = []
    authors = _authors_gb(reference.authors)
    if authors:
        parts.append(f"{authors}. ")
    if reference.title:
        parts.append(f"{_clean(reference.title)}{_kind_tag(reference.kind)}. ")
    if reference.kind in ("book", "thesis"):
        if reference.place or reference.publisher:
            parts.append(
                f"{_clean(reference.place) or '出版地不详'}: "
                f"{_clean(reference.publisher) or '出版者不详'}, "
            )
    elif reference.source:
        parts.append(f"{_clean(reference.source)}, ")
        if reference.year:
            parts.append(f"{reference.year}")
            if reference.volume:
                parts.append(f", {reference.volume}")
            if reference.issue:
                parts.append(f"({reference.issue})")
            if reference.pages:
                parts.append(f": {reference.pages}")
            parts.append(". ")
    if reference.year and reference.kind in ("book", "thesis"):
        parts.append(f"{reference.year}. ")
    if reference.doi:
        parts.append(f"DOI: {reference.doi}. ")
    elif reference.url:
        parts.append(f"{reference.url}. ")
    text = "".join(parts).strip()
    return text or reference.raw


def _apa(reference: Reference) -> str:
    if reference.raw and not reference.source:
        return reference.raw
    authors = _authors_apa(reference.authors)
    year = f"({reference.year}). " if reference.year else "(n.d.). "
    title = f"{_clean(reference.title)}. " if reference.title else ""
    source = ""
    if reference.source:
        source = _clean(reference.source)
        if reference.volume:
            source += f", {reference.volume}"
        if reference.issue:
            source += f"({reference.issue})"
        if reference.pages:
            source += f", {reference.pages}"
        source += ". "
    if reference.doi:
        source += f"https://doi.org/{reference.doi}"
    elif reference.url:
        source += reference.url
    return f"{authors + '. ' if authors else ''}{year}{title}{source}".strip()


def _mla(reference: Reference) -> str:
    if reference.raw and not reference.source:
        return reference.raw
    authors = _authors_apa(reference.authors)
    title = f'"{_clean(reference.title)}." ' if reference.title else ""
    source = f"{_clean(reference.source)}, " if reference.source else ""
    year = f"{reference.year}. " if reference.year else ""
    pages = f"pp. {reference.pages}. " if reference.pages else ""
    return f"{authors + '. ' if authors else ''}{title}{source}{year}{pages}".strip()


def _ieee(reference: Reference) -> str:
    if reference.raw and not reference.source:
        return reference.raw
    authors = _authors_ieee(reference.authors)
    title = f'"{_clean(reference.title)}," ' if reference.title else ""
    source = f"{_clean(reference.source)}, " if reference.source else ""
    volume = f"vol. {reference.volume}, " if reference.volume else ""
    issue = f"no. {reference.issue}, " if reference.issue else ""
    pages = f"pp. {reference.pages}, " if reference.pages else ""
    year = f"{reference.year}" if reference.year else ""
    tail = (
        f"doi: {reference.doi}."
        if reference.doi
        else (f"{reference.url}." if reference.url else "")
    )
    return f"{authors + ', ' if authors else ''}{title}{source}{volume}{issue}{pages}{year}. {tail}".strip()


def format_reference(value: Any, style: str | None = None) -> str:
    reference = Reference.from_any(value)
    label = resolve_citation_style(style)
    if label == "APA 7":
        return _apa(reference)
    if label == "MLA 9":
        return _mla(reference)
    if label == "IEEE":
        return _ieee(reference)
    return _gb(reference)


def format_references(values: Any, style: str | None = None, *, numbered: bool = True) -> list[str]:
    references = parse_references(values)
    label = resolve_citation_style(style)
    output: list[str] = []
    for index, reference in enumerate(references, start=1):
        text = format_reference(reference, label)
        if not text:
            continue
        if label in ("IEEE", "GB/T 7714-2015", "GB/T 7714-2025") and numbered and not text.startswith("["):
            text = f"[{index}] {text}"
        output.append(text)
    return output


__all__ = [
    "CITATION_STYLES",
    "DEFAULT_CITATION_STYLE",
    "Reference",
    "format_reference",
    "format_references",
    "parse_references",
    "resolve_citation_style",
]
