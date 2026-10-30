"""docx_utils.py —— Agent 操作 .docx 的通用函数库。

为什么单独抽这一层：真实文档加工经常是「统一正文 → 重排标题 → 加表格 → 替换措辞」，
如果每次让模型现场拼 XML，样式常量会散落一地、`w:eastAsia` 漏写导致中文变宋体以外的字体。
这里把常用预设和操作固化成常量 + 函数，脚本里 `from docx_utils import *` 直接用。

设计约定（对应 docs/docx-knowledge-base-2026-10-25.md）：
- 样式常量集中于此，不在脚本里现场发挥；
- 最小改动：函数默认只处理「你指定的范围」，不做全量重置；
- 中文字体一律同时写 `w:rFonts/@w:eastAsia`，否则 Word 里中文字体不生效；
- 返回改动计数，方便脚本打印「改了 N 处」给用户核对。
"""

from __future__ import annotations

import datetime
import os
import shutil
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

__all__ = [
    "FONT_BODY",
    "FONT_BODY_GONGWEN",
    "FONT_BODY_MODERN",
    "FONT_H1",
    "FONT_H2",
    "FONT_H3",
    "FONT_NOTE",
    "FONT_TABLE",
    "PAGE_COMPACT",
    "PAGE_DEFAULT",
    "PAGE_GONGWEN",
    "PAGE_LETTER",
    "PAGE_PRESETS",
    "PAGE_RESUME",
    "PAGE_THESIS",
    "add_page_number",
    "add_table_simple",
    "apply_body",
    "apply_headings",
    "backup",
    "ensure_doc",
    "read_report",
    "repeat_header",
    "replace_text",
    "set_font",
    "set_page",
    "set_para",
    "shade_cell",
]

# --------------------------------------------------------------------------- #
# 样式预设：默认值 = 通用中文办公文档；公文 = GB/T 9704
# --------------------------------------------------------------------------- #

PAGE_DEFAULT = {
    "width": Cm(21.0),
    "height": Cm(29.7),
    "top": Cm(2.54),
    "bottom": Cm(2.54),
    "left": Cm(3.18),
    "right": Cm(3.18),
}
PAGE_COMPACT = {
    "width": Cm(21.0),
    "height": Cm(29.7),
    "top": Cm(2.0),
    "bottom": Cm(2.0),
    "left": Cm(2.0),
    "right": Cm(2.0),
}
PAGE_GONGWEN = {
    "width": Cm(21.0),
    "height": Cm(29.7),
    "top": Cm(3.7),
    "bottom": Cm(3.5),
    "left": Cm(2.8),
    "right": Cm(2.6),
}
PAGE_THESIS = {
    "width": Cm(21.0),
    "height": Cm(29.7),
    "top": Cm(2.5),
    "bottom": Cm(2.5),
    "left": Cm(3.0),
    "right": Cm(3.0),
}
PAGE_RESUME = {
    "width": Cm(21.0),
    "height": Cm(29.7),
    "top": Cm(1.5),
    "bottom": Cm(1.5),
    "left": Cm(2.0),
    "right": Cm(2.0),
}
PAGE_LETTER = {
    "width": Cm(21.0),
    "height": Cm(29.7),
    "top": Cm(2.54),
    "bottom": Cm(2.54),
    "left": Cm(3.0),
    "right": Cm(3.0),
}
PAGE_PRESETS = {
    "default": PAGE_DEFAULT,
    "compact": PAGE_COMPACT,
    "gongwen": PAGE_GONGWEN,
    "thesis": PAGE_THESIS,
    "resume": PAGE_RESUME,
    "letter": PAGE_LETTER,
}


