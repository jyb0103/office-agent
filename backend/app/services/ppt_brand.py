"""宣传类 PPT 的品牌锁合与实景图片蒙版编排（R84）。

- 学校宣传：在每页左上角加「校徽（椭圆蒙版）+ 校名」品牌锁合；封面用三联蒙版照片墙，
  章节页用单张蒙版实景卡，结尾页用校园映像卡；模板自带的无关图（笔记本/装饰图形）原位
  替换为无水印校园实景，并套 roundRect / ellipse 蒙版与文字渐变遮罩。
- 美食宣传（河南）：把路线页的通用火锅图原位替换为无品牌水印的胡辣汤实拍，套圆角蒙版。
- 通用能力：其它学校/机构可以通过 `assets/brands/<slug>/brand.json` 放入自己的 logo 与
  无水印实景照片；prompt 同时要求 Agent 没有本地品牌包时先联网找官方素材再传入图片页。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.dml.color import RGBColor
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from .ppt_masks import (
    RGB,
    add_caption_pill,
    add_masked_picture,
    add_mask_overlay,
    add_photo_ring,
    replace_picture_with_masked,
)

_ASSETS_DIR = Path(__file__).resolve().parent / "assets"
_DEFAULT_ACCENT: RGB = (23, 138, 76)
_DARK_TEXT: RGB = (30, 41, 59)
_MUTED_TEXT: RGB = (100, 116, 139)
_WHITE: RGB = (255, 255, 255)


def _brands_root() -> Path:
    return _ASSETS_DIR / "brands"


def _cuisine_root() -> Path:
    return _ASSETS_DIR / "cuisine"


def load_brand_packs() -> list[dict[str, Any]]:
    """读取本地品牌包；每个目录含 brand.json + logo + 无水印实景照片。"""
    packs: list[dict[str, Any]] = []
    root = _brands_root()
    if not root.is_dir():
        return packs
    for meta_path in sorted(root.glob("*/brand.json")):
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        base = meta_path.parent
        logo_rel = str(data.get("logo") or "").strip()
        logo_path = base / logo_rel if logo_rel else None
        photos: list[dict[str, Any]] = []
        for item in data.get("photos") or []:
            if not isinstance(item, dict):
                continue
            fp = base / str(item.get("file") or "").strip()
            if fp.is_file():
                photos.append(
                    {
                        "path": str(fp),
                        "caption": str(item.get("caption") or "").strip(),
                        "source": str(item.get("source") or "").strip(),
                        "credit": str(item.get("credit") or "").strip(),
                    }
                )
        packs.append(
            {
                "slug": base.name,
                "name": str(data.get("name") or "").strip(),
                "english": str(data.get("english") or "").strip(),
                "aliases": [str(a).strip() for a in (data.get("aliases") or []) if str(a).strip()],
                "accent_rgb": tuple(data.get("accent_rgb") or _DEFAULT_ACCENT)[:3],
                "logo_path": str(logo_path) if logo_path and logo_path.is_file() else "",
                "photos": photos,
            }
        )
    return packs


def find_brand_pack(text: str) -> dict[str, Any] | None:
    """按标题/正文命中本地品牌包（别名最长优先，避免短词误命中）。"""
    hay = str(text or "")
    if not hay.strip():
        return None
    low = hay.lower()
    best: tuple[int, dict[str, Any]] | None = None
    for pack in load_brand_packs():
        hits = [a for a in ([pack.get("name", "")] + list(pack.get("aliases") or [])) if a]
        for alias in sorted(set(hits), key=len, reverse=True):
            ok = alias.lower() in low if re.search(r"[A-Za-z]", alias) else alias in hay
            if ok:
                score = len(alias)
                if best is None or score > best[0]:
                    best = (score, pack)
                break
    return best[1] if best else None


def promo_kind(title: str, body: str = "", template_query: str = "") -> str:
    """判断宣传题材：school / food / scenic / ''（普通汇报不强行套宣传包装）。"""
    title_s = str(title or "")
    text = f"{title_s} {template_query} {str(body or '')[:1800]}"
    scores = {"school": 0, "food": 0, "scenic": 0}
    school_core = ("大学", "学院", "高校", "师范", "校园", "校训", "校徽")
    school_promo = ("宣传", "招生", "报考", "欢迎", "介绍", "风采", "名片", "概况")
    if any(k in title_s for k in school_core) or any(k in text for k in ("高校宣传", "学校介绍", "学院介绍", "大学宣传")):
        scores["school"] += 3
    scores["school"] += sum(1 for k in school_core if k in text)
    scores["school"] += sum(1 for k in school_promo if k in text)
    food_kw = ("美食", "餐饮", "菜系", "地方菜", "地方特色", "小吃", "味道", "豫菜", "胡辣汤", "烩面", "灌汤包", "水席")
    scores["food"] += sum(1 for k in food_kw if k in title_s) * 2 + sum(1 for k in food_kw if k in text)
    scenic_kw = ("旅游", "景区", "景点", "攻略", "风景", "美景", "文旅", "古城", "山水", "寻味")
    scores["scenic"] += sum(1 for k in scenic_kw if k in title_s) * 2 + sum(1 for k in scenic_kw if k in text)
    order = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    if order[0][1] < 3:
        return ""
    return order[0][0]


def _photo_by_caption(pack: dict[str, Any], caption: str) -> dict[str, Any] | None:
    photos = pack.get("photos") or []
    for ph in photos:
        if caption and caption in str(ph.get("caption") or ""):
            return ph
    return None


def _photo_or_first(pack: dict[str, Any], caption: str) -> dict[str, Any] | None:
    ph = _photo_by_caption(pack, caption)
    if ph:
        return ph
    photos = pack.get("photos") or []
    return photos[0] if photos else None


def _add_textbox(
    slide: Any,
    left: float,
    top: float,
    width: float,
    height: float,
    paragraphs: list[dict[str, Any]],
    *,
    align: Any = PP_ALIGN.LEFT,
    anchor: Any = MSO_ANCHOR.MIDDLE,
    name: str = "oa_brand_text",
) -> Any:
    tb = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(width), Inches(height))
    try:
        tb.name = name
    except Exception:  # noqa: BLE001
        pass
    tf = tb.text_frame
    tf.clear()
    tf.word_wrap = False
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    for i, spec in enumerate(paragraphs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_before = Pt(0)
        p.space_after = Pt(0)
        try:
            p.line_spacing = float(spec.get("line_spacing") or 1.0)
        except Exception:  # noqa: BLE001
            pass
        run = p.add_run()
        run.text = str(spec.get("text") or "")
        run.font.size = Pt(float(spec.get("size") or 10.0))
        run.font.bold = bool(spec.get("bold"))
        run.font.name = str(spec.get("font") or "Microsoft YaHei")
        run.font.color.rgb = RGBColor(*tuple(spec.get("color") or _DARK_TEXT))
    return tb


def _add_monogram(slide: Any, cx: float, cy: float, size: float, name: str, accent: RGB) -> None:
    """没有校徽图片时用主题字做中性单字徽章（不冒充官方校徽，仅作占位锁合）。"""
    char = re.sub(r"\s+", "", str(name or ""))[:1] or "校"
    left, top = cx - size / 2.0, cy - size / 2.0
    shape = add_mask_overlay(
        slide, left, top, size, size, mask="ellipse", fill=accent, alpha=1.0,
        name="oa_brand_monogram",
    )
    try:
        tf = shape.text_frame
        tf.clear()
        tf.word_wrap = False
        tf.margin_left = 0
        tf.margin_right = 0
        tf.margin_top = 0
        tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        run = p.add_run()
        run.text = char
        run.font.size = Pt(max(8.0, size * 32.0))
        run.font.bold = True
        run.font.name = "Microsoft YaHei"
        run.font.color.rgb = RGBColor(*_WHITE)
    except Exception:  # noqa: BLE001
        pass


def add_brand_lockup(
    slide: Any,
    pack: dict[str, Any],
    *,
    variant: str = "compact",
) -> bool:
    """在幻灯片左上角加「校徽/单字徽章 + 单位名称」品牌锁合；返回是否成功。"""
    name = str(pack.get("name") or "").strip()
    if not name:
        return False
    accent = tuple(pack.get("accent_rgb") or _DEFAULT_ACCENT)[:3]
    logo = str(pack.get("logo_path") or "")
    english = str(pack.get("english") or "").strip()
    n = max(2, len(re.sub(r"\s+", "", name)))
    if variant == "hero":
        x, y, h = 0.42, 0.30, 0.66
        font_pt = 15.0 if n <= 8 else max(11.0, 15.0 * 8.0 / n)
        logo_size = 0.44
        logo_x, logo_y = x + 0.08, y + (h - logo_size) / 2.0
        text_x = logo_x + logo_size + 0.10
        text_w = max(0.85, n * (font_pt / 72.0) + 0.10)
        w = min(3.35, max(2.08, (text_x - x) + text_w + 0.24))
        radius = 0.24
        text_w = max(0.80, x + w - text_x - 0.13)
        if english:
            paras = [
                {"text": name, "size": font_pt, "bold": True, "color": _DARK_TEXT, "line_spacing": 0.95},
                {"text": english, "size": 6.2, "bold": False, "color": _MUTED_TEXT, "font": "Arial", "line_spacing": 0.95},
            ]
        else:
            paras = [{"text": name, "size": font_pt, "bold": True, "color": _DARK_TEXT}]
        text_y, text_h = y + 0.03, h - 0.06
    else:
        x, y, h = 0.24, 0.27, 0.42
        font_pt = 7.5 if n <= 6 else max(5.8, 7.5 * 6.0 / n)
        logo_size = 0.29
        logo_x, logo_y = x + 0.04, y + (h - logo_size) / 2.0
        text_x = logo_x + logo_size + 0.07
        text_w = max(0.40, n * (font_pt / 72.0) + 0.04)
        w = min(1.10, (text_x - x) + text_w + 0.045)
        radius = 0.5
        text_w = max(0.36, x + w - text_x - 0.03)
        paras = [{"text": name, "size": font_pt, "bold": True, "color": (15, 23, 42)}]
        text_y, text_h = y + 0.015, h - 0.03
        english = ""

    # 白色半透明胶囊：浅底模板上不刺眼，深色/图片页上也保证可读。
    add_mask_overlay(
        slide, x, y, w, h, mask="roundRect", radius=radius,
        fill=_WHITE, alpha=0.97 if variant == "compact" else 0.92,
        line=accent, line_pt=0.9 if variant == "hero" else 0.75,
        name="oa_brand_pill",
    )
    if logo:
        add_masked_picture(
            slide, logo, logo_x, logo_y, logo_size, logo_size,
            mask="ellipse", radius=0.5, border=_WHITE, border_pt=1.0,
            name="oa_brand_logo",
        )
    else:
        _add_monogram(slide, logo_x + logo_size / 2.0, logo_y + logo_size / 2.0, logo_size, name, accent)
    _add_textbox(
        slide, text_x, text_y, text_w, text_h, paras,
        align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.MIDDLE, name="oa_brand_name",
    )
    return True


def _recursive_shape_text(sh: Any) -> str:
    """读取形状/组合内全部文字（模板页脚的「箭头 + 校名」常被包在 GROUP 里）。"""
    parts: list[str] = []
    try:
        if getattr(sh, "has_text_frame", False):
            parts.append(str(getattr(sh, "text", "") or ""))
        if getattr(sh, "shape_type", None) == MSO_SHAPE_TYPE.GROUP:
            for child in sh.shapes:
                parts.append(_recursive_shape_text(child))
    except Exception:  # noqa: BLE001
        pass
    return " ".join(p for p in parts if p)


def _prune_footer_in_tree(shapes: Any, names: set[str], slide_h: float) -> int:
    """递归清理模板页脚：组内文字 / 独立文字与底左孤儿箭头。"""
    removed = 0
    for sh in list(shapes):
        try:
            tree = sh._element.getparent()
        except Exception:  # noqa: BLE001
            tree = None
        if tree is None:
            continue
        try:
            is_group = getattr(sh, "shape_type", None) == MSO_SHAPE_TYPE.GROUP
        except Exception:  # noqa: BLE001
            is_group = False
        text = re.sub(r"\s+", "", _recursive_shape_text(sh))
        try:
            left = float(sh.left) / 914400.0
            top = float(sh.top) / 914400.0
            width = float(sh.width) / 914400.0
            height = float(sh.height) / 914400.0
        except Exception:  # noqa: BLE001
            left = top = width = height = -999.0
        # 只包含页脚的底部小组合可以整体移除；跨页装饰大组合则递归到子元素。
        if is_group and text and any(n in text for n in names) and top >= slide_h * 0.78 and top + height <= slide_h * 1.06:
            try:
                tree.remove(sh._element)
                removed += 1
                continue
            except Exception:  # noqa: BLE001
                pass
        if is_group:
            try:
                removed += _prune_footer_in_tree(sh.shapes, names, slide_h)
                continue
            except Exception:  # noqa: BLE001
                continue
        if top >= slide_h * 0.78 and text and any(n in text for n in names):
            try:
                tree.remove(sh._element)
                removed += 1
                continue
            except Exception:  # noqa: BLE001
                pass
        if (
            top >= slide_h * 0.88
            and left <= 0.6
            and 0.45 <= width <= 2.6
            and height <= 0.35
            and "LINE" in str(getattr(sh, "shape_type", ""))
        ):
            try:
                tree.remove(sh._element)
                removed += 1
            except Exception:  # noqa: BLE001
                pass
    return removed


def _remove_footer_brand(slide: Any, aliases: list[str], slide_h: float) -> int:
    """去掉模板底部重复的「校名」落款（含版式组合里的页脚），避免一页出现两次。"""
    names = {re.sub(r"\s+", "", a) for a in aliases if a}
    removed = _prune_footer_in_tree(slide.shapes, names, slide_h)
    try:
        removed += _prune_footer_in_tree(slide.slide_layout.shapes, names, slide_h)
    except Exception:  # noqa: BLE001
        pass
    return removed


def _clear_content_corner_ornament(slide: Any) -> int:
    """内容页左上角原本是给模板 LOGO 留的橙色方块装饰；品牌锁合启用后移除，
    避免白色校名胶囊里外露出半截装饰（只清版式里位于左上角的小型无文字组合）。"""
    removed = 0
    try:
        layout = slide.slide_layout
        layout_tree = layout.shapes._spTree
        for sh in list(layout.shapes):
            try:
                if getattr(sh, "is_placeholder", False):
                    continue
                l = float(sh.left) / 914400.0
                t = float(sh.top) / 914400.0
                w = float(sh.width) / 914400.0
                h = float(sh.height) / 914400.0
                text = _recursive_shape_text(sh).strip()
            except Exception:  # noqa: BLE001
                continue
            if text or w > 1.45 or h > 1.30:
                continue
            if -0.15 <= l <= 0.25 and -0.10 <= t <= 0.40 and l + w <= 1.35 and t + h <= 1.30:
                el = sh._element
                if el.getparent() is layout_tree:
                    layout_tree.remove(el)
                    removed += 1
    except Exception:  # noqa: BLE001
        pass
    return removed


def _add_caption_card(
    slide: Any,
    photo_path: str,
    left: float,
    top: float,
    width: float,
    height: float,
    caption: str,
    *,
    mask: str = "roundRect",
    radius: float = 0.09,
    border: RGB = _WHITE,
    border_pt: float = 1.6,
    font_pt: float = 8.5,
    scrim: bool = True,
    name: str = "oa_brand_photo_card",
) -> bool:
    if not photo_path:
        return False
    grad = None
    if scrim:
        grad = (
            90.0,
            [
                (0.0, (10, 16, 24), 0.0),
                (0.52, (10, 16, 24), 0.04),
                (1.0, (10, 16, 24), 0.74),
            ],
        )
    pic = add_masked_picture(
        slide, photo_path, left, top, width, height,
        mask=mask, radius=radius, border=border, border_pt=border_pt,
        scrim=grad, name=name,
    )
    if pic is None:
        return False
    if caption:
        pill_w = min(max(0.62, width - 0.2), max(0.68, 0.155 * len(caption) + 0.30))
        add_caption_pill(
            slide, left + 0.10, top + height - 0.33, pill_w, 0.235, caption,
            font_pt=font_pt, fill=(15, 23, 42), fill_alpha=0.66,
            align=PP_ALIGN.CENTER, name="oa_brand_photo_caption",
        )
    return True


def _iter_top_pictures(slide: Any) -> list[Any]:
    out: list[Any] = []
    for sh in slide.shapes:
        try:
            if sh.shape_type == MSO_SHAPE_TYPE.PICTURE:
                out.append(sh)
        except Exception:  # noqa: BLE001
            continue
    return out


def _has_blip(sh: Any) -> bool:
    try:
        return bool(sh._element.findall(".//" + qn("a:blip")))
    except Exception:  # noqa: BLE001
        return False


def _slide_elements(slide: Any) -> list[Any]:
    return list(slide.shapes._spTree)


def _add_card_at_bbox(
    slide: Any,
    photo_path: str,
    left: float,
    top: float,
    width: float,
    height: float,
    caption: str,
    *,
    mask: str = "roundRect",
    radius: float = 0.07,
    border: RGB = _WHITE,
    border_pt: float = 1.8,
    font_pt: float = 9.0,
    scrim: bool = True,
    caption_at: str = "bottom",
) -> list[Any] | None:
    """在指定 bbox 生成带蒙版/图注的实景卡，返回新增的 OOXML 元素（用于精确回插 z 序）。"""
    tree = slide.shapes._spTree
    n_before = len(tree)
    ok = _add_caption_card(
        slide, photo_path, left, top, width, height, caption,
        mask=mask, radius=radius, border=border, border_pt=border_pt,
        font_pt=font_pt, scrim=scrim,
    )
    if not ok:
        return None
    # 新形状总是 append 到 spTree 末尾：按长度切片比用 id() 比较 lxml 代理可靠。
    new_els = list(tree)[n_before:]
    if caption and caption_at == "top":
        # 默认图注在底部；需要放顶部时把最后新建的胶囊标签挪到图片上方。
        try:
            pill = next((sh for sh in slide.shapes if str(sh.name) == "oa_brand_photo_caption"), None)
            if pill is not None:
                pill.top = Inches(top + 0.10)
                pill.left = Inches(left + 0.10)
        except Exception:  # noqa: BLE001
            pass
    return new_els or None


def _move_elements_before(parent: Any, old_el: Any, new_els: list[Any]) -> bool:
    try:
        idx = list(parent).index(old_el)
    except Exception:  # noqa: BLE001
        return False
    for off, el in enumerate(new_els):
        try:
            cur = el.getparent()
            if cur is not None:
                cur.remove(el)
            parent.insert(idx + off, el)
        except Exception:  # noqa: BLE001
            continue
    try:
        if old_el.getparent() is parent:
            parent.remove(old_el)
    except Exception:  # noqa: BLE001
        pass
    return True


def _replace_z_preserved(slide: Any, old_shape: Any, photo_path: str, caption: str, **kw: Any) -> tuple[bool, tuple[float, float, float, float]]:
    """用实景蒙版卡替换任意顶层形状/组合，保持原 z 序与原 bbox。"""
    try:
        left = float(old_shape.left) / 914400.0
        top = float(old_shape.top) / 914400.0
        width = float(old_shape.width) / 914400.0
        height = float(old_shape.height) / 914400.0
    except Exception:  # noqa: BLE001
        return False, (0.0, 0.0, 0.0, 0.0)
    new_els = _add_card_at_bbox(slide, photo_path, left, top, width, height, caption, **kw)
    if not new_els:
        return False, (left, top, width, height)
    old_el = old_shape._element
    parent = old_el.getparent()
    if parent is None:
        return False, (left, top, width, height)
    ok = _move_elements_before(parent, old_el, new_els)
    return ok, (left, top, width, height)


def _remove_shape(el: Any) -> bool:
    try:
        parent = el.getparent()
        if parent is not None:
            parent.remove(el)
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


def enhance_school_deck(
    prs: Any,
    slide_layouts: list[str],
    pack: dict[str, Any],
    *,
    slide_w: float,
    slide_h: float,
) -> dict[str, Any]:
    """学校宣传增强：左上角品牌锁合 + 校园实景蒙版照片墙 + 模板图替换。"""
    stats: dict[str, Any] = {
        "lockups": 0,
        "footer_removed": 0,
        "photos_replaced": 0,
        "photo_cards": 0,
        "masks": [],
    }
    name = str(pack.get("name") or "")
    aliases = [name] + list(pack.get("aliases") or [])
    accent = tuple(pack.get("accent_rgb") or _DEFAULT_ACCENT)[:3]
    photos = list(pack.get("photos") or [])
    if not name:
        return stats
    slides = list(prs.slides)
    total = len(slides)
    section_no = 0

    for i, slide in enumerate(slides):
        layout = slide_layouts[i] if i < len(slide_layouts) else ""
        if i == 0 and not layout:
            layout = "cover"
        if i == total - 1 and not layout and i > 0:
            layout = "closing"

        stats["footer_removed"] += _remove_footer_brand(slide, aliases, slide_h)
        variant = "hero" if layout in ("cover", "section", "closing") else "compact"
        if variant == "compact":
            _clear_content_corner_ornament(slide)
        if add_brand_lockup(slide, pack, variant=variant):
            stats["lockups"] += 1

        if layout == "cover" and i == 0 and photos:
            picks: list[dict[str, Any]] = []
            for cap in ("图书馆", "南大门", "春满周师"):
                ph = _photo_by_caption(pack, cap)
                if ph and ph not in picks:
                    picks.append(ph)
            for ph in photos:
                if ph not in picks:
                    picks.append(ph)
            picks = picks[:3]
            if picks:
                cw, ch, gap, x0, y0 = 2.0, 1.24, 0.14, 5.55, 5.36
                # 避免照片墙压到右侧/底部边缘：按实际宽度微调
                if x0 + 3 * cw + 2 * gap > slide_w - 0.45:
                    cw = max(1.35, (slide_w - 0.45 - x0 - 2 * gap) / 3.0)
                for j, ph in enumerate(picks):
                    ok = _add_caption_card(
                        slide, ph["path"], x0 + j * (cw + gap), y0, cw, ch,
                        str(ph.get("caption") or ""),
                        mask="roundRect", radius=0.10, border=_WHITE, border_pt=1.6, font_pt=8.3,
                    )
                    if ok:
                        stats["photo_cards"] += 1
                        stats["masks"].append({"slide": i + 1, "mask": "roundRect", "role": "cover_ribbon"})
        elif layout == "section" and photos:
            ph = photos[section_no % len(photos)]
            section_no += 1
            ok = _add_caption_card(
                slide, ph["path"], 7.70, 4.92, 4.42, 1.52,
                f"校园映像 · {ph.get('caption') or ''}".strip(" ·"),
                mask="roundRect", radius=0.09, border=_WHITE, border_pt=1.8, font_pt=9.0,
            )
            if ok:
                stats["photo_cards"] += 1
                stats["masks"].append({"slide": i + 1, "mask": "roundRect", "role": "section_card"})
        elif layout == "closing" and photos:
            ph = _photo_by_caption(pack, "至善会堂") or _photo_or_first(pack, "图书馆") or photos[0]
            ok = _add_caption_card(
                slide, ph["path"], 1.76, 4.62, 3.05, 1.68,
                f"{name} · 校园映像",
                mask="roundRect", radius=0.10, border=_WHITE, border_pt=1.8, font_pt=9.0,
            )
            if ok:
                stats["photo_cards"] += 1
                stats["masks"].append({"slide": i + 1, "mask": "roundRect", "role": "closing_card"})
        elif layout not in ("cover", "toc", "section", "closing"):
            # 内容页（含 quote/statement）：把模板自带的通用图/电路板/办公图换成校园实景并套蒙版。
            for pic in sorted(_iter_top_pictures(slide), key=lambda p: float(p.width) * float(p.height), reverse=True):
                try:
                    if str(pic.name or "").startswith(("oa_", "图标")):
                        continue
                    l = float(pic.left) / 914400.0
                    t = float(pic.top) / 914400.0
                    w = float(pic.width) / 914400.0
                    h = float(pic.height) / 914400.0
                except Exception:  # noqa: BLE001
                    continue
                area = w * h
                if area < 1.4:
                    continue
                cx = (l + w / 2.0) / max(1e-6, slide_w)
                # 右侧竖版大图 → 校园实景（春满周师）
                if l > slide_w * 0.52 and h >= 2.2 and w >= 2.0:
                    ph = _photo_or_first(pack, "春满周师")
                    if not ph:
                        continue
                    grad = (
                        90.0,
                        [
                            (0.0, (10, 16, 24), 0.0),
                            (0.62, (10, 16, 24), 0.02),
                            (1.0, (10, 16, 24), 0.72),
                        ],
                    )
                    pic2, box = replace_picture_with_masked(
                        slide, pic, ph["path"], mask="roundRect", radius=0.065,
                        focus=(0.5, 0.5), border=_WHITE, border_pt=2.0,
                        tint=accent, tint_alpha=0.04, scrim=grad,
                    )
                    if pic2 is not None:
                        stats["photos_replaced"] += 1
                        stats["masks"].append({"slide": i + 1, "mask": "roundRect", "role": "content_feature"})
                        add_caption_pill(
                            slide, box[0] + 0.16, box[1] + box[3] - 0.50,
                            min(box[2] - 0.32, 1.55), 0.30,
                            f"{ph.get('caption') or '校园映像'}",
                            font_pt=9.3, fill=(15, 23, 42), fill_alpha=0.68,
                            name="oa_brand_feature_caption",
                        )
                # 居中方形图 → 圆形校徽式实景（图书馆）
                elif 0.34 <= cx <= 0.66 and 0.9 <= w <= 2.35 and 0.9 <= h <= 2.35:
                    ph = _photo_or_first(pack, "图书馆")
                    if not ph:
                        continue
                    pic2, box = replace_picture_with_masked(
                        slide, pic, ph["path"], mask="ellipse", radius=0.5,
                        focus=(0.5, 0.5), border=_WHITE, border_pt=2.2,
                        tint=None, scrim=None,
                    )
                    if pic2 is not None:
                        stats["photos_replaced"] += 1
                        stats["masks"].append({"slide": i + 1, "mask": "ellipse", "role": "content_medallion"})
                        add_photo_ring(
                            slide, box[0], box[1], box[2], box[3],
                            mask="ellipse", line=accent, line_pt=2.1, inset=-0.055,
                        )
                        cap_w = min(1.75, box[2] + 0.35)
                        add_caption_pill(
                            slide, box[0] + (box[2] - cap_w) / 2.0, box[1] + box[3] + 0.13,
                            cap_w, 0.30, "周师图书馆",
                            font_pt=9.2, color=accent, fill=_WHITE, fill_alpha=0.94,
                            line=accent, name="oa_brand_medallion_caption",
                        )
                # 其它未被模板占位规则覆盖的通用图（如左下电路板/办公图）→ 校园实景蒙版卡
                elif area >= 1.4 and w >= 1.6 and h >= 1.0:
                    fallback_caps = ("南大门", "至善会堂", "春满周师", "图书馆")
                    ph = None
                    for cap in fallback_caps:
                        cand = _photo_or_first(pack, cap)
                        if cand:
                            ph = cand
                            break
                    if not ph:
                        continue
                    pic2, box = replace_picture_with_masked(
                        slide, pic, ph["path"], mask="roundRect", radius=0.07,
                        focus=(0.5, 0.5), border=_WHITE, border_pt=2.0,
                        tint=None, scrim=(
                            90.0,
                            [
                                (0.0, (10, 16, 24), 0.0),
                                (0.60, (10, 16, 24), 0.02),
                                (1.0, (10, 16, 24), 0.66),
                            ],
                        ),
                    )
                    if pic2 is not None:
                        stats["photos_replaced"] += 1
                        stats["masks"].append({"slide": i + 1, "mask": "roundRect", "role": "content_fallback"})
                        cap_text = str(ph.get("caption") or "校园映像")
                        if len(cap_text) > 8:
                            cap_text = "周师校园"
                        add_caption_pill(
                            slide, box[0] + 0.14, box[1] + box[3] - 0.40,
                            min(box[2] - 0.28, max(0.95, 0.18 * len(cap_text) + 0.40)), 0.28,
                            cap_text, font_pt=8.8, fill=(15, 23, 42), fill_alpha=0.68,
                            name="oa_brand_feature_caption",
                        )
    return stats


_HENAN_DISHES: list[tuple[str, str, str]] = [
    ("hulatang", "逍遥胡辣汤 · 周口西华", "hulatang.jpg"),
    ("huimian", "郑州烩面 · 羊骨白汤", "huimian.jpg"),
    ("xiaolongbao", "开封小笼包 · 灌汤流油", "xiaolongbao.jpg"),
    ("shuixi", "洛阳水席 · 牡丹燕菜", "shuixi.jpg"),
    ("daokou", "道口烧鸡 · 安阳滑县", "daokou.jpg"),
]


def _slide_heading(slide: Any) -> str:
    """取页面顶部主标题（优先最靠上的短文本），避免正文里顺带提到别的菜名导致配图错位。"""
    heads: list[tuple[float, int, str]] = []
    for sh in slide.shapes:
        try:
            t = float(sh.top) / 914400.0
        except Exception:  # noqa: BLE001
            t = 99.0
        txt = re.sub(r"\s+", " ", _recursive_shape_text(sh)).strip()
        if txt and t < 1.45 and 3 <= len(txt) <= 60:
            heads.append((t, -len(txt), txt))
    if not heads:
        return ""
    heads.sort(key=lambda x: (round(x[0], 1), x[1]))
    return heads[0][2]


def _henan_dish_for(text: str, index: int, total: int) -> tuple[str, str, str]:
    """按页标题挑对应的河南名吃素材；标题无明确菜名时按页位轮换。"""
    s = str(text or "")
    if "速查" in s or "一张表" in s or "吃遍河南" in s:
        return _HENAN_DISHES[3]
    if "五个坐标" in s or "路线" in s or "走遍" in s:
        return _HENAN_DISHES[0]
    keys = [
        (("胡辣汤", "逍遥镇", "西华"), _HENAN_DISHES[0]),
        (("烩面", "合记", "萧记", "方城"), _HENAN_DISHES[1]),
        (("小笼包", "灌汤包", "第一楼"), _HENAN_DISHES[2]),
        (("水席", "燕菜", "真不同"), _HENAN_DISHES[3]),
        (("烧鸡", "道口", "义兴张"), _HENAN_DISHES[4]),
    ]
    for words, item in keys:
        if any(w in s for w in words):
            return item
    if index == 0 or index == total - 1:
        return _HENAN_DISHES[0]
    if "最老" in s or "一碗面" in s:
        return _HENAN_DISHES[1]
    return _HENAN_DISHES[index % len(_HENAN_DISHES)]


def _delete_inner_blips(group: Any) -> int:
    """删除组合内部的模板照片元素（保留组合中的文字卡片与装饰）。"""
    removed = 0
    try:
        for el in list(group._element.iter(qn("p:pic"))):
            if el.findall(".//" + qn("a:blip")):
                if _remove_shape(el):
                    removed += 1
    except Exception:  # noqa: BLE001
        pass
    return removed


def enhance_food_deck(
    prs: Any,
    slide_layouts: list[str],
    *,
    slide_w: float,
    slide_h: float,
    title: str = "",
    body: str = "",
    template_query: str = "",
) -> dict[str, Any]:
    """河南美食宣传增强：逐页把模板里的西餐/通用图换成无水印河南名吃实拍，
    套圆角蒙版、白/黄描边、底部渐变遮罩与图注胶囊；带文字卡的组合只换背景图、保留文字卡。"""
    stats: dict[str, Any] = {"photos_replaced": 0, "photo_cards": 0, "masks": [], "dishes": []}
    text = f"{title} {template_query} {str(body or '')[:1600]}"
    if not any(k in text for k in ("河南", "中原", "豫菜", "胡辣汤", "烩面", "逍遥镇", "周口")):
        return stats
    root = _cuisine_root() / "henan"
    if not (root / "hulatang.jpg").is_file():
        return stats
    yellow = (247, 190, 20)
    slides = list(prs.slides)
    total = len(slides)
    for i, slide in enumerate(slides):
        slide_text = " ".join(_recursive_shape_text(sh) for sh in slide.shapes) + f" {title}"
        heading = _slide_heading(slide)
        dish_key, caption, fname = _henan_dish_for(heading or slide_text, i, total)
        asset = root / fname
        if not asset.is_file():
            asset = root / "hulatang.jpg"
        cur_layout = slide_layouts[i] if i < len(slide_layouts) else ""
        is_gallery = "图集" in slide_text or "实拍镜头" in slide_text or cur_layout == "gallery"
        photo_seq = 0
        # 只处理带图片填充的顶层组合/图片，跳过已由引擎生成的 oa_ 形状与图标
        candidates: list[Any] = []
        for sh in slide.shapes:
            if str(sh.name or "").startswith(("oa_", "图标")):
                continue
            if not _has_blip(sh):
                continue
            try:
                l = float(sh.left) / 914400.0
                t = float(sh.top) / 914400.0
                w = float(sh.width) / 914400.0
                h = float(sh.height) / 914400.0
            except Exception:  # noqa: BLE001
                continue
            if w < 1.2 or h < 1.0 or w * h < 2.2:
                continue
            candidates.append((w * h, sh, l, t, w, h))
        if len(candidates) >= 2:
            is_gallery = True  # 同页多张图按名吃轮换，避免一页重复同一张
        for area, sh, l, t, w, h in sorted(candidates, key=lambda x: x[0], reverse=True):
            # 图集/多图页按顺序轮换名吃（从烩面、小笼包开始，契合“面食/名吃版图”主题）
            if is_gallery:
                dish_key, caption, fname = _HENAN_DISHES[(photo_seq + 1) % len(_HENAN_DISHES)]
                asset = root / fname
                if not asset.is_file():
                    asset = root / "hulatang.jpg"
                photo_seq += 1
            off_slide = t < -0.25 or t + h > slide_h + 0.25 or l < -0.25 or l + w > slide_w + 0.25
            if off_slide:
                # 封面/结尾的大型装饰组合：只取可见区域重建一张大图卡（原组合常延伸出画布）
                if i == 0:
                    fx, fy = max(slide_w * 0.54, 7.25), 0.42
                    fw, fh = min(5.55, slide_w - fx - 0.42), min(5.62, slide_h - 1.25)
                elif i == total - 1:
                    fx, fy = max(slide_w * 0.55, 7.35), 0.58
                    fw, fh = min(5.40, slide_w - fx - 0.42), min(5.05, slide_h - 1.55)
                elif i <= 2 and l < 0.1 and t < 0.1 and w >= 4.0 and h >= 4.5:
                    # 目录页左上角装饰大图（常延伸到画布外并压住“目录”标题）：缩成左上角小蒙版卡
                    fx, fy, fw, fh = 0.34, 0.30, 2.65, 2.36
                else:
                    fx, fy = max(0.3, min(l, slide_w - 6.0)), max(0.25, t)
                    fw, fh = min(w, slide_w - fx - 0.35), min(h, slide_h - fy - 0.35)
                cap = caption if i == 0 else "河南味道 · 中原烟火"
                new_els = _add_card_at_bbox(
                    slide, str(asset), fx, fy, fw, fh, cap,
                    mask="roundRect", radius=0.09, border=yellow, border_pt=3.2,
                    font_pt=9.6, scrim=True,
                )
                if new_els:
                    # 保持原组合的 z 序（替换掉会延伸到画布外的大装饰组合）
                    old_el = sh._element
                    parent = old_el.getparent()
                    if parent is not None:
                        try:
                            idx0 = list(parent).index(old_el)
                            for off, el in enumerate(new_els):
                                cur = el.getparent()
                                if cur is not None:
                                    cur.remove(el)
                                parent.insert(idx0 + off, el)
                            parent.remove(old_el)
                        except Exception:  # noqa: BLE001
                            pass
                    stats["photos_replaced"] += 1
                    stats["photo_cards"] += 1
                    stats["masks"].append({"slide": i + 1, "mask": "roundRect", "role": "food_cover" if i == 0 else "food_closing"})
                    stats["dishes"].append({"slide": i + 1, "dish": dish_key})
                continue

            is_group = getattr(sh, "shape_type", None) == MSO_SHAPE_TYPE.GROUP
            group_text = re.sub(r"\s+", "", _recursive_shape_text(sh)) if is_group else ""
            # 目录页左上角的大装饰组合照片（带圆环、延伸到画布外或覆盖标题区）：缩成左上角小图卡
            if is_group and i <= 2 and l <= 0.35 and t <= 0.35 and w >= 4.0 and h >= 4.5:
                new_els = _add_card_at_bbox(
                    slide, str(asset), 0.34, 0.30, 2.65, 2.36, caption,
                    mask="roundRect", radius=0.09, border=yellow, border_pt=3.0,
                    font_pt=8.6, scrim=True,
                )
                if new_els:
                    old_el = sh._element
                    parent = old_el.getparent()
                    if parent is not None:
                        try:
                            idx0 = list(parent).index(old_el)
                            for off, el in enumerate(new_els):
                                cur = el.getparent()
                                if cur is not None:
                                    cur.remove(el)
                                parent.insert(idx0 + off, el)
                            parent.remove(old_el)
                        except Exception:  # noqa: BLE001
                            pass
                    stats["photos_replaced"] += 1
                    stats["photo_cards"] += 1
                    stats["masks"].append({"slide": i + 1, "mask": "roundRect", "role": "food_toc_corner"})
                    stats["dishes"].append({"slide": i + 1, "dish": dish_key})
                continue
            if is_group and len(group_text) > 10 and area >= 24:
                # 文字卡片叠在照片上的模板页：新实景图垫到组合下方，再删掉组合里的旧照片
                new_els = _add_card_at_bbox(
                    slide, str(asset), l, t, w, h, "",
                    mask="roundRect", radius=0.06, border=_WHITE, border_pt=1.6,
                    font_pt=8.8, scrim=False,
                )
                if new_els:
                    g_el = sh._element
                    parent = g_el.getparent()
                    if parent is not None:
                        try:
                            idx0 = list(parent).index(g_el)
                            for off, el in enumerate(new_els):
                                cur = el.getparent()
                                if cur is not None:
                                    cur.remove(el)
                                parent.insert(idx0 + off, el)
                        except Exception:  # noqa: BLE001
                            pass
                    _delete_inner_blips(sh)
                    stats["photos_replaced"] += 1
                    stats["masks"].append({"slide": i + 1, "mask": "roundRect", "role": "food_background"})
                    stats["dishes"].append({"slide": i + 1, "dish": dish_key})
                continue

            # 纯照片组合或顶层图片：整块换成一张无水印名吃蒙版卡
            if is_group and len(group_text) > 10:
                # 小尺寸文字卡里的小照片不动（避免把卡片里的小图标替换成大图）
                continue
            border = yellow if (i == 0 or i == total - 1) else _WHITE
            ok, _box = _replace_z_preserved(
                slide, sh, str(asset), caption,
                mask="roundRect", radius=0.075, border=border, border_pt=2.6 if border is yellow else 1.9,
                font_pt=9.2, scrim=True,
            )
            if ok:
                stats["photos_replaced"] += 1
                stats["photo_cards"] += 1
                stats["masks"].append({"slide": i + 1, "mask": "roundRect", "role": "food_card"})
                stats["dishes"].append({"slide": i + 1, "dish": dish_key})
    return stats


def enhance_promo_deck(
    prs: Any,
    slide_layouts: list[str],
    *,
    title: str,
    body: str = "",
    template_query: str = "",
) -> dict[str, Any]:
    """按题材分派宣传增强；普通汇报原样返回。"""
    try:
        slide_w = float(prs.slide_width) / 914400.0
        slide_h = float(prs.slide_height) / 914400.0
    except Exception:  # noqa: BLE001
        slide_w, slide_h = 13.333, 7.5
    kind = promo_kind(title, body, template_query)
    result: dict[str, Any] = {"promo_kind": kind}
    if kind == "school":
        pack = find_brand_pack(f"{title} {template_query} {str(body or '')[:1600]}")
        if pack:
            result.update(enhance_school_deck(prs, slide_layouts, pack, slide_w=slide_w, slide_h=slide_h))
            result["brand"] = pack.get("name") or ""
            result["brand_logo"] = bool(pack.get("logo_path"))
    elif kind == "food":
        result.update(
            enhance_food_deck(
                prs, slide_layouts, slide_w=slide_w, slide_h=slide_h,
                title=title, body=body, template_query=template_query,
            )
        )
    return result