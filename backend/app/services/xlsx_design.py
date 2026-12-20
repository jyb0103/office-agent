"""xlsx_design.py —— 把 Markdown 内容排成一份「白底黑字、可计算」的 Excel。

设计原则（与 PPT 的视觉主题分开）：
- 只用白底与纯黑文字：单元格不填任何底色，表头与合计行只加粗、不铺灰底；
  不使用主题色、链接蓝、状态色、标题色带或工作表标签色，表格内外统一用正常黑色细线分隔。
- 内容准确优先：日期解析成真日期；百分比存 0.xxx 并用 0.0% 显示（纯数字 34 / 0.34
  都会归一成 34%）；金额无论原表写元、万元还是亿元，统一换算为「元」并用 ¥ 展示两位小数；
  表头里的单位标注同步去掉，避免单位重复或矛盾；编号保持文本不丢前导零。
- 实用公式：目标/实际成对列自动补「差异」「完成率」公式列；「单价」+「数量」生成
  「金额」列；「开始日期」+「结束日期」生成「工期(天)」列；合计/平均/记录数用公式。
- 功能：冻结表头、自动筛选、打印标题行与 A4 适配、状态下拉验证；多张表时生成「概览」
  页，带工作表跳转、`COUNTA` 记录数与跨表 `SUM` 实时汇总公式。
"""

from __future__ import annotations

import math
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.worksheet import Worksheet

from .sheet_lexicon import format_for, looks_like_id

__all__ = ["render_workbook"]

_FONT = "Microsoft YaHei"
_TEXT = "000000"
_MUTED = "000000"
_BORDER = "FF000000"
_LINK = "000000"

# 发丝线（hair）+ 纯黑：Excel 最轻的一档实线，屏幕上就是正常 1px 黑线，
# 缩放 / 导出 PDF / 手机上看都不会发粗
_LINE = Side(style="hair", color=_BORDER)
_BORDER_ALL = Border(left=_LINE, right=_LINE, top=_LINE, bottom=_LINE)
_HEADER_BORDER = _BORDER_ALL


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
# 解析：日期 / 百分比 / 金额 / 普通数值
# --------------------------------------------------------------------------- #
_DATE_FULL = re.compile(r"^(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})日?$")
_DATE_MONTH = re.compile(r"^(\d{4})[-/.年](\d{1,2})月?$")
_DATETIME = re.compile(r"^(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})日?[ T]+(\d{1,2}):(\d{2})(?::(\d{2}))?$")
_NUM = re.compile(r"^[+\-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?$")
_PCT = re.compile(r"^([+\-]?[\d,]+(?:\.\d+)?)\s*[%％]$")
_PLAIN_NUM = re.compile(r"^[+\-]?\d+(?:\.\d+)?$")

_DATE_HEADER_KEYS = ("日期", "时间", "截止", "开始", "结束", "上线", "创建", "更新", "到期", "出生", "有效期", "月份", "年月", "月度")
_PCT_HEADER_KEYS = ("率", "占比", "比例", "百分比", "完成度", "达成度")
_MONEY_HEADER_KEYS = ("金额", "单价", "总价", "费用", "成本", "收入", "支出", "预算", "工资", "薪酬", "报销", "回款", "付款", "余额", "利润", "毛利", "合计", "小计", "营收", "销售额", "报价", "报价单")
_ID_HEADER_KEYS = ("编号", "工号", "学号", "订单号", "手机", "电话", "身份证", "批次", "单号")


def _parse_date(text: str, *, month_only: bool) -> tuple[Any, str] | None:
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


def _is_money_header(header: str, fmt: str | None) -> bool:
    return bool(fmt and "¥" in fmt) or any(key in header for key in _MONEY_HEADER_KEYS)


