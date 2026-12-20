"""R73 回归：PPT 图表混合单位（万辆 + %）不能共用百分比坐标轴。"""

from __future__ import annotations

from xml.etree import ElementTree as ET

from backend.app.services import pptx_utils


def _mixed_chart_xml() -> str:
    page = {
        "layout": "chart",
        "title": "月度销量与渗透率趋势",
        "chart_type": "line",
        "table": {
            "header": ["月份", "销量（万辆）", "渗透率"],
            "rows": [["1月", "88.4", "48.2%"], ["2月", "84.3", "47.1%"], ["3月", "131.4", "55.6%"]],
        },
    }
    spec = pptx_utils._chart_spec(page)
    assert spec is not None
    pal = pptx_utils._palette("极简")
    return pptx_utils._chart_xml(spec, pal)


def test_mixed_unit_chart_uses_secondary_percent_axis():
    xml = _mixed_chart_xml()
    root = ET.fromstring(xml)
    ns = {"c": "http://schemas.openxmlformats.org/drawingml/2006/chart"}
    val_axes = root.findall(".//c:valAx", ns)
    assert len(val_axes) == 2, "混合单位应生成主/次两条数值轴"
    fmts = [ax.find("c:numFmt", ns).attrib["formatCode"] for ax in val_axes]
    assert fmts == ["General", "0.0%"]
    # 非百分比系列（88.4）的值保持 88.4，不再被错误显示成 8840%
    values = [node.text for node in root.findall(".//c:ser/c:val//c:pt/c:v", ns)]
    assert "88.4" in values
    assert "0.482" in values or "0.482000" in values
    # 两个绘图组分别绑定主轴与次轴
    line_charts = root.findall(".//c:lineChart", ns)
    assert len(line_charts) == 2
    ax_ids = [[a.attrib["val"] for a in chart.findall("c:axId", ns)] for chart in line_charts]
    assert ax_ids == [["1001", "1002"], ["1003", "1004"]]


def test_all_percent_chart_keeps_single_percent_axis():
    page = {
        "layout": "chart",
        "title": "渗透率月度趋势",
        "chart_type": "line",
        "table": {
            "header": ["月份", "渗透率"],
            "rows": [["1月", "48.2%"], ["2月", "47.1%"], ["3月", "55.6%"]],
        },
    }
    spec = pptx_utils._chart_spec(page)
    assert spec is not None
    pal = {
        "accent": "1F2937", "accent2": "64748B", "surface": "FFFFFF", "muted": "6B7280",
        "line": "E3E6EB", "title": "111418", "grad_start": "1C2530", "grad_end": "475569",
    }
    root = ET.fromstring(pptx_utils._chart_xml(spec, pal))
    ns = {"c": "http://schemas.openxmlformats.org/drawingml/2006/chart"}
    val_axes = root.findall(".//c:valAx", ns)
    assert len(val_axes) == 1
    assert val_axes[0].find("c:numFmt", ns).attrib["formatCode"] == "0.0%"