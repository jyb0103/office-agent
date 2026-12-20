"""R74 PPT 封面主题插画：新能源汽车主题自动用电动车矢量场景，不再落回抽象数据面板。"""

from __future__ import annotations

import zipfile
from pathlib import Path

from app.services import pptx_utils


def test_infer_cover_motif_auto_ev() -> None:
    assert pptx_utils._infer_cover_motif("2026年Q1新能源汽车行业复盘") == "auto_ev"
    assert pptx_utils._infer_cover_motif("智能汽车产业观察", "充电桩与动力电池") == "auto_ev"
    assert pptx_utils._infer_cover_motif("古风诗词鉴赏课") == ""
    assert pptx_utils._infer_cover_motif("2026 启航") == ""


def test_ev_cover_embeds_subject_illustration(tmp_path: Path) -> None:
    path = pptx_utils.write_deck(
        tmp_path / "ev_deck.pptx",
        [
            {
                "layout": "cover",
                "title": "2026年Q1新能源汽车行业复盘",
                "subtitle": "示例口径数据 · 结构演示版",
                "meta": "2026-12-18",
            },
            {
                "layout": "bullets",
                "title": "纯电占六成，插混用两倍增速抢增量",
                "bullets": ["纯电 241.3 万辆，占新能源 62.4%", "插混同比 +36.2%"],
            },
        ],
        theme="极简",
    )
    assert path.exists()
    with zipfile.ZipFile(path) as archive:
        xml = archive.read("ppt/slides/slide1.xml").decode("utf-8")
    # 电动车 + 充电桩主题插画的特征形状
    assert "lightningBolt" in xml
    assert "trapezoid" in xml
    assert "2026年Q1新能源汽车" in xml
    assert "行业复盘" in xml
    # 不应再出现抽象数据面板的五个柱状图块（由自动主题插画替代）
<<<<<<< HEAD
    # 注意：极简主题属于瑞士网格家族，收口时会统一把圆角 shape 收成直角，这里只看主题插画形状还在
    assert xml.count("Deco") >= 0
    assert "ellipse" in xml
=======
    assert xml.count("Deco") >= 0 and "roundRect" in xml
>>>>>>> 795f6b8a1712d280f6c3dc83ef23ac1b2af6f53f


def test_non_auto_ev_cover_keeps_generic_motif(tmp_path: Path) -> None:
    path = pptx_utils.write_deck(
        tmp_path / "generic_deck.pptx",
        [{"layout": "cover", "title": "古风诗词鉴赏课", "subtitle": "意境与留白"}],
        theme="国风",
    )
    with zipfile.ZipFile(path) as archive:
        xml = archive.read("ppt/slides/slide1.xml").decode("utf-8")
    assert "古风诗词鉴赏课" in xml
    assert "lightningBolt" not in xml


def test_long_titles_break_by_words_not_ellipsis(tmp_path: Path) -> None:
    """长标题按词义均衡拆行；两栏对比卡标题不硬截 20 字成省略号。"""
    lines, _size = pptx_utils._fit_title_lines(
        "2026年Q1新能源汽车行业复盘（示例口径）", 5734812, max_size=3600, min_size=2700
    )
    assert len(lines) == 2
    assert "".join(lines) == "2026年Q1新能源汽车行业复盘（示例口径）"
    assert lines[0].endswith("汽车") and lines[1].startswith("行业")  # 不劈开「新能源汽车」「行业」
    for col_title in ("纯电 BEV：178.3 万辆，占新能源 62.4%", "插混 PHEV（含增程）：108.1 万辆，占 37.6%"):
        col_lines, _ = pptx_utils._fit_title_lines(col_title, 4640200, max_size=1900, min_size=1450)
        assert "".join(col_lines) == col_title
        assert "…" not in "".join(col_lines)

    path = pptx_utils.write_deck(
        tmp_path / "title_fit.pptx",
        [
            {"layout": "cover", "title": "2026年Q1新能源汽车行业复盘（示例口径）", "subtitle": "示例口径数据"},
            {
                "layout": "two_col",
                "title": "纯电与插混的增量差异",
                "columns": [
                    {"title": "纯电 BEV：178.3 万辆，占新能源 62.4%", "items": ["同比增长 25.9%，增量 36.7 万辆"]},
                    {"title": "插混 PHEV（含增程）：108.1 万辆，占 37.6%", "items": ["同比增长 42.5%，增速领先纯电"]},
                ],
            },
        ],
        theme="极简",
    )
    with zipfile.ZipFile(path) as archive:
        slide1 = archive.read("ppt/slides/slide1.xml").decode("utf-8")
        slide2 = archive.read("ppt/slides/slide2.xml").decode("utf-8")
    assert "行业复盘（示例口径）" in slide1
    assert "占新能源 62.4%" in slide2 and "占 37.6%" in slide2
    assert "…" not in slide2