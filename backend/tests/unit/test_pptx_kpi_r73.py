"""R73：KPI 页长数字单位不得换行，{kpi} 节首说明段必须成为副题而不是溢出孤页。"""
import re
from pathlib import Path

from backend.app.services import pptx_utils as p
from backend.app.tools.builtin.doc import _pptx_pages_from_markdown


def test_kpi_value_font_shrinks_to_fit_card():
    page = {
        "layout": "kpi",
        "title": "Q1 四条核心指标：销量与出口两位数增长，均价继续下探",
        "kpis": [
            "312.6 万辆：Q1 新能源乘用车销量，同比 +34.8%",
            "49.2%：Q1 整体渗透率，3 月单月已到 52.1%",
            "62.4 万辆：出口量，同比 +41.5%，占季度销量 20%",
            "18.8 万元：单车均价，同比 -3.2%，量增价减",
        ],
    }
    xml = p._kpi_slide(
        page, p._palette("极简"), 12192000, 6858000, page_no="04 / 10", deck_title="复盘"
    )
    # 四张卡的数字共用同一字号，且已按卡片内宽缩放（默认 4 卡 7 字会到 3300，必然换行）
    value_sizes = []
    for value in ("312.6万辆", "49.2%", "62.4万辆", "18.8万元"):
        m = re.search(
            r'sz="(\d+)"[^>]*>(?:(?!</a:rPr>).)*?</a:rPr><a:t>' + re.escape(value) + r"</a:t>",
            xml,
            re.S,
        )
        assert m, f"未找到数值 run: {value}"
        value_sizes.append(int(m.group(1)))
    assert max(value_sizes) <= 2600, f"数字字号过大仍会换行: {max(value_sizes)}"
    assert len(set(value_sizes)) == 1, "四张 KPI 卡数字应统一字号"
    assert "辆：" not in xml and "元：" not in xml, "复合单位不得被拆到说明里"


def test_kpi_markdown_intro_becomes_subtitle_without_orphan_page():
    body = (
        "## Q1 四条核心指标：销量与出口两位数增长，均价继续下探 {kpi}\n\n"
        "示例口径：销量 312.6 万辆（同比 +34.8%）、渗透率 49.2%、出口 62.4 万辆（+41.5%）、均价 18.8 万元（-3.2%）。\n\n"
        "- 312.6 万辆：Q1 新能源乘用车销量，同比 +34.8%\n"
        "- 49.2%：Q1 整体渗透率，3 月单月已到 52.1%\n"
        "- 62.4 万辆：出口量，同比 +41.5%，占季度销量 20%\n"
        "- 18.8 万元：单车均价，同比 -3.2%，量增价减\n"
    )
    pages = _pptx_pages_from_markdown("2026 年 Q1 新能源汽车行业复盘", "", body)
    kpi_pages = [x for x in pages if x.get("layout") == "kpi"]
    assert len(kpi_pages) == 1, f"不应拆出 KPI 续页: {[x.get('title') for x in pages]}"
    assert len(kpi_pages[0]["kpis"]) == 4
    assert kpi_pages[0]["subtitle"]
    assert "示例口径" in kpi_pages[0]["subtitle"]