"""xlsx_utils.py —— Agent 操作 .xlsx / .csv 的通用函数库。

设计要点（对应 docs/xlsx-knowledge-base-2026-10-25.md）：
- 打开既有表一律 `data_only=False`（拿公式原文），统计值另用 `data_only=True` 读一次；
- 表头/列宽/冻结/筛选/千分位这些「格式活」全部走这里，脚本不现场拼 Style 对象；
- 读写的中间结构统一是「list[dict]」，方便清洗、汇总、再去写回；
- 任何覆盖式修改都必须先 `backup`，产物另存新文件。

不引入 pandas：项目依赖里没有，装它只为几行汇总不划算；分组汇总用 dict 足够。
"""

from __future__ import annotations

import csv
import shutil
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

__all__ = [
    "HEADER_FILL",
    "add_autofilter",
    "add_total_row",
    "append_records",
    "autofit_columns",
    "backup",
    "freeze_header",
    "group_sum",
    "load_workbook_safe",
    "read_csv_records",
    "read_report",
    "records_to_rows",
    "sheet_records",
    "style_header",
    "write_csv",
    "write_table",
]

HEADER_FILL = "EEF1F6"
_THIN = Side(style="thin", color="B9C0CC")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


# --------------------------------------------------------------------------- #
# 打开与体检
# --------------------------------------------------------------------------- #


def load_workbook_safe(path: str | Path, data_only: bool = False):
    """统一入口：路径不存在 / 不是 xlsx 时给一句能转述给用户的错误。"""
    target = Path(path)
    if not target.is_file():
        raise FileNotFoundError(f"找不到表格文件：{target}")
    try:
        return load_workbook(str(target), data_only=data_only)
    except Exception as exc:
        raise ValueError(f"打不开这个表格（可能不是 .xlsx 或已损坏）：{exc}") from exc


def read_report(path: str | Path, max_rows: int = 200_000) -> dict[str, Any]:
    """先报告再动手：每个 sheet 的行列数、表头、空值、公式、合并单元格。

    和 docx_utils.read_report 一样兜住两种写法：传路径，或直接传已打开的 workbook。
    """
    if hasattr(path, "worksheets"):  # openpyxl.Workbook
        workbook = path
        label = "<已打开的 workbook>"
    else:
        workbook = load_workbook_safe(path)
        label = Path(path).name
    sheets: list[dict[str, Any]] = []
    for worksheet in workbook.worksheets:
        rows = min(worksheet.max_row, max_rows)
        cols = worksheet.max_column
        headers = [
            str(worksheet.cell(row=1, column=index).value or "")
            for index in range(1, min(cols, 40) + 1)
        ]
        blanks = 0
        formulas = 0
        scanned = 0
        for row in worksheet.iter_rows(min_row=2, max_row=rows, max_col=cols):
            for cell in row:
                scanned += 1
                if cell.value in (None, ""):
                    blanks += 1
                elif isinstance(cell.value, str) and cell.value.startswith("="):
                    formulas += 1
        sheets.append(
            {
                "name": worksheet.title,
                "rows": max(worksheet.max_row - 1, 0),
                "cols": cols,
                "headers": headers,
                "blank_ratio": round(blanks / scanned, 3) if scanned else 0.0,
                "formulas": formulas,
                "merged": [str(item) for item in worksheet.merged_cells.ranges][:20],
            }
        )
    return {"file": label, "sheets": sheets, "active": workbook.active.title}


# --------------------------------------------------------------------------- #
# 读成记录
# --------------------------------------------------------------------------- #