def _parse_cell(raw: Any, header: str) -> tuple[Any, str, str | None]:
    """返回 (值, 类型, 数字格式)。类型：empty/text/number/percent/money/date。"""
    if raw is None:
        return None, "empty", None
    if isinstance(raw, bool):
        return raw, "text", None
    if isinstance(raw, (date, datetime)):
        fmt = format_for(header) or "yyyy-mm-dd"
        return raw, "date", fmt
    if isinstance(raw, (int, float)):
        if isinstance(raw, float) and raw.is_integer():
            raw = int(raw)
        fmt = format_for(header)
        if fmt in ("0.0%", "0%"):
            value = float(raw)
            # 数值型「34」与字符串「34%」同样按 34% 处理，避免套 0.0% 后变成 3400%
            if abs(value) > 1:
                value /= 100
            return round(value, 6), "percent", "0.0%"
        if _is_money_header(header, fmt):
            number = float(raw) * _header_unit_scale(header)
            number = int(number) if float(number).is_integer() else round(number, 2)
            return number, "money", _money_format(header)
        return raw, "number", fmt

    text = str(raw).strip()
    if not text or text in ("-", "—", "–", "/", "N/A", "n/a", "无"):
        return text, ("empty" if not text else "text"), None

    header_s = str(header or "")
    fmt = format_for(header_s)
    is_date_header = bool(fmt and "yyyy" in fmt) or any(key in header_s for key in _DATE_HEADER_KEYS)
    is_pct_header = fmt in ("0.0%", "0%") or any(key in header_s for key in _PCT_HEADER_KEYS)
    is_id_header = (fmt == "@") or any(key in header_s for key in _ID_HEADER_KEYS)

    # 模型在 Markdown 表格里直接写公式（如 =SUM(...)）：保留为真公式，并按表头语义套格式，
    # 否则公式会以 General 显示，执行率之类的比例被显示成 0.95。
    if text.startswith("=") and len(text) > 1:
        if is_pct_header:
            return text, "percent", "0.0%"
        if _is_money_header(header_s, fmt):
            return text, "money", _money_format(header_s)
        return text, "number", fmt

    if is_id_header or looks_like_id(text):
        return text, "text", "@"

    if is_date_header:
        month_only = fmt == "yyyy-mm" or any(key in header_s for key in ("月份", "年月", "月度"))
        parsed_date = _parse_date(text, month_only=month_only)
        if parsed_date:
            return parsed_date[0], "date", fmt if fmt and "yyyy" in fmt else parsed_date[1]
        return text, "text", None

    if is_pct_header:
        match = _PCT.match(text)
        if match:
            try:
                return round(float(match.group(1).replace(",", "")) / 100, 6), "percent", "0.0%"
            except ValueError:
                return text, "text", None
        if _PLAIN_NUM.match(text):
            number = float(text)
            # 「34」和「0.34」都按 34% 处理，避免存 34 再套 0.0% 变成 3400%
            if abs(number) > 1:
                number /= 100
            return round(number, 6), "percent", "0.0%"
        return text, "text", None

    explicit_money = text.startswith(("¥", "￥", "$", "＄")) or bool(
        re.search(r"(?:元|万元|亿元|万|亿)$", text.replace(",", "").replace("，", "").replace(" ", ""))
        and re.match(r"^[¥￥$＄]?[+\-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", text.replace(",", "").replace("，", "").replace(" ", ""))
    )
    if _is_money_header(header_s, fmt) or explicit_money:
        cleaned = text.replace(",", "").replace("，", "").replace(" ", "")
        explicit_scale: float | None = None
        if cleaned.endswith("亿元"):
            explicit_scale, cleaned = 100000000.0, cleaned[:-2]
        elif cleaned.endswith("亿"):
            explicit_scale, cleaned = 100000000.0, cleaned[:-1]
        elif cleaned.endswith("万元"):
            explicit_scale, cleaned = 10000.0, cleaned[:-2]
        elif cleaned.endswith("万"):
            explicit_scale, cleaned = 10000.0, cleaned[:-1]
        elif cleaned.endswith("元"):
            explicit_scale, cleaned = 1.0, cleaned[:-1]
        cleaned = cleaned.lstrip("¥￥$")
        if _PLAIN_NUM.match(cleaned):
            scale = explicit_scale if explicit_scale is not None else _header_unit_scale(header_s)
            number = round(float(cleaned) * scale, 2)
            if number.is_integer():
                number = int(number)
            return number, "money", _money_format(header_s)
        return text, "text", None

    match = _PCT.match(text)
    if match:
        try:
            return round(float(match.group(1).replace(",", "")) / 100, 6), "percent", "0.0%"
        except ValueError:
            return text, "text", None

    if _NUM.match(text):
        try:
            number = float(text.replace(",", ""))
            if number.is_integer():
                number = int(number)
            return number, "number", fmt
        except ValueError:
            return text, "text", None

    return text, "text", None


#: 全工作簿统一金额口径：人民币「元」，¥ 前缀、千分位、两位小数，负数符号也放在 ¥ 前。
_MONEY_FORMAT = "¥#,##0.00;-¥#,##0.00"
_UNIT_SUFFIX = re.compile(
    r"\s*[（(]\s*(?:人民币)?\s*[¥￥$]?\s*(?:亿元|万元|亿|万|元)\s*[)）]\s*$"
)


def _money_format(header: str) -> str:
    del header
    return _MONEY_FORMAT


def _header_unit_scale(header: str) -> float:
    """表头标注了金额量纲时，把它换算到「元」的倍数。"""
    text = str(header or "")
    if "亿元" in text:
        return 100000000.0
    if "万元" in text:
        return 10000.0
    if re.search(r"[（(]\s*万\s*[)）]", text):
        return 10000.0
    return 1.0


def _display_header(header: str) -> str:
    """去掉表头里的金额单位标注，单位统一由单元格的 ¥ 展示。"""
    return _UNIT_SUFFIX.sub("", str(header or "")).strip() or str(header or "").strip()


# --------------------------------------------------------------------------- #
# 派生公式列：目标/实际、单价×数量、开始/结束
# --------------------------------------------------------------------------- #
_TARGET_KEYS = ("目标", "计划", "预算", "预计")
_ACTUAL_KEYS = ("实际", "完成", "达成", "执行", "支出", "实付", "已付")
_STEM_CLEAN = re.compile(r"[（(].*?[)）]|[目标计划预算预计实际完成达成执行支出实付已付金额数值合计\s]")


def _stem(header: str) -> str:
    return _STEM_CLEAN.sub("", str(header or "")).strip("：: _-")


