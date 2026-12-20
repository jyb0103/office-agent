"""R73 回归：预算表「800元」要转成真数值金额；已有概览表时导航页不能叫「概览1」。"""

from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook

from backend.app.services import xlsx_design


def test_explicit_yuan_suffix_is_parsed_as_money_even_when_header_is_category() -> None:
    value, kind, fmt = xlsx_design._parse_cell("800元", "课程")
    assert value == 800
    assert kind == "money"
    assert "¥" in fmt and "0.00" in fmt
    value, kind, fmt = xlsx_design._parse_cell("1.2万元", "其他")
    assert value == 12000
    assert kind == "money"


def test_budget_sheet_plain_numbers_get_money_format(tmp_path: Path) -> None:
    body = """## 月度预算
| 月份 | 课程 | 书籍 |
| --- | --- | --- |
| 1月 | 3600 | 300 |
| 2月 | 300 | 260 |
"""
    out = tmp_path / "预算2.xlsx"
    xlsx_design.render_workbook(out, "年度预算", body=body)
    ws = load_workbook(out, data_only=False).active
    header_row = next(row[0].row for row in ws.iter_rows() if str(row[0].value) == "月份")
    cell = ws.cell(row=header_row + 1, column=2)
    assert cell.value == 3600
    assert "¥" in cell.number_format and "0.00" in cell.number_format


def test_budget_workbook_sheets_numeric_and_no_duplicate_overview(tmp_path: Path) -> None:
    body = """## 概览
| 指标 | 金额 |
| --- | --- |
| 全年预算合计 | =SUM(月度预算!B2:E3) |
| 实际支出合计 | =SUM(实际支出!B2:E3) |
| 结余 | =B2-B3 |
| 执行率 | =B3/B2 |

## 月度预算
| 月份 | 课程 | 书籍 | 设备 | 考试报名 |
| --- | --- | --- | --- | --- |
| 1月 | 800元 | 300元 | 0元 | 500元 |
| 2月 | 600元 | 200元 | 2000元 | 0元 |

## 实际支出
| 月份 | 课程 | 书籍 | 设备 | 考试报名 |
| --- | --- | --- | --- | --- |
| 1月 | 760元 | 280元 | 0元 | 480元 |
| 2月 | 600元 | 180元 | 1980元 | 0元 |
"""
    out = tmp_path / "预算.xlsx"
    xlsx_design.render_workbook(out, "2026 年度个人学习预算表", body=body)
    wb = load_workbook(out, data_only=False)
    assert wb.sheetnames == ["目录", "概览", "月度预算", "实际支出"]
    budget = wb["月度预算"]
    header_row = next(row[0].row for row in budget.iter_rows() if str(row[0].value) == "月份")
    first_value = budget.cell(row=header_row + 1, column=2)
    assert first_value.value == 800
    assert isinstance(first_value.value, int)
    assert "¥" in first_value.number_format and "0.00" in first_value.number_format
    overview = wb["概览"]
    summary_formula_cell = next(
        cell for row in overview.iter_rows() for cell in row
        if isinstance(cell.value, str) and cell.value.startswith("=SUM(") and "月度预算" in cell.value
    )
    assert summary_formula_cell is not None
    # 跨表引用要平移到数据真实行：月度预算首行数据是 header_row+1，最后一行 +2
    assert f"B{header_row + 1}:E{header_row + 2}" in summary_formula_cell.value
    # 同表引用也要平移：结余/执行率不能引用标题区的 B2/B3
    ov_header = next(row[0].row for row in overview.iter_rows() if str(row[0].value) == "指标")
    balance_row = next(row for row in overview.iter_rows() if str(row[0].value).strip() == "结余")
    rate_row = next(row for row in overview.iter_rows() if str(row[0].value).strip() == "执行率")
    assert balance_row[1].value == f"=B{ov_header + 1}-B{ov_header + 2}"
    assert rate_row[1].value == f"=B{ov_header + 2}/B{ov_header + 1}"
    assert str(rate_row[1].value).startswith("=")
    assert rate_row[1].number_format == "0.0%"
    assert "¥" in balance_row[1].number_format