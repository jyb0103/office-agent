"""xlsx_design.py —— 通用型 Markdown → Excel 排版引擎（类型无关）。

重构原则：
- 不再内置任何行业/题材词表（预算、目标、单价、状态、优先级、风险……统统移除）；
- 列格式完全由**单元格的值签名**推断：日期、带 % 的百分比、带货币符号/单位的金额、
  前导零或超长数字串的编号、公式；标题文字只作为表头原样显示，不参与猜类型；
- 不擅自派生「目标差异 / 完成率 / 单价×数量 / 工期」等业务列，也不添加默认合计、
  平均、记录数、下拉选项、自动图表——用户给什么就排什么，公式由内容自己带；
- 视觉默认极简：白底、黑字、发丝黑框线；表头不加粗、不填底色、不强制居中。
  只有用户在 meta/style 里明确要求「表头加粗 / 表头居中 / 表头底色 / 表头强调」时，
  才做对应强化；
- 只保留通用的可用性：标题区、说明区、冻结表头、筛选、打印适配、多表导航、
  模型自带公式的真实行号平移。
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from .sheet_lexicon import looks_like_id

__all__ = ["render_workbook"]

_FONT = "Microsoft YaHei"
_TEXT = "000000"
_BORDER = "FF000000"
_LINE = Side(style="hair", color=_BORDER)
_BORDER_ALL = Border(left=_LINE, right=_LINE, top=_LINE, bottom=_LINE)


def _font(
    size: float = 10.5,
    *,
    bold: bool = False,
    color: str = _TEXT,
    italic: bool = False,
    underline: str | None = None,
) -> Font:
    return Font(name=_FONT, size=size, bold=bold, color=f"FF{color}", italic=italic, underline=underline)


def _disp_width(text: Any) -> int:
    total = 0
    for ch in str(text or ""):
        total += 2 if ord(ch) > 0x2E80 else 1
    return total


def _clip(text: Any, limit: int = 500) -> str:
    value = str(text or "").strip()
    return value if len(value) <= limit else value[: limit - 1] + "…"


def _plain(text: Any) -> str:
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
# 值签名：只认单元格里真实出现的格式，不认表头属于哪个行业
# --------------------------------------------------------------------------- #
_DATE_FULL = re.compile(r"^(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})日?$")
_DATE_MONTH = re.compile(r"^(\d{4})[-/.年](\d{1,2})月?$")
_DATETIME = re.compile(r"^(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})日?[ T]+(\d{1,2}):(\d{2})(?::(\d{2}))?$")
_NUM = re.compile(r"^[+\-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$")
_PCT = re.compile(r"^([+\-]?[\d,]+(?:\.\d+)?)\s*[%％]$")
_PLAIN_NUM = re.compile(r"^[+\-]?\d+(?:\.\d+)?$")

#: 货币符号/单位 → (统一到基准单位的倍数, Excel 数字格式)。只识别显式写在值里的符号。
_CURRENCY_PREFIX = {"¥": ("¥", 1.0), "￥": ("¥", 1.0), "$": ("$", 1.0), "＄": ("$", 1.0), "€": ("€", 1.0), "£": ("£", 1.0)}
_CURRENCY_SUFFIX = (
    ("亿元", 100000000.0, "¥"),
    ("万元", 10000.0, "¥"),
    ("亿", 100000000.0, "¥"),
    ("万", 10000.0, "¥"),
    ("元", 1.0, "¥"),
    ("usd", 1.0, "$"),
    ("美元", 1.0, "$"),
    ("eur", 1.0, "€"),
    ("欧元", 1.0, "€"),
)


def _currency_format(symbol: str) -> str:
    return f"{symbol}#,##0.00;-{symbol}#,##0.00" if symbol != "¥" else "¥#,##0.00;-¥#,##0.00"


def _parse_date(text: str, *, month_only: bool = False) -> tuple[Any, str] | None:
    match = _DATETIME.match(text)
    if match:
        try:
            year, month, day, hour, minute, second = (int(part or 0) for part in match.groups())
            return datetime(year, month, day, hour, minute, second), "yyyy-mm-dd hh:mm"
        except ValueError:
            return None
    match = _DATE_FULL.match(text)
    if match:
        try:
            year, month, day = (int(part) for part in match.groups())
            return date(year, month, day), "yyyy-mm-dd"
        except ValueError:
            return None
    if month_only:
        match = _DATE_MONTH.match(text)
        if match:
            try:
                year, month = int(match.group(1)), int(match.group(2))
                return date(year, month, 1), "yyyy-mm"
            except ValueError:
                return None
    return None


def _parse_money_text(text: str) -> tuple[Any, str] | None:
    """只解析显式带货币符号或货币单位的文本，如 ¥1,200 / 1.2万元 / $99。"""
    compact = text.replace(",", "").replace("，", "").replace(" ", "").strip()
    if not compact:
        return None
    symbol = ""
    scale = 1.0
    body = compact
    for prefix, (sym, _) in _CURRENCY_PREFIX.items():
        if body.startswith(prefix):
            symbol = sym
            body = body[len(prefix):]
            break
    low = body.lower()
    for suffix, factor, sym in _CURRENCY_SUFFIX:
        if low.endswith(suffix):
            scale = factor
            symbol = symbol or sym
            body = body[: len(body) - len(suffix)]
            break
    if not symbol and scale == 1.0:
        return None
    if not _PLAIN_NUM.match(body):
        return None
    try:
        value = float(body) * scale
    except ValueError:
        return None
    if float(value).is_integer():
        value = int(value)
    else:
        value = round(value, 2)
    return value, _currency_format(symbol)


def _looks_like_text_id(text: str) -> bool:
    """前导零编号或超长纯数字串：保留文本，避免 Excel 吃零/变科学计数。"""
    compact = text.strip()
    if not re.fullmatch(r"\d+", compact):
        return False
    return looks_like_id(compact) or len(compact) >= 11


def _parse_cell(raw: Any, header: str = "") -> tuple[Any, str, str | None]:
    """返回 (值, 类型, 数字格式)。类型：empty/text/number/percent/money/date/formula。

    header 仅为兼容旧调用保留，不参与格式猜测；所有判断只看原始值本身。
    """
    del header
    if raw is None:
        return None, "empty", None
    if isinstance(raw, bool):
        return raw, "text", None
    if isinstance(raw, (date, datetime)):
        fmt = "yyyy-mm-dd hh:mm" if isinstance(raw, datetime) else "yyyy-mm-dd"
        return raw, "date", fmt
    if isinstance(raw, (int, float)):
        if isinstance(raw, float) and raw.is_integer():
            raw = int(raw)
        return raw, "number", None

    text = str(raw).strip()
    if not text or text in ("-", "—", "–", "/", "N/A", "n/a", "无"):
        return (text if text else None), ("text" if text else "empty"), None

    if text.startswith("=") and len(text) > 1:
        return text, "formula", None

    money = _parse_money_text(text)
    if money is not None:
        return money[0], "money", money[1]

    pct = _PCT.match(text)
    if pct:
        try:
            return round(float(pct.group(1).replace(",", "")) / 100, 6), "percent", "0.0%"
        except ValueError:
            return text, "text", None

    if _looks_like_text_id(text):
        return text, "text", "@"

    parsed_date = _parse_date(text)
    if parsed_date is not None:
        return parsed_date[0], "date", parsed_date[1]

    if _NUM.match(text):
        try:
            number = float(text.replace(",", ""))
            if number.is_integer():
                number = int(number)
            return number, "number", None
        except ValueError:
            return text, "text", None

    return text, "text", None


# --------------------------------------------------------------------------- #
# 列级推断：按整列的多数值签名决定该列的统一格式
# --------------------------------------------------------------------------- #
def _infer_columns(
    parsed_rows: list[list[Any]],
    parsed_kinds: list[list[str]],
    raw_rows: list[list[str]],
) -> tuple[list[str], dict[int, str | None]]:
    cols = max((len(row) for row in parsed_kinds), default=0)
    col_kinds: list[str] = []
    col_formats: dict[int, str | None] = {}
    for col in range(cols):
        kinds = [row[col] for row in parsed_kinds if col < len(row) and row[col] not in ("empty", "formula")]
        values = [row[col] for row in parsed_rows if col < len(row) and row[col] is not None]
        raw_values = [str(row[col]).strip() for row in raw_rows if col < len(row) and str(row[col]).strip()]
        if not kinds:
            # 整列都是公式
            col_kinds.append("formula" if any(col < len(r) and r[col] == "formula" for r in parsed_kinds) else "text")
            col_formats[col] = None
            continue
        total = len(kinds)
        counts = {kind: kinds.count(kind) for kind in set(kinds)}
        date_n = counts.get("date", 0)
        pct_n = counts.get("percent", 0)
        money_n = counts.get("money", 0)
        num_n = counts.get("number", 0)
        text_n = counts.get("text", 0)

        if date_n >= max(1, total * 0.5):
            col_kinds.append("date")
            fmts = [parsed_kinds[r][col] for r in range(len(parsed_kinds)) if col < len(parsed_kinds[r]) and parsed_kinds[r][col] == "date"]
            has_ym = any("yyyy-mm" == f for f in fmts)
            has_dt = any("hh:mm" in str(f) for f in fmts)
            has_full = any(f == "yyyy-mm-dd" for f in fmts)
            col_formats[col] = "yyyy-mm-dd hh:mm" if has_dt else ("yyyy-mm-dd" if has_full or not has_ym else "yyyy-mm")
            continue
        if pct_n >= max(1, total * 0.5):
            col_kinds.append("percent")
            col_formats[col] = "0.0%"
            continue
        if money_n >= max(1, total * 0.5):
            col_kinds.append("money")
            sym = "¥"
            for p, (psym, _) in _CURRENCY_PREFIX.items():
                if any(p in rv for rv in raw_values):
                    sym = psym
                    break
            else:
                for suffix, _, csym in _CURRENCY_SUFFIX:
                    if any(rv.lower().endswith(suffix) for rv in raw_values):
                        sym = csym
                        break
            col_formats[col] = _currency_format(sym)
            continue
        if num_n >= max(1, total * 0.6):
            col_kinds.append("number")
            decimals = 0
            for rv in raw_values:
                plain_num = rv.replace(",", "")
                if "." in plain_num:
                    decimals = max(decimals, len(plain_num.split(".", 1)[1]))
            col_formats[col] = ("0." + "0" * min(4, decimals)) if decimals > 0 else "General"
            continue
        if all(_looks_like_text_id(v) for v in raw_values):
            col_kinds.append("text")
            col_formats[col] = "@"
            continue
        col_kinds.append("text")
        col_formats[col] = None
    return col_kinds, col_formats


# --------------------------------------------------------------------------- #
# 版式：白底黑字、细框线、不加粗、不填底
# --------------------------------------------------------------------------- #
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


def _write_title(ws: Worksheet, title: str, subtitle: str, meta: str, ncols: int) -> int:
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(ncols, 1))
    cell = ws.cell(row=1, column=1, value=_plain(title))
    cell.font = _font(14, color=_TEXT)
    cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 24
    pieces = [str(piece).strip() for piece in (subtitle, meta) if str(piece or "").strip()]
    if pieces:
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max(ncols, 1))
        info = ws.cell(row=2, column=1, value=_clip("  ·  ".join(pieces), 120))
        info.font = _font(9.5, color=_TEXT)
        info.alignment = Alignment(horizontal="left", vertical="center")
        ws.row_dimensions[2].height = 17
        return 3
    return 2


def _write_note_row(ws: Worksheet, row: int, text: str, widths: list[float], ncols: int) -> int:
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=max(ncols, 1))
    cell = ws.cell(row=row, column=1, value=_plain(text))
    cell.font = _font(10, color=_TEXT)
    cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
    avail = sum(widths[:ncols]) * 1.05 - 2 if widths else 40
    lines = max(1, math.ceil(_disp_width(text) / max(avail, 10)))
    ws.row_dimensions[row].height = max(18.0, lines * 14.5 + 4)
    return row + 1


def _style_hints(theme: str, meta: str) -> dict[str, Any]:
    """从用户/调用方的显式提示里读取表头强化与筛选要求；默认全关。"""
    blob = f"{theme} {meta}"
    header_bold = any(key in blob for key in ("表头加粗", "表头强调", "header bold", "header_bold"))
    header_center = any(key in blob for key in ("表头居中", "header center", "header_center"))
    fill = ""
    match = re.search(r"(?:表头底色|表头填充|header[ _-]?fill)\s*[:：=]?\s*#?([0-9A-Fa-f]{6})", blob)
    if match:
        fill = match.group(1).upper()
    negative_filter = any(key in blob for key in ("不筛选", "关闭筛选", "无需筛选", "no filter", "no_filter"))
    filter_rows = (not negative_filter) and any(
        key in blob
        for key in ("自动筛选", "开启筛选", "加筛选", "筛选行", "筛选表头", "auto filter", "auto_filter", "autofilter", "filter rows")
    )
    return {
        "header_bold": header_bold,
        "header_center": header_center,
        "header_fill": fill,
        "filter_rows": filter_rows,
    }


def _apply_header_fill(cell: Any, fill: str) -> None:
    if not fill:
        return
    try:
        from openpyxl.styles import PatternFill

        cell.fill = PatternFill("solid", fgColor=f"FF{fill}")
    except Exception:
        pass


def _write_report_sheet(
    ws: Worksheet,
    title: str,
    subtitle: str,
    meta: str,
    sections: list[dict[str, Any]],
    hints: dict[str, Any],
) -> None:
    widths = [34.0] * 3
    _setup(ws, widths, landscape=False)
    ncols = 3
    row = _write_title(ws, title, subtitle, meta, ncols) + 1
    for section in sections:
        if section.get("heading"):
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
            cell = ws.cell(row=row, column=1, value=_plain(section["heading"]))
            cell.font = _font(11, color=_TEXT)
            cell.alignment = Alignment(horizontal="left", vertical="center")
            cell.border = Border(bottom=_LINE)
            ws.row_dimensions[row].height = 22
            row += 1
        for kind, value in section["items"]:
            if kind == "table":
                table = value
                header = [_plain(item) for item in table.get("header") or []]
                rows = [[_plain(cell) for cell in item] for item in table.get("rows") or []]
                if header:
                    for c_idx, name in enumerate(header, start=1):
                        cell = ws.cell(row=row, column=c_idx, value=name)
                        cell.font = _font(10, bold=bool(hints.get("header_bold")))
                        cell.border = _BORDER_ALL
                        cell.alignment = Alignment(
                            horizontal="center" if hints.get("header_center") else "left",
                            vertical="center", wrap_text=True,
                        )
                        _apply_header_fill(cell, str(hints.get("header_fill") or ""))
                    row += 1
                    for values in rows:
                        for c_idx, name in enumerate(values, start=1):
                            cell = ws.cell(row=row, column=c_idx, value=name)
                            cell.font = _font(10)
                            cell.border = _BORDER_ALL
                            cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
                        row += 1
                    continue
            if kind == "quote":
                text = f"“{_plain(value)}”"
                row = _write_note_row(ws, row, text, widths, ncols)
                ws.cell(row=row - 1, column=1).font = _font(10, color=_TEXT, italic=True)
            elif kind in ("b", "n"):
                prefix = "•  " if kind == "b" else ""
                row = _write_note_row(ws, row, prefix + _plain(value), widths, ncols)
                ws.cell(row=row - 1, column=1).alignment = Alignment(horizontal="left", vertical="top", wrap_text=True, indent=1)
            else:
                row = _write_note_row(ws, row, _plain(value), widths, ncols)
        row += 1


def _summary_of(section: dict[str, Any]) -> str:
    for kind, value in section["items"]:
        if kind in ("p", "b", "quote", "n"):
            return _clip(_plain(value), 60)
    for kind, value in section["items"]:
        if kind == "table" and value.get("header"):
            return f"{' / '.join(value['header'][:4])} · {len(value.get('rows') or [])} 行"
    return ""


# --------------------------------------------------------------------------- #
# 数据工作表
# --------------------------------------------------------------------------- #
def _data_widths(header: list[str], raw_rows: list[list[str]], col_kinds: list[str]) -> list[float]:
    widths: list[float] = []
    for col in range(len(header)):
        texts = [header[col]]
        texts.extend(row[col] if col < len(row) else "" for row in raw_rows[:80])
        longest = max((_disp_width(text) for text in texts), default=4)
        # `_disp_width` 中文按 2 格计、西文按 1 格计；列宽按内容等比例放大再留边距，
        # 中文名称与日期不会紧贴右侧列线，也不再按表头业务词猜宽度。
        width = min(48.0, max(9.0, longest * 1.12 + 4.8))
        if col_kinds[col] in ("date",):
            width = max(width, 12.0)
        widths.append(round(width, 1))
    total = sum(widths) or 1.0
    if total < 72:
        scale = min(1.35, 72 / total)
        widths = [min(40.0, round(item * scale, 1)) for item in widths]
    return widths


def _row_height(values: list[Any], widths: list[float], size: float = 10.5) -> float:
    lines = 1
    for index, value in enumerate(values):
        if not isinstance(value, str) or not value:
            continue
        avail = widths[index] - 2.6 if index < len(widths) else 10
        lines = max(lines, math.ceil(_disp_width(value) / max(avail, 4)))
    return max(20.0, lines * (size * 1.42) + 5)


def _sheet_ref(sheet_name: str) -> str:
    return "'" + sheet_name.replace("'", "''") + "'"


def _write_data_sheet(
    ws: Worksheet,
    sheet_name: str,
    title: str,
    subtitle: str,
    meta: str,
    table: dict[str, Any],
    notes: list[tuple[str, Any]],
    hints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    hints = hints or {}
    raw_header = [_plain(cell) for cell in table.get("header") or []]
    raw_rows = [[_plain(cell) for cell in row] for row in table.get("rows") or []]
    cols = max(len(raw_header), max((len(row) for row in raw_rows), default=0), 2)
    raw_header = raw_header + [""] * (cols - len(raw_header))
    raw_rows = [row + [""] * (cols - len(row)) for row in raw_rows]

    parsed_rows: list[list[Any]] = []
    parsed_kinds: list[list[str]] = []
    for values in raw_rows:
        row_values: list[Any] = []
        row_kinds: list[str] = []
        for col in range(cols):
            value, kind, fmt = _parse_cell(values[col])
            row_values.append(value)
            row_kinds.append(kind)
        parsed_rows.append(row_values)
        parsed_kinds.append(row_kinds)

    col_kinds, col_formats = _infer_columns(parsed_rows, parsed_kinds, raw_rows)

    # 列级归一：把字符串型百分比/金额/日期统一写入对应类型的值
    for r_idx, row in enumerate(parsed_rows):
        for col in range(cols):
            kind = parsed_kinds[r_idx][col]
            target = col_kinds[col]
            value = row[col]
            if target == "percent" and kind in ("number", "percent") and value is not None:
                try:
                    number = float(value)
                    if kind == "number" and abs(number) > 1:
                        number /= 100
                    row[col] = round(number, 6)
                    parsed_kinds[r_idx][col] = "percent"
                except (TypeError, ValueError):
                    pass
            elif target == "money" and kind in ("number", "money") and value is not None:
                parsed_kinds[r_idx][col] = "money"
            elif target == "date" and kind == "date":
                parsed_kinds[r_idx][col] = "date"

    display_header = raw_header
    widths = _data_widths(display_header, raw_rows, col_kinds)
    model_formula_cells: list[tuple[Any, str, str]] = []
    _setup(ws, widths, landscape=True)

    row = _write_title(ws, title, subtitle, meta, cols)
    ws.row_dimensions[row].height = 5
    row += 1
    for kind, value in notes:
        if kind == "table":
            continue
        row = _write_note_row(ws, row, ("•  " if kind == "b" else "") + _plain(value), widths, cols)
    if notes:
        ws.row_dimensions[row].height = 5
        row += 1

    header_row = row
    for col in range(1, cols + 1):
        cell = ws.cell(row=header_row, column=col, value=display_header[col - 1])
        cell.font = _font(10.5, bold=bool(hints.get("header_bold")), color=_TEXT)
        cell.border = _BORDER_ALL
        cell.alignment = Alignment(
            horizontal="center" if hints.get("header_center") else "left",
            vertical="center", wrap_text=True,
        )
        _apply_header_fill(cell, str(hints.get("header_fill") or ""))
    header_lines = 1
    for col in range(1, cols + 1):
        avail = widths[col - 1] * 1.05 - 2
        header_lines = max(header_lines, math.ceil(_disp_width(display_header[col - 1]) / max(avail, 4)))
    ws.row_dimensions[header_row].height = max(22.0, header_lines * 14 + 8)
    row += 1
    first_data_row = row

    for i, values in enumerate(parsed_rows):
        current_row = first_data_row + i
        row_for_height: list[Any] = []
        for col in range(cols):
            value = values[col]
            kind = col_kinds[col]
            fmt = col_formats.get(col)
            cell = ws.cell(row=current_row, column=col + 1, value=value)
            if isinstance(value, str) and value.startswith("="):
                model_formula_cells.append((ws, cell.coordinate, value))
            cell.font = _font(10.5, color=_TEXT)
            cell.border = _BORDER_ALL
            align = "right" if kind in ("number", "money", "percent", "date", "formula") else "left"
            cell.alignment = Alignment(horizontal=align, vertical="center", wrap_text=(kind == "text"))
            if value is not None and value != "":
                if kind in ("number", "money", "percent", "date"):
                    if kind == "number":
                        cell.number_format = fmt or "General"
                    elif kind == "money":
                        cell.number_format = fmt or _currency_format("¥")
                    elif kind == "percent":
                        cell.number_format = "0.0%"
                    elif kind == "date":
                        cell.number_format = fmt or "yyyy-mm-dd"
                elif kind == "text" and fmt == "@":
                    cell.number_format = "@"
            row_for_height.append(value if not isinstance(value, (date, datetime)) else "2026-01-01")
        ws.row_dimensions[current_row].height = _row_height(row_for_height, widths)
        row = current_row + 1

    last_data_row = row - 1
    n_rows = len(parsed_rows)
    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    if n_rows and hints.get("filter_rows"):
        ws.auto_filter.ref = f"A{header_row}:{get_column_letter(cols)}{last_data_row}"
    ws.print_title_rows = f"{header_row}:{header_row}"

    return {
        "sheet": sheet_name,
        "first_row": first_data_row,
        "last_row": last_data_row,
        "rows": n_rows,
        "headers": [name for name in display_header if name],
        "formula_cells": model_formula_cells,
    }


# --------------------------------------------------------------------------- #
# 概览页（简洁导航：仅保留通用字段，不猜主要数值列/合计值）
# --------------------------------------------------------------------------- #
def _write_overview_sheet(
    ws: Worksheet,
    title: str,
    subtitle: str,
    meta: str,
    narrative: list[dict[str, Any]],
    nav: list[dict[str, Any]],
    hints: dict[str, Any],
) -> None:
    widths = [6.0, 20.0, 34.0, 10.0, 40.0]
    ncols = len(widths)
    _setup(ws, widths, landscape=True)
    row = _write_title(ws, title, subtitle, meta, ncols)
    ws.row_dimensions[row].height = 5
    row += 1

    if nav:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
        heading = ws.cell(row=row, column=1, value="工作表索引")
        heading.font = _font(11, color=_TEXT)
        heading.alignment = Alignment(horizontal="left", vertical="center")
        heading.border = Border(bottom=_LINE)
        ws.row_dimensions[row].height = 22
        row += 1
        headers = ["序号", "工作表", "内容摘要", "记录数", "字段"]
        for col, name in enumerate(headers, start=1):
            cell = ws.cell(row=row, column=col, value=name)
            cell.font = _font(10, bold=bool(hints.get("header_bold")), color=_TEXT)
            cell.border = _BORDER_ALL
            cell.alignment = Alignment(horizontal="center" if hints.get("header_center") else "left", vertical="center")
            _apply_header_fill(cell, str(hints.get("header_fill") or ""))
        ws.row_dimensions[row].height = 22
        row += 1
        for idx, item in enumerate(nav, start=1):
            sheet_ref = _sheet_ref(item["sheet"])
            values: list[Any] = [
                idx,
                item["sheet"],
                item.get("desc") or "",
                f"=COUNTA({sheet_ref}!A{item['first_row']}:A{item['last_row']})",
                "、".join(name for name in item.get("headers", []) if name),
            ]
            for col, value in enumerate(values, start=1):
                cell = ws.cell(row=row, column=col, value=value)
                cell.font = _font(10, color=_TEXT, underline="single" if col == 2 else None)
                cell.border = _BORDER_ALL
                cell.alignment = Alignment(
                    horizontal="left",
                    vertical="center",
                    wrap_text=col in (3, 5),
                )
                if col == 2:
                    cell.hyperlink = f"#'{item['sheet']}'!A1"
                    cell.font = _font(10, color=_TEXT, underline="single")
                if col == 4:
                    cell.number_format = "0"
            ws.row_dimensions[row].height = max(21.0, _row_height([str(v) for v in values], widths, 10))
            row += 1
        row += 1
        note = ws.cell(row=row, column=1, value="说明：记录数为跨表公式；点击工作表名称可跳转。")
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
        note.font = _font(9, color=_TEXT)
        note.alignment = Alignment(horizontal="left", vertical="center")
        row += 2

    for section in narrative:
        if section.get("heading"):
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
            heading = ws.cell(row=row, column=1, value=_plain(section["heading"]))
            heading.font = _font(11, color=_TEXT)
            heading.alignment = Alignment(horizontal="left", vertical="center")
            heading.border = Border(bottom=_LINE)
            ws.row_dimensions[row].height = 22
            row += 1
        for kind, value in section["items"]:
            if kind == "table":
                table = value
                header = [_plain(cell) for cell in table.get("header") or []]
                rows = [[_plain(cell) for cell in item] for item in table.get("rows") or []]
                if header:
                    for c_idx, name in enumerate(header[:ncols], start=1):
                        cell = ws.cell(row=row, column=c_idx, value=name)
                        cell.font = _font(10, bold=bool(hints.get("header_bold")))
                        cell.border = _BORDER_ALL
                        cell.alignment = Alignment(horizontal="center" if hints.get("header_center") else "left", vertical="center", wrap_text=True)
                        _apply_header_fill(cell, str(hints.get("header_fill") or ""))
                    row += 1
                    for values in rows:
                        for c_idx, name in enumerate(values[:ncols], start=1):
                            cell = ws.cell(row=row, column=c_idx, value=name)
                            cell.font = _font(10)
                            cell.border = _BORDER_ALL
                            cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
                        row += 1
                    continue
            text = ("•  " if kind == "b" else "") + _plain(value)
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
            cell = ws.cell(row=row, column=1, value=text)
            cell.font = _font(10, color=_TEXT, italic=(kind == "quote"))
            cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True, indent=1 if kind in ("b", "n") else 0)
            avail = sum(widths) * 1.05 - 2
            lines = max(1, math.ceil(_disp_width(text) / max(avail, 20)))
            ws.row_dimensions[row].height = max(18.0, lines * 14.5 + 4)
            row += 1
        row += 1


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


_A1_TOKEN = re.compile(r"^(\$?)([A-Z]{1,3})(\$?)(\d+)$")
_CROSS_SHEET_REF = re.compile(
    r"('([^']+)'|([^\s'!(),+\-*/:]+))!(\$?[A-Z]{1,3}\$?\d+)(?::(\$?[A-Z]{1,3}\$?\d+))?"
)
_OWN_CELL_REF = re.compile(r"(?<![A-Za-z0-9_@])(\$?[A-Z]{1,3}\$?\d+)(?!\()")


def _shift_a1_token(token: str, offset: int) -> str:
    match = _A1_TOKEN.match(token)
    if not match or offset == 0:
        return token
    col_abs, col, row_abs, row_text = match.groups()
    new_row = max(1, int(row_text) + offset)
    return f"{col_abs}{col}{row_abs}{new_row}"


def _shift_formula(formula: str, own_sheet: str, offsets: dict[str, int]) -> str:
    if not isinstance(formula, str) or not formula.startswith("="):
        return formula
    placeholders: list[str] = []

    def cross_repl(match: re.Match[str]) -> str:
        sheet = match.group(2) or match.group(3)
        offset = offsets.get(sheet, 0)
        first = _shift_a1_token(match.group(4), offset)
        second = f":{_shift_a1_token(match.group(5), offset)}" if match.group(5) else ""
        quoted = match.group(1)
        placeholders.append(f"{quoted}!{first}{second}")
        return f"@@XF{len(placeholders) - 1}@@"

    out = _CROSS_SHEET_REF.sub(cross_repl, formula)
    own_offset = offsets.get(own_sheet, 0)
    if own_offset:
        out = _OWN_CELL_REF.sub(lambda m: _shift_a1_token(m.group(1), own_offset), out)
    for index, token in enumerate(placeholders):
        out = out.replace(f"@@XF{index}@@", token)
    return out


def _apply_model_formula_offsets(
    formula_cells: list[tuple[Any, str, str]], offsets: dict[str, int]
) -> None:
    for ws, coord, formula in formula_cells:
        try:
            ws[coord].value = _shift_formula(formula, ws.title, offsets)
        except Exception:
            continue


def render_workbook(
    path: str | Path,
    title: str,
    subtitle: str = "",
    body: str = "",
    theme: str = "",
    meta: str = "",
    *,
    header_bold: bool | None = None,
    header_center: bool | None = None,
    header_fill: str = "",
    filter_rows: bool | None = None,
) -> Path:
    """把 Markdown body 排成通用、可计算、极简的 xlsx。

    theme/meta 只用于读取用户明确写出的表头强调与筛选要求（表头加粗/居中/底色、
    自动筛选），不再有任何行业词表或业务派生。只含一张数据表时不再额外生成概览页。
    """
    path = Path(path)
    hints = _style_hints(theme, meta)
    if header_bold is not None:
        hints["header_bold"] = bool(header_bold)
    if header_center is not None:
        hints["header_center"] = bool(header_center)
    if header_fill:
        hints["header_fill"] = str(header_fill).lstrip("#").upper()
    if filter_rows is not None:
        hints["filter_rows"] = bool(filter_rows)

    sections = _parse_sections(body)
    if not sections:
        sections = [{"heading": "", "items": [("p", subtitle or title)]}]

    narrative = [section for section in sections if not any(k == "table" for k, _ in section["items"])]
    data_sections = [section for section in sections if any(k == "table" for k, _ in section["items"])]
    narrative = [section for section in narrative if section["heading"] or section["items"]]

    wb = Workbook()
    wb.remove(wb.active)
    used: set[str] = set()

    single_tables = [value for section in data_sections for kind, value in section["items"] if kind == "table"]
    if len(data_sections) == 1 and len(single_tables) == 1:
        section = data_sections[0]
        table = single_tables[0]
        name = _unique_sheet_name(section["heading"] or title or "数据", used)
        ws = wb.create_sheet(name)
        # 单表场景把正文说明并入当前数据表，不为了放几行备注额外建概览页。
        notes: list[tuple[str, Any]] = []
        for src in sections:
            if src.get("heading") and src is not section:
                notes.append(("b", src["heading"]))
            notes.extend(_non_table_items(src))
        sheet_meta = _write_data_sheet(ws, name, section["heading"] or title, subtitle, meta, table, notes, hints)
        _apply_model_formula_offsets(
            sheet_meta.get("formula_cells") or [], {name: sheet_meta["first_row"] - 2}
        )
        wb.calculation.fullCalcOnLoad = True
        wb.save(path)
        return path

    if not data_sections:
        ws = wb.create_sheet("报告")
        _write_report_sheet(ws, title, subtitle, meta, narrative, hints)
        wb.calculation.fullCalcOnLoad = True
        wb.save(path)
        return path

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
                    "desc": f"{len([h for h in (table.get('header') or []) if str(h).strip()])} 个字段 · {len(table.get('rows') or [])} 行",
                }
            )

    nav_meta: list[dict[str, Any]] = []
    for item in planned:
        ws = wb.create_sheet(item["name"])
        sheet_meta = _write_data_sheet(
            ws, item["name"], item["title"], subtitle, meta, item["table"], item["notes"], hints
        )
        sheet_meta["desc"] = item["desc"]
        nav_meta.append(sheet_meta)

    offsets = {meta_item["sheet"]: meta_item["first_row"] - 2 for meta_item in nav_meta}
    formula_cells: list[tuple[Any, str, str]] = []
    for meta_item in nav_meta:
        formula_cells.extend(meta_item.get("formula_cells") or [])
    _apply_model_formula_offsets(formula_cells, offsets)

    overview_name = "概览"
    if overview_name in used:
        overview_name = "索引"
    overview_name = _unique_sheet_name(overview_name, used)
    overview = wb.create_sheet(overview_name, 0)
    _write_overview_sheet(overview, title, subtitle, meta, narrative, nav_meta, hints)
    wb.active = 0
    wb.calculation.fullCalcOnLoad = True
    wb.save(path)
    return path