def ensure_doc(doc):
    """把「文件路径」自动换成 Document 对象。

    模型写脚本时最常犯的错，是把路径直接丢给 read_report / apply_body，
    报出来却是 `'str' object has no attribute 'paragraphs'`——一句看不出所以然的话，
    于是它再猜一次、再错一次。这里统一兜住：
    传 str / Path 就按路径打开，传 Document 原样返回，传 None 给一句能照着改的话。
    """
    if doc is None:
        raise ValueError("没有拿到 docx：请传入 Document 对象或 .docx 文件路径（素材在 $OA_INPUT_DIR）")
    if isinstance(doc, (str, os.PathLike)):
        path = Path(doc)
        if not path.is_file():
            raise FileNotFoundError(f"找不到 docx 文件：{path}（素材在 $OA_INPUT_DIR）")
        return Document(str(path))
    if not hasattr(doc, "paragraphs"):
        raise TypeError(
            f"这不是 docx 对象（拿到的是 {type(doc).__name__}）：请传 Document 或 .docx 路径"
        )
    return doc

# (中文字体, 西文/数字字体, 字号 pt)
FONT_BODY = ("宋体", "Times New Roman", 12)  # 正文 小四
FONT_BODY_GONGWEN = ("仿宋_GB2312", "Times New Roman", 16)  # 公文正文 三号
FONT_BODY_MODERN = ("微软雅黑", "Segoe UI", 11)  # 简历 / 商务
FONT_H1 = ("黑体", "Arial", 16)  # 一级标题 三号
FONT_H2 = ("黑体", "Arial", 14)  # 二级标题 四号
FONT_H3 = ("宋体", "Times New Roman", 14)  # 三级标题 四号加粗
FONT_TABLE = ("宋体", "Times New Roman", 10.5)  # 表格 五号
FONT_NOTE = ("宋体", "Times New Roman", 9)  # 脚注 小五

# 行距预设：浮点=倍数，Length=固定值
LINE_SINGLE = 1.0
LINE_ONE_HALF = 1.5
LINE_DOUBLE = 2.0
LINE_FIXED_22 = Pt(22)  # 简历紧凑
LINE_FIXED_28 = Pt(28)  # 公文正文

_DEFAULT_HEADING_MAP = {
    "Heading 1": (FONT_H1[0], FONT_H1[1], FONT_H1[2], True),
    "Heading 2": (FONT_H2[0], FONT_H2[1], FONT_H2[2], True),
    "Heading 3": (FONT_H3[0], FONT_H3[1], FONT_H3[2], True),
}


# --------------------------------------------------------------------------- #
# 底层：字体 / 段落
# --------------------------------------------------------------------------- #


def set_font(
    run,
    cn: str = FONT_BODY[0],
    en: str = FONT_BODY[1],
    size: float = FONT_BODY[2],
    bold: bool | None = None,
    spacing: float | None = None,
    color: RGBColor | None = None,
):
    """设置一个 run 的字体。

    spacing：字符间距（pt），正数加宽、负数紧缩。写的是 `w:spacing/@w:val`，
    单位是 1/20 pt，所以 pt * 20。
    """
    run.font.name = en
    run.font.size = Pt(size)
    if bold is not None:
        # None = 保持原加粗状态：正文统一字体时不该把用户/脚本设的粗体抹掉
        run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.append(rFonts)
    rFonts.set(qn("w:ascii"), en)
    rFonts.set(qn("w:hAnsi"), en)
    rFonts.set(qn("w:eastAsia"), cn)
    if spacing is not None:
        node = rPr.find(qn("w:spacing"))
        if node is None:
            node = OxmlElement("w:spacing")
            rPr.append(node)
        node.set(qn("w:val"), str(round(spacing * 20)))
    return run


