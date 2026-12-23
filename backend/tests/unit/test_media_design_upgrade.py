"""设计升级回归：视频转场/动态变体/图表模式/风格主题推断，PPT 自动版式与 dict 条目。

这些用例覆盖本轮 9/10 设计升级里最容易回归的契约：
- 中文转场/版式/图表别名必须被归一化成前端可消费的英文值；
- 未显式给主题时，style/mood 文案应能推断主题，显式 theme 必须优先；
- PPT 未写 layout 时按数据形态推断，cards/kpis/columns 支持字符串与 dict；
- 新几何（编辑式封面、要点页、卡片页、KPI 页、双栏页）正文不越界、没把 dict 当字符串打印。
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.services import pptx_utils  # noqa: E402
from backend.app.services.slide_lexicon import resolve_theme  # noqa: E402
from backend.app.services.video_templates import normalize_spec  # noqa: E402

NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"


def _slide_texts(pptx: Path) -> list[str]:
    with zipfile.ZipFile(pptx) as archive:
        names = sorted(
            name for name in archive.namelist()
            if name.startswith("ppt/slides/slide") and name.endswith(".xml")
        )
        out: list[str] = []
        for name in names:
            root = ET.fromstring(archive.read(name))
            out.append("\n".join((node.text or "") for node in root.iter(f"{{{NS_A}}}t")))
        return out


def _assert_body_in_bounds(pptx: Path, slide_count: int, width: int, height: int) -> None:
    with zipfile.ZipFile(pptx) as archive:
        for index in range(1, slide_count + 1):
            root = ET.fromstring(archive.read(f"ppt/slides/slide{index}.xml"))
            for shape in root.iter(f"{{{NS_P}}}sp"):
                nv = next(shape.iter(f"{{{NS_P}}}cNvPr"), None)
                if nv is not None and str(nv.get("name", "")).startswith("Deco"):
                    continue
                tx = shape.find(f"{{{NS_P}}}txBody")
                if tx is None or not any((node.text or "").strip() for node in tx.iter(f"{{{NS_A}}}t")):
                    continue
                off = next(shape.iter(f"{{{NS_A}}}off"), None)
                ext = next(shape.iter(f"{{{NS_A}}}ext"), None)
                if off is None or ext is None:
                    continue
                x, y = int(off.get("x", "0")), int(off.get("y", "0"))
                cx, cy = int(ext.get("cx", "0")), int(ext.get("cy", "0"))
                assert x >= 0 and y >= 0, f"slide{index} 负坐标：{x},{y}"
                assert x + cx <= width + 2 and y + cy <= height + 2, (
                    f"slide{index} 超界：({x},{y},{cx},{cy}) vs ({width},{height})"
                )


# ---------------- 视频模板归一化：转场 / 变体 / 图表 / 主题 / CTA ----------------


def test_video_normalize_transitions_variant_chart_cta() -> None:
    spec = normalize_spec(
        "promo",
        {
            "title": "星海发布",
            "style": "极简科技",
            "transition": "甩镜",
            "scenes": [
                {"type": "point", "title": "卖点", "bullets": ["轻 30%", "续航 2 天"], "variant": "卡片", "transition": "推近"},
                {"type": "point", "title": "对比", "bullets": ["甲", "乙"], "transition": "硬切"},
                {"type": "chart", "title": "占比", "chart": "环形图", "items": [{"label": "线上", "value": 55}]},
                {"type": "chart", "title": "季度", "chart_type": "柱状图", "items": [{"label": "Q1", "value": 120}]},
                {"type": "image", "title": "实拍", "asset": "photo.png", "transition": "左滑"},
                {"type": "outro", "title": "谢谢", "cta": "立即体验"},
            ],
        },
    )
    assert spec.get("transition") == "whip-left"
    scenes = spec["scenes"]
    assert scenes[0]["type"] == "cover"
    by_title = {scene["title"]: scene for scene in scenes}
    assert by_title["卖点"]["variant"] == "cards"
    assert by_title["卖点"].get("transition") == "zoom"
    assert by_title["对比"].get("transition") == "cut"
    assert by_title["占比"]["chart_type"] == "donut"
    assert by_title["季度"]["chart_type"] == "column"
    assert by_title["实拍"].get("transition") == "slide-left"
    assert by_title["谢谢"]["cta"] == "立即体验"


def test_video_theme_inference_prefers_explicit_theme() -> None:
    inferred = normalize_spec(
        "promo",
        {"title": "极简发布", "style": "极简科技", "scenes": [{"type": "cover", "title": "x"}]},
    )
    # 风格调色板由连续 DNA 即时计算，不再锁死某个固定主题色；但必须是合法颜色。
    assert inferred["palette"]["accent"].startswith("#") and len(inferred["palette"]["accent"]) == 7
    assert inferred["palette"]["bg"].startswith("#") and len(inferred["palette"]["bg"]) == 7

    explicit = normalize_spec(
        "promo",
        {"title": "暗夜发布", "style": "极简科技", "theme": "暗夜", "scenes": [{"type": "cover", "title": "x"}]},
    )
    assert explicit["palette"]["accent"].lstrip("#") == resolve_theme("暗夜")["accent"].lstrip("#")
    assert explicit["palette"]["accent"].lstrip("#") != inferred["palette"]["accent"].lstrip("#")


def test_video_unknown_transition_ignored_not_crash() -> None:
    spec = normalize_spec(
        "promo",
        {
            "title": "x",
            "transition": "完全不存在的转场",
            "scenes": [
                {"type": "point", "title": "a", "bullets": ["b"], "transition": "也不存在"},
                {"type": "outro", "title": "结束"},
            ],
        },
    )
    assert "transition" not in spec
    assert "transition" not in spec["scenes"][0]


# ---------------- PPT：自动版式、dict 条目、变体交替、几何边界 ----------------


def test_pptx_infer_layout_and_bullet_variant_aliases() -> None:
    assert pptx_utils._infer_slide_layout({"cards": [{"title": "a", "desc": "b"}]}) == "cards"
    assert pptx_utils._infer_slide_layout({"kpis": [{"value": "1", "label": "a"}]}) == "kpi"
    assert pptx_utils._infer_slide_layout({"columns": [{"title": "a"}, {"title": "b"}]}) == "two_col"
    assert pptx_utils._infer_slide_layout({"cells": [{"title": "a"}]}) == "matrix"
    assert pptx_utils._infer_slide_layout({"items": [{"time": "2026", "title": "a"}]}) == "timeline"
    assert pptx_utils._infer_slide_layout({"bullets": ["轻：更轻的机身", "快：更快充电"]}) == "cards"
    assert pptx_utils._infer_slide_layout({"bullets": ["87% 复购率", "4.9 评分"]}) == "kpi"
    assert pptx_utils._infer_slide_layout({"bullets": ["2024 年启动", "2025 年扩张", "2026 年上市"]}) == "timeline"
    assert pptx_utils._infer_slide_layout({"bullets": ["一段普通描述", "另一段普通描述"]}) == "bullets"
    assert pptx_utils._normalize_bullet_variant({"variant": "分栏"}) == "split"
    assert pptx_utils._normalize_bullet_variant({"variant": "杂志"}) == "editorial"
    assert pptx_utils._item_text({"title": "城市通勤", "desc": "轻巧机身"}) == "城市通勤：轻巧机身"


def test_pptx_upgrade_renders_dict_items_inferred_layouts_and_bounds(tmp_path: Path) -> None:
    pptx = tmp_path / "upgrade.pptx"
    pages = [
        {"layout": "cover", "title": "星海新品发布", "subtitle": "更轻、更快、更智能"},
        # 不写 layout：按数据形态自动推断为 cards / kpi / timeline / two_col，并传 dict 条目
        {"title": "四类场景", "cards": [
            {"title": "城市通勤", "desc": "轻巧机身随手掌控"},
            {"title": "户外运动", "desc": "防泼溅不惧汗水"},
            {"title": "商务差旅", "desc": "两天续航告别焦虑"},
            {"title": "学习办公", "desc": "全域快充随时补能"},
        ]},
        {"title": "关键指标", "kpis": [
            {"value": "87%", "label": "用户复购率", "desc": "同比提升 12%"},
            {"value": "4.9", "label": "平均评分", "desc": "12 万条评价"},
            {"value": "12万", "label": "活跃用户", "desc": "覆盖 30 城"},
        ]},
        {"layout": "two_col", "title": "升级前后", "columns": [
            {"title": "旧版", "bullets": ["重量偏高", "续航一天"]},
            {"title": "新版", "bullets": ["轻 30%", "续航 2 天"]},
        ]},
        {"layout": "bullets", "title": "杂志式要点", "bullets": [
            "航空级一体成型，长时间握持依然轻松",
            "双电芯架构带来两天续航，重度使用不断电",
            "全域快充十五分钟回血，出门前即可补满",
        ]},
        {"layout": "bullets", "title": "分栏式要点", "bullets": [
            "通勤场景：轻巧机身单手操作",
            "运动场景：IP68 防尘防泼溅",
            "差旅场景：两天续航全域快充",
        ]},
    ]
    pptx_utils.write_deck(pptx, pages, title="星海新品发布", theme="极光")
    assert pptx.exists() and pptx.stat().st_size > 10000
    texts = _slide_texts(pptx)
    assert len(texts) == len(pages)
    joined = "\n".join(texts)
    for forbidden in ("{'title'", "{'value'", "None", "['"):
        assert forbidden not in joined
    # 自动推断出的 dict 卡片/KPI 页面必须真的展示字段值
    assert "城市通勤" in texts[1] and "轻巧机身随手掌控" in texts[1]
    assert "87%" in texts[2] and "用户复购率" in texts[2] and "同比提升 12%" in texts[2]
    # two_col 传 bullets 也能显示
    assert "轻 30%" in texts[3] and "重量偏高" in texts[3]
    # 两种要点版式都能产出，且文本完整
    assert "杂志式要点" in texts[4] and "航空级一体成型" in texts[4]
    assert "分栏式要点" in texts[5] and "通勤场景" in texts[5]
    _assert_body_in_bounds(pptx, len(pages), *pptx_utils.SLIDE_16_9)


def test_pptx_alternating_bullet_variants_do_not_crash(tmp_path: Path) -> None:
    pptx = tmp_path / "bullets.pptx"
    pages = [
        {"layout": "cover", "title": "目录"},
        *[
            {"layout": "bullets", "title": f"要点页 {i}", "bullets": ["第一条较长说明文字，用来验证自动交替版式下的行高与边界不会溢出", "第二条较长说明文字，用来验证自动交替版式下的行高与边界不会溢出", "第三条较长说明文字，用来验证自动交替版式下的行高与边界不会溢出"]}
            for i in range(1, 5)
        ],
    ]
    pptx_utils.write_deck(pptx, pages, title="目录", theme="商务蓝")
    texts = _slide_texts(pptx)
    assert len(texts) == 5
    for i in range(1, 5):
        assert f"要点页 {i}" in texts[i]
        assert "第一条较长说明文字" in texts[i]
    _assert_body_in_bounds(pptx, 5, *pptx_utils.SLIDE_16_9)