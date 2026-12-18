"""R84：PPT 图片蒙版 / 宣传品牌锁合单测。"""
from __future__ import annotations

from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from app.services import ppt_brand, ppt_masks


def _img(path: Path, size=(640, 360), color=(40, 120, 200)) -> str:
    Image.new("RGB", size, color).save(path)
    return str(path)


def test_cover_crop_fractions_wide_and_tall():
    l, t, r, b = ppt_masks.cover_crop_fractions(1600, 900, 400, 400)
    assert abs((l + r) - (1 - 400 / 400 / (1600 / 900))) < 1e-6
    assert abs(l - r) < 1e-6 and t == 0 and b == 0
    l2, t2, r2, b2 = ppt_masks.cover_crop_fractions(600, 800, 400, 300)
    assert l2 == 0 and r2 == 0
    assert abs(t2 - b2) < 1e-6 and (t2 + b2) > 0


def test_normalize_mask_aliases():
    assert ppt_masks.normalize_mask("rounded", 0.1)[0] == "roundRect"
    assert ppt_masks.normalize_mask("circle", 0.1)[0] == "ellipse"
    assert ppt_masks.normalize_mask("unknown-xx", 0.2) == ("roundRect", 0.2)


def test_add_masked_picture_sets_geometry_crop_and_overlays(tmp_path: Path):
    src = _img(tmp_path / "wide.png", (800, 400))
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    pic = ppt_masks.add_masked_picture(
        slide, src, 1.0, 1.0, 4.0, 2.0,
        mask="roundRect", radius=0.10, focus=(0.5, 0.5),
        border=(255, 255, 255), border_pt=2.0,
        tint=(23, 138, 76), tint_alpha=0.18,
        scrim=(90.0, [(0.0, (0, 0, 0), 0.0), (1.0, (0, 0, 0), 0.7)]),
    )
    assert pic is not None
    prst = pic._element.spPr.find(
        "{http://schemas.openxmlformats.org/drawingml/2006/main}prstGeom"
    )
    assert prst is not None and prst.get("prst") == "roundRect"
    # 800x400 放进 4x2 框：比例一致，不产生裁剪
    assert abs(pic.crop_left) < 1e-6 and abs(pic.crop_right) < 1e-6
    names = [sh.name for sh in slide.shapes]
    assert "oa_mask_tint" in names
    assert "oa_mask_scrim" in names
    assert "oa_mask_stroke" in names
    # 渐变遮罩写成了 gradFill
    scrim = next(sh for sh in slide.shapes if sh.name == "oa_mask_scrim")
    xml = scrim._element.spPr.xml
    assert "gradFill" in xml and "gsLst" in xml


def test_replace_picture_keeps_position_and_z_order(tmp_path: Path):
    old_src = _img(tmp_path / "old.png", (600, 600), (200, 50, 50))
    new_src = _img(tmp_path / "new.png", (800, 500), (50, 200, 120))
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_textbox(Inches(0.2), Inches(0.2), Inches(2), Inches(0.5)).text = "before"
    old = slide.shapes.add_picture(old_src, Inches(5), Inches(1), Inches(3), Inches(3))
    slide.shapes.add_textbox(Inches(0.2), Inches(0.2), Inches(2), Inches(0.5)).text = "after"
    pic2, box = ppt_masks.replace_picture_with_masked(
        slide, old, new_src, mask="ellipse", radius=0.5, border=(255, 255, 255)
    )
    assert pic2 is not None
    assert box == (5.0, 1.0, 3.0, 3.0)
    prst = pic2._element.spPr.find(
        "{http://schemas.openxmlformats.org/drawingml/2006/main}prstGeom"
    )
    assert prst is not None and prst.get("prst") == "ellipse"
    # 新图仍位于“after”文本框之前，保持原 z 序
    shapes = list(slide.shapes)
    idx_pic = next(i for i, sh in enumerate(shapes) if sh.shape_id == pic2.shape_id)
    idx_after = max(i for i, sh in enumerate(shapes) if getattr(sh, "text", "") == "after")
    assert idx_pic < idx_after


def test_brand_pack_and_promo_kind():
    packs = ppt_brand.load_brand_packs()
    zknu = next(p for p in packs if p["slug"] == "zknu")
    assert zknu["name"] == "周口师范学院"
    assert Path(zknu["logo_path"]).is_file()
    assert len(zknu["photos"]) >= 3
    assert ppt_brand.find_brand_pack("宣传周口师范学院招生简章")["slug"] == "zknu"
    assert ppt_brand.promo_kind("周口师范学院", "欢迎报考", "高校宣传 学校介绍") == "school"
    assert ppt_brand.promo_kind("河南美食", "胡辣汤与烩面", "美食 地方菜") == "food"
    assert ppt_brand.promo_kind("项目周报", "本周完成接口联调", "工作汇报") == ""


def test_school_enhance_lockup_cards_and_footer(tmp_path: Path):
    pack = next(p for p in ppt_brand.load_brand_packs() if p["slug"] == "zknu")
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    layouts = []
    for i in range(4):
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        # 模拟模板原页脚（左上角不应出现重复校名）
        if i != 3:
            tb = slide.shapes.add_textbox(Inches(0.6), Inches(6.95), Inches(2.2), Inches(0.3))
            tb.text = "周口师范学院"
            layouts.append(["cover", "section", "content"][i])
        else:
            layouts.append("closing")
    stats = ppt_brand.enhance_school_deck(prs, layouts, pack, slide_w=13.333, slide_h=7.5)
    assert stats["lockups"] == 4
    assert stats["footer_removed"] >= 3
    assert stats["photo_cards"] >= 3
    for slide in prs.slides:
        names = [sh.name for sh in slide.shapes]
        assert "oa_brand_logo" in names
        assert "oa_brand_name" in names
        assert not any(getattr(sh, "text", "") == "周口师范学院" and sh.top / 914400 > 6.5 for sh in slide.shapes)
    cover_names = [sh.name for sh in prs.slides[0].shapes]
    assert cover_names.count("oa_brand_photo_card") == 3


def test_food_enhance_replaces_henan_hero(tmp_path: Path):
    src = _img(tmp_path / "hotpot.png", (900, 600), (180, 60, 30))
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_picture(src, Inches(6.7), Inches(2.0), Inches(6.0), Inches(4.0))
    stats = ppt_brand.enhance_food_deck(
        prs, ["content"], slide_w=13.333, slide_h=7.5,
        title="河南美食", body="逍遥胡辣汤与郑州烩面", template_query="美食 地方菜",
    )
    assert stats["photos_replaced"] == 1
    names = [sh.name for sh in slide.shapes]
    assert "oa_brand_photo_card" in names
    assert "oa_brand_photo_caption" in names