def set_para(
    p,
    line=LINE_ONE_HALF,
    indent_pt: float = 24,
    before: float = 0,
    after: float = 0,
    align=WD_ALIGN_PARAGRAPH.JUSTIFY,
    hanging: bool = False,
):
    """段落格式。

    line：浮点=倍数行距，`Pt(22)` 这类 Length=固定行距；
    indent_pt：首行缩进 pt（0 表示不缩进）；hanging=True 改为悬挂缩进（列表用）。
    """
    pf = p.paragraph_format
    pf.line_spacing = line
    if indent_pt:
        if hanging:
            pf.left_indent = Pt(indent_pt)
            pf.first_line_indent = Pt(-indent_pt)
        else:
            pf.first_line_indent = Pt(indent_pt)
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    if align is not None:
        pf.alignment = align
    return p


def apply_body(
    doc,
    cn: str = FONT_BODY[0],
    en: str = FONT_BODY[1],
    size: float = FONT_BODY[2],
    line=LINE_ONE_HALF,
    indent_pt: float | None = None,
    include_empty: bool = False,
) -> int:
    """正文段落统一格式，返回处理过的段落数。

    只动 style=Normal 的段落：标题、题注、表格里的段落保持原样，
    避免把「Heading 1」也拉成 12pt。空段落默认跳过（不参与缩进与行距重置）。
    """
    doc = ensure_doc(doc)
    if indent_pt is None:
        indent_pt = size * 2  # 2 字符：小四 ≈ 24pt
    touched = 0
    for p in doc.paragraphs:
        if p.style.name != "Normal":
            continue
        if not include_empty and not p.text.strip():
            continue
        set_para(p, line=line, indent_pt=indent_pt)
        for r in p.runs:
            set_font(r, cn, en, size)
        touched += 1
    return touched


def apply_headings(doc, mapping: dict | None = None) -> int:
    """按层级设置标题样式，返回生效的层级数。

    mapping 形如 {"Heading 1": ("黑体", "Arial", 16, True)}；
    `st.element.rPr` 在部分模板里是 None，这里用 get_or_add_rPr 兜住。
    """
    doc = ensure_doc(doc)
    mapping = mapping or _DEFAULT_HEADING_MAP
    applied = 0
    for name, (cn, en, size, bold) in mapping.items():
        try:
            style = doc.styles[name]
        except KeyError:  # 模板里没有这个样式名就跳过，不要中断整个脚本
            continue
        style.font.name = en
        style.font.size = Pt(size)
        style.font.bold = bold
        rPr = style.element.get_or_add_rPr()
        rFonts = rPr.find(qn("w:rFonts"))
        if rFonts is None:
            rFonts = OxmlElement("w:rFonts")
            rPr.append(rFonts)
        rFonts.set(qn("w:ascii"), en)
        rFonts.set(qn("w:hAnsi"), en)
        rFonts.set(qn("w:eastAsia"), cn)
        applied += 1
    return applied


def set_page(doc, spec: dict | str | None = None, preset: str | None = None) -> int:
    """设置纸张与页边距，返回节数。

    spec 可以传 PAGE_* 字典，也可以直接传预设名（"default"/"gongwen"/"thesis"…）；
    也接受 `set_page(doc, preset="gongwen")` 这种写法——模型经常这么写。
    """
    doc = ensure_doc(doc)
    name = preset if isinstance(preset, str) else (spec if isinstance(spec, str) else None)
    if name is not None:
        key = str(name).strip().lower()
        if key not in PAGE_PRESETS:
            raise KeyError(f"未知页面预设：{name}；可用：{'、'.join(PAGE_PRESETS)}")
        spec = PAGE_PRESETS[key]
    spec = spec or PAGE_DEFAULT
    if not isinstance(spec, dict):
        raise TypeError(f"页面参数应为 PAGE_* 字典或预设名，收到 {type(spec).__name__}")
    count = 0
    for sec in doc.sections:
        sec.page_width = spec["width"]
        sec.page_height = spec["height"]
        sec.top_margin = spec["top"]
        sec.bottom_margin = spec["bottom"]
        sec.left_margin = spec["left"]
        sec.right_margin = spec["right"]
        count += 1
    return count


# --------------------------------------------------------------------------- #
# 表格
# --------------------------------------------------------------------------- #