def _derive_columns(
    header: list[str],
    col_kinds: list[str],
    col_formats: dict[int, str | None],
    *,
    allow_summary: bool = True,
) -> list[dict[str, Any]]:
    """在原始列后追加公式列。只依赖原始列字母与当前行号。"""
    derived: list[dict[str, Any]] = []
    existing = {str(item).strip() for item in header}
    used_cols: set[int] = set()

    # 1) 目标/计划/预算/预计  vs  实际/完成/达成/执行
    targets = [
        idx for idx, name in enumerate(header)
        if any(key in name for key in _TARGET_KEYS) and "率" not in name and "完成度" not in name
    ]
    actuals = [idx for idx, name in enumerate(header) if any(key in name for key in _ACTUAL_KEYS)]
    for t_idx in targets:
        candidates = [a for a in actuals if a not in used_cols]
        if not candidates:
            continue
        t_stem = _stem(header[t_idx])
        a_idx = next((a for a in candidates if _stem(header[a]) == t_stem and t_stem), candidates[0])
        used_cols.add(a_idx)
        stem = t_stem or _stem(header[a_idx])
        diff_name = f"{stem}差异" if stem else "差异"
        rate_name = f"{stem}完成率" if stem else "完成率"
        t_letter = get_column_letter(t_idx + 1)
        a_letter = get_column_letter(a_idx + 1)
        base_fmt = col_formats.get(t_idx) or col_formats.get(a_idx)
        target_kind = col_kinds[t_idx] if t_idx < len(col_kinds) else "number"
        actual_kind = col_kinds[a_idx] if a_idx < len(col_kinds) else "number"
        numeric_pair = target_kind in ("number", "money", "percent") and actual_kind in ("number", "money", "percent")
        if numeric_pair and diff_name not in existing:
            diff_fmt = "0.0%" if (base_fmt in ("0.0%", "0%")) else (_money_format(header[t_idx]) if base_fmt and "¥" in base_fmt else base_fmt)
            derived.append(
                {
                    "header": diff_name,
                    "kind": "number",
                    "fmt": diff_fmt or "General",
                    "formula": lambda row, tl=t_letter, al=a_letter: f'=IFERROR({al}{row}-{tl}{row},"")',
                    "summable": allow_summary,
                    "average": False,
                }
            )
        if numeric_pair and rate_name not in existing:
            derived.append(
                {
                    "header": rate_name,
                    "kind": "percent",
                    "fmt": "0.0%",
                    "formula": lambda row, tl=t_letter, al=a_letter: f'=IFERROR({al}{row}/{tl}{row},"")',
                    "summable": False,
                    "average": allow_summary,
                }
            )

    # 2) 单价 × 数量 → 金额
    unit_idx = next((i for i, name in enumerate(header) if "单价" in name), None)
    qty_idx = next((i for i, name in enumerate(header) if "数量" in name and i != unit_idx), None)
    has_amount = any(any(key in name for key in ("金额", "总价", "小计")) for name in header)
    if unit_idx is not None and qty_idx is not None and not has_amount and "金额" not in existing:
        u_letter = get_column_letter(unit_idx + 1)
        q_letter = get_column_letter(qty_idx + 1)
        derived.append(
            {
                "header": "金额",
                "kind": "money",
                "fmt": _MONEY_FORMAT,
                "formula": lambda row, ul=u_letter, ql=q_letter: f'=IFERROR({ul}{row}*{ql}{row},"")',
                "summable": allow_summary,
                "average": False,
            }
        )

    # 3) 开始日期 + 结束日期 → 工期(天)
    start_idx = next((i for i, name in enumerate(header) if "开始" in name and ("日期" in name or "时间" in name)), None)
    end_idx = next((i for i, name in enumerate(header) if "结束" in name and ("日期" in name or "时间" in name)), None)
    has_duration = any(key in name for name in header for key in ("工期", "天数", "用时"))
    if start_idx is not None and end_idx is not None and not has_duration and "工期(天)" not in existing:
        s_letter = get_column_letter(start_idx + 1)
        e_letter = get_column_letter(end_idx + 1)
        derived.append(
            {
                "header": "工期(天)",
                "kind": "number",
                "fmt": "0",
                "formula": lambda row, sl=s_letter, el=e_letter: f'=IFERROR({el}{row}-{sl}{row},"")',
                "summable": False,
                "average": False,
            }
        )
    return derived


# --------------------------------------------------------------------------- #
# 版式：白底、灰线、简洁标题区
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
    """普通工作表的标题区：白底黑字、不加色带。返回下一个可用行。"""
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(ncols, 1))
    cell = ws.cell(row=1, column=1, value=_plain(title))
    cell.font = _font(15, bold=True, color=_TEXT)
    cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 26
    pieces = [str(piece).strip() for piece in (subtitle, meta) if str(piece or "").strip()]
    if pieces:
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max(ncols, 1))
        info = ws.cell(row=2, column=1, value=_clip("  ·  ".join(pieces), 120))
        info.font = _font(9.5, color=_MUTED)
        info.alignment = Alignment(horizontal="left", vertical="center")
        ws.row_dimensions[2].height = 18
        return 3
    return 2


def _write_note_row(ws: Worksheet, row: int, text: str, widths: list[float], ncols: int) -> int:
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=max(ncols, 1))
    cell = ws.cell(row=row, column=1, value=_plain(text))
    cell.font = _font(10, color=_TEXT)
    cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
    avail = sum(widths[:ncols]) * 1.05 - 2 if widths else 40
    lines = max(1, math.ceil(_disp_width(text) / max(avail, 10)))
    ws.row_dimensions[row].height = max(19.0, lines * 15 + 5)
    return row + 1