def sheet_records(
    worksheet: Worksheet | str | Path,
    sheet: str | None = None,
    header_row: int = 1,
    fill_blank_header: bool = True,
) -> list[dict[str, Any]]:
    """把一张表读成 list[dict]；空表头补成「列N」，重复表头加后缀避免互相覆盖。"""
    if isinstance(worksheet, (str, Path)):
        workbook = load_workbook_safe(worksheet, data_only=True)
        target = workbook[sheet] if sheet else workbook.active
    else:
        target = worksheet

    headers: list[str] = []
    for index in range(1, target.max_column + 1):
        raw = target.cell(row=header_row, column=index).value
        name = str(raw).strip() if raw not in (None, "") else ""
        if not name:
            name = f"列{index}" if fill_blank_header else ""
        if name in headers:
            suffix = 2
            while f"{name}_{suffix}" in headers:
                suffix += 1
            name = f"{name}_{suffix}"
        headers.append(name)

    records: list[dict[str, Any]] = []
    for row in target.iter_rows(min_row=header_row + 1, max_col=len(headers)):
        values = [cell.value for cell in row]
        if all(value in (None, "") for value in values):
            continue  # 整行空白直接跳过，汇总时不该被算成一条
        records.append(dict(zip(headers, values, strict=False)))
    return records


def read_csv_records(path: str | Path, encoding: str | None = None) -> list[dict[str, Any]]:
    """读 CSV：默认先试 utf-8-sig，再退 gbk（Windows 上导出的表常是 GBK）。"""
    target = Path(path)
    candidates = [encoding] if encoding else ["utf-8-sig", "gb18030"]
    last_error: Exception | None = None
    for codec in candidates:
        try:
            with target.open("r", encoding=codec, newline="") as handle:
                return list(csv.DictReader(handle))
        except UnicodeDecodeError as exc:
            last_error = exc
    raise ValueError(f"CSV 编码识别失败：{last_error}")


# --------------------------------------------------------------------------- #
# 写
# --------------------------------------------------------------------------- #


def records_to_rows(records: Sequence[dict[str, Any]], headers: Sequence[str] | None = None):
    """list[dict] → (表头, 数据行)；表头缺省取并集，保持首次出现顺序。"""
    if headers is None:
        seen: list[str] = []
        for record in records:
            for key in record:
                if key not in seen:
                    seen.append(key)
        headers = seen
    rows = [[record.get(header) for header in headers] for record in records]
    return list(headers), rows


def write_table(
    path: str | Path,
    rows: Sequence[Sequence[Any]],
    headers: Sequence[Any] | None = None,
    sheet: str = "Sheet1",
    number_formats: dict[str, str] | None = None,
    widths: dict[str, float] | None = None,
) -> dict[str, Any]:
    """新建一个工作簿写一张表（表头加粗、冻结首行、可选列格式）。"""
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = sheet
    start = 1
    if headers:
        for index, value in enumerate(headers, start=1):
            worksheet.cell(row=1, column=index, value=value)
        style_header(worksheet)
        start = 2
    for offset, row in enumerate(rows):
        for index, value in enumerate(row, start=1):
            worksheet.cell(row=start + offset, column=index, value=value)
    if headers:
        freeze_header(worksheet)
        add_autofilter(worksheet, len(headers), start + len(rows) - 1)
        autofit_columns(worksheet)
    if number_formats:
        for column, fmt in number_formats.items():
            apply_number_format(worksheet, column, fmt)
    if widths:
        for column, width in widths.items():
            worksheet.column_dimensions[column].width = width
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(str(out))
    cols = len(headers) if headers else (len(rows[0]) if rows else 0)
    return {"out": str(out), "rows": len(rows), "cols": cols}


def append_records(
    path: str | Path,
    records: Sequence[dict[str, Any]],
    sheet: str | None = None,
) -> dict[str, Any]:
    """向既有表追加记录（按表头名对齐，缺列留空；不认识的列直接忽略并报告）。"""
    workbook = load_workbook_safe(path)
    worksheet = workbook[sheet] if sheet else workbook.active
    headers = [
        str(worksheet.cell(row=1, column=index).value or "").strip()
        for index in range(1, worksheet.max_column + 1)
    ]
    appended = 0
    ignored: set[str] = set()
    for record in records:
        values: list[Any] = []
        for header in headers:
            values.append(record.get(header))
        for key in record:
            if key not in headers:
                ignored.add(str(key))
        worksheet.append(values)
        appended += 1
    workbook.save(str(path))
    return {"appended": appended, "ignored_columns": sorted(ignored)}