def _set_borders(table, edges: dict[str, tuple[str, int]]) -> None:
    """写 `w:tblBorders`：edges 形如 {"top": ("single", 12), "insideH": ("nil", 0)}。"""
    tblPr = table._tbl.tblPr
    borders = tblPr.find(qn("w:tblBorders"))
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tblPr.append(borders)
    for edge, (val, size) in edges.items():
        node = borders.find(qn(f"w:{edge}"))
        if node is None:
            node = OxmlElement(f"w:{edge}")
            borders.append(node)
        node.set(qn("w:val"), val)
        node.set(qn("w:sz"), str(size))
        node.set(qn("w:color"), "000000")


def _bottom_border(paragraph, size: int = 8) -> None:
    """给段落加下框线（三线表的栏目线）。"""
    pPr = paragraph._p.get_or_add_pPr()
    pBdr = pPr.find(qn("w:pBdr"))
    if pBdr is None:
        pBdr = OxmlElement("w:pBdr")
        pPr.append(pBdr)
    bottom = pBdr.find(qn("w:bottom"))
    if bottom is None:
        bottom = OxmlElement("w:bottom")
        pBdr.append(bottom)
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), str(size))
    bottom.set(qn("w:color"), "000000")


def add_table_simple(
    doc,
    header,
    rows,
    style: str = "triple",
    font=FONT_TABLE,
    header_fill: str | None = None,
    repeat: bool = True,
):
    """插入表格：style="triple" 三线表 / "grid" 全框线 / "plain" 无框线。

    表头加粗并可选浅灰底纹，跨页自动重复表头；列宽按页面可用宽度均分。
    """
    doc = ensure_doc(doc)
    cols = len(header)
    table = doc.add_table(rows=len(rows) + 1, cols=cols)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    for j, title in enumerate(header):
        cell = table.rows[0].cells[j]
        cell.text = str(title)
        for paragraph in cell.paragraphs:
            set_para(paragraph, line=LINE_SINGLE, indent_pt=0, align=WD_ALIGN_PARAGRAPH.CENTER)
            for run in paragraph.runs:
                set_font(run, font[0], font[1], font[2], bold=True)
        if header_fill:
            shade_cell(cell, header_fill)

    for i, row in enumerate(rows, start=1):
        for j in range(cols):
            value = row[j] if j < len(row) else ""
            cell = table.rows[i].cells[j]
            cell.text = str(value)
            for paragraph in cell.paragraphs:
                set_para(paragraph, line=LINE_SINGLE, indent_pt=0, align=WD_ALIGN_PARAGRAPH.LEFT)
                for run in paragraph.runs:
                    set_font(run, font[0], font[1], font[2])

    if style == "grid":
        _set_borders(
            table,
            {
                "top": ("single", 4),
                "bottom": ("single", 4),
                "left": ("single", 4),
                "right": ("single", 4),
                "insideH": ("single", 4),
                "insideV": ("single", 4),
            },
        )
    elif style == "triple":
        # 三线表：只留顶线、栏目线、底线，其余置 nil（不是 sz=0，Word 里 0 仍会画细线）
        _set_borders(
            table,
            {
                "top": ("single", 12),
                "bottom": ("single", 12),
                "left": ("nil", 0),
                "right": ("nil", 0),
                "insideH": ("nil", 0),
                "insideV": ("nil", 0),
            },
        )
        for cell in table.rows[0].cells:
            for paragraph in cell.paragraphs:
                _bottom_border(paragraph, size=8)
    elif style == "plain":
        _set_borders(
            table,
            {edge: ("nil", 0) for edge in ("top", "bottom", "left", "right", "insideH", "insideV")},
        )

    if repeat and len(table.rows) > 1:
        repeat_header(table.rows[0])
    return table