def _write_report_sheet(
    ws: Worksheet,
    title: str,
    subtitle: str,
    meta: str,
    sections: list[dict[str, Any]],
) -> None:
    widths = [34.0] * 3
    _setup(ws, widths, landscape=False)
    ncols = 3
    row = _write_title(ws, title, subtitle, meta, ncols) + 1
    for section in sections:
        if section.get("heading"):
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
            cell = ws.cell(row=row, column=1, value=_plain(section["heading"]))
            cell.font = _font(12, bold=True, color=_TEXT)
            cell.alignment = Alignment(horizontal="left", vertical="center")
            cell.border = Border(bottom=_LINE)
            ws.row_dimensions[row].height = 24
            row += 1
        for kind, value in section["items"]:
            if kind == "table":
                table = value
                header = [_plain(item) for item in table.get("header") or []]
                rows = [[_plain(cell) for cell in item] for item in table.get("rows") or []]
                if header:
                    for c_idx, name in enumerate(header, start=1):
                        cell = ws.cell(row=row, column=c_idx, value=name)
                        cell.font = _font(10, bold=True)
                        cell.border = _BORDER_ALL
                        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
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
                ws.cell(row=row - 1, column=1).font = _font(10, color=_MUTED, italic=True)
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
def _data_widths(header: list[str], raw_rows: list[list[str]], derived: list[dict[str, Any]]) -> list[float]:
    cols = len(header) + len(derived)
    widths: list[float] = []
    for col in range(cols):
        if col < len(header):
            texts = [header[col]]
            texts.extend(row[col] if col < len(row) else "" for row in raw_rows[:60])
            longest = max((_disp_width(text) for text in texts), default=4)
            width = longest * 0.82 + 4.6
            name = header[col]
            if any(key in name for key in ("日期", "截止", "开始", "结束", "上线")) or "日期" in str(format_for(name)):
                width = max(width, 12.5)
            if any(key in name for key in _PCT_HEADER_KEYS) or "%" in str(format_for(name)):
                width = max(width, 10.5)
            if any(key in name for key in _MONEY_HEADER_KEYS):
                width = max(width, 17.0)
            if any(key in name for key in ("备注", "说明", "描述")):
                width = max(width, 24.0)
            widths.append(round(min(36.0, max(9.0, width)), 1))
        else:
            item = derived[col - len(header)]
            width = 12.5 if item["header"] not in ("差异", "完成率") else 11.5
            if "差异" in item["header"] or "完成率" in item["header"]:
                width = 13.5
            if "¥" in str(item.get("fmt") or ""):
                width = max(width, 17.0)
            if item.get("header") == "金额":
                width = max(width, 17.0)
            widths.append(width)
    total = sum(widths) or 1.0
    if total < 84:
        scale = min(1.5, 84 / total)
        widths = [min(34.0, round(item * scale, 1)) for item in widths]
    return widths


_SUM_HEADERS = ("数量", "金额", "费用", "成本", "收入", "支出", "预算", "人数", "工作量", "工时", "时长", "销量", "库存", "件数", "次数", "总额", "余额", "差异")
_SUM_EXCLUDE = ("率", "占比", "百分比", "环比", "同比", "平均", "单价", "日期", "编号", "序号", "排名", "指数", "工期")


def _row_height(values: list[Any], widths: list[float], size: float = 10.5) -> float:
    lines = 1
    for index, value in enumerate(values):
        if not isinstance(value, str) or not value:
            continue
        # Excel 列宽按默认字体字符计，中文按 2 个字符 + 左右留白与缩进，
        # 这里保守扣掉 2.6 个单位，宁可多算一行也不让第二行被行高切掉
        avail = widths[index] - 2.6 if index < len(widths) else 10
        lines = max(lines, math.ceil(_disp_width(value) / max(avail, 4)))
    return max(21.0, lines * (size * 1.45) + 6)


def _sheet_ref(sheet_name: str) -> str:
    return "'" + sheet_name.replace("'", "''") + "'"


def _is_metric_table(header: list[str], raw_rows: list[list[str]]) -> bool:
    """「指标/目标/实际」这类一行一个不同口径指标的表格，数值列不能跨行相加。"""
    keys = {str(name).strip() for name in header[:2]}
    return bool(keys & {"指标", "指标名称", "度量", "统计项", "KPI"}) and len(raw_rows) >= 2