def write_csv(
    path: str | Path, records: Sequence[dict[str, Any]], encoding: str = "utf-8-sig"
) -> str:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    headers, rows = records_to_rows(records)
    with out.open("w", encoding=encoding, newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        writer.writerows(rows)
    return str(out)


# --------------------------------------------------------------------------- #
# 格式化
# --------------------------------------------------------------------------- #


def style_header(worksheet: Worksheet, row: int = 1, fill: str = HEADER_FILL) -> None:
    for cell in worksheet[row]:
        if cell.value in (None, ""):
            continue
        cell.font = Font(bold=True, color="1F2937")
        cell.fill = PatternFill("solid", fgColor=fill)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = _BORDER


def autofit_columns(worksheet: Worksheet, min_width: float = 8, max_width: float = 40) -> None:
    """按内容估宽：中文算 2 个字符宽，避免「序号」列被撑成 20 格。"""
    widths: dict[int, float] = {}
    for row in worksheet.iter_rows():
        for cell in row:
            if cell.value is None:
                continue
            if hasattr(cell, "column"):
                column = cell.column
            else:  # pragma: no cover - 合并单元格代理
                continue
            text = str(cell.value)
            width = sum(2 if ord(char) > 127 else 1 for char in text) + 2
            widths[column] = max(widths.get(column, 0), width)
    for column, width in widths.items():
        worksheet.column_dimensions[get_column_letter(column)].width = max(
            min_width, min(float(width), max_width)
        )


def freeze_header(worksheet: Worksheet, row: int = 2) -> None:
    worksheet.freeze_panes = f"A{row}"


def add_autofilter(worksheet: Worksheet, columns: int, last_row: int) -> None:
    if columns <= 0 or last_row < 1:
        return
    worksheet.auto_filter.ref = f"A1:{get_column_letter(columns)}{last_row}"


def apply_number_format(worksheet: Worksheet, column: str, fmt: str, min_row: int = 2) -> None:
    """整列设数字格式：金额 '¥#,##0.00'、百分比 '0.0%'、日期 'yyyy-mm-dd'。"""
    for row in worksheet.iter_rows(min_row=min_row):
        for cell in row:
            if cell.column_letter == column.upper():
                cell.number_format = fmt


def add_total_row(
    worksheet: Worksheet,
    columns: Sequence[str],
    label: str = "合计",
    label_column: str = "A",
    first_row: int = 2,
) -> int:
    """在最后一行加合计（SUM 公式，保留可复算性）。返回写入的行号。"""
    last_row = worksheet.max_row
    target = last_row + 1
    worksheet[f"{label_column}{target}"] = label
    for column in columns:
        worksheet[f"{column}{target}"] = f"=SUM({column}{first_row}:{column}{last_row})"
    for cell in worksheet[target]:
        cell.font = Font(bold=True)
    return target


def group_sum(
    records: Sequence[dict[str, Any]],
    group_by: str | Sequence[str],
    value_field: str,
) -> list[dict[str, Any]]:
    """按一列或多列分组求和，返回按合计倒序的记录（含「笔数」）。"""
    keys = [group_by] if isinstance(group_by, str) else list(group_by)
    buckets: dict[tuple[Any, ...], dict[str, Any]] = {}
    for record in records:
        key = tuple(record.get(item) for item in keys)
        bucket = buckets.setdefault(
            key, {**{item: record.get(item) for item in keys}, "笔数": 0, value_field: 0.0}
        )
        raw = record.get(value_field)
        number = float(raw) if isinstance(raw, (int, float)) else 0.0
        bucket[value_field] += number
        bucket["笔数"] += 1
    return sorted(buckets.values(), key=lambda item: item[value_field], reverse=True)


def backup(src: str | Path, out_dir: str | Path) -> str:
    source = Path(src)
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{source.stem}.bak{source.suffix}"
    shutil.copy2(source, target)
    return str(target)


def iter_sheets(path: str | Path) -> Iterable[str]:
    return load_workbook_safe(path).sheetnames