def repeat_header(row) -> None:
    """表头跨页重复（`w:tblHeader`）。"""
    trPr = row._tr.get_or_add_trPr()
    node = OxmlElement("w:tblHeader")
    node.set(qn("w:val"), "true")
    trPr.append(node)


def shade_cell(cell, fill: str = "EEF1F6") -> None:
    """单元格底纹（表头浅灰）。"""
    tcPr = cell._tc.get_or_add_tcPr()
    shd = tcPr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tcPr.append(shd)
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)


# --------------------------------------------------------------------------- #
# 文本替换
# --------------------------------------------------------------------------- #


def _replace_in_paragraph(paragraph, old: str, new: str) -> int:
    hits = 0
    for run in paragraph.runs:
        if old in run.text:
            hits += run.text.count(old)
            run.text = run.text.replace(old, new)
    if hits:
        return hits
    # 跨 run 的情况（Word 常把一句话拆成多个 run）：整段合并回第一个 run，
    # 段落与首个 run 的格式保留，代价是段内局部加粗会丢——比「替换不掉」可接受。
    if old in paragraph.text:
        hits = paragraph.text.count(old)
        merged = paragraph.text.replace(old, new)
        runs = paragraph.runs
        if runs:
            runs[0].text = merged
            for run in runs[1:]:
                run.text = ""
        return hits
    return 0


def replace_text(doc, old: str, new: str) -> int:
    """全文替换（正文 + 表格 + 页眉页脚），返回替换次数。

    old 为空字符串时直接返回 0：空串在 Python 里「处处匹配」，会把整段文字写坏。
    """
    if not old:
        return 0
    doc = ensure_doc(doc)
    total = 0
    for paragraph in doc.paragraphs:
        total += _replace_in_paragraph(paragraph, old, new)
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                for paragraph in cell.paragraphs:
                    total += _replace_in_paragraph(paragraph, old, new)
    for section in doc.sections:
        for part in (section.header, section.footer):
            for paragraph in part.paragraphs:
                total += _replace_in_paragraph(paragraph, old, new)
    return total


# --------------------------------------------------------------------------- #
# 页码 / 备份 / 只读审计
# --------------------------------------------------------------------------- #


def add_page_number(section, align: str = "center", prefix: str = "", suffix: str = "") -> None:
    """页脚插入 PAGE 域（python-docx 不会自动算页码，Word/WPS 打开后由域刷新）。"""
    paragraph = (
        section.footer.paragraphs[0]
        if section.footer.paragraphs
        else section.footer.add_paragraph()
    )
    paragraph.alignment = {
        "center": WD_ALIGN_PARAGRAPH.CENTER,
        "right": WD_ALIGN_PARAGRAPH.RIGHT,
        "left": WD_ALIGN_PARAGRAPH.LEFT,
    }[align]
    if prefix:
        paragraph.add_run(prefix)
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = "PAGE"
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.append(begin)
    run._r.append(instr)
    run._r.append(end)
    if suffix:
        paragraph.add_run(suffix)


def backup(src: str, out_dir: str) -> str:
    """修改前备份原件：<名>_备份_<时间戳>.docx，写到 out_dir（不碰原件）。"""
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    name, ext = os.path.splitext(os.path.basename(src))
    target = os.path.join(out_dir, f"{name}_备份_{stamp}{ext}")
    shutil.copy2(src, target)
    return target


def read_report(doc) -> dict:
    """只读审计：段落数、字符数、表格数、各样式使用情况。

    改之前跑一次、改之后跑一次，两份报告对比就是「这次改了什么」。
    """
    doc = ensure_doc(doc)
    styles: dict[str, int] = {}
    chars = 0
    for paragraph in doc.paragraphs:
        chars += len(paragraph.text)
        styles[paragraph.style.name] = styles.get(paragraph.style.name, 0) + 1
    return {
        "paragraphs": len(doc.paragraphs),
        "chars": chars,
        "tables": len(doc.tables),
        "sections": len(doc.sections),
        "styles": styles,
    }
