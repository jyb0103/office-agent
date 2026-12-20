"""PPT 图片蒙版与渐变叠色工具（R84）。

设计参考（仅借鉴公开仓库的 OOXML / 裁剪思路，未复制代码）：
- pipipi-pikachu/PPTist（MIT）：图片裁剪形状集合与 colorMask 叠色，
  https://github.com/pipipi-pikachu/PPTist/blob/master/src/configs/imageClip.ts
- shbernal/pptx-ts：clip shape + cover 裁剪，
  https://github.com/shbernal/pptx-ts
- XinaTian/MROffice（AGPL，仅参考 OOXML 语义）：PowerPoint「裁剪为形状」即
  p:spPr/a:prstGeom@prst，https://github.com/XinaTian/MROffice
- shiwenwen/hope-agent：p:pic / p:blipFill 图片结构写法，
  https://github.com/shiwenwen/hope-agent

核心能力：
1. 给已有 Picture 或叠加 Shape 设置预设几何蒙版（roundRect / ellipse / parallelogram /
   hexagon / pentagon / chevron / homePlate / snip1Rect / round2SameRect / triangle / star5）。
2. 按目标框做 cover 裁剪（只裁源图，不拉伸），支持焦点 focus=(x, y)。
3. 同形状 solid colorMask / 多段渐变遮罩（gradient scrim）与描边，文字压在图上仍清晰。
4. add_masked_picture 一步完成「cover 裁剪 → 形状蒙版 → 叠色/渐变 → 描边」。
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Sequence

from lxml import etree
from PIL import Image
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

RGB = tuple[int, int, int]
GradientStop = tuple[float, RGB, float]  # (position 0..1, rgb, alpha 0..1)

# 常用且 PowerPoint / WPS / LibreOffice 兼容的预设蒙版。
MASK_PRESETS: dict[str, dict[str, Any]] = {
    "rect": {"prst": "rect", "rounded": False},
    "roundRect": {"prst": "roundRect", "rounded": True},
    "round2SameRect": {"prst": "round2SameRect", "rounded": True},
    "snip1Rect": {"prst": "snip1Rect", "rounded": True},
    "ellipse": {"prst": "ellipse", "rounded": False},
    "triangle": {"prst": "triangle", "rounded": False},
    "parallelogram": {"prst": "parallelogram", "rounded": False},
    "hexagon": {"prst": "hexagon", "rounded": False},
    "pentagon": {"prst": "pentagon", "rounded": False},
    "chevron": {"prst": "chevron", "rounded": False},
    "homePlate": {"prst": "homePlate", "rounded": False},
    "star5": {"prst": "star5", "rounded": False},
}

_MASK_ALIASES = {
    "rounded": "roundRect",
    "roundedrect": "roundRect",
    "round": "roundRect",
    "circle": "ellipse",
    "oval": "ellipse",
    "diamond": "parallelogram",
    "arrow": "chevron",
    "shield": "homePlate",
    "snip": "snip1Rect",
    "star": "star5",
}

_FILL_TAGS = ("a:noFill", "a:solidFill", "a:gradFill", "a:blipFill", "a:pattFill", "a:grpFill")


def normalize_mask(mask: str | None, radius: float = 0.10) -> tuple[str, float]:
    """返回 (合法预设名, 圆角系数 0..0.5)；未知名称回退 roundRect。"""
    raw = str(mask or "").strip()
    key = _MASK_ALIASES.get(raw.lower(), raw)
    if key not in MASK_PRESETS:
        key = _MASK_ALIASES.get(raw.lower().replace(" ", ""), "roundRect")
    if key not in MASK_PRESETS:
        key = "roundRect"
    try:
        r = max(0.0, min(0.5, float(radius)))
    except (TypeError, ValueError):
        r = 0.10
    return key, r


def apply_shape_mask(element: Any, mask: str = "roundRect", radius: float = 0.10) -> str:
    """把 p:pic / p:sp 的 a:prstGeom 改成指定蒙版形状，返回实际使用的预设名。"""
    key, r = normalize_mask(mask, radius)
    spec = MASK_PRESETS[key]
    sp_pr = element.spPr
    prst_geom = sp_pr.find(qn("a:prstGeom"))
    if prst_geom is None:
        prst_geom = etree.Element(qn("a:prstGeom"))
        xfrm = sp_pr.find(qn("a:xfrm"))
        if xfrm is not None:
            xfrm.addnext(prst_geom)
        else:
            sp_pr.insert(0, prst_geom)
    for av in prst_geom.findall(qn("a:avLst")):
        prst_geom.remove(av)
    prst_geom.set("prst", spec["prst"])
    av_lst = etree.SubElement(prst_geom, qn("a:avLst"))
    if spec.get("rounded"):
        val = max(0, min(50000, int(round(r * 100000))))
        names = ("adj1", "adj2") if key == "round2SameRect" else ("adj",)
        for name in names:
            gd = etree.SubElement(av_lst, qn("a:gd"))
            gd.set("name", name)
            gd.set("fmla", f"val {val}")
    return key


def cover_crop_fractions(
    src_w: float,
    src_h: float,
    box_w: float,
    box_h: float,
    focus: tuple[float, float] = (0.5, 0.5),
) -> tuple[float, float, float, float]:
    """计算 cover 裁剪的 (left, top, right, bottom) 比例，保证不拉伸且铺满目标框。"""
    src_w, src_h = max(1e-6, float(src_w)), max(1e-6, float(src_h))
    box_w, box_h = max(1e-6, float(box_w)), max(1e-6, float(box_h))
    fx = max(0.05, min(0.95, float(focus[0])))
    fy = max(0.05, min(0.95, float(focus[1])))
    src_ratio = src_w / src_h
    box_ratio = box_w / box_h
    left = top = right = bottom = 0.0
    if src_ratio > box_ratio:
        visible = box_ratio / src_ratio
        crop = max(0.0, 1.0 - visible)
        left = crop * fx
        right = crop * (1.0 - fx)
    elif src_ratio < box_ratio:
        visible = src_ratio / box_ratio
        crop = max(0.0, 1.0 - visible)
        top = crop * fy
        bottom = crop * (1.0 - fy)
    return (left, top, right, bottom)


def set_picture_cover_crop(
    pic: Any,
    src_w: float,
    src_h: float,
    box_w: float,
    box_h: float,
    focus: tuple[float, float] = (0.5, 0.5),
) -> tuple[float, float, float, float]:
    left, top, right, bottom = cover_crop_fractions(src_w, src_h, box_w, box_h, focus)
    pic.crop_left = left
    pic.crop_top = top
    pic.crop_right = right
    pic.crop_bottom = bottom
    return left, top, right, bottom


def image_size(src: Any) -> tuple[int, int]:
    """读取路径 / BytesIO / file-like 的像素尺寸；不改变调用方最终读取位置。"""
    if hasattr(src, "seek"):
        src.seek(0)
    with Image.open(src) as im:
        size = im.size
    if hasattr(src, "seek"):
        src.seek(0)
    return max(1, int(size[0])), max(1, int(size[1]))


def _hex(rgb: Sequence[int]) -> str:
    r, g, b = [max(0, min(255, int(v))) for v in rgb[:3]]
    return f"{r:02X}{g:02X}{b:02X}"


def _set_alpha(clr_el: Any, alpha: float) -> None:
    for old in clr_el.findall(qn("a:alpha")):
        clr_el.remove(old)
    a = max(0.0, min(1.0, float(alpha)))
    if a < 0.999:
        al = etree.SubElement(clr_el, qn("a:alpha"))
        al.set("val", str(int(round(a * 100000))))


def _replace_fill_xml(sp_pr: Any, fill_builder: Any) -> None:
    for tag in _FILL_TAGS:
        for old in sp_pr.findall(qn(tag)):
            sp_pr.remove(old)
    new_fill = fill_builder()
    ln_el = sp_pr.find(qn("a:ln"))
    inserted = False
    for anchor in (qn("a:ln"), qn("a:effectLst"), qn("a:scene3d"), qn("a:sp3d"), qn("a:extLst")):
        node = sp_pr.find(anchor)
        if node is not None:
            node.addprevious(new_fill)
            inserted = True
            break
    if not inserted:
        sp_pr.append(new_fill)


def add_mask_overlay(
    slide: Any,
    left: float,
    top: float,
    width: float,
    height: float,
    *,
    mask: str = "rect",
    radius: float = 0.10,
    fill: RGB | None = None,
    alpha: float = 1.0,
    gradient: tuple[float, Sequence[GradientStop]] | None = None,
    line: RGB | None = None,
    line_pt: float = 1.0,
    name: str = "oa_mask_overlay",
) -> Any:
    """在指定框上叠加同形状的 colorMask / 渐变遮罩 / 描边（无文字）。"""
    shape = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    try:
        shape.name = name
    except Exception:  # noqa: BLE001
        pass
    apply_shape_mask(shape._element, mask, radius)
    sp_pr = shape._element.spPr
    if gradient:
        angle, stops = gradient

        def _build_grad() -> Any:
            grad = etree.Element(qn("a:gradFill"))
            grad.set("rotWithShape", "1")
            gs_lst = etree.SubElement(grad, qn("a:gsLst"))
            for pos, rgb, a in stops:
                p = max(0.0, min(1.0, float(pos)))
                gs = etree.SubElement(gs_lst, qn("a:gs"))
                gs.set("pos", str(int(round(p * 100000))))
                clr = etree.SubElement(gs, qn("a:srgbClr"))
                clr.set("val", _hex(rgb))
                _set_alpha(clr, float(a))
            lin = etree.SubElement(grad, qn("a:lin"))
            lin.set("ang", str(int(round((float(angle) % 360) * 60000))))
            lin.set("scaled", "1")
            return grad

        _replace_fill_xml(sp_pr, _build_grad)
    elif fill is not None:
        def _build_solid() -> Any:
            solid = etree.Element(qn("a:solidFill"))
            clr = etree.SubElement(solid, qn("a:srgbClr"))
            clr.set("val", _hex(fill))
            _set_alpha(clr, float(alpha))
            return solid

        _replace_fill_xml(sp_pr, _build_solid)
    else:
        shape.fill.background()

    if line is not None:
        shape.line.color.rgb = RGBColor(*line)
        shape.line.width = Pt(line_pt)
    else:
        shape.line.fill.background()
    return shape


def add_masked_picture(
    slide: Any,
    src: Any,
    left: float,
    top: float,
    width: float,
    height: float,
    *,
    mask: str = "roundRect",
    radius: float = 0.10,
    focus: tuple[float, float] = (0.5, 0.5),
    border: RGB | None = None,
    border_pt: float = 1.5,
    tint: RGB | None = None,
    tint_alpha: float = 0.14,
    scrim: tuple[float, Sequence[GradientStop]] | None = None,
    name: str = "oa_masked_picture",
) -> Any | None:
    """插入一张带蒙版的图片（cover 裁剪 + 预设几何 + 可选叠色/渐变/描边）。"""
    try:
        src_w, src_h = image_size(src)
        if hasattr(src, "seek"):
            src.seek(0)
        pic = slide.shapes.add_picture(
            src, Inches(left), Inches(top), width=Inches(width), height=Inches(height)
        )
    except Exception:  # noqa: BLE001
        return None
    try:
        pic.name = name
    except Exception:  # noqa: BLE001
        pass
    used_mask = apply_shape_mask(pic._element, mask, radius)
    set_picture_cover_crop(pic, src_w, src_h, width, height, focus)
    if tint is not None and tint_alpha > 0:
        add_mask_overlay(
            slide, left, top, width, height,
            mask=used_mask, radius=radius, fill=tint, alpha=tint_alpha,
            name="oa_mask_tint",
        )
    if scrim:
        add_mask_overlay(
            slide, left, top, width, height,
            mask=used_mask, radius=radius, gradient=scrim,
            name="oa_mask_scrim",
        )
    if border is not None:
        add_mask_overlay(
            slide, left, top, width, height,
            mask=used_mask, radius=radius, line=border, line_pt=border_pt,
            name="oa_mask_stroke",
        )
    return pic


def replace_picture_with_masked(
    slide: Any,
    old_pic: Any,
    src: Any,
    *,
    mask: str = "roundRect",
    radius: float = 0.10,
    focus: tuple[float, float] = (0.5, 0.5),
    border: RGB | None = None,
    border_pt: float = 1.5,
    tint: RGB | None = None,
    tint_alpha: float = 0.12,
    scrim: tuple[float, Sequence[GradientStop]] | None = None,
    name: str = "oa_brand_masked_photo",
) -> tuple[Any | None, tuple[float, float, float, float]]:
    """原位替换模板里的图片（保持 bbox 与 z-order），返回 (新图, (l,t,w,h))。"""
    try:
        left = float(old_pic.left) / 914400.0
        top = float(old_pic.top) / 914400.0
        width = float(old_pic.width) / 914400.0
        height = float(old_pic.height) / 914400.0
    except Exception:  # noqa: BLE001
        return None, (0.0, 0.0, 0.0, 0.0)
    el = old_pic._element
    parent = el.getparent()
    if parent is None:
        return None, (left, top, width, height)
    index = list(parent).index(el)
    parent.remove(el)
    pic = add_masked_picture(
        slide, src, left, top, width, height,
        mask=mask, radius=radius, focus=focus, border=border, border_pt=border_pt,
        tint=tint, tint_alpha=tint_alpha, scrim=scrim, name=name,
    )
    if pic is not None:
        parent = pic._element.getparent()
        if parent is not None:
            parent.remove(pic._element)
            # 放在原图片同一 z 序位置；叠加的蒙版/描边保持在新图上方。
            parent.insert(index, pic._element)
    return pic, (left, top, width, height)


def add_caption_pill(
    slide: Any,
    left: float,
    top: float,
    width: float,
    height: float,
    text: str,
    *,
    font_pt: float = 9.0,
    color: RGB = (255, 255, 255),
    fill: RGB = (20, 20, 20),
    fill_alpha: float = 0.62,
    line: RGB | None = None,
    align: Any = PP_ALIGN.CENTER,
    name: str = "oa_mask_caption",
) -> Any | None:
    """在图片上/旁边加一个小胶囊标签；不影响图片本身。"""
    if not str(text or "").strip():
        return None
    try:
        shape = add_mask_overlay(
            slide, left, top, width, height,
            mask="roundRect", radius=0.5, fill=fill, alpha=fill_alpha,
            line=line, line_pt=0.75 if line else 1.0, name=name,
        )
        tf = shape.text_frame
        tf.clear()
        tf.word_wrap = False
        tf.margin_left = Inches(0.05)
        tf.margin_right = Inches(0.05)
        tf.margin_top = 0
        tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.alignment = align
        run = p.add_run()
        run.text = str(text)
        run.font.size = Pt(font_pt)
        run.font.bold = True
        run.font.name = "Microsoft YaHei"
        run.font.color.rgb = RGBColor(*color)
        return shape
    except Exception:  # noqa: BLE001
        return None


def add_photo_ring(
    slide: Any,
    left: float,
    top: float,
    width: float,
    height: float,
    *,
    mask: str = "ellipse",
    radius: float = 0.1,
    line: RGB = (23, 138, 76),
    line_pt: float = 2.0,
    inset: float = -0.055,
    name: str = "oa_mask_ring",
) -> Any | None:
    """在图片外侧加一圈细描边（椭圆/圆角矩形等），做出高级徽章感。"""
    try:
        l, t, w, h = left + inset, top + inset, width - inset * 2, height - inset * 2
        return add_mask_overlay(
            slide, l, t, w, h, mask=mask, radius=radius, line=line, line_pt=line_pt, name=name
        )
    except Exception:  # noqa: BLE001
        return None