def _maybe_add_sheet_chart(
    ws: Worksheet,
    sheet_name: str,
    title: str,
    header_row: int,
    first_data_row: int,
    last_data_row: int,
    raw_header: list[str],
    col_kinds: list[str],
    total_cols: int,
) -> None:
    """给占比/分布类表自动配条形图，给趋势/走势/月度汇总自动配折线图。

    只在原始数据列上建图（派生公式列不参与），锚点放在表格右侧空白区，
    不占表格单元格，也不影响冻结窗格、筛选与打印标题行。
    """
    n_rows = last_data_row - first_data_row + 1
    if n_rows < 2 or total_cols < 2:
        return
    name = str(sheet_name or "")
    if "明细" in name or "记录" in name:
        return
    label = str(title or name)
    want_bar = any(key in name for key in ("占比", "分布", "构成", "排名"))
    want_line = (not want_bar) and (
        any(key in name for key in ("趋势", "走势")) or name == "月度汇总"
    )
    if not (want_bar or want_line):
        return
    numeric_cols = [
        col for col in range(1, len(raw_header))
        if col_kinds[col] in ("number", "money", "percent") and raw_header[col]
    ]
    if not numeric_cols:
        return
    if want_bar:
        percent_cols = [col for col in numeric_cols if col_kinds[col] == "percent"]
        series_cols = [percent_cols[0]] if percent_cols else [numeric_cols[0]]
        chart = BarChart()
        chart.type = "bar"
        chart.grouping = "clustered"
        chart.style = 10
        chart.gapWidth = 45
        chart.y_axis.numFmt = "0%" if percent_cols else "General"
        chart.y_axis.majorGridlines = None
        chart.dataLabels = DataLabelList()
        chart.dataLabels.showVal = True
        chart.dataLabels.showSerName = False
        chart.dataLabels.showCatName = False
        chart.dataLabels.showLegendKey = False
        if percent_cols:
            chart.dataLabels.numFmt = "0.0%"
    else:
        series_cols = numeric_cols[:2]
        chart = LineChart()
        chart.style = 12
        chart.smooth = False
        chart.marker = True
    chart.title = label
    chart.height = 9.2
    chart.width = 17.5
    chart.x_axis.delete = False
    chart.y_axis.delete = False
    chart.legend = None if len(series_cols) == 1 else chart.legend
    cats = Reference(ws, min_col=1, min_row=first_data_row, max_row=last_data_row)
    for col in series_cols:
        data = Reference(ws, min_col=col + 1, min_row=header_row, max_row=last_data_row)
        chart.add_data(data, titles_from_data=True)
    chart.set_categories(cats)
    ws.add_chart(chart, f"{get_column_letter(total_cols + 2)}{header_row}")


