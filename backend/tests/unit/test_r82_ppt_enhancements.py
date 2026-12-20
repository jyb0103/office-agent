"""R82 PPT 增强：开源图标、原生图表改写与数据标签、模板清洗与用途过滤。"""
from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

from app.services import ppt_icons, ppt_templates
from app.services.ppt_templates import (
    _iter_leaf_shapes,
    _page_items,
    _polish_logo_badges,
    _skip_candidate_title,
    _update_native_chart,
    _shape_info,
)


def test_icon_assets_exist_and_pick_icon_dedupes() -> None:
    assert len(ppt_icons.ICON_ASSETS) >= 30
    for slug in ppt_icons.ICON_ASSETS:
        assert ppt_icons.icon_path(slug) is not None, slug
    first = ppt_icons.pick_icon("实验室", "校内实验室支撑实验实训教学", theme="school")
    second = ppt_icons.pick_icon("实验室", "校内实验室支撑实验实训教学", theme="school", used={first or ""})
    assert first and second and first != second
    assert ppt_icons.detect_theme("河南美食", "胡辣汤、烩面、灌汤包") == "food"
    assert ppt_icons.detect_theme("周口师范学院", "招生与专业介绍") == "school"


def test_inject_slot_icons_adds_named_picture(tmp_path: Path) -> None:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    hb = slide.shapes.add_textbox(Inches(1.0), Inches(1.0), Inches(2.0), Inches(0.5))
    hb.text_frame.paragraphs[0].add_run().text = "实验室"
    hb.text_frame.paragraphs[0].runs[0].font.size = Pt(24)
    bb = slide.shapes.add_textbox(Inches(1.0), Inches(1.7), Inches(3.2), Inches(0.9))
    bb.text_frame.paragraphs[0].add_run().text = "校内实验室支撑实验实训教学"
    leaves = list(_iter_leaf_shapes(slide.shapes))
    coords = {sh._element: (al, at, aw, ah) for sh, al, at, aw, ah in leaves}  # noqa: SLF001
    slot = {
        "h": {**_shape_info(hb, coords[hb._element]), "shape": hb},  # noqa: SLF001
        "b": {**_shape_info(bb, coords[bb._element]), "shape": bb},  # noqa: SLF001
    }
    added = ppt_icons.inject_slot_icons(
        slide, [(slot, "实验室", "校内实验室支撑实验实训教学")], leaves,
        slide_w=13.333, slide_h=7.5, theme="school",
    )
    assert len(added) == 1
    names = [sh.name for sh in slide.shapes]
    assert any(n.startswith("oa_icon_") for n in names)
    out = tmp_path / "icon.pptx"
    prs.save(str(out))
    assert out.stat().st_size > 0


def test_native_chart_cache_update_and_data_labels() -> None:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    data = CategoryChartData()
    data.categories = ["A", "B", "C"]
    data.add_series("样例一", (1, 2, 3))
    data.add_series("样例二", (4, 5, 6))
    gf = slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(1), Inches(5), Inches(3), data)
    chart_info = {"shape": gf, "chart_type": "COLUMN_CLUSTERED", "n_series": 2}
    cats = ["国家级一流专业", "国家级特色专业", "省级一流专业", "通过认证专业"]
    series = [("专业数量", [3, 1, 15, 11])]
    assert _update_native_chart(chart_info, cats, series) is True
    xml = gf.chart._chartSpace.xml  # noqa: SLF001
    for c in cats:
        assert c in xml
    assert ">15<" in xml and ">11<" in xml
    # 多余的第二系列被删掉，且模板柱状图开启数值标签
    assert len(gf.chart.plots[0].series) == 1
    assert 'showVal val="1"' in xml or "showVal val='1'" in xml or "<c:showVal" in xml


def test_polish_logo_badges_text_and_picture() -> None:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    pill = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(1.0), Inches(1.0), Inches(1.2), Inches(0.35))
    pill.fill.solid()
    pill.fill.fore_color.rgb = RGBColor(0xF5, 0xC2, 0x00)
    pill.text_frame.text = "LOGO"
    _polish_logo_badges(slide, "河南美食")
    assert pill.text_frame.text.strip() == "河南美食"

    slide2 = prs.slides.add_slide(prs.slide_layouts[6])
    cap = slide2.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(1.0), Inches(1.0), Inches(1.2), Inches(0.35))
    cap.text_frame.text = ""
    cap2 = slide2.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(5.0), Inches(1.0), Inches(1.2), Inches(0.35))
    cap2.text_frame.text = "OTHER"
    icon = next(iter(ppt_icons.ICON_ASSETS))
    pic = slide2.shapes.add_picture(str(ppt_icons.icon_path(icon)), Inches(1.35), Inches(1.08), Inches(0.38), Inches(0.23))
    _polish_logo_badges(slide2, "周口师范学院")
    assert all(not str(sh.shape_type).startswith("PICTURE") for sh in slide2.shapes)
    assert cap.text_frame.text.strip() == "周口师范学院"
    # 其它普通小胶囊不能被误改
    assert cap2.text_frame.text.strip() == "OTHER"
    assert pic is not None


def test_skip_candidate_title_and_timeline_items() -> None:
    assert _skip_candidate_title("小学卡通班会模板", ["高校宣传", "学校介绍"]) is True
    assert _skip_candidate_title("立方体科技风网络技术项目介绍", ["高校宣传", "学校介绍"]) is False
    assert _skip_candidate_title("水果西瓜夏日清凉模板", ["美食", "地方菜"]) is True
    assert _skip_candidate_title("美食餐饮项目招商模板", ["美食", "地方菜"]) is False
    page = {
        "layout": "timeline",
        "items": [
            {"time": "1973年", "title": "学校创建", "desc": "开启豫东师范教育办学历史"},
            {"time": "2002年", "title": "升格本科", "desc": "开启本科办学新阶段"},
        ],
    }
    items = _page_items(page)
    assert len(items) == 2
    joined = " ".join(f"{i.get('lead')} {i.get('desc')}" for i in items)
    assert "1973" in joined and "学校创建" in joined and "2002" in joined
    assert "学校创建：开启豫东师范教育办学历史" in joined


def test_replace_template_slogan_in_layout() -> None:
    prs = Presentation()
    lay = prs.slide_layouts[0]
    box = lay.shapes[0]
    box.text_frame.text = "互联世界，无惧未来"
    ppt_templates._replace_template_slogans(prs, "周口师范学院")  # noqa: SLF001
    assert box.text_frame.text.strip() == "周口师范学院"
    assert _skip_candidate_title("高端大气企业宣传PPT模板", ["高校宣传", "学校介绍"]) is True