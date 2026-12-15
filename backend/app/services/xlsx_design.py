"""xlsx_design.py —— 按内容意图排一份 Excel 工作簿（不是把 Markdown 倒进格子）。

以前 `render_xlsx` 只做两件事：所有文字塞进「正文」两列，每张表单独开一张原样表。
用户拿到手的第一眼是「章节 / 内容」四个字，像导出日志，不像一份可以拿去汇报的工作簿。

这一层的做法：
- body 里每个 `## 小节` 是一份内容的标题；带表格的小节 → 一张数据工作表，
  小节标题做页面大标题，前面的说明文字作为「表前说明」留在同一张表上；
- 不带表格的小节 → 收进「报告」页（或总览页里的要点区），按标题 + 段落 + 要点排；
- 两张及以上数据表时才生成「概览」页，列本册的工作表导航；
- 颜色走和 PPT 同一套主题（`slide_lexicon.resolve_theme`），表头 / 标题带 / 状态色一致；
- 数字列自动转数值并套格式，状态列上语义色，合计行用公式——能直接筛选、求和、改数。
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from .sheet_lexicon import format_for, looks_like_id

__all__ = ["render_workbook"]

_FONT = "Microsoft YaHei"
_TITLE_ROWS = 5  # 标题带两行 + 强调条 + 说明行 + 留白


def _argb(hex_color: str) -> str:
    value = str(hex_color or "").strip().lstrip("#").upper()
    return f"FF{value}" if len(value) == 6 else "FF1F2937"


def _fill(color: str) -> PatternFill:
    return PatternFill("solid", fgColor=_argb(color))


def _font(size: float = 11, *, bold: bool = False, color: str = "1F2937", italic: bool = False) -> Font:
    return Font(name=_FONT, size=size, bold=bold, color=_argb(color), italic=italic)


def _side(color: str, style: str = "thin") -> Side:
    return Side(style=style, color=_argb(color))


def _disp_width(text: str) -> int:
    """中文按 2 个宽度算：Excel 的列宽单位接近一个半角字符。"""
    total = 0
    for ch in str(text or ""):
        code = ord(ch)
        total += 2 if code > 0x2E80 else 1
    return total


def _clip(text: Any, limit: int = 500) -> str:
    value = str(text or "").strip()
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _plain(text: Any) -> str:
    """去掉 Markdown 的行内标记，Excel 单元格里留 ** 很脏。"""
    return str(text or "").replace("**", "").replace("`", "").strip()


def _unique_sheet_name(name: str, used: set[str]) -> str:
    base = re.sub(r"[\[\]:*?/\\]", " ", str(name or "")).strip()
    base = re.sub(r"\s+", " ", base)[:31] or "数据"
    candidate = base
    index = 2
    while candidate in used:
        suffix = f"（{index}）"
        candidate = f"{base[: 31 - len(suffix)]}{suffix}"
        index += 1
    used.add(candidate)
    return candidate


# --------------------------------------------------------------------------- #
# 数值 / 状态
# --------------------------------------------------------------------------- #
_NUM_RE = re.compile(r"^[+\-]?[\d,]+(?:\.\d+)?$")
_PCT_RE = re.compile(r"^([+\-]?[\d.]+)\s*%$")
_MONEY_RE = re.compile(r"^[¥￥$]?\s*([+\-]?[\d,]+(?:\.\d+)?)\s*(万|亿)?$")

_STATUS_RULES: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (("已完成", "完成", "已解决", "已上线", "正常", "通过", "已交付", "达成", "是", "ok", "done"), "E7F6EE", "067647"),
    (("进行中", "处理中", "推进中", "部分完成", "开发中", "联调中", "跟进中", "wip", "doing"), "E8F0FD", "1D4ED8"),
    (("阻塞", "风险", "延期", "未完成", "失败", "异常", "高", "紧急", "blocked", "fail"), "FDECEC", "B42318"),
    (("待办", "未开始", "计划", "待处理", "中", "todo", "pending"), "FFF4E2", "B54708"),
)

_STATUS_HEADERS = ("状态", "进度", "优先级", "风险", "结论", "结果", "阶段")
_NUMERIC_HEADERS = ("数量", "金额", "费用", "成本", "收入", "预算", "人数", "得分", "分数", "时长", "工时", "占比", "比例", "率", "数", "值", "单价", "总价")


def _coerce(value: Any, header: str) -> Any:
    """把 Markdown 里的字符串数字转成真数值，让格式、求和、筛选都能用。"""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    text = str(value).strip()
    if not text or text in ("-", "—", "–", "/", "N/A", "n/a", "无"):
        return text
    if looks_like_id(text):
        return text
    pct = _PCT_RE.match(text)
    if pct:
        try:
            return round(float(pct.group(1)) / 100, 6)
        except ValueError:
            return text
    if _NUM_RE.match(text):
        try:
            num = float(text.replace(",", ""))
            return int(num) if num.is_integer() and "." not in text else num
        except ValueError:
            return text
    # 带单位/货币的只在表头明确是数值列时尝试拆分
    if any(key in str(header) for key in _NUMERIC_HEADERS):
        money = _MONEY_RE.match(text.replace(",", ""))
        if money:
            try:
                num = float(money.group(1))
                if money.group(2) == "万":
                    num *= 10000
                elif money.group(2) == "亿":
                    num *= 100000000
                return int(num) if num.is_integer() else num
            except ValueError:
                return text
    return text


def _status_style(text: str) -> tuple[str, str] | None:
    value = _plain(text).lower()
    if not value or len(value) > 10:
        return None
    for words, bg, fg in _STATUS_RULES:
        if any(word.lower() in value for word in words):
            return bg, fg
    return None


# --------------------------------------------------------------------------- #
# 单元格工具
# --------------------------------------------------------------------------- #
def _style_range(
    ws: Worksheet,
    r1: int,
    c1: int,
    r2: int,
    c2: int,
    *,
    fill: str = "",
    border_bottom: str = "",
    border_top: str = "",
) -> None:
    for r in range(r1, r2 + 1):
        for c in range(c1, c2 + 1):
            cell = ws.cell(row=r, column=c)
            if fill:
                cell.fill = _fill(fill)
            bottom = _side(border_bottom) if border_bottom else Side()
            top = _side(border_top) if border_top else Side()
            cell.border = Border(bottom=bottom, top=top)


def _write_merged(
    ws: Worksheet,
    row: int,
    c1: int,
    c2: int,
    value: Any,
    *,
    font: Font | None = None,
    fill_color: str = "",
    align: str = "left",
    valign: str = "center",
    wrap: bool = True,
    indent: int = 0,
    border: Border | None = None,
) -> Any:
    if c2 > c1:
        ws.merge_cells(start_row=row, start_column=c1, end_row=row, end_column=c2)
    for c in range(c1, c2 + 1):
        cell = ws.cell(row=row, column=c)
        if fill_color:
            cell.fill = _fill(fill_color)
        if border is not None:
            cell.border = border
    cell = ws.cell(row=row, column=c1)
    cell.value = value
    cell.font = font or _font(11)
    cell.alignment = Alignment(horizontal=align, vertical=valign, wrap_text=wrap, indent=indent)
    return cell


def _row_height_for(text: str, widths: list[float], c1: int, c2: int, size: float = 11) -> float:
    avail = sum(widths[c - 1] for c in range(c1, c2 + 1)) * 1.05 - 2
    if avail <= 4:
        avail = 20
    lines = max(1, math.ceil(_disp_width(text) / avail))
    return max(20.0, lines * (size * 1.55) + 6)


def _palette(theme: str) -> dict[str, str]:
    from .slide_lexicon import resolve_theme

    raw = resolve_theme(theme)
    defaults = {
        "surface": "FFFFFF",
        "accent2": raw.get("accent", "2D5AA9"),
        "muted": "6B7280",
        "line": "DCE3EC",
        "grad_start": raw.get("title", "1F2937"),
        "grad_end": raw.get("accent", "2D5AA9"),
        "dark": "0",
    }
    return {**defaults, **raw}


def _band(ws: Worksheet, title: str, subtitle: str, meta: str, pal: dict[str, str], ncols: int) -> int:
    """页面顶部：深色标题带 + 主题色细条 + 说明行。返回下一个可用行。"""
    ws.merge_cells(start_row=1, start_column=1, end_row=2, end_column=ncols)
    _style_range(ws, 1, 1, 2, ncols, fill=pal["grad_start"])
    cell = ws.cell(row=1, column=1, value=_plain(title))
    cell.font = _font(20, bold=True, color="FFFFFF")
    cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=False, indent=1)
    ws.row_dimensions[1].height = 26
    ws.row_dimensions[2].height = 26
    ws.merge_cells(start_row=3, start_column=1, end_row=3, end_column=ncols)
    _style_range(ws, 3, 1, 3, ncols, fill=pal["accent"])
    ws.row_dimensions[3].height = 4
    pieces = [piece for piece in (subtitle, meta) if str(piece or "").strip()]
    _write_merged(
        ws, 4, 1, ncols, _clip("  ·  ".join(str(piece).strip() for piece in pieces), 66),
        font=_font(9.5, color=pal["muted"]), indent=1, wrap=False,
    )
    ws.row_dimensions[4].height = 22
    ws.row_dimensions[5].height = 6
    return 6


def _setup(ws: Worksheet, widths: list[float], *, landscape: bool = True) -> None:
    for index, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(index)].width = width
    ws.sheet_view.showGridLines = False
    ws.sheet_view.zoomScale = 100
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.orientation = "landscape" if landscape else "portrait"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    ws.page_margins.left = 0.4
    ws.page_margins.right = 0.4
    ws.page_margins.top = 0.5
    ws.page_margins.bottom = 0.5


# --------------------------------------------------------------------------- #
# Markdown → 内容段
# --------------------------------------------------------------------------- #
def _parse_sections(body: str) -> list[dict[str, Any]]:
    from .doc_render import parse_markdown

    sections: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

    def ensure() -> dict[str, Any]:
        nonlocal current
        if current is None:
            current = {"heading": "", "items": []}
            sections.append(current)
        return current

    for block in parse_markdown(body or "", keep_bullets=True):
        if block.kind == "heading":
            text = _plain(block.text)
            if block.level <= 2:
                current = {"heading": text, "items": []}
                sections.append(current)
            else:
                ensure()["items"].append(("h3", text))
            continue
        section = ensure()
        if block.kind == "paragraph":
            if block.text.strip():
                section["items"].append(("p", _plain(block.text)))
        elif block.kind == "bullet":
            for item in block.items:
                if str(item).strip():
                    section["items"].append(("b", _plain(item)))
        elif block.kind == "number":
            for index, item in enumerate(block.items, start=1):
                if str(item).strip():
                    section["items"].append(("n", f"{index}. {_plain(item)}"))
        elif block.kind == "table":
            header = [_plain(cell) for cell in (block.header or [])]
            rows = [[_plain(cell) for cell in row] for row in block.rows]
            if header and rows:
                section["items"].append(("table", {"header": header, "rows": rows}))
            elif rows:
                section["items"].append(("table", {"header": [], "rows": rows}))
        elif block.kind == "quote":
            if block.text.strip():
                section["items"].append(("quote", _plain(block.text)))
        elif block.kind == "figure":
            if block.caption.strip():
                section["items"].append(("p", f"图：{_plain(block.caption)}"))
        elif block.kind == "code" and block.text.strip():
            section["items"].append(("p", _plain(block.text)))
    return [section for section in sections if section["heading"] or section["items"]]


def _non_table_items(section: dict[str, Any]) -> list[tuple[str, Any]]:
    return [(kind, value) for kind, value in section["items"] if kind != "table"]


def _summary_of(section: dict[str, Any]) -> str:
    for kind, value in section["items"]:
        if kind in ("p", "b", "quote", "n"):
            return _clip(_plain(value), 60)
    for kind, value in section["items"]:
        if kind == "table" and value.get("header"):
            return f"{' / '.join(value['header'][:4])} · {len(value.get('rows') or [])} 行"
    return ""


# --------------------------------------------------------------------------- #
# 报告 / 概览页
# --------------------------------------------------------------------------- #
def _write_text_block(
    ws: Worksheet,
    row: int,
    kind: str,
    value: str,
    widths: list[float],
    pal: dict[str, str],
    *,
    c1: int = 2,
    c2: int = 6,
) -> int:
    if kind == "h3":
        _write_merged(
            ws, row, c1, c2, _plain(value), font=_font(12, bold=True, color=pal["title"]),
            border=Border(bottom=_side(pal["line"])),
        )
        ws.row_dimensions[row].height = 26
        return row + 1
    if kind == "quote":
        text = f"“{_plain(value)}”"
        _write_merged(
            ws, row, c1, c2, text, font=_font(10.5, color=pal["muted"], italic=True),
            fill_color=pal["bg"], indent=1,
        )
        ws.row_dimensions[row].height = _row_height_for(text, widths, c1, c2, 10.5) + 6
        return row + 1
    if kind in ("b", "n"):
        text = ("•  " if kind == "b" else "") + _plain(value)
        _write_merged(ws, row, c1, c2, text, font=_font(10.5, color=pal["body"]), indent=1)
        ws.row_dimensions[row].height = _row_height_for(text, widths, c1, c2, 10.5)
        return row + 1
    text = _plain(value)
    _write_merged(ws, row, c1, c2, text, font=_font(10.5, color=pal["body"]))
    ws.row_dimensions[row].height = _row_height_for(text, widths, c1, c2, 10.5)
    return row + 1


def _section_heading(ws: Worksheet, row: int, text: str, pal: dict[str, str], c1: int, c2: int) -> int:
    """小节标题：A 列（窄栏）填主题色 = 一条竖向色条，正文从 B 列开始。"""
    ws.cell(row=row, column=1).fill = _fill(pal["accent"])
    _write_merged(ws, row, c1, c2, _plain(text), font=_font(14, bold=True, color=pal["title"]), indent=1)
    ws.row_dimensions[row].height = 32
    return row + 2


def _write_report_sheet(
    ws: Worksheet,
    title: str,
    subtitle: str,
    meta: str,
    sections: list[dict[str, Any]],
    pal: dict[str, str],
) -> None:
    widths = [2.4, 20, 20, 20, 20, 20]
    _setup(ws, widths, landscape=False)
    ws.sheet_properties.tabColor = pal["grad_start"]
    row = _band(ws, title, subtitle, meta, pal, len(widths))
    for section in sections:
        if section["heading"]:
            row = _section_heading(ws, row, section["heading"], pal, 2, len(widths))
        for kind, value in section["items"]:
            row = _write_text_block(ws, row, kind, value, widths, pal)
        row += 1


def _write_overview_sheet(
    ws: Worksheet,
    title: str,
    subtitle: str,
    meta: str,
    narrative: list[dict[str, Any]],
    nav: list[tuple[str, str]],
    pal: dict[str, str],
) -> None:
    widths = [2.4, 26, 15.5, 15.5, 15.5, 15.5, 15.5, 15.5]
    _setup(ws, widths, landscape=False)
    ws.sheet_properties.tabColor = pal["grad_start"]
    row = _band(ws, title, subtitle, meta, pal, len(widths))
    if nav:
        row = _section_heading(ws, row, "本册导航", pal, 2, len(widths))
        for name, desc in nav:
            ws.cell(row=row, column=1).fill = _fill(pal["bg"])
            cell = _write_merged(
                ws, row, 2, 2, name, font=_font(11, bold=True, color=pal["accent"]),
                border=Border(bottom=_side(pal["line"])),
            )
            cell.hyperlink = f"#'{name}'!A1"
            _write_merged(
                ws, row, 3, len(widths), desc, font=_font(10.5, color=pal["body"]),
                border=Border(bottom=_side(pal["line"])), indent=1,
            )
            ws.row_dimensions[row].height = 24
            row += 1
        row += 1
    for section in narrative:
        if section["heading"]:
            row = _section_heading(ws, row, section["heading"], pal, 2, len(widths))
        for kind, value in section["items"]:
            row = _write_text_block(ws, row, kind, value, widths, pal, c1=2, c2=len(widths))
        row += 1


# --------------------------------------------------------------------------- #
# 数据工作表
# --------------------------------------------------------------------------- #
def _data_widths(header: list[str], rows: list[list[str]]) -> list[float]:
    cols = max(len(header), max((len(row) for row in rows), default=0), 1)
    widths: list[float] = []
    for col in range(cols):
        texts = [header[col] if col < len(header) else ""]
        texts.extend(row[col] if col < len(row) else "" for row in rows[:40])
        longest = max(_disp_width(text) for text in texts)
        hint = format_for(header[col]) if col < len(header) else None
        width = longest * 0.78 + 3.2
        if hint in ("yyyy-mm-dd", "yyyy-mm", "yyyy-mm-dd hh:mm"):
            width = max(width, 12.5)
        if hint == "0.0%" or hint == "0%":
            width = max(width, 9.5)
        if hint and ("¥" in hint or "#,##0" in hint):
            width = max(width, 12.5)
        widths.append(round(min(38.0, max(9.5, width)), 1))
    # 列少的时候按比例放宽到约 A4 横版的大半页宽，打印出来不是挤在中间的一小条
    total = sum(widths) or 1.0
    if total < 96:
        scale = min(1.6, 96 / total)
        widths = [min(40.0, round(item * scale, 1)) for item in widths]
    return widths


#: 这些表头下的数值可以求和；率 / 占比 / 环比 / 平均 / 日期这类列不求和。
_SUM_HEADERS = ("数量", "金额", "费用", "成本", "收入", "预算", "人数", "工作量", "工时", "时长", "销量", "库存", "件数", "次数", "总额", "余额")
_SUM_EXCLUDE = ("率", "占比", "百分比", "环比", "同比", "平均", "单价", "日期", "编号", "序号", "排名", "指数")


def _write_data_sheet(
    ws: Worksheet,
    title: str,
    subtitle: str,
    meta: str,
    table: dict[str, Any],
    notes: list[tuple[str, Any]],
    pal: dict[str, str],
) -> None:
    header = [_plain(cell) for cell in table.get("header") or []]
    rows = [[_plain(cell) for cell in row] for row in table.get("rows") or []]
    cols = max(len(header), max((len(row) for row in rows), default=0), 3)
    # 补齐每行长度，避免写表时越界
    header = header + [""] * (cols - len(header))
    rows = [row + [""] * (cols - len(row)) for row in rows]
    widths = _data_widths(header, rows)
    while len(widths) < cols:
        widths.append(10.0)
    _setup(ws, widths, landscape=True)
    ws.sheet_properties.tabColor = pal["accent"]
    row = _band(ws, title, subtitle, meta, pal, cols)

    # 表前说明：小节里表格之前的段落 / 要点，留在同一张表上，不另开「正文」页
    for kind, value in notes:
        if kind == "table":
            continue
        row = _write_text_block(ws, row, kind, value, widths, pal, c1=1, c2=cols)
    if notes:
        row += 1

    header_row = row
    for col in range(1, cols + 1):
        cell = ws.cell(row=row, column=col, value=header[col - 1])
        cell.font = _font(11, bold=True, color="FFFFFF")
        cell.fill = _fill(pal["accent"])
        cell.alignment = Alignment(
            horizontal="center" if col > 1 else "left", vertical="center", wrap_text=True, indent=0 if col > 1 else 1
        )
        cell.border = Border(top=_side(pal["accent"]), bottom=_side(pal["grad_start"]))
    header_lines = 1
    for col in range(1, cols + 1):
        avail = widths[col - 1] * 1.05 - 2
        header_lines = max(header_lines, math.ceil(_disp_width(header[col - 1]) / max(avail, 4)))
    ws.row_dimensions[row].height = max(28, header_lines * 16 + 12)
    row += 1
    first_data_row = row

    formats = {col: format_for(header[col - 1]) if col <= len(header) else None for col in range(1, cols + 1)}
    status_cols = {
        col
        for col in range(1, cols + 1)
        if header[col - 1] and any(key in header[col - 1] for key in _STATUS_HEADERS)
    }
    numeric_cols: list[int] = []

    alt = pal["bg"] if pal["dark"] != "1" else pal["surface"]
    for offset, values in enumerate(rows):
        band_fill = pal["surface"] if offset % 2 == 0 else alt
        for col in range(1, cols + 1):
            raw = values[col - 1]
            value = _coerce(raw, header[col - 1])
            cell = ws.cell(row=row, column=col, value=value)
            is_num = isinstance(value, (int, float))
            if is_num and col not in numeric_cols:
                numeric_cols.append(col)
            cell.font = _font(10.5, bold=(col == 1), color=pal["title"] if col == 1 else pal["body"])
            cell.fill = _fill(band_fill)
            cell.alignment = Alignment(
                horizontal="right" if is_num else ("left" if col == 1 or (formats.get(col) and formats[col] == "@") else "center" if col in status_cols else "left"),
                vertical="center",
                wrap_text=True,
                indent=0 if is_num or col in status_cols else 1,
            )
            cell.border = Border(bottom=_side(pal["line"]))
            if formats.get(col) and is_num:
                cell.number_format = formats[col]
            elif is_num and _PCT_RE.match(raw):
                cell.number_format = "0.0%"
            if col in status_cols:
                style = _status_style(raw)
                if style:
                    bg, fg = style
                    cell.fill = _fill(bg)
                    cell.font = _font(10.5, bold=True, color=fg)
                    cell.alignment = Alignment(horizontal="center", vertical="center")
        # 行高按每列实际折行数算，避免日期 / 长事项被压成两行只露半截
        lines = 1
        for col in range(1, cols + 1):
            avail = widths[col - 1] * 1.05 - 2
            lines = max(lines, math.ceil(_disp_width(values[col - 1]) / max(avail, 4)))
        ws.row_dimensions[row].height = max(23.0, lines * 15.5 + 8)
        row += 1

    last_data_row = row - 1
    sum_cols = [
        col
        for col in numeric_cols
        if any(key in header[col - 1] for key in _SUM_HEADERS)
        and not any(key in header[col - 1] for key in _SUM_EXCLUDE)
    ]
    # 合计行：只在「能加」的列（工作量 / 金额 / 数量…）加公式，率和环比不求和
    if sum_cols and len(rows) >= 2:
        sum_row = row
        for col in range(1, cols + 1):
            cell = ws.cell(row=sum_row, column=col)
            cell.fill = _fill(pal["bg"])
            cell.border = Border(top=_side(pal["grad_start"], "medium"), bottom=_side(pal["line"]))
            if col == 1:
                cell.value = "合计"
                cell.font = _font(10.5, bold=True, color=pal["title"])
                cell.alignment = Alignment(horizontal="left", vertical="center", indent=1)
            elif col in sum_cols:
                letter = get_column_letter(col)
                cell.value = f"=SUM({letter}{first_data_row}:{letter}{last_data_row})"
                cell.font = _font(10.5, bold=True, color=pal["accent"])
                cell.alignment = Alignment(horizontal="right", vertical="center")
                if formats.get(col):
                    cell.number_format = formats[col]
        ws.row_dimensions[sum_row].height = 25
        row = sum_row + 1

    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    if rows:
        ws.auto_filter.ref = f"A{header_row}:{get_column_letter(cols)}{last_data_row}"
    ws.print_title_rows = f"{header_row}:{header_row}"


# --------------------------------------------------------------------------- #
# 入口
# --------------------------------------------------------------------------- #
def render_workbook(
    path: str | Path,
    title: str,
    subtitle: str = "",
    body: str = "",
    theme: str = "",
    meta: str = "",
) -> Path:
    """把 Markdown body 排成一份 xlsx。规则见模块 docstring。"""
    path = Path(path)
    pal = _palette(theme)
    sections = _parse_sections(body)
    if not sections:
        sections = [{"heading": "", "items": [("p", subtitle or title)]}]

    narrative = [section for section in sections if not any(k == "table" for k, _ in section["items"])]
    data_sections = [section for section in sections if any(k == "table" for k, _ in section["items"])]
    # 纯文字小节且没有标题（前言）时，也当叙事项
    narrative = [section for section in narrative if section["heading"] or section["items"]]

    wb = Workbook()
    wb.remove(wb.active)
    used: set[str] = set()

    # 只含一张表、没有其它叙述：直接给一张排好的数据表，不额外加壳
    if len(data_sections) == 1 and len(narrative) == 0 and len(_non_table_items(data_sections[0])) == 0:
        section = data_sections[0]
        table = next(value for kind, value in section["items"] if kind == "table")
        name = _unique_sheet_name(section["heading"] or title or "数据", used)
        ws = wb.create_sheet(name)
        _write_data_sheet(ws, section["heading"] or title, subtitle, meta, table, [], pal)
        wb.save(path)
        return path

    if not data_sections:
        ws = wb.create_sheet("报告")
        _write_report_sheet(ws, title, subtitle, meta, narrative, pal)
        wb.save(path)
        return path

    # 预分配数据表名，导航与建表用同一份名字
    planned: list[dict[str, Any]] = []
    for section in data_sections:
        tables = [value for kind, value in section["items"] if kind == "table"]
        heading = section["heading"] or title or "数据"
        for index, table in enumerate(tables):
            suffix = "" if index == 0 else f"（{index + 1}）"
            name = _unique_sheet_name(f"{heading}{suffix}", used)
            planned.append(
                {
                    "name": name,
                    "title": f"{heading}{suffix}",
                    "table": table,
                    "notes": _non_table_items(section) if index == 0 else [],
                    "desc": _summary_of(section) or f"共 {len(table['rows'])} 行数据",
                }
            )

    overview = wb.create_sheet("概览")
    used.add("概览")
    _write_overview_sheet(
        overview,
        title,
        subtitle,
        meta,
        narrative,
        [(item["name"], item["desc"]) for item in planned],
        pal,
    )
    for item in planned:
        ws = wb.create_sheet(item["name"])
        _write_data_sheet(
            ws, item["title"], subtitle, meta, item["table"], item["notes"], pal
        )
    wb.save(path)
    return path