def _write_data_sheet(
    ws: Worksheet,
    sheet_name: str,
    title: str,
    subtitle: str,
    meta: str,
    table: dict[str, Any],
    notes: list[tuple[str, Any]],
) -> dict[str, Any]:
    raw_header = [_plain(cell) for cell in table.get("header") or []]
    raw_rows = [[_plain(cell) for cell in row] for row in table.get("rows") or []]
    cols = max(len(raw_header), max((len(row) for row in raw_rows), default=0), 2)
    raw_header = raw_header + [""] * (cols - len(raw_header))
    raw_rows = [row + [""] * (cols - len(row)) for row in raw_rows]

    # 第一遍：解析原始单元格
    parsed_rows: list[list[Any]] = []
    parsed_kinds: list[list[str]] = []
    col_kinds = [""] * cols
    col_formats: dict[int, str | None] = {}
    for values in raw_rows:
        row_values: list[Any] = []
        row_kinds: list[str] = []
        for col in range(cols):
            value, kind, fmt = _parse_cell(values[col], raw_header[col])
            row_values.append(value)
            row_kinds.append(kind)
            if kind != "empty" and (not col_kinds[col] or col_kinds[col] == "empty"):
                col_kinds[col] = kind
                col_formats[col] = fmt
            elif fmt and col_formats.get(col) is None:
                col_formats[col] = fmt
        parsed_rows.append(row_values)
        parsed_kinds.append(row_kinds)

    money_context = any(key in f"{title} {sheet_name}" for key in ("预算", "支出", "费用", "成本", "账单", "开销", "记账", "收支"))
    money_exclude = ("日期", "月份", "年份", "率", "占比", "比例", "编号", "序号", "数量", "人数", "天数", "次数", "件数", "评分", "分数", "名次")
    if money_context:
        for col in range(cols):
            header_name = raw_header[col] if col < len(raw_header) else ""
            if col_kinds[col] == "number" and not any(key in str(header_name) for key in money_exclude):
                col_kinds[col] = "money"
                col_formats[col] = _MONEY_FORMAT

    display_header = [_display_header(name) for name in raw_header]
    metric_table = _is_metric_table(raw_header, raw_rows)
    derived = _derive_columns(raw_header, col_kinds, col_formats, allow_summary=not metric_table)
    all_header = display_header + [item["header"] for item in derived]
    total_cols = len(all_header)
    widths = _data_widths(display_header, raw_rows, derived)
    model_formula_cells: list[tuple[Any, str, str]] = []
    _setup(ws, widths, landscape=True)
    # 工作表标签保持默认颜色，不按主题上色

    row = _write_title(ws, title, subtitle, meta, total_cols)
    ws.row_dimensions[row].height = 6
    row += 1
    for kind, value in notes:
        if kind == "table":
            continue
        row = _write_note_row(ws, row, ("•  " if kind == "b" else "") + _plain(value), widths, total_cols)
    if notes:
        ws.row_dimensions[row].height = 6
        row += 1

    header_row = row
    for col in range(1, total_cols + 1):
        cell = ws.cell(row=header_row, column=col, value=all_header[col - 1])
        cell.font = _font(10.5, bold=True, color=_TEXT)
        cell.border = _HEADER_BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    header_lines = 1
    for col in range(1, total_cols + 1):
        avail = widths[col - 1] * 1.05 - 2
        header_lines = max(header_lines, math.ceil(_disp_width(all_header[col - 1]) / max(avail, 4)))
    ws.row_dimensions[header_row].height = max(24.0, header_lines * 14 + 10)
    row += 1
    first_data_row = row

    # 每列对齐：数字/金额/百分比、派生公式列默认居中；文本列靠左；日期/短枚举居中
    col_align: dict[int, str] = {}
    for col in range(cols):
        name = raw_header[col]
        kind = col_kinds[col]
        if kind in ("number", "money", "percent", "date") or (
            any(key in name for key in ("状态", "负责人", "级别", "周期", "阶段")) and len(name) <= 6
        ):
            col_align[col] = "center"
        else:
            col_align[col] = "left"
    for offset in range(len(derived)):
        col_align[cols + offset] = "center"

    for i, values in enumerate(parsed_rows):
        current_row = first_data_row + i
        row_for_height: list[Any] = []
        for col in range(cols):
            value = values[col]
            kind = parsed_kinds[i][col]
            fmt = col_formats.get(col)
            cell = ws.cell(row=current_row, column=col + 1, value=value)
            if isinstance(value, str) and value.startswith("="):
                model_formula_cells.append((ws, cell.coordinate, value))
            cell.font = _font(10.5, color=_TEXT)
            cell.border = _BORDER_ALL
            align = col_align.get(col, "left")
            avail = widths[col] * 1.05 - 2 if col < len(widths) else 10
            cell.alignment = Alignment(
                horizontal=align,
                vertical="center",
                # 文本一律允许换行：宁可折两行，也不让长项目名 / 长指标名被边框切掉
                wrap_text=(kind == "text"),
                indent=1 if align == "left" else 0,
            )
            if kind in ("number", "money", "percent") and value is not None:
                cell.number_format = fmt or ("0.0%" if kind == "percent" else "General")
                # 「执行率 / 占比」这类指标行某列是通用「数值」或「金额」表头时，也按百分比展示
                row_label = str(values[0]) if values else ""
                if (
                    col > 0
                    and kind in ("number", "money")
                    and any(key in row_label for key in ("率", "占比", "比例"))
                    and not any(key in str(raw_header[col]) for key in ("天", "日", "人", "次"))
                ):
                    cell.number_format = "0.0%"
            elif kind == "date" and value is not None:
                cell.number_format = fmt or "yyyy-mm-dd"
            elif kind == "text" and fmt == "@":
                cell.number_format = "@"
            row_for_height.append(value if not isinstance(value, (date, datetime)) else "2026-01-01")
        for d_idx, item in enumerate(derived):
            col_num = cols + d_idx + 1
            cell = ws.cell(row=current_row, column=col_num, value=item["formula"](current_row))
            cell.font = _font(10.5, color=_TEXT)
            cell.border = _BORDER_ALL
            cell.alignment = Alignment(horizontal="center", vertical="center")
            cell.number_format = item["fmt"]
            row_for_height.append("123,456.78")
        ws.row_dimensions[current_row].height = _row_height(row_for_height, widths)
        row = current_row + 1

    last_data_row = row - 1
    n_rows = len(parsed_rows)

    # 汇总列
    sum_cols: list[int] = []
    avg_cols: list[int] = []
    for col in range(cols):
        name = raw_header[col]
        kind = col_kinds[col]
        if metric_table or kind not in ("number", "money", "percent"):
            continue
        if (
            kind in ("number", "money")
            and any(key in name for key in _SUM_HEADERS)
            and not any(key in name for key in _SUM_EXCLUDE)
        ):
            sum_cols.append(col)
        if kind == "percent" or any(key in name for key in ("平均", "单价", "得分", "分数", "满意度", "时长", "率", "占比", "比例")):
            avg_cols.append(col)
    for d_idx, item in enumerate(derived):
        if item["summable"]:
            sum_cols.append(cols + d_idx)
        if item["average"]:
            avg_cols.append(cols + d_idx)

    def style_summary_row(summary_row: int, label: str) -> None:
        for col in range(1, total_cols + 1):
            cell = ws.cell(row=summary_row, column=col)
            cell.border = _BORDER_ALL
            cell.font = _font(10.5, bold=True, color=_TEXT)
            cell.alignment = Alignment(horizontal="center" if col > 1 else "left", vertical="center", indent=1)
        ws.cell(row=summary_row, column=1, value=label)
        ws.cell(row=summary_row, column=1).alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws.row_dimensions[summary_row].height = 23

    if sum_cols and n_rows >= 2:
        sum_row = row
        style_summary_row(sum_row, "合计")
        for col in sum_cols:
            letter = get_column_letter(col + 1)
            cell = ws.cell(row=sum_row, column=col + 1, value=f"=SUM({letter}{first_data_row}:{letter}{last_data_row})")
            fmt = derived[col - cols]["fmt"] if col >= cols else col_formats.get(col)
            if fmt:
                cell.number_format = fmt
        row = sum_row + 1

    if avg_cols and n_rows >= 2:
        avg_row = row
        style_summary_row(avg_row, "平均")
        for col in avg_cols:
            letter = get_column_letter(col + 1)
            cell = ws.cell(
                row=avg_row,
                column=col + 1,
                value=f'=IFERROR(AVERAGE({letter}{first_data_row}:{letter}{last_data_row}),"")',
            )
            fmt = derived[col - cols]["fmt"] if col >= cols else col_formats.get(col)
            if fmt:
                cell.number_format = fmt
            elif col_kinds[col] == "percent":
                cell.number_format = "0.0%"
        row = avg_row + 1

    if n_rows >= 2:
        count_row = row
        style_summary_row(count_row, "记录数")
        first_letter = get_column_letter(1)
        ws.cell(
            row=count_row, column=2,
            value=f"=COUNTA({first_letter}{first_data_row}:{first_letter}{last_data_row})",
        ).number_format = "0"
        ws.cell(row=count_row, column=2).alignment = Alignment(horizontal="center", vertical="center")
        row = count_row + 1

    # 下拉验证：状态 / 优先级 / 风险 / 结论
    for col in range(cols):
        name = raw_header[col]
        options: list[str] = []
        if "状态" in name:
            options = ["已完成", "进行中", "待办", "阻塞", "未开始", "已取消"]
        elif "优先级" in name:
            options = ["高", "中", "低", "紧急"]
        elif "风险" in name and ("等级" in name or "级别" in name or name.strip() == "风险"):
            options = ["高", "中", "低", "无"]
        elif "结论" in name:
            options = ["通过", "不通过", "待定"]
        if not options or n_rows == 0:
            continue
        seen = set(options)
        for values in parsed_rows:
            value = str(values[col] or "").strip()
            if 0 < len(value) <= 10 and value not in seen:
                options.append(value)
                seen.add(value)
        formula = '"' + ",".join(options[:20]) + '"'
        if len(formula) > 255:
            continue
        dv = DataValidation(type="list", formula1=formula, allow_blank=True)
        dv.showDropDown = False
        dv.errorTitle = "输入无效"
        dv.error = "请从下拉列表中选择"
        ws.add_data_validation(dv)
        letter = get_column_letter(col + 1)
        dv.add(f"{letter}{first_data_row}:{letter}{last_data_row}")

    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    if n_rows:
        ws.auto_filter.ref = f"A{header_row}:{get_column_letter(total_cols)}{last_data_row}"
    ws.print_title_rows = f"{header_row}:{header_row}"
    _maybe_add_sheet_chart(
        ws, sheet_name, title, header_row, first_data_row, last_data_row,
        raw_header, col_kinds, total_cols,
    )

    sum_col = None
    if sum_cols:
        money_keys = ("金额", "总额", "收入", "销售额", "营收", "费用", "成本")
        def _sum_priority(index: int) -> tuple[int, int]:
            name = all_header[index]
            if any(key in name for key in money_keys):
                return (0, index)
            if any(key in name for key in ("预算", "实际", "支出")):
                return (1, index)
            return (2, index)

        col_index = sorted(sum_cols, key=_sum_priority)[0]
        sum_col = {
            "letter": get_column_letter(col_index + 1),
            "label": all_header[col_index],
            "fmt": derived[col_index - cols]["fmt"] if col_index >= cols else col_formats.get(col_index),
        }
    return {
        "sheet": sheet_name,
        "first_row": first_data_row,
        "last_row": last_data_row,
        "rows": n_rows,
        "sum_col": sum_col,
        "headers": display_header,
        "formula_cells": model_formula_cells,
    }


