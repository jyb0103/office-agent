"""学位论文排版：封面 → 摘要 → 目录 → 正文 → 参考文献。

正文仍然交给 `doc_render.DocxRenderer`（标题层级、表格、图片、编号都复用同一套），
这一层只补论文特有的四件事：

1. 封面单独一页、不编页码；
2. 摘要 / 目录用罗马数字页码，正文从 1 重新开始；
3. 目录是 Word 域（TOC），打开后右键「更新域」就能生成，不写死页码；
4. 参考文献按 GB/T 7714-2015 / APA 7 / MLA 9 / IEEE 著录，正文不插入内部引用标记。

为什么不用 `render_docx_blocks` 一把梭：它默认「第一段就是大标题」，而论文的
第一段是封面信息，标题在封面中间；硬套会把封面排成正文。
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt

from .citation_formats import format_references, resolve_citation_style
from .doc_render import (
    BODY,
    INK,
    MUTED,
    PRESETS,
    Block,
    DocxRenderer,
    blocks_to_html,
    parse_markdown,
    preset_with_style,
)
from .docx_utils import set_rfonts, strip_inline_citations_from_docx


def _clear(paragraph: Any) -> None:
    with contextlib.suppress(Exception):
        paragraph.clear()


def _run_font(run: Any, cn: str = "宋体", en: str = "Times New Roman") -> None:
    with contextlib.suppress(Exception):
        set_rfonts(run._element.get_or_add_rPr(), cn, en)


def _write_paragraph(
    doc: Any,
    text: str,
    *,
    size: float = 12.0,
    bold: bool = False,
    color: Any = BODY,
    align: str = "center",
    space_after: float = 6.0,
    line: float = 1.5,
    cn: str = "宋体",
    en: str = "Times New Roman",
) -> Any:
    paragraph = doc.add_paragraph()
    paragraph.alignment = {
        "center": WD_ALIGN_PARAGRAPH.CENTER,
        "left": WD_ALIGN_PARAGRAPH.LEFT,
        "right": WD_ALIGN_PARAGRAPH.RIGHT,
        "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
    }.get(align, WD_ALIGN_PARAGRAPH.CENTER)
    pf = paragraph.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(space_after)
    pf.line_spacing = line
    run = paragraph.add_run(text or "")
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    _run_font(run, cn, en)
    return paragraph


def _heading_without_number(doc: Any, text: str, size: float = 16.0) -> None:
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    pf = paragraph.paragraph_format
    pf.space_before = Pt(16)
    pf.space_after = Pt(8)
    pf.line_spacing = 1.3
    pf.first_line_indent = Pt(0)
    pf.keep_with_next = True
    run = paragraph.add_run(text)
    run.font.size = Pt(size)
    run.font.bold = True
    run.font.color.rgb = INK
    _run_font(run, "黑体", "Times New Roman")


def _page_number(section: Any, *, fmt: str, start: int = 1, show: bool = True) -> None:
    """给一节设置页码格式与页脚。每节都取消「链接到前一节」，否则会串页。"""
    with contextlib.suppress(Exception):
        section.footer.is_linked_to_previous = False
    footer = section.footer
    paragraph = footer.paragraphs[0]
    _clear(paragraph)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if not show:
        return
    prefix = paragraph.add_run("— ")
    prefix.font.size = Pt(9)
    prefix.font.color.rgb = MUTED
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    run = OxmlElement("w:r")
    text = OxmlElement("w:t")
    text.text = "1"
    run.append(text)
    field.append(run)
    paragraph._p.append(field)
    suffix = paragraph.add_run(" —")
    suffix.font.size = Pt(9)
    suffix.font.color.rgb = MUTED
    with contextlib.suppress(Exception):
        sect_pr = section._sectPr
        for old in sect_pr.findall(qn("w:pgNumType")):
            sect_pr.remove(old)
        pg_num = OxmlElement("w:pgNumType")
        pg_num.set(qn("w:fmt"), fmt)
        pg_num.set(qn("w:start"), str(start))
        sect_pr.append(pg_num)


def _new_section(doc: Any, *, fmt: str, start: int = 1, show: bool = True) -> Any:
    section = doc.add_section(WD_SECTION.NEW_PAGE)
    _page_number(section, fmt=fmt, start=start, show=show)
    return section


def _toc(doc: Any) -> None:
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(8)
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = 'TOC \\o "1-3" \\h \\z \\u'
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = "右键此处 → 更新域，生成目录"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(instr)
    run._r.append(separate)
    run._r.append(text)
    run._r.append(end)


@dataclass
class ThesisMeta:
    title: str
    author: str = ""
    student_id: str = ""
    college: str = ""
    major: str = ""
    advisor: str = ""
    date: str = ""
    abstract: str = ""
    keywords: str = ""
    english_title: str = ""
    english_abstract: str = ""
    english_keywords: str = ""
    citation_style: str = "GB/T 7714-2015"
    include_toc: bool = True
    page_number: bool = True
    references: list[Any] = field(default_factory=list)
    # 没有可核验文献时，参考文献页只写说明，不生成示例条目。
    reference_note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "author": self.author,
            "student_id": self.student_id,
            "college": self.college,
            "major": self.major,
            "advisor": self.advisor,
            "date": self.date,
            "abstract_chars": len(self.abstract),
            "keywords": self.keywords,
            "english_title": self.english_title,
            "citation_style": resolve_citation_style(self.citation_style),
            "include_toc": self.include_toc,
            "page_number": self.page_number,
            "references": len(self.references),
            "reference_note_chars": len(self.reference_note),
        }


def _cover(doc: Any, meta: ThesisMeta) -> None:
    # 顶部留白靠空段实现，不用表格：空段在 WPS / Word 里都不会跑版
    for _ in range(3):
        _write_paragraph(doc, "", size=12, space_after=18)
    _write_paragraph(
        doc,
        meta.title or "学位论文",
        size=22,
        bold=True,
        color=INK,
        space_after=18,
    )
    if meta.english_title:
        _write_paragraph(doc, meta.english_title, size=16, bold=True, color=INK, space_after=12)
    for _ in range(4):
        _write_paragraph(doc, "", size=12, space_after=14)
    rows = [
        ("作者", meta.author),
        ("学号", meta.student_id),
        ("学院", meta.college),
        ("专业", meta.major),
        ("指导教师", meta.advisor),
    ]
    for label, value in rows:
        if not value:
            continue
        _write_paragraph(
            doc,
            f"{label}：{value}",
            size=14,
            bold=False,
            align="center",
            space_after=10,
        )
    if meta.date:
        _write_paragraph(doc, meta.date, size=14, align="center", space_after=6)


def _front_matter(doc: Any, meta: ThesisMeta) -> list[Block]:
    preview_blocks: list[Block] = []
    wrote_something = False
    if meta.abstract:
        _heading_without_number(doc, "摘 要")
        for line in meta.abstract.splitlines():
            if line.strip():
                _write_paragraph(
                    doc, line.strip(), size=12, align="justify", space_after=6, line=1.5
                )
        if meta.keywords:
            _write_paragraph(
                doc,
                f"关键词：{meta.keywords}",
                size=12,
                align="left",
                space_after=12,
                line=1.5,
            )
        preview_blocks.append(Block(kind="heading", text="摘要", level=1))
        preview_blocks.append(Block(kind="paragraph", text=meta.abstract))
        if meta.keywords:
            preview_blocks.append(Block(kind="paragraph", text=f"关键词：{meta.keywords}"))
        wrote_something = True
    if meta.english_abstract or meta.english_title:
        if wrote_something:
            doc.add_page_break()
        _heading_without_number(doc, "Abstract")
        if meta.english_title:
            _write_paragraph(
                doc, meta.english_title, size=14, bold=True, align="center", space_after=10
            )
        for line in (meta.english_abstract or "").splitlines():
            if line.strip():
                _write_paragraph(
                    doc,
                    line.strip(),
                    size=12,
                    align="justify",
                    space_after=6,
                    line=1.5,
                    en="Times New Roman",
                )
        if meta.english_keywords:
            _write_paragraph(
                doc,
                f"Keywords: {meta.english_keywords}",
                size=12,
                align="left",
                space_after=12,
                line=1.5,
            )
        preview_blocks.append(Block(kind="heading", text="Abstract", level=1))
        if meta.english_abstract:
            preview_blocks.append(Block(kind="paragraph", text=meta.english_abstract))
        if meta.english_keywords:
            preview_blocks.append(
                Block(kind="paragraph", text=f"Keywords: {meta.english_keywords}")
            )
        wrote_something = True
    if meta.include_toc:
        if wrote_something:
            doc.add_page_break()
        _heading_without_number(doc, "目 录")
        _toc(doc)
        preview_blocks.append(Block(kind="heading", text="目录", level=1))
        preview_blocks.append(
            Block(kind="paragraph", text="（目录在 Word / WPS 中右键更新域后生成）")
        )
    return preview_blocks


def _references(doc: Any, meta: ThesisMeta) -> list[Block]:
    entries = format_references(meta.references, meta.citation_style)
    if not entries:
        if not meta.reference_note.strip():
            return []
        _heading_without_number(doc, "参考文献")
        paragraphs: list[Block] = []
        for line in meta.reference_note.splitlines():
            text = line.strip()
            if not text:
                continue
            paragraph = doc.add_paragraph()
            pf = paragraph.paragraph_format
            pf.space_before = Pt(0)
            pf.space_after = Pt(4)
            pf.line_spacing = 1.4
            pf.first_line_indent = Pt(0)
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            run = paragraph.add_run(text)
            run.font.size = Pt(10.5)
            run.font.color.rgb = MUTED
            _run_font(run, "宋体", "Times New Roman")
            paragraphs.append(Block(kind="paragraph", text=text))
        return [Block(kind="heading", text="参考文献", level=1)] + paragraphs
    _heading_without_number(doc, "参考文献")
    for entry in entries:
        paragraph = doc.add_paragraph()
        pf = paragraph.paragraph_format
        pf.space_before = Pt(0)
        pf.space_after = Pt(4)
        pf.line_spacing = 1.4
        pf.first_line_indent = Pt(0)
        pf.left_indent = Pt(0)
        paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
        run = paragraph.add_run(entry)
        run.font.size = Pt(10.5)
        run.font.color.rgb = BODY
        _run_font(run, "宋体", "Times New Roman")
    return [Block(kind="heading", text="参考文献", level=1)] + [
        Block(kind="paragraph", text=entry) for entry in entries
    ]


def render_thesis(
    path: Path,
    *,
    meta: ThesisMeta,
    body: str,
    style: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """写一份论文 docx，返回进度信息（章节数、参考文献数、预览 HTML）。"""
    layout = preset_with_style(PRESETS["thesis"], style)
    renderer = DocxRenderer(layout, numbering="decimal")
    doc = renderer.doc
    # DocxRenderer 默认给第一节加了页码；封面不要页码，清掉并取消链接
    _page_number(doc.sections[0], fmt="decimal", start=1, show=False)
    _cover(doc, meta)
    has_front = bool(
        meta.abstract or meta.english_abstract or meta.english_title or meta.include_toc
    )
    if has_front:
        _new_section(doc, fmt="lowerRoman", start=1, show=meta.page_number)
        preview_blocks = _front_matter(doc, meta)
    else:
        preview_blocks = []
    _new_section(doc, fmt="decimal", start=1, show=meta.page_number)
    body_blocks = parse_markdown(body or "")
    renderer.write(body_blocks)
    ref_blocks = _references(doc, meta)
    reference_count = len(format_references(meta.references, meta.citation_style))
    preview_blocks.extend(body_blocks)
    preview_blocks.extend(ref_blocks)
    doc.save(str(path))
    if not path.exists() or path.stat().st_size == 0:
        raise RuntimeError("论文 DOCX 保存失败")
    # 正文里不允许残留 `[K...]` / `[S...]`：那是内部核对标记，不是论文引用
    with contextlib.suppress(Exception):
        strip_inline_citations_from_docx(path)
    html = blocks_to_html(
        meta.title,
        preview_blocks,
        subtitle=" · ".join(part for part in (meta.author, meta.major) if part),
        preset="thesis",
        numbering="decimal",
        style=style,
    )
    return {
        "sections": len([block for block in body_blocks if block.kind == "heading"]),
        "references": reference_count,
        "preview_html": html,
    }


__all__ = ["ThesisMeta", "render_thesis"]
