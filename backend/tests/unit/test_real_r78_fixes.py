"""R78 real 验收修复回归：DOCX 表格行禁止跨页拆断；Excel 只做值签名格式化，不自动加图表或派生列。"""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from openpyxl import load_workbook

from app.services import docx_utils as d
from app.services import xlsx_design
from app.services.doc_render import parse_markdown, render_docx_blocks


def test_table_rows_are_marked_cant_split_and_header_keeps_tbl_header(tmp_path: Path) -> None:
    doc = Document()
    table = d.add_table_simple(
        doc,
        ["事项", "负责人", "截止时间"],
        [["完成联调", "张三", "周五"], ["输出复盘", "李四", "下周一"]],
        repeat=True,
    )
    assert len(table.rows) == 3
    for row in table.rows:
        tr_pr = row._tr.trPr
        assert tr_pr is not None
        assert tr_pr.find(qn("w:cantSplit")) is not None
    header_tags = [child.tag for child in table.rows[0]._tr.trPr]
    assert header_tags.index(qn("w:cantSplit")) < header_tags.index(qn("w:tblHeader"))


def test_doc_report_tables_mark_every_row_cant_split(tmp_path: Path) -> None:
    body = """## 下周行动计划
| 事项 | 负责人 | 截止时间 |
| --- | --- | --- |
| 完成联调 | 张三 | 周五 |
| 输出复盘 | 李四 | 下周一 |
"""
    out = tmp_path / "纪要.docx"
    render_docx_blocks(out, title="产品周会纪要", blocks=parse_markdown(body))
    doc = Document(str(out))
    table = doc.tables[0]
    assert len(table.rows) == 3
    for row in table.rows:
        assert row._tr.trPr is not None
        assert row._tr.trPr.find(qn("w:cantSplit")) is not None


def test_percent_share_sheet_formats_by_value_without_auto_chart(tmp_path: Path) -> None:
    body = """## 分类占比
| 分类 | 金额 | 占比 |
| --- | --- | --- |
| 课程学习 | 4000 | 50.0% |
| 书籍考试 | 2000 | 25.0% |
| 设备数码 | 2000 | 25.0% |
"""
    out = tmp_path / "学习预算.xlsx"
    xlsx_design.render_workbook(out, "2026 年度个人学习预算表", body=body)
    wb = load_workbook(out, data_only=False)
    ws = wb["分类占比"]
    # 默认极简：不做自动图表，只按单元格值识别数值/百分比格式。
    assert len(ws._charts) == 0
    assert wb.sheetnames == ["分类占比"]
    rows = [[cell.value for cell in row] for row in ws.iter_rows()]
    assert [4000, 0.5] in [row[1:3] for row in rows if len(row) >= 3]


def test_monthly_summary_keeps_values_without_auto_chart_or_derived_columns(tmp_path: Path) -> None:
    body = """## 月度汇总
| 月份 | 预算金额 | 实际支出 |
| --- | --- | --- |
| 1月 | 1000 | 900 |
| 2月 | 1200 | 1100 |
| 3月 | 800 | 820 |
"""
    out = tmp_path / "月度预算.xlsx"
    xlsx_design.render_workbook(out, "学习预算", body=body)
    wb = load_workbook(out, data_only=False)
    ws = wb["月度汇总"]
    assert len(ws._charts) == 0
    values = [cell.value for row in ws.iter_rows() for cell in row if cell.value is not None]
    # 不擅自派生差额/合计，也不默认加筛选与表头底色。
    assert 1000 in values and 900 in values
    assert ws.auto_filter.ref is None
    header = next(cell for row in ws.iter_rows() for cell in row if cell.value == "月份")
    assert header.font.bold is False and (header.fill.fill_type or "none") == "none"