# --------------------------------------------------------------------------- #
# 概览页（简洁导航 + 跨表实时公式）
# --------------------------------------------------------------------------- #
def _write_overview_sheet(
    ws: Worksheet,
    title: str,
    subtitle: str,
    meta: str,
    narrative: list[dict[str, Any]],
    nav: list[dict[str, Any]],
) -> None:
    widths = [5.0, 18.0, 32.0, 9.0, 14.0, 18.5, 34.0]
    ncols = len(widths)
    _setup(ws, widths, landscape=True)
    row = _write_title(ws, title, subtitle, meta, ncols)
    ws.row_dimensions[row].height = 6
    row += 1

    if nav:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
        heading = ws.cell(row=row, column=1, value="工作簿导航")
        heading.font = _font(11.5, bold=True, color=_TEXT)
        heading.alignment = Alignment(horizontal="left", vertical="center")
        heading.border = Border(bottom=_LINE)
        ws.row_dimensions[row].height = 22
        row += 1
        headers = ["序号", "工作表", "内容摘要", "记录数", "主要数值列", "合计值", "字段"]
        for col, name in enumerate(headers, start=1):
            cell = ws.cell(row=row, column=col, value=name)
            cell.font = _font(10, bold=True, color=_TEXT)
            cell.border = _HEADER_BORDER
            cell.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[row].height = 22
        row += 1
        for idx, item in enumerate(nav, start=1):
            sheet_ref = _sheet_ref(item["sheet"])
            values: list[Any] = [
                idx,
                item["sheet"],
                item.get("desc") or "",
                f"=COUNTA({sheet_ref}!A{item['first_row']}:A{item['last_row']})",
                item["sum_col"]["label"] if item.get("sum_col") else "—",
                f"=IFERROR(SUM({sheet_ref}!{item['sum_col']['letter']}{item['first_row']}:{item['sum_col']['letter']}{item['last_row']}),\"\")"
                if item.get("sum_col") else "—",
                "、".join(name for name in item.get("headers", []) if name),
            ]
            for col, value in enumerate(values, start=1):
                cell = ws.cell(row=row, column=col, value=value)
                cell.font = _font(10, bold=(col == 2), color=_LINK if col == 2 else _TEXT)
                cell.border = _BORDER_ALL
                cell.alignment = Alignment(
                    horizontal="center" if col in (1, 2, 4, 5, 6) else "left",
                    vertical="center",
                    wrap_text=col in (3, 7),
                    indent=1 if col in (3, 7) else 0,
                )
                if col == 2:
                    cell.hyperlink = f"#'{item['sheet']}'!A1"
                    cell.font = _font(10, bold=True, color=_LINK, underline="single")
                if col == 4:
                    cell.number_format = "0"
                if col == 6 and item.get("sum_col") and item["sum_col"].get("fmt"):
                    cell.number_format = item["sum_col"]["fmt"]
            ws.row_dimensions[row].height = max(22.0, _row_height([str(v) for v in values], widths, 10))
            row += 1
        ws.row_dimensions[row].height = 6
        row += 1
        note = ws.cell(row=row, column=1, value="说明：记录数与合计值为跨表公式，修改各工作表数据后会自动更新；点击工作表名称可跳转。")
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
        note.font = _font(9, color=_MUTED)
        note.alignment = Alignment(horizontal="left", vertical="center")
        row += 2

    for section in narrative:
        if section.get("heading"):
            ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=ncols)
            heading = ws.cell(row=row, column=1, value=_plain(section["heading"]))
            heading.font = _font(11.5, bold=True, color=_TEXT)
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
                        cell.font = _font(10, bold=True)
                        cell.border = _BORDER_ALL
                        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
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
            cell.font = _font(10, color=_MUTED if kind == "quote" else _TEXT, italic=(kind == "quote"))
            cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True, indent=1 if kind in ("b", "n") else 0)
            avail = sum(widths) * 1.05 - 2
            lines = max(1, math.ceil(_disp_width(text) / max(avail, 20)))
            ws.row_dimensions[row].height = max(19.0, lines * 15 + 5)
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
    """把模型按「表头第 1 行、数据从第 2 行」写下的公式，平移到真实行号。

    引擎写标题/说明会占若干行，模型给的 `=B2-B3`、`=SUM('月度预算'!B2:M5)`
    若不平移，轻则错行引用，重则只统计到第一行数据。
    """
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
) -> Path:
    """把 Markdown body 排成一份常规简洁、可计算的 xlsx。`theme` 仅为兼容旧调用保留，不再参与 Excel 配色。"""
    del theme
    path = Path(path)
    sections = _parse_sections(body)
    if not sections:
        sections = [{"heading": "", "items": [("p", subtitle or title)]}]

    narrative = [section for section in sections if not any(k == "table" for k, _ in section["items"])]
    data_sections = [section for section in sections if any(k == "table" for k, _ in section["items"])]
    narrative = [section for section in narrative if section["heading"] or section["items"]]

    wb = Workbook()
    wb.remove(wb.active)
    used: set[str] = set()

    # 只含一张表、没有叙述：直接给一张干净的数据表，不加「概览」壳
    if len(data_sections) == 1 and len(narrative) == 0 and len(_non_table_items(data_sections[0])) == 0:
        section = data_sections[0]
        table = next(value for kind, value in section["items"] if kind == "table")
        name = _unique_sheet_name(section["heading"] or title or "数据", used)
        ws = wb.create_sheet(name)
        sheet_meta = _write_data_sheet(ws, name, section["heading"] or title, subtitle, meta, table, [])
        _apply_model_formula_offsets(
            sheet_meta.get("formula_cells") or [], {name: sheet_meta["first_row"] - 2}
        )
        wb.calculation.fullCalcOnLoad = True
        wb.save(path)
        return path

    if not data_sections:
        ws = wb.create_sheet("报告")
        _write_report_sheet(ws, title, subtitle, meta, narrative)
        wb.calculation.fullCalcOnLoad = True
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

    nav_meta: list[dict[str, Any]] = []
    for item in planned:
        ws = wb.create_sheet(item["name"])
        sheet_meta = _write_data_sheet(
            ws, item["name"], item["title"], subtitle, meta, item["table"], item["notes"]
        )
        sheet_meta["desc"] = item["desc"]
        nav_meta.append(sheet_meta)

    # 模型写的公式按 markdown 行号（表头 1、数据 2 起）平移到自己表和跨表真实行号
    offsets = {meta_item["sheet"]: meta_item["first_row"] - 2 for meta_item in nav_meta}
    formula_cells: list[tuple[Any, str, str]] = []
    for meta_item in nav_meta:
        formula_cells.extend(meta_item.get("formula_cells") or [])
    _apply_model_formula_offsets(formula_cells, offsets)

    # 模型自己已经给出「概览」表时，自动导航页改用「目录」，避免出现「概览」+「概览1」
    overview_name = "概览"
    if overview_name in used:
        overview_name = "目录"
    overview_name = _unique_sheet_name(overview_name, used)
    overview = wb.create_sheet(overview_name, 0)
    _write_overview_sheet(overview, title, subtitle, meta, narrative, nav_meta)
    wb.active = 0
    wb.calculation.fullCalcOnLoad = True
    wb.save(path)
    return path