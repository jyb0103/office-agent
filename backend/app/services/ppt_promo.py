"""PPT 图片杂志风渲染器：按本次输入动态抽取主体、检索素材并生成版式。

不区分任何题材类别，也不读取本地品牌/菜系素材包；主体、维度标签、照片、
标识与配色均来自当次输入与在线检索首图取色。渲染侧只负责版式、蒙版、
字号下限（正文不低于 13.5pt、标题 26pt+、KPI 40pt+）、同页去重与图文语义匹配。
"""

from __future__ import annotations

import contextvars
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt
from pptx.oxml.ns import qn

from .ppt_masks import add_masked_picture, add_mask_overlay, style_dna, style_index, style_names
from .ppt_brand import build_topic_profile, profile_palette

EMU = 914400
SLIDE_W = 13.333
SLIDE_H = 7.5
FONT = "Microsoft YaHei"
ASSETS = Path(__file__).resolve().parent / "assets"
_CURRENT_CFG: contextvars.ContextVar[Any] = contextvars.ContextVar("ppt_promo_cfg", default=None)


@dataclass
class Photo:
    path: Path
    caption: str
    keywords: tuple[str, ...] = ()
    group: str = ""
    strong_scene: bool = False
    source: str = ""


@dataclass
class PromoTheme:
    name: str
    english: str
    title: str
    primary: tuple[int, int, int]
    dark: tuple[int, int, int]
    accent: tuple[int, int, int]
    bg: tuple[int, int, int]
    ink: tuple[int, int, int]
    muted: tuple[int, int, int]
    tint: tuple[int, int, int]
    photos: list[Photo] = field(default_factory=list)
    logo: Path | None = None
    tags: list[str] = field(default_factory=list)
    closing: str = ""
    source: str = ""
    queries: list[str] = field(default_factory=list)
    seed: int = 0
    style: str = "swiss_editorial"
    dna: dict[str, Any] = field(default_factory=dict)
    _usage: dict[str, int] = field(default_factory=dict, repr=False)
    _last_page: dict[str, int] = field(default_factory=dict, repr=False)
    _current_page: int = field(default=-1, repr=False)
    _page_paths: set[str] = field(default_factory=set, repr=False)
    _last_card_variant: dict[int, str] = field(default_factory=dict, repr=False)

    def begin_page(self, page_idx: int) -> None:
        """开始渲染新的一页：同页去重，跨页按使用次数与最近使用页均衡轮换。"""
        self._current_page = page_idx
        self._page_paths = set()

    def _fallback_photos(self) -> list[Photo]:
        """无明确语义命中时的通用候选：优先使用带维度分组的主图。"""
        grouped = [p for p in self.photos if p.group and p.group != self.name]
        return grouped or list(self.photos)

    def _pick(self, candidates: list[Photo], fallback_index: int, *, relevance: bool = False) -> Photo:
        base = list(self.photos) if relevance else self._fallback_photos()
        unused = [p for p in base if str(p.path) not in self._page_paths] or base
        cand_unused = [p for p in candidates if str(p.path) not in self._page_paths]
        pool = cand_unused if (relevance and cand_unused) else unused

        def sort_key(item: tuple[int, Photo]) -> tuple[int, int, int]:
            pos, photo = item
            key = str(photo.path)
            used = self._usage.get(key, 0)
            gap = self._current_page - self._last_page.get(key, -999)
            order = (pos - fallback_index) % max(1, len(self.photos))
            return (used, -gap, order)

        picked = sorted(enumerate(pool), key=sort_key)[0][1]
        key = str(picked.path)
        self._usage[key] = self._usage.get(key, 0) + 1
        self._last_page[key] = self._current_page
        self._page_paths.add(key)
        return picked

    def pick_photos(self, text: str, count: int) -> list[Photo]:
        """为拼贴/多图区挑选多张互不相同的照片，并同步累计使用次数。"""
        picks: list[Photo] = []
        for i in range(count):
            photo = self.photo_for(text, i)
            if photo.path not in [p.path for p in picks]:
                picks.append(photo)
            else:
                remaining = [p for p in self.photos if p.path not in [x.path for x in picks]]
                if not remaining:
                    break
                picks.append(self._pick(remaining, i))
        return picks

    def _photo_terms(self, photo: Photo) -> list[str]:
        terms = [t for t in (photo.caption, photo.group) if t]
        terms.extend(str(k) for k in (photo.keywords or ()) if k)
        return [t for t in dict.fromkeys(terms) if len(t) >= 2]

    def _photo_match_score(self, photo: Photo, text: str) -> int:
        hay = str(text or "")
        if not hay:
            return 0
        terms = self._photo_terms(photo)
        scores = [len(t) for t in terms if t in hay]
        return max(scores) if scores else 0

    def related_photos(self, text: str) -> list[Photo]:
        """返回文本命中的主题实拍候选（可能为空，不消耗使用次数）。

        按命中关键词长度从长到短排序：同页里精准命中主体/维度的图先用，
        但仍保留其他命中图供同一专题页/图集页继续取第二张。
        """
        scored = [(self._photo_match_score(p, text), i, p) for i, p in enumerate(self.photos)]
        scored = [item for item in scored if item[0] > 0]
        if not scored:
            return []
        return [p for _score, _i, p in sorted(scored, key=lambda x: (-x[0], x[1]))]

    def focus_match(self, text: str) -> str:
        """识别一页是否只聚焦于同一个维度/对象；命中多个维度返回空串走普通多卡页。"""
        hay = str(text or "")
        best_by_group: dict[str, int] = {}
        for photo in self.photos:
            group = str(photo.group or photo.caption or "").strip()
            if not group or group == self.name:
                continue
            score = self._photo_match_score(photo, hay)
            if score > 0:
                best_by_group[group] = max(best_by_group.get(group, 0), score)
        if len(best_by_group) != 1:
            return ""
        group, score = next(iter(best_by_group.items()))
        return group if score >= 2 else ""

    def photo_for_related(self, text: str, fallback_index: int = 0) -> Photo | None:
        """只从语义命中的候选里选图；本页已用完或无命中时返回 None，避免硬贴无关图。"""
        candidates = [
            photo for photo in self.related_photos(text)
            if str(photo.path) not in self._page_paths
        ]
        if not candidates:
            return None
        return self._pick(candidates, fallback_index, relevance=True)

    def photo_for(self, text: str, fallback_index: int = 0) -> Photo:
        if not self.photos:
            raise RuntimeError("no photos")
        related = self.related_photos(text)
        if related:
            return self._pick(related, fallback_index, relevance=True)
        return self._pick(self._fallback_photos(), fallback_index)


def _theme_from_profile(profile: dict[str, Any]) -> PromoTheme:
    pal = profile_palette(profile)
    photos: list[Photo] = []
    for ph in profile.get("photos") or []:
        fp = Path(str(ph.get("path") or ""))
        if not fp.is_file():
            continue
        photos.append(
            Photo(
                path=fp,
                caption=str(ph.get("caption") or "").strip(),
                keywords=tuple(str(k) for k in (ph.get("keywords") or []) if str(k).strip()),
                group=str(ph.get("group") or "").strip(),
                strong_scene=bool(ph.get("strong_scene")),
                source=str(ph.get("source") or "").strip(),
            )
        )
    logo_raw = str(profile.get("logo_path") or "").strip()
    logo = Path(logo_raw) if logo_raw and Path(logo_raw).is_file() else None
    name = str(profile.get("name") or profile.get("subject") or "").strip()
    english = str(profile.get("english") or "").strip()
    tags = [str(t).strip() for t in (profile.get("tags") or profile.get("aspects") or []) if str(t).strip()]
    if not tags:
        tags = [t for t in (x.get("caption") or "" for x in photos) if t and t != name][:3]
    closing = str(profile.get("closing") or "").strip() or (f"谢谢 · {name}" if name else "谢谢")
    signature = "|".join([name, str(profile.get("title") or ""), *tags, *[str(q) for q in (profile.get("queries") or [])]])
    seed = sum((i + 1) * ord(ch) for i, ch in enumerate(signature)) % 100003
    # 15 套风格 DNA 由输入哈希稳定轮换；用户/模型显式给出风格名时优先采用。
    requested_style = str(profile.get("style") or profile.get("ppt_style") or "").strip()
    dna = style_dna(requested_style) if requested_style else style_dna(seed)
    return PromoTheme(
        name=name,
        english=english,
        title=str(profile.get("title") or "").strip() or name or "演示主题",
        primary=pal["primary"],
        dark=pal["dark"],
        accent=pal["accent"],
        bg=pal["bg"],
        ink=pal["ink"],
        muted=pal["muted"],
        tint=pal["tint"],
        photos=photos,
        logo=logo,
        tags=tags[:3],
        closing=closing,
        source=str(profile.get("source") or "").strip(),
        queries=[str(q) for q in (profile.get("queries") or []) if str(q).strip()],
        seed=seed,
        style=str(dna["id"]),
        dna=dna,
    )


def theme_from_input(
    *,
    title: str = "",
    subtitle: str = "",
    body: str = "",
    template_query: str = "",
    pages: Sequence[dict[str, Any]] | None = None,
    profile: dict[str, Any] | None = None,
    style: str = "",
) -> PromoTheme:
    """按任意输入动态构建渲染主题（无题材分类）。"""
    if profile is None:
        profile = build_topic_profile(
            title=title, subtitle=subtitle, body=body,
            template_query=template_query, pages=pages,
        )
    if style:
        profile = {**profile, "style": style}
    return _theme_from_profile(profile)


# ---------------------------------------------------------------------------
# 基础绘制工具
# ---------------------------------------------------------------------------


def _rgb(c: tuple[int, int, int]) -> RGBColor:
    return RGBColor(c[0], c[1], c[2])


def _clean(text: Any) -> str:
    s = str(text or "")
    # 去掉 Markdown 图片/链接残留：模型有时把 ![图注](figure:1) 紧贴在说明段后面，
    # 解析截断后只剩半截 `![图注：…`，也要清掉，不能让它漏到 PPT 页面上。
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", s)
    s = re.sub(r"!\[[^\]]*\]\([^)]*$", " ", s)
    s = re.sub(r"!\[[^\]]*$", " ", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = s.replace("**", "").replace("__", "").replace("`", "")
    # 只剥离「1. 」「- 」这种后面跟空格的列表符号；不能误伤 2.4万 / 474.31亿 这类小数
    s = re.sub(r"^\s*(?:[-*•·]\s+|\d{1,2}[.、)]\s+)", "", s)
    # 模型有时把字段名原样写进正文（如「副题：…」「小标题：…」），不能印到成稿上
    s = re.sub(
        r"^\s*(?:副题|副标题|主标题|小标题|标题|导语|摘要|总结|结语|结语页|文案|要点|说明)\s*[:：]\s*",
        "",
        s,
    )
    return re.sub(r"\s+", " ", s).strip()


def _clip(text: str, limit: int) -> str:
    text = _clean(text)
    if len(text) <= limit:
        return text
    return text[: max(1, limit - 1)].rstrip("，。；、,.;: ") + "…"


def _visual_len(text: str) -> float:
    total = 0.0
    for ch in text:
        if ord(ch) < 128:
            total += 0.56
        else:
            total += 1.0
    return total


def _fit(text: str, width: float, height: float, base: float, minimum: float, line: float = 1.22) -> tuple[str, float]:
    """估算容器容量，先在 base 下缩字号，再必要时截断，保证不溢出容器。"""
    cleaned = _clean(text)
    size = base
    while size >= minimum:
        cap = max(1.0, width * 72.0 / (size * 1.03))
        lines = max(1, int(height * 72.0 / (size * line)))
        capacity = int(cap * lines) - 1
        if _visual_len(cleaned) <= capacity:
            return cleaned, size
        size -= 0.5
    cap = max(1.0, width * 72.0 / (minimum * 1.03))
    lines = max(1, int(height * 72.0 / (minimum * line)))
    capacity = max(2, int(cap * lines) - 1)
    if _visual_len(cleaned) > capacity:
        out: list[str] = []
        acc = 0.0
        for ch in cleaned:
            step = 0.56 if ord(ch) < 128 else 1.0
            if acc + step > max(1, capacity - 1):
                break
            out.append(ch)
            acc += step
        cleaned = "".join(out).rstrip("，。；、,.;: ") + "…"
    return cleaned, minimum


def _set_run_font(run: Any, size: float, color: tuple[int, int, int], bold: bool) -> None:
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = _rgb(color)
    run.font.name = FONT
    rpr = run._r.get_or_add_rPr()
    for tag in ("a:latin", "a:ea", "a:cs"):
        el = rpr.find(qn(tag))
        if el is None:
            el = etree.SubElement(rpr, qn(tag))
        el.set("typeface", FONT)


def add_text(
    slide: Any,
    text: Any,
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    size: float = 16,
    color: tuple[int, int, int] = (30, 30, 30),
    bold: bool = False,
    align: PP_ALIGN = PP_ALIGN.LEFT,
    anchor: MSO_ANCHOR = MSO_ANCHOR.MIDDLE,
    minimum: float | None = None,
    line_spacing: float = 1.12,
    clip_limit: int | None = None,
) -> Any:
    raw = str(text or "")
    if clip_limit:
        raw = _clip(raw, clip_limit)
    min_size = minimum if minimum is not None else max(12.5, size - 4.5)
    # 投影可读性下限：页脚/图注不低于 11pt，正文类不低于 12.5pt
    min_size = max(11.0, min_size)
    if size >= 13.5 and min_size < 12.5:
        min_size = 12.5
    fitted, used = _fit(raw, w, h, max(size, min_size), min_size, line=line_spacing * 1.12)
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    for i, line_text in enumerate(fitted.split("\n") or [""]):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        run = p.add_run()
        run.text = line_text or " "
        _set_run_font(run, used, color, bold)
    return box


def _avoid_orphan_size(text: str, w: float, base: float, minimum: float = 12.0) -> float:
    """估算中文排字：尽量缩到单行，否则别让第二行只剩 1~2 个字（孤字）。"""
    n = max(1, _visual_len(text))
    size = base
    while size > minimum:
        per_line = max(1.0, w * 72.0 / (size * 0.84))
        if n <= per_line:
            return size
        rem = n - int(per_line) * int(n // per_line)
        if n % int(per_line) >= 3 or int(n // per_line) == 0:
            return size
        size -= 0.5
    return max(minimum, size)


def add_rich_bullet(
    slide: Any,
    label: str,
    body: str,
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    size: float = 16.5,
    color: tuple[int, int, int] = (30, 30, 30),
    muted: tuple[int, int, int] = (95, 110, 100),
) -> None:
    """一条要点：粗体小标题 + 常规说明，同一段内自动换行，优先缩字而不是截断。"""
    label = _clean(label)
    body = _clean(body)
    full = f"{label} {body}" if body else label
    fit_size = size
    # 先尝试单行：能从基准字号缩到 13.5pt 就单行完整显示，避免最后一行只孤零零剩一个字
    one_line = size
    while one_line > 13.5 and _visual_len(full) > w * 72.0 / (one_line * 1.02):
        one_line -= 0.5
    single_ok = _visual_len(full) <= w * 72.0 / (one_line * 1.02)
    cap_w = max(4.0, w * 72.0 / (fit_size * 1.02))
    n_lines = max(1, int(h * 72.0 / (fit_size * 1.18)))
    capacity = cap_w * n_lines
    if single_ok:
        fit_size = one_line
    else:
        while fit_size >= 13.5:
            cap_w = max(4.0, w * 72.0 / (fit_size * 1.02))
            # 行高按 1.1 倍行距估算，留一点余量：0.5in 高、15pt 也能容两行
            n_lines = max(1, int(h * 72.0 / (fit_size * 1.18)))
            capacity = cap_w * n_lines
            if _visual_len(full) <= capacity:
                break
            fit_size -= 0.5

    def _draw(label_text: str, body_text: str, sz: float) -> None:
        box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = box.text_frame
        tf.clear()
        tf.word_wrap = True
        tf.margin_left = 0
        tf.margin_right = 0
        tf.margin_top = 0
        tf.margin_bottom = 0
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.line_spacing = 1.1
        r1 = p.add_run()
        r1.text = label_text
        _set_run_font(r1, sz, color, True)
        if body_text:
            r2 = p.add_run()
            r2.text = " " + body_text
            _set_run_font(r2, max(12.5, sz - 1.4), muted, False)

    _draw(label, body, max(12.5, fit_size))


def add_rect(
    slide: Any,
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    fill: tuple[int, int, int],
    line: tuple[int, int, int] | None = None,
    rounded: bool = True,
    radius: float = 0.08,
    line_pt: float = 1.0,
    name: str = "card",
) -> Any:
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shape = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.name = name
    if rounded:
        try:
            shape.adjustments[0] = radius
        except Exception:  # noqa: BLE001
            pass
    shape.fill.solid()
    shape.fill.fore_color.rgb = _rgb(fill)
    if line is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = _rgb(line)
        shape.line.width = Pt(line_pt)
    shape.shadow.inherit = False
    return shape


def add_circle(slide: Any, x: float, y: float, d: float, fill: tuple[int, int, int]) -> Any:
    shape = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d))
    shape.fill.solid()
    shape.fill.fore_color.rgb = _rgb(fill)
    shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def set_bg(slide: Any, color: tuple[int, int, int]) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = _rgb(color)


def add_photo(
    slide: Any,
    photo: Photo,
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    rounded: bool = True,
    caption: bool = True,
    caption_text: str | None = None,
    dark_scrim: bool = False,
    cfg: PromoTheme | None = None,
    mask: str | None = None,
) -> Any:
    """按当前风格 DNA 选蒙版、描边与图注胶囊，而不是所有页面统一圆角白边。"""
    cfg = cfg or _CURRENT_CFG.get()
    dna = (cfg.dna if cfg is not None else {}) or {}
    style_mask = str(mask or dna.get("mask") or ("roundRect" if rounded else "rect"))
    if not rounded and mask is None and style_mask in ("roundRect", "round2SameRect", "snip1Rect", "plaque"):
        style_mask = "rect"
    radius = 0.06 if style_mask in ("roundRect", "round2SameRect", "snip1Rect", "snipRoundRect", "round1Rect") else 0.0
    border = None
    if cfg is not None and rounded:
        border = _mix_rgb((255, 255, 255), cfg.accent, 0.22)
    elif rounded:
        border = (255, 255, 255)
    scrim = None
    if dark_scrim:
        scrim = (90, [(0.0, (0, 0, 0), 0.05), (0.55, (0, 0, 0), 0.35), (1.0, (0, 0, 0), 0.78)])
    pic = add_masked_picture(
        slide,
        str(photo.path),
        x,
        y,
        w,
        h,
        mask=style_mask,
        radius=radius,
        border=border,
        border_pt=1.2 if border else 0,
        scrim=scrim,
        name="topic_photo",
    )
    if caption and caption_text:
        pill_w = min(max(1.5, len(caption_text) * 0.19 + 0.42), w - 0.3)
        px = x + 0.16
        py = y + h - 0.54
        pill_fill = _mix_rgb(cfg.dark, cfg.primary, 0.2) if cfg is not None else (20, 26, 34)
        add_mask_overlay(
            slide, px, py, pill_w, 0.36, mask="roundRect", radius=0.5,
            fill=pill_fill, alpha=0.74, name="caption_pill_bg",
        )
        add_text(
            slide, caption_text, px + 0.15, py + 0.01, pill_w - 0.3, 0.34,
            size=11.5, color=(255, 255, 255), bold=True, minimum=10,
            clip_limit=24,
        )
    return pic


def add_brand_mark(slide: Any, cfg: PromoTheme, *, on_dark: bool = False) -> None:
    color = (255, 255, 255) if on_dark else cfg.ink
    sub = _mix_rgb((255, 255, 255), cfg.tint, 0.22) if on_dark else cfg.muted
    if cfg.logo is not None:
        try:
            add_masked_picture(
                slide, str(cfg.logo), 0.6, 0.3, 0.46, 0.46,
                mask="ellipse", radius=0.5,
                border=(255, 255, 255) if on_dark else None, border_pt=1.0,
                name="brand_logo",
            )
        except Exception:  # noqa: BLE001
            pass
        tx = 1.18
    else:
        add_circle(slide, 0.6, 0.33, 0.38, cfg.accent)
        add_text(slide, (cfg.name or "主")[:1], 0.6, 0.36, 0.38, 0.30, size=11.5, color=(255, 255, 255),
                 bold=True, align=PP_ALIGN.CENTER, minimum=8, clip_limit=2)
        tx = 1.1
    add_text(slide, cfg.name, tx, 0.27, 3.6, 0.3, size=13, color=color, bold=True, minimum=11)
    if cfg.english:
        add_text(slide, cfg.english, tx, 0.55, 4.0, 0.2, size=9.0, color=sub, bold=False, minimum=7)


def _kicker(slide: Any, cfg: PromoTheme, text: str, x: float, y: float, w: float = 3.0) -> None:
    add_text(slide, text, x, y, w, 0.28, size=12.0, color=cfg.primary, bold=True, minimum=10)


def _page_title(slide: Any, cfg: PromoTheme, title: str, subtitle: str = "", *, x: float = 0.62, w: float = 11.9) -> None:
    # 标题预估留 14% 安全余量：宁可略缩字号也保持一行，避免最后一行只挂一个孤字
    title = _clean(title)
    size = 27.0
    while size > 16.0 and _visual_len(title) > w * 72.0 / (size * 1.14):
        size -= 0.5
    if title:
        add_text(slide, title, x, 0.98, w, 0.66, size=size, color=cfg.ink, bold=True, minimum=size)
    if subtitle:
        add_text(slide, subtitle, x, 1.64, w, 0.4, size=14, color=cfg.muted, minimum=11.5)


def _page_note(slide: Any, cfg: PromoTheme, page: dict[str, Any]) -> None:
    """页脚数据口径/来源注：有 note/source 才显示，小字号不抢主体。"""
    note = _clean(page.get("note") or page.get("source") or "")
    if not note:
        return
    add_text(slide, note, 0.62, 7.08, 12.1, 0.24, size=10.5, color=cfg.muted,
             align=PP_ALIGN.RIGHT, minimum=8.5, clip_limit=110)


def _split_item(text: str) -> tuple[str, str]:
    raw = _clean(text)
    for sep in ("｜", "|", "：", ":", "——", "—", " - ", "，", ","):
        if sep in raw:
            head, tail = raw.split(sep, 1)
            head, tail = head.strip(), tail.strip()
            if head and tail and len(head) <= 26:
                return head, tail
    return raw, ""


def _split_kpi(text: str) -> tuple[str, str]:
    raw = _clean(text)
    unit = (
        r"(?:万平方米|万㎡|万册|万份|万台|万套|万条|万张|万门|万项|万人次|万亩|余万元|余亩|亿元|万元|万吨|平方米|㎡|亿|万|千|百|%|％|元|亩|个|人|年|项|门|所|家|位|道|名|轮|条|座|种|层|册|台|套|篇|章)?"
    )
    m = re.match(
        rf"^([+\-]?\d[\d,.]*\s*(?:余|多)?\s*{unit}\+?)"
        rf"\s*(?:[｜|：:·\-\—]\s*|\s+)?(.*)$",
        raw,
    )
    if m and m.group(1).strip():
        num = re.sub(r"\s+", "", m.group(1)).strip()
        label = m.group(2).strip()
        return num, label or raw
    # 非数字型 KPI 也常写成「第五批 国家级名录」「传统技艺 项目类别」：
    # 首个短词当大号关键词、后半句当说明，避免整句塞进大号数字框被截成省略号。
    m2 = re.match(r"^(\S{2,8})\s+(\S.{1,})$", raw)
    if m2:
        return m2.group(1), m2.group(2).strip()
    return _split_item(raw)


def _photo_pages_text(page: dict[str, Any]) -> str:
    parts = [str(page.get("title") or ""), str(page.get("subtitle") or "")]
    for key in ("bullets", "cards", "kpis"):
        for it in page.get(key) or []:
            parts.append(str(it))
    for it in page.get("items") or []:
        if isinstance(it, dict):
            parts.extend(str(v) for v in it.values())
        else:
            parts.append(str(it))
    for col in page.get("columns") or []:
        parts.append(str(col.get("title") or ""))
        parts.extend(str(x) for x in col.get("items") or [])
    return " ".join(parts)


# ---------------------------------------------------------------------------
# 各类版式
# ---------------------------------------------------------------------------


def _cover_title_plan(title: str, width: float, base: float = 42, minimum: float = 26) -> tuple[list[str], float]:
    title = _clean(title)
    max_single = max(8, int(width * 1.62))
    lines = [title]
    if len(title) > max_single:
        mid = len(title) // 2
        cut = mid
        for sep in ("，", "、", " · ", "：", ":", " "):
            pos = title.find(sep, max(4, mid - 5), min(len(title) - 2, mid + 5))
            if pos > 0:
                cut = pos + len(sep)
                break
        a, b = title[:cut].strip(), title[cut:].strip()
        if a and b:
            lines = [a, b]
    longest = max(_visual_len(x) for x in lines)
    size = min(base, width * 72.0 / (max(1.0, longest) * 1.14))
    size = max(minimum, math.floor(size * 2) / 2)
    return lines, size


def _draw_title_lines(slide: Any, lines: list[str], x: float, y: float, w: float, line_h: float,
                      size: float, color: tuple[int, int, int], *, align: Any = None, minimum: float = 22) -> None:
    for i, line in enumerate(lines):
        add_text(slide, line, x, y + i * line_h, w, line_h, size=size, color=color, bold=True,
                 align=align, minimum=minimum, line_spacing=1.08)


def _cover_dispatcher(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    kind = int(cfg.dna.get("cover", 0)) if cfg.dna else 0
    if kind == 1:
        _cover_immersive(prs, cfg, page, idx)
    elif kind == 2:
        _cover_broadsheet(prs, cfg, page, idx)
    elif kind >= 3:
        _cover_variant(prs, cfg, page, idx, kind)
    else:
        _cover_split(prs, cfg, page, idx)


def _cover_split(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.dark)
    photo = cfg.photo_for(str(page.get("title") or "") + str(page.get("subtitle") or ""), idx)
    add_masked_picture(
        slide, str(photo.path), 6.75, 0, SLIDE_W - 6.75, SLIDE_H,
        mask="rect", radius=0, name="cover_photo",
        scrim=(0, [(0.0, cfg.dark, 0.55), (0.35, cfg.dark, 0.12), (1.0, (0, 0, 0), 0.28)]),
    )
    add_rect(slide, 0, 0, 6.78, SLIDE_H, fill=cfg.dark, rounded=False, name="cover_panel")
    add_circle(slide, 6.15, 4.95 + (cfg.seed % 3) * 0.3, 1.55, cfg.primary)
    add_circle(slide, 5.75, 6.25 - (cfg.seed % 2) * 0.25, 0.55, cfg.accent)
    if cfg.logo is not None:
        add_masked_picture(
            slide, str(cfg.logo), 0.66, 0.55, 0.66, 0.66,
            mask="ellipse", radius=0.5, border=(255, 255, 255), border_pt=1.2,
            name="cover_logo",
        )
        tx = 1.48
    else:
        add_circle(slide, 0.68, 0.62, 0.52, cfg.accent)
        add_text(slide, (cfg.name or "主")[:1], 0.68, 0.66, 0.52, 0.40, size=17, color=(255, 255, 255),
                 bold=True, align=PP_ALIGN.CENTER, minimum=12, clip_limit=2)
        tx = 1.34
    add_text(slide, cfg.name, tx, 0.56, 4.6, 0.38, size=16.5, color=(255, 255, 255), bold=True, minimum=13)
    if cfg.english:
        soft_white = _mix_rgb((255, 255, 255), cfg.accent, 0.14)
        add_text(slide, cfg.english, tx, 0.94, 4.8, 0.24, size=9.5, color=soft_white, bold=False, minimum=8)

    title = _clean(page.get("title") or cfg.title)
    lines, size = _cover_title_plan(title, 5.65, base=42, minimum=26)
    _draw_title_lines(slide, lines, 0.68, 2.18 if len(lines) == 1 else 2.0, 5.65, 0.95, size, (255, 255, 255), minimum=26)

    add_rect(slide, 0.7, 4.22, 0.92, 0.075, fill=cfg.accent, rounded=False, name="accent_bar")
    subtitle = _clip(page.get("subtitle") or "", 56)
    if subtitle:
        soft_text = _mix_rgb((255, 255, 255), cfg.tint, 0.18)
        add_text(slide, subtitle, 0.68, 4.48, 5.55, 0.86, size=16.5, color=soft_text, bold=False, minimum=13.5, line_spacing=1.2)
    cx = 0.68
    for tag in cfg.tags[:3]:
        tw = len(tag) * 0.195 + 0.46
        add_mask_overlay(
            slide, cx, 6.18, tw, 0.4, mask="roundRect", radius=0.5,
            fill=_mix_rgb(cfg.primary, cfg.dark, 0.35), alpha=1.0, name="tag_bg",
        )
        add_text(slide, tag, cx + 0.16, 6.2, tw - 0.32, 0.34, size=11, color=(255, 255, 255), bold=False, minimum=9.5)
        cx += tw + 0.16
    meta = _clip(page.get("meta") or "", 36)
    if meta:
        add_text(slide, meta, 0.68, 6.82, 5.5, 0.3, size=11.2, color=_mix_rgb((255, 255, 255), cfg.tint, 0.38), minimum=10)
    cap_w = min(max(1.8, len(photo.caption) * 0.2 + 0.5), 4.2)
    add_mask_overlay(slide, SLIDE_W - cap_w - 0.45, 6.63, cap_w, 0.42, mask="roundRect", radius=0.5, fill=cfg.dark, alpha=0.78, name="cover_cap_bg")
    add_text(slide, photo.caption, SLIDE_W - cap_w - 0.27, 6.67, cap_w - 0.36, 0.34, size=11.5, color=(255, 255, 255), bold=True, minimum=10)


def _cover_immersive(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.dark)
    photo = cfg.photo_for(str(page.get("title") or "") + str(page.get("subtitle") or ""), idx)
    add_masked_picture(
        slide, str(photo.path), 0, 0, SLIDE_W, SLIDE_H,
        mask="rect", radius=0, name="cover_photo",
        scrim=(0, [(0.0, cfg.dark, 0.78), (0.52, cfg.dark, 0.34), (0.82, (0, 0, 0), 0.12), (1.0, (0, 0, 0), 0.2)]),
    )
    # 顶部品牌条 + 悬浮深色文字卡：满幅实拍仍可见，同时保证任意亮图上的可读性
    add_rect(slide, 0, 0, 4.6, 1.0, fill=cfg.dark, rounded=False, name="cover_brand_bar")
    add_brand_mark(slide, cfg, on_dark=True)
    panel = _mix_rgb(cfg.dark, cfg.primary, 0.14)
    add_rect(slide, 0.52, 1.32, 7.1, 5.5, fill=panel, rounded=True, radius=0.055, name="cover_text_panel")
    add_rect(slide, 0.78, 1.72, 0.9, 0.075, fill=cfg.accent, rounded=False, name="accent_bar")
    kicker = _clip(page.get("meta") or cfg.english or cfg.name, 30)
    if kicker:
        add_text(slide, kicker, 0.8, 1.86, 6.0, 0.3, size=10.8, color=_mix_rgb(cfg.accent, (255, 255, 255), 0.35), bold=True, minimum=9)
    title = _clean(page.get("title") or cfg.title)
    lines, size = _cover_title_plan(title, 6.1, base=46, minimum=28)
    _draw_title_lines(slide, lines, 0.78, 2.22 if len(lines) == 1 else 2.1, 6.2, 1.06, size, (255, 255, 255), minimum=26)
    subtitle = _clip(page.get("subtitle") or "", 64)
    sy = (2.22 + 1.0) if len(lines) == 1 else (2.1 + len(lines) * 1.0)
    if subtitle:
        add_text(slide, subtitle, 0.8, sy + 0.06, 6.0, 0.78, size=16, color=_mix_rgb((255, 255, 255), cfg.tint, 0.2),
                 bold=False, minimum=13.5, line_spacing=1.2)
    cx = 0.8
    for tag in cfg.tags[:3]:
        tw = len(tag) * 0.195 + 0.46
        add_rect(slide, cx, 5.88, tw, 0.4, fill=_mix_rgb(cfg.primary, cfg.dark, 0.35), rounded=True,
                 radius=0.5, name="tag_bg")
        add_text(slide, tag, cx + 0.16, 5.91, tw - 0.32, 0.32, size=10.8, color=(255, 255, 255), minimum=9.5)
        cx += tw + 0.16
    meta = _clip(page.get("meta") or "", 42)
    if meta:
        add_text(slide, meta, 0.8, 6.42, 5.8, 0.28, size=10.8, color=_mix_rgb((255, 255, 255), cfg.tint, 0.42), minimum=9.5)
    cap_w = min(max(1.8, len(photo.caption) * 0.2 + 0.5), 4.2)
    add_rect(slide, SLIDE_W - cap_w - 0.5, 0.5, cap_w, 0.42, fill=cfg.dark, rounded=True, radius=0.5, name="cover_cap_bg")
    add_text(slide, photo.caption, SLIDE_W - cap_w - 0.32, 0.54, cap_w - 0.36, 0.34, size=11.2,
             color=(255, 255, 255), bold=True, minimum=10)


def _cover_broadsheet(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.bg)
    add_brand_mark(slide, cfg)
    area = _mix_rgb(cfg.bg, cfg.primary, 0.07)
    edge = _mix_rgb(cfg.primary, cfg.bg, 0.68)
    picks = cfg.pick_photos(str(page.get("title") or "") + str(page.get("subtitle") or ""), 2)
    if len(picks) >= 2:
        add_rect(slide, 7.6, 0.86, 5.04, 3.86, fill=area, line=edge, rounded=False, line_pt=1.0, name="cover_frame")
        add_photo(slide, picks[0], 7.75, 1.0, 4.74, 3.6, caption=True)
        add_rect(slide, 8.28, 3.42, 4.14, 3.1, fill=area, line=edge, rounded=False, line_pt=1.0, name="cover_frame")
        add_photo(slide, picks[1], 8.42, 3.56, 3.86, 2.82, caption=False)
    elif picks:
        add_rect(slide, 7.6, 0.86, 5.04, 5.85, fill=area, line=edge, rounded=False, line_pt=1.0, name="cover_frame")
        add_photo(slide, picks[0], 7.75, 1.0, 4.74, 5.56, caption=True)
    else:
        add_rect(slide, 7.6, 0.86, 5.04, 5.85, fill=cfg.tint, line=edge, rounded=False, line_pt=1.0, name="cover_frame")
    title = _clean(page.get("title") or cfg.title)
    lines, size = _cover_title_plan(title, 6.75, base=42, minimum=26)
    _draw_title_lines(slide, lines, 0.7, 1.4 if len(lines) == 1 else 1.28, 6.8, 0.92, size, cfg.ink, minimum=26)
    add_rect(slide, 0.72, 3.48, 1.0, 0.08, fill=cfg.accent, rounded=False, name="accent_bar")
    subtitle = _clip(page.get("subtitle") or "", 60)
    if subtitle:
        add_text(slide, subtitle, 0.7, 3.76, 6.7, 0.95, size=15.5, color=cfg.muted, bold=False,
                 minimum=12.5, line_spacing=1.22)
    cx = 0.7
    for tag in cfg.tags[:3]:
        tw = len(tag) * 0.19 + 0.44
        add_mask_overlay(slide, cx, 5.08, tw, 0.38, mask="roundRect", radius=0.5,
                         fill=_mix_rgb(cfg.primary, cfg.bg, 0.78), alpha=1.0, name="tag_bg")
        add_text(slide, tag, cx + 0.15, 5.1, tw - 0.3, 0.32, size=10.8, color=cfg.primary, bold=True, minimum=9.5)
        cx += tw + 0.14
    meta = _clip(page.get("meta") or "", 40)
    if meta:
        add_text(slide, meta, 0.7, 6.68, 6.4, 0.3, size=11.2, color=cfg.muted, minimum=10)
    if picks:
        cap = _clip(picks[0].caption, 20)
        add_text(slide, cap, 7.78, 6.78, 4.4, 0.28, size=10.2, color=cfg.muted, minimum=9)


def _cover_variant(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int, kind: int) -> None:
    """第 4–15 套封面构图：由风格 DNA 的 cover 序号决定，几何/蒙版/明暗都不同。"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    mask = str((cfg.dna or {}).get("mask", "roundRect"))
    title = _clean(page.get("title") or cfg.title)
    subtitle = _clip(page.get("subtitle") or "", 60)
    meta = _clip(page.get("meta") or "", 42)
    kicker = _clip(page.get("meta") or cfg.english or cfg.name, 30)
    probe = f"{title} {subtitle}"
    photo = cfg.photo_for(probe, idx)
    white = (255, 255, 255)
    soft = _mix_rgb(white, cfg.tint, 0.2)

    if kind == 3:  # 右脊分栏：图左文右
        set_bg(slide, cfg.dark)
        add_masked_picture(slide, str(photo.path), 0, 0, 6.55, SLIDE_H, mask="rect", radius=0,
                           name="cover_photo", scrim=(0, [(0.0, (0, 0, 0), 0.18), (0.55, (0, 0, 0), 0.12), (1.0, cfg.dark, 0.72)]))
        add_rect(slide, 6.52, 0, SLIDE_W - 6.52, SLIDE_H, fill=cfg.dark, rounded=False, name="cover_panel")
        add_rect(slide, 7.0, 0, 0.075, SLIDE_H, fill=cfg.accent, rounded=False, name="accent_bar")
        add_brand_mark(slide, cfg, on_dark=True)
        k_y = 1.58
        if kicker:
            add_text(slide, kicker, 7.22, k_y, 5.2, 0.3, size=10.8, color=_mix_rgb(cfg.accent, white, 0.35), bold=True, minimum=9)
        lines, size = _cover_title_plan(title, 5.3, base=42, minimum=26)
        _draw_title_lines(slide, lines, 7.2, 2.1, 5.4, 0.94, size, white, minimum=26)
        if subtitle:
            add_text(slide, subtitle, 7.22, 2.1 + len(lines) * 0.88 + 0.22, 5.25, 0.9, size=15.5, color=soft, minimum=13, line_spacing=1.2)
        cx, cy = 7.22, 6.08
        for tag in cfg.tags[:3]:
            tw = min(4.9, len(tag) * 0.18 + 0.44)
            add_mask_overlay(slide, cx, cy, tw, 0.38, mask="roundRect", radius=0.5,
                             fill=_mix_rgb(cfg.primary, cfg.dark, 0.35), alpha=1.0, name="tag_bg")
            add_text(slide, tag, cx + 0.14, cy + 0.03, tw - 0.28, 0.3, size=10.5, color=white, minimum=9)
            cx += tw + 0.12
            if cx > 12.5:
                break
        if meta:
            add_text(slide, meta, 7.22, 6.82, 5.2, 0.28, size=10.5, color=_mix_rgb(white, cfg.tint, 0.4), minimum=9)
        return

    if kind == 4:  # 底部横幅：上图下文带
        set_bg(slide, cfg.dark)
        add_masked_picture(slide, str(photo.path), 0, 0, SLIDE_W, 4.58, mask=mask, radius=0.02,
                           name="cover_photo", scrim=(0, [(0.0, (0, 0, 0), 0.22), (0.7, (0, 0, 0), 0.05), (1.0, cfg.dark, 0.45)]))
        add_rect(slide, 0, 4.55, SLIDE_W, SLIDE_H - 4.55, fill=_mix_rgb(cfg.dark, cfg.primary, 0.2), rounded=False, name="cover_band")
        add_rect(slide, 0, 4.55, SLIDE_W, 0.085, fill=cfg.accent, rounded=False, name="accent_bar")
        lines, size = _cover_title_plan(title, 9.2, base=40, minimum=26)
        _draw_title_lines(slide, lines, 0.72, 4.86, 9.4, 0.76, size, white, minimum=25)
        if subtitle:
            add_text(slide, subtitle, 9.95, 5.02, 2.75, 1.3, size=12.5, color=soft, minimum=10.5, line_spacing=1.2, clip_limit=50)
        add_text(slide, cfg.name, 0.74, 6.86, 3.8, 0.3, size=11.5, color=_mix_rgb(white, cfg.tint, 0.35), bold=True, minimum=9.5)
        cap = _clip(photo.caption, 20)
        if cap:
            add_text(slide, cap, 8.8, 6.82, 3.8, 0.3, size=10, color=_mix_rgb(white, cfg.tint, 0.38), align=PP_ALIGN.RIGHT, minimum=8.5)
        return

    if kind == 5:  # 顶栏画报：上文下图
        set_bg(slide, cfg.bg)
        add_rect(slide, 0, 0, SLIDE_W, 2.85, fill=_mix_rgb(cfg.primary, cfg.dark, 0.35), rounded=False, name="cover_topband")
        add_brand_mark(slide, cfg, on_dark=True)
        add_masked_picture(slide, str(photo.path), 0, 2.78, SLIDE_W, SLIDE_H - 2.78, mask=mask, radius=0.02,
                           name="cover_photo", scrim=(0, [(0.0, cfg.dark, 0.12), (0.7, (0, 0, 0), 0.05), (1.0, cfg.dark, 0.3)]))
        lines, size = _cover_title_plan(title, 11.8, base=42, minimum=27)
        _draw_title_lines(slide, lines, 0.72, 1.02, 11.9, 0.86, size, white, minimum=26)
        if subtitle:
            add_text(slide, subtitle, 0.74, 2.18, 9.2, 0.4, size=13.5, color=soft, minimum=11)
        cap_w = min(max(1.8, len(photo.caption) * 0.2 + 0.5), 4.2)
        add_mask_overlay(slide, SLIDE_W - cap_w - 0.42, 6.5, cap_w, 0.4, mask="roundRect", radius=0.5, fill=cfg.dark, alpha=0.74, name="cover_cap_bg")
        add_text(slide, photo.caption, SLIDE_W - cap_w - 0.26, 6.54, cap_w - 0.34, 0.32, size=10.8, color=white, bold=True, minimum=9.5)
        return

    if kind == 6:  # 圆形聚焦
        set_bg(slide, cfg.bg)
        add_brand_mark(slide, cfg)
        add_circle(slide, 7.95, 1.16, 5.02, _mix_rgb(cfg.primary, cfg.bg, 0.78))
        add_masked_picture(slide, str(photo.path), 7.62, 1.02, 4.68, 5.48, mask="ellipse", radius=0.5,
                           border=_mix_rgb(cfg.accent, white, 0.25), border_pt=1.6, name="cover_photo")
        add_rect(slide, 0.72, 1.48, 0.78, 0.085, fill=cfg.accent, rounded=False, name="accent_bar")
        add_text(slide, kicker, 0.74, 1.66, 5.5, 0.3, size=10.5, color=cfg.primary, bold=True, minimum=9)
        lines, size = _cover_title_plan(title, 6.2, base=42, minimum=26)
        _draw_title_lines(slide, lines, 0.72, 2.12, 6.3, 0.94, size, cfg.ink, minimum=26)
        if subtitle:
            add_text(slide, subtitle, 0.74, 2.14 + len(lines) * 0.9 + 0.18, 6.2, 0.86, size=15.5, color=cfg.muted, minimum=13, line_spacing=1.2)
        cx = 0.74
        for tag in cfg.tags[:3]:
            tw = min(5.8, len(tag) * 0.18 + 0.42)
            add_mask_overlay(slide, cx, 5.72, tw, 0.36, mask="roundRect", radius=0.5, fill=_mix_rgb(cfg.primary, cfg.bg, 0.78), alpha=1.0, name="tag_bg")
            add_text(slide, tag, cx + 0.14, 5.75, tw - 0.28, 0.3, size=10.2, color=cfg.primary, bold=True, minimum=9)
            cx += tw + 0.12
        if meta:
            add_text(slide, meta, 0.74, 6.8, 5.9, 0.3, size=10.5, color=cfg.muted, minimum=9)
        return

    if kind == 7:  # 拱形图录
        set_bg(slide, cfg.bg)
        add_brand_mark(slide, cfg)
        add_rect(slide, 0.62, 0.94, 6.85, 5.98, fill=cfg.tint, rounded=False, name="cover_card")
        add_masked_picture(slide, str(photo.path), 7.74, 0.86, 4.96, 5.96, mask="homePlate", radius=0.25,
                           border=_mix_rgb(cfg.primary, cfg.bg, 0.3), border_pt=1.3, name="cover_photo",
                           scrim=(0, [(0.0, cfg.dark, 0.12), (0.7, (0, 0, 0), 0.0), (1.0, cfg.dark, 0.25)]))
        lines, size = _cover_title_plan(title, 5.7, base=44, minimum=28)
        _draw_title_lines(slide, lines, 0.98, 1.62, 5.85, 0.96, size, cfg.ink, minimum=27)
        add_rect(slide, 1.0, 4.72, 0.95, 0.08, fill=cfg.accent, rounded=False, name="accent_bar")
        if subtitle:
            add_text(slide, subtitle, 0.98, 4.98, 5.6, 0.9, size=15, color=cfg.muted, minimum=12.5, line_spacing=1.2)
        add_text(slide, " / ".join(cfg.tags[:2]), 0.98, 6.18, 5.4, 0.32, size=10.5, color=cfg.primary, bold=True, minimum=9)
        if meta:
            add_text(slide, meta, 7.86, 6.98, 4.7, 0.3, size=10, color=cfg.muted, align=PP_ALIGN.RIGHT, minimum=8.5)
        return

    if kind == 8:  # 缎带现代
        set_bg(slide, cfg.dark)
        add_mask_overlay(slide, -0.9, 0, 3.6, SLIDE_H, mask="chevron", radius=0.0,
                         gradient=(0, [(0.0, _mix_rgb(cfg.primary, cfg.dark, 0.18), 1.0), (1.0, cfg.accent, 1.0)]), name="cover_ribbon")
        add_masked_picture(slide, str(photo.path), 7.15, 0.7, 5.55, 6.1, mask=mask, radius=0.12,
                           border=_mix_rgb(cfg.accent, white, 0.35), border_pt=1.5, name="cover_photo",
                           scrim=(0, [(0.0, cfg.dark, 0.2), (0.7, (0, 0, 0), 0.0), (1.0, cfg.dark, 0.35)]))
        add_text(slide, "01", 0.58, 1.2, 1.2, 0.9, size=46, color=_mix_rgb(white, cfg.accent, 0.2), bold=True, minimum=32)
        lines, size = _cover_title_plan(title, 5.0, base=40, minimum=27)
        _draw_title_lines(slide, lines, 1.85, 2.18, 5.15, 0.9, size, white, minimum=26)
        if subtitle:
            add_text(slide, subtitle, 1.88, 2.2 + len(lines) * 0.84 + 0.18, 4.95, 0.88, size=15, color=soft, minimum=13, line_spacing=1.2)
        add_rect(slide, 1.88, 5.86, 1.0, 0.075, fill=cfg.accent, rounded=False, name="accent_bar")
        add_text(slide, cfg.name, 1.88, 6.1, 4.6, 0.32, size=12.5, color=_mix_rgb(white, cfg.tint, 0.3), bold=True, minimum=10)
        if meta:
            add_text(slide, meta, 1.88, 6.55, 4.8, 0.28, size=10, color=_mix_rgb(white, cfg.tint, 0.42), minimum=8.5)
        return

    if kind == 9:  # 双图杂志
        set_bg(slide, _mix_rgb(cfg.tint, white, 0.35))
        add_brand_mark(slide, cfg)
        picks = cfg.pick_photos(probe, 2)
        add_masked_picture(slide, str(picks[0].path), 8.12, 0.82, 4.62, 3.22, mask=mask, radius=0.08,
                           border=_mix_rgb(cfg.primary, cfg.bg, 0.22), border_pt=1.2, name="cover_photo_a")
        if len(picks) > 1:
            add_masked_picture(slide, str(picks[1].path), 7.6, 3.72, 5.05, 3.04, mask=mask, radius=0.08,
                               border=_mix_rgb(cfg.primary, cfg.bg, 0.22), border_pt=1.2, name="cover_photo_b")
        add_rect(slide, 0, 0, 0.16, SLIDE_H, fill=cfg.primary, rounded=False, name="accent_bar")
        lines, size = _cover_title_plan(title, 6.55, base=44, minimum=27)
        _draw_title_lines(slide, lines, 0.66, 1.26, 6.7, 0.96, size, cfg.ink, minimum=27)
        add_rect(slide, 0.68, 3.58, 0.95, 0.08, fill=cfg.accent, rounded=False, name="accent_bar")
        if subtitle:
            add_text(slide, subtitle, 0.66, 3.86, 6.5, 0.92, size=15.5, color=cfg.muted, minimum=13, line_spacing=1.2)
        add_text(slide, " · ".join(cfg.tags[:3]), 0.68, 5.22, 6.35, 0.34, size=10.8, color=cfg.primary, bold=True, minimum=9)
        if meta:
            add_text(slide, meta, 0.68, 6.82, 6.4, 0.3, size=10.5, color=cfg.muted, minimum=8.5)
        return

    if kind == 10:  # 静默字体
        set_bg(slide, cfg.dark)
        add_text(slide, title[:1] or "·", 8.4, 0.5, 4.3, 5.7, size=300, color=_mix_rgb(cfg.dark, cfg.primary, 0.42), bold=True, minimum=220, clip_limit=2)
        add_brand_mark(slide, cfg, on_dark=True)
        lines, size = _cover_title_plan(title, 9.4, base=52, minimum=32)
        _draw_title_lines(slide, lines, 0.72, 1.86, 9.7, 1.18, size, white, minimum=30)
        add_rect(slide, 0.74, 4.42, 1.2, 0.075, fill=cfg.accent, rounded=False, name="accent_bar")
        if subtitle:
            add_text(slide, subtitle, 0.72, 4.68, 8.4, 0.8, size=16.5, color=soft, minimum=13.5, line_spacing=1.2)
        if cfg.tags:
            add_text(slide, "  ·  ".join(cfg.tags[:3]), 0.74, 6.34, 8.5, 0.34, size=11, color=_mix_rgb(white, cfg.tint, 0.35), minimum=9)
        if meta:
            add_text(slide, meta, 0.74, 6.84, 6.0, 0.3, size=10.5, color=_mix_rgb(white, cfg.tint, 0.42), minimum=8.5)
        return

    if kind == 11:  # 折角纸感
        set_bg(slide, cfg.bg)
        add_brand_mark(slide, cfg)
        add_masked_picture(slide, str(photo.path), 0.62, 1.32, 5.8, 5.4, mask="foldedCorner", radius=0.16,
                           border=_mix_rgb(cfg.primary, cfg.bg, 0.3), border_pt=1.4, name="cover_photo")
        add_rect(slide, 6.85, 1.02, 5.83, 5.84, fill=cfg.tint, rounded=False, name="cover_card")
        add_rect(slide, 7.12, 1.3, 0.92, 0.08, fill=cfg.accent, rounded=False, name="accent_bar")
        lines, size = _cover_title_plan(title, 5.1, base=40, minimum=26)
        _draw_title_lines(slide, lines, 7.12, 1.72, 5.2, 0.9, size, cfg.ink, minimum=26)
        if subtitle:
            add_text(slide, subtitle, 7.14, 1.74 + len(lines) * 0.84 + 0.2, 5.05, 0.92, size=15, color=cfg.muted, minimum=12.5, line_spacing=1.2)
        if cfg.tags:
            add_text(slide, " / ".join(cfg.tags[:3]), 7.14, 6.04, 5.0, 0.34, size=10.5, color=cfg.primary, bold=True, minimum=9)
        if meta:
            add_text(slide, meta, 0.68, 6.9, 5.4, 0.28, size=10, color=cfg.muted, minimum=8.5)
        return

    if kind == 12:  # 波浪全景
        set_bg(slide, cfg.dark)
        add_masked_picture(slide, str(photo.path), 0, 0, SLIDE_W, SLIDE_H, mask="rect", radius=0,
                           name="cover_photo", scrim=(0, [(0.0, cfg.dark, 0.82), (0.5, cfg.dark, 0.42), (1.0, (0, 0, 0), 0.22)]))
        add_mask_overlay(slide, 0, 5.66, SLIDE_W, 1.84, mask="wave", radius=0.0,
                         gradient=(0, [(0.0, _mix_rgb(cfg.dark, cfg.primary, 0.35), 0.98), (1.0, cfg.dark, 1.0)]), name="cover_wave")
        add_brand_mark(slide, cfg, on_dark=True)
        lines, size = _cover_title_plan(title, 10.8, base=46, minimum=29)
        _draw_title_lines(slide, lines, 0.72, 1.66, 11.0, 1.04, size, white, minimum=28)
        if subtitle:
            add_text(slide, subtitle, 0.74, 3.68, 9.0, 0.85, size=16.5, color=soft, minimum=13.5, line_spacing=1.2)
        add_text(slide, " · ".join(cfg.tags[:3]), 0.78, 5.96, 8.4, 0.35, size=11, color=_mix_rgb(white, cfg.tint, 0.22), minimum=9)
        if meta:
            add_text(slide, meta, 9.8, 5.98, 2.8, 0.3, size=10, color=_mix_rgb(white, cfg.tint, 0.36), align=PP_ALIGN.RIGHT, minimum=8.5)
        return

    if kind == 13:  # 六边未来
        set_bg(slide, cfg.dark)
        add_rect(slide, 0, 0, 0.2, SLIDE_H, fill=cfg.accent, rounded=False, name="accent_bar")
        add_masked_picture(slide, str(photo.path), 7.42, 1.02, 5.28, 5.46, mask="hexagon", radius=0.05,
                           border=_mix_rgb(cfg.accent, white, 0.3), border_pt=1.5, name="cover_photo",
                           scrim=(0, [(0.0, cfg.dark, 0.22), (0.5, (0, 0, 0), 0.0), (1.0, cfg.dark, 0.28)]))
        add_brand_mark(slide, cfg, on_dark=True)
        add_text(slide, kicker, 0.74, 1.28, 5.6, 0.3, size=10.5, color=cfg.accent, bold=True, minimum=9)
        lines, size = _cover_title_plan(title, 5.95, base=42, minimum=27)
        _draw_title_lines(slide, lines, 0.72, 1.7, 6.1, 0.92, size, white, minimum=26)
        if subtitle:
            add_text(slide, subtitle, 0.74, 1.72 + len(lines) * 0.86 + 0.18, 5.95, 0.88, size=15, color=soft, minimum=13, line_spacing=1.2)
        add_rect(slide, 0.76, 5.5, 1.1, 0.075, fill=cfg.accent, rounded=False, name="accent_bar")
        add_text(slide, " / ".join(cfg.tags[:3]), 0.76, 5.74, 5.8, 0.34, size=10.5, color=_mix_rgb(white, cfg.tint, 0.25), minimum=9)
        if meta:
            add_text(slide, meta, 0.76, 6.64, 5.5, 0.3, size=10, color=_mix_rgb(white, cfg.tint, 0.42), minimum=8.5)
        return

    # kind == 14 票根复古
    set_bg(slide, _mix_rgb(cfg.tint, (250, 244, 232), 0.55))
    add_brand_mark(slide, cfg)
    add_masked_picture(slide, str(photo.path), 7.42, 0.95, 5.3, 5.6, mask="snipRoundRect", radius=0.12,
                       border=_mix_rgb(cfg.primary, cfg.bg, 0.2), border_pt=1.5, name="cover_photo")
    add_text(slide, kicker, 0.72, 1.16, 5.8, 0.3, size=10.5, color=cfg.primary, bold=True, minimum=9)
    lines, size = _cover_title_plan(title, 6.1, base=44, minimum=27)
    _draw_title_lines(slide, lines, 0.7, 1.56, 6.25, 0.96, size, cfg.ink, minimum=27)
    add_rect(slide, 0.72, 3.72, 5.8, 0.035, fill=_mix_rgb(cfg.primary, cfg.bg, 0.45), rounded=False, name="accent_bar")
    if subtitle:
        add_text(slide, subtitle, 0.72, 3.98, 6.0, 0.92, size=15.5, color=cfg.muted, minimum=13, line_spacing=1.2)
    if cfg.tags:
        add_text(slide, "  ·  ".join(cfg.tags[:3]), 0.74, 5.42, 6.2, 0.34, size=10.5, color=cfg.primary, bold=True, minimum=9)
    if meta:
        add_text(slide, meta, 0.74, 6.78, 6.0, 0.3, size=10.5, color=cfg.muted, minimum=8.5)


def _cover(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    _cover_dispatcher(prs, cfg, page, idx)


def _toc(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    raw_items = page.get("items") or page.get("bullets") or []
    items = [_clip(_clean(it), 32) for it in raw_items if _clean(it)][:8]
    if not items:
        items = [t for t in ([cfg.name] + cfg.tags) if t][:5]
    kind = int(cfg.dna.get("toc", 0)) if cfg.dna else 0
    if kind == 1:
        _toc_panorama(prs, cfg, page, idx, items)
    elif kind == 2:
        _toc_sidebar(prs, cfg, page, idx, items)
    else:
        _toc_split(prs, cfg, page, idx, items)


def _toc_split(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int, items: list[str]) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.bg)
    add_brand_mark(slide, cfg)
    photo = cfg.photo_for(cfg.name, idx + 1)
    add_photo(slide, photo, 0.62, 1.22, 4.55, 5.62, caption=True)
    add_text(slide, "目录", 5.62, 1.18, 6.5, 0.62, size=30, color=cfg.ink, bold=True, minimum=24)
    add_text(slide, "CONTENTS", 5.66, 1.78, 4.0, 0.24, size=10.5, color=cfg.primary, bold=True, minimum=9)
    _draw_toc_list(slide, cfg, items, 5.64, 2.28, cols=2 if len(items) > 4 else 1, total_w=6.95, total_h=4.45, light=False)


def _draw_toc_list(slide: Any, cfg: PromoTheme, items: list[str], x0: float, y0: float,
                   *, cols: int, total_w: float, total_h: float, light: bool = False,
                   center: bool = False) -> None:
    cols = max(1, min(2, cols))
    per_col = math.ceil(len(items) / cols)
    gap = 0.25
    col_w = (total_w - gap * (cols - 1)) / cols
    row_step = min(1.12 if light else 1.48, total_h / max(1, per_col))
    spare = max(0.0, total_h - row_step * per_col)
    offset = spare / 2 if center else min(0.24, spare / 2)
    dense = len(items) >= 5
    ink = (255, 255, 255) if light else cfg.ink
    for c in range(cols):
        subset = items[c * per_col : (c + 1) * per_col]
        for r, item in enumerate(subset):
            i = c * per_col + r
            x = x0 + c * (col_w + gap)
            y = y0 + offset + r * row_step
            if light:
                add_rect(slide, x, y, col_w, max(0.66, row_step - 0.16), fill=_mix_rgb(cfg.dark, cfg.primary, 0.22),
                         rounded=True, radius=0.08, name="toc_card")
                num_color = cfg.accent
            else:
                add_circle(slide, x, y + 0.04, 0.44, cfg.primary if i % 2 == 0 else cfg.accent)
                num_color = (255, 255, 255)
            if light:
                add_text(slide, f"{i + 1:02d}", x + 0.18, y + 0.14, 0.62, 0.45, size=19, color=num_color, bold=True, minimum=14)
                add_text(slide, item, x + 0.86, y + 0.18, col_w - 1.02, row_step - 0.42, size=14.5, color=ink, bold=True,
                         minimum=11.5, line_spacing=1.05, clip_limit=32)
            else:
                add_text(slide, f"{i + 1:02d}", x, y + 0.06, 0.44, 0.40, size=12, color=num_color, bold=True,
                         align=PP_ALIGN.CENTER, minimum=10)
                add_text(slide, item, x + 0.62, y + 0.02, col_w - 0.68, 0.76 if dense else 0.62, size=15.5 if dense else 17,
                         color=ink, bold=True, minimum=13, line_spacing=1.02, clip_limit=32)
                add_rect(slide, x + 0.62, y + (0.87 if dense else 0.76), col_w - 0.75, 0.015, fill=cfg.tint, rounded=False, name="toc_rule")


def _toc_panorama(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int, items: list[str]) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.bg)
    photo = cfg.photo_for(cfg.name, idx + 1)
    add_masked_picture(
        slide, str(photo.path), 0, 0, SLIDE_W, 2.4, mask="rect", radius=0, name="toc_photo",
        scrim=(0, [(0.0, cfg.dark, 0.86), (0.55, cfg.dark, 0.62), (1.0, (0, 0, 0), 0.28)]),
    )
    add_rect(slide, 0, 0, 4.6, 0.92, fill=cfg.dark, rounded=False, name="toc_brand_bar")
    add_brand_mark(slide, cfg, on_dark=True)
    add_rect(slide, 0.5, 1.0, 2.65, 1.22, fill=_mix_rgb(cfg.dark, cfg.primary, 0.15), rounded=True, radius=0.07, name="toc_title_plate")
    add_text(slide, "目录", 0.72, 1.07, 2.2, 0.78, size=38, color=(255, 255, 255), bold=True, minimum=28)
    add_text(slide, "CONTENTS", 0.75, 1.84, 2.2, 0.24, size=10.2, color=_mix_rgb(cfg.accent, (255, 255, 255), 0.35), bold=True, minimum=9)
    add_rect(slide, 0, 2.4, SLIDE_W, 0.07, fill=cfg.accent, rounded=False, name="toc_accent")
    _draw_toc_list(slide, cfg, items, 0.7, 2.78, cols=2 if len(items) > 3 else 1, total_w=11.94, total_h=4.15, light=False, center=True)
    cap_w = min(max(1.8, len(photo.caption) * 0.2 + 0.5), 4.2)
    add_rect(slide, SLIDE_W - cap_w - 0.42, 1.68, cap_w, 0.4, fill=cfg.dark, rounded=True, radius=0.5, name="toc_cap_bg")
    add_text(slide, photo.caption, SLIDE_W - cap_w - 0.26, 1.72, cap_w - 0.34, 0.32, size=11, color=(255, 255, 255),
             bold=True, minimum=9.5)


def _toc_sidebar(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int, items: list[str]) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.dark)
    photo = cfg.photo_for(cfg.name, idx + 1)
    add_masked_picture(
        slide, str(photo.path), 8.78, 0, SLIDE_W - 8.78, SLIDE_H, mask="rect", radius=0, name="toc_photo",
        scrim=(0, [(0.0, cfg.dark, 0.68), (0.32, cfg.dark, 0.12), (1.0, (0, 0, 0), 0.25)]),
    )
    add_brand_mark(slide, cfg, on_dark=True)
    add_text(slide, "目录", 0.68, 1.12, 4.0, 0.8, size=40, color=(255, 255, 255), bold=True, minimum=30)
    add_text(slide, "CONTENTS", 0.72, 1.94, 3.2, 0.26, size=10.5, color=cfg.accent, bold=True, minimum=9)
    add_rect(slide, 0.72, 2.3, 0.9, 0.07, fill=cfg.accent, rounded=False, name="toc_accent")
    _draw_toc_list(slide, cfg, items, 0.68, 2.72, cols=2 if len(items) > 3 else 1, total_w=7.72, total_h=4.18, light=True)
    cap_w = min(max(1.8, len(photo.caption) * 0.2 + 0.5), 3.6)
    add_mask_overlay(slide, 12.32 - cap_w, 6.5, cap_w, 0.4, mask="roundRect", radius=0.5,
                     fill=cfg.dark, alpha=0.76, name="toc_cap_bg")
    add_text(slide, photo.caption, 12.44 - cap_w, 6.54, cap_w - 0.3, 0.32, size=10.8, color=(255, 255, 255),
             bold=True, minimum=9.5)


def _section(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.dark)
    photo = cfg.photo_for(_photo_pages_text(page), idx)
    add_masked_picture(
        slide, str(photo.path), 0, 0, SLIDE_W, SLIDE_H, mask="rect", radius=0,
        name="section_photo",
        scrim=(0, [(0.0, cfg.dark, 0.86), (0.55, cfg.dark, 0.45), (1.0, (0, 0, 0), 0.3)]),
    )
    add_brand_mark(slide, cfg, on_dark=True)
    k = _clip(page.get("kicker") or f"{idx:02d}", 6)
    add_text(slide, k, 0.68, 2.08, 1.8, 0.72, size=44, color=cfg.accent, bold=True, minimum=32)
    title = _clean(page.get("title") or cfg.title)
    add_text(slide, title, 0.68, 2.9, 9.2, 1.35, size=38, color=(255, 255, 255), bold=True, minimum=28, line_spacing=1.08, clip_limit=30)
    add_rect(slide, 0.72, 4.42, 0.95, 0.07, fill=cfg.accent, rounded=False, name="accent_bar")
    sub = _clean(page.get("subtitle") or "")
    if sub:
        add_text(slide, sub, 0.68, 4.68, 8.6, 0.9, size=18, color=_mix_rgb((255, 255, 255), cfg.tint, 0.18), minimum=14.5, line_spacing=1.2, clip_limit=58)
    cap_w = min(max(1.8, len(photo.caption) * 0.2 + 0.5), 4.2)
    add_mask_overlay(slide, SLIDE_W - cap_w - 0.45, 6.65, cap_w, 0.42, mask="roundRect", radius=0.5, fill=cfg.dark, alpha=0.78, name="section_cap_bg")
    add_text(slide, photo.caption, SLIDE_W - cap_w - 0.27, 6.69, cap_w - 0.36, 0.34, size=11.5, color=(255, 255, 255), bold=True, minimum=10)


def _statement(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.bg)
    add_brand_mark(slide, cfg)
    photo_side_left = ((idx + cfg.seed) % 2 == 0)
    px = 0.62 if photo_side_left else 6.88
    tx = 7.12 if photo_side_left else 0.68
    photo = cfg.photo_for(_photo_pages_text(page), idx)
    add_photo(slide, photo, px, 1.16, 5.82, 5.7, caption=True)
    # 文字侧铺满淡色面板 + 色条，不让陈述页半边留白
    panel_x = tx - 0.26
    panel_w = 12.72 - panel_x
    add_rect(slide, panel_x, 1.16, panel_w, 5.7, fill=_card_fill(cfg, idx), line=cfg.tint, line_pt=1.2, radius=0.08, name="statement_panel")
    add_rect(slide, panel_x + 0.06, 1.48, 0.095, 5.06, fill=cfg.primary if idx % 2 == 0 else cfg.accent, rounded=True, radius=0.5, name="statement_accent")
    statement = _clean(page.get("statement") or page.get("subtitle") or page.get("title") or "")
    title = _clean(page.get("title") or "")
    top = 1.25
    if title and title not in statement:
        _kicker(slide, cfg, _clip(title, 24), tx, top, 5.4)
        top += 0.42
    add_text(slide, statement or title, tx, top + 0.15, 5.42, 2.65, size=28 if len(statement or title) > 13 else 32, color=cfg.ink, bold=True, minimum=22, line_spacing=1.14, clip_limit=72)
    add_rect(slide, tx + 0.02, top + 3.02, 0.92, 0.075, fill=cfg.accent, rounded=False, name="accent_bar")
    sub = _clean(page.get("subtitle") or "") if statement != _clean(page.get("subtitle") or "") else ""
    if sub:
        add_text(slide, sub, tx, top + 3.3, 5.3, 1.2, size=17.5, color=cfg.muted, minimum=14, line_spacing=1.2, clip_limit=64)
    # 补充要点（避免与主陈述/副题重复）
    bullets = [
        _clean(x) for x in (page.get("bullets") or [])
        if _clean(x) and _clean(x) not in {statement, _clean(page.get("subtitle") or ""), title}
    ]
    if bullets:
        by = max(top + 3.55, 5.78)
        for j, b in enumerate(bullets[:2]):
            add_circle(slide, tx + 0.02, by + 0.16, 0.14, cfg.accent)
            add_text(slide, b, tx + 0.32, by + 0.02, 5.05, 0.58, size=14.5, color=cfg.ink, minimum=12.5, clip_limit=44)
            by += 0.62
    else:
        # 无补充要点时，在面板右下角放同色系装饰圆，避免下半块空着
        add_circle(slide, panel_x + panel_w - 1.28, 5.62, 1.06, _mix_rgb(cfg.tint, (255, 255, 255), 0.12))
        add_circle(slide, panel_x + panel_w - 1.62, 5.42, 0.34, _mix_rgb(cfg.accent, (255, 255, 255), 0.25))


def _bullets(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    b_kind = int((cfg.dna or {}).get("cards", 0) or 0)
    if b_kind == 1:
        _image_fullbleed(prs, cfg, page, idx)
        return
    if b_kind == 2:
        _image_topband(prs, cfg, page, idx)
        return
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.bg)
    add_brand_mark(slide, cfg)
    photo_left = ((idx + cfg.seed) % 2 == 1)
    px = 0.62 if photo_left else 6.95
    tx = 6.95 if photo_left else 0.68
    photo = cfg.photo_for(_photo_pages_text(page), idx)
    add_photo(slide, photo, px, 1.24, 5.74, 5.56, caption=True)
    kicker_text = str(page.get("kicker") or f"{idx:02d}")
    if cfg.english:
        kicker_text = f"{kicker_text} / {cfg.english}"
    _kicker(slide, cfg, kicker_text, tx, 1.12, 5.4)
    title = _clean(page.get("title") or "")
    # 长标题（18 字以上）略收字号，半栏宽度下避免最后一个字单独掉到第二行
    t_len = _visual_len(title)
    title_size = 27.0 if t_len <= 14 else (24.5 if t_len <= 18 else 23.0)
    add_text(slide, title, tx, 1.42, 5.7, 1.0, size=title_size, color=cfg.ink, bold=True, minimum=19, line_spacing=1.08)
    sub = _clean(page.get("subtitle") or "")
    y = 2.46
    if sub:
        add_text(slide, sub, tx, y, 5.62, 0.62, size=14.5, color=cfg.primary, bold=True, minimum=11.5, line_spacing=1.15)
        y += 0.66
    bullets = [_clean(x) for x in (page.get("bullets") or []) if _clean(x)][:5]
    if not bullets:
        bullets = cfg.tags or ([sub] if sub else [title])
    area_h = 6.98 - y
    gap = 0.12
    row_h = min(1.05, (area_h - gap * (len(bullets) - 1)) / max(1, len(bullets)))
    for i, item in enumerate(bullets):
        ry = y + i * (row_h + gap)
        add_rect(slide, tx, ry, 5.62, row_h, fill=_card_fill(cfg, i), line=cfg.tint, line_pt=1.1, radius=0.16, name="bullet_card")
        add_circle(slide, tx + 0.16, ry + (row_h - 0.4) / 2, 0.4, cfg.primary if i % 2 == 0 else cfg.accent)
        add_text(slide, str(i + 1), tx + 0.16, ry + (row_h - 0.4) / 2 + 0.02, 0.4, 0.36, size=12.5, color=(255, 255, 255), bold=True, align=PP_ALIGN.CENTER, minimum=10)
        label, body = _split_item(item)
        add_rich_bullet(slide, label, body, tx + 0.7, ry + 0.04, 4.74, row_h - 0.08, size=16.5, color=cfg.ink, muted=cfg.muted)


def _bullets_alt_card(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    _bullets(prs, cfg, page, idx)


def _mix_rgb(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(round(a[i] * (1.0 - t) + b[i] * t)) for i in range(3))  # type: ignore[return-value]


def _card_fill(cfg: PromoTheme, i: int) -> tuple[int, int, int]:
    """卡片底色不用纯白：主题淡色与更浅的奶油色交替，图文区始终有颜色承托。"""
    return cfg.tint if i % 2 == 0 else _mix_rgb(cfg.tint, (255, 255, 255), 0.42)


def _stable_choice(page: dict[str, Any], idx: int, options: Sequence[str]) -> str:
    seed = sum(ord(ch) for ch in (str(page.get("title") or "") + str(page.get("subtitle") or "")))
    return options[(seed + idx * 5) % len(options)]


def _pick_variant(cfg: PromoTheme, count: int, page: dict[str, Any], idx: int, options: Sequence[str]) -> str:
    """相邻同类页面换构图；风格 DNA 只决定起点，不再把风格锁死成一两种构图。"""
    opts = list(options)
    if not opts:
        return ""
    dna = cfg.dna or {}
    kind = int(dna.get("cards", 0) or 0)
    preferred = {
        0: ("grid-2x2", "columns", "duo-split"),
        1: ("overlay-grid", "overlay-trio", "filmstrip", "overlay-duo", "overlay-hero"),
        2: ("feature-stack", "hero-stack", "top-columns", "filmstrip"),
    }.get(kind, ())
    biased = [o for o in opts if any(p in o for p in preferred)]
    if biased:
        # 偏好构图只占一部分权重，其余构图仍按种子轮入，避免 15 套风格退化成 3 类模板。
        opts = biased + [o for o in opts if o not in biased]
    seed = cfg.seed + sum(ord(ch) for ch in (str(page.get("title") or "") + str(page.get("subtitle") or ""))) + idx * 7
    first = opts[seed % len(opts)]
    last = cfg._last_card_variant.get(count)
    if len(opts) > 1 and first == last:
        first = opts[(opts.index(first) + 1) % len(opts)]
    cfg._last_card_variant[count] = first
    return first


def _photo_probe(cfg: PromoTheme, page: dict[str, Any], item_text: str, extra: str = "") -> str:
    """条目自身有明确主题词就先按条目配图，防止页面标题把整页图片锁成同一种。"""
    own = f"{item_text} {extra}"
    if cfg.related_photos(own):
        return own
    return f"{page.get('title') or ''} {page.get('subtitle') or ''} {own}"


def _pick_card_photos(cfg: PromoTheme, page: dict[str, Any], items: list[str], idx: int) -> list[Photo]:
    """每个条目先按自己的语义配图，避免页副标题里的某个维度把整页都配成同一组图。"""
    photos: list[Photo] = []
    page_probe = f"{page.get('title') or ''} {page.get('subtitle') or ''}"
    for i, item in enumerate(items):
        probe = item if cfg.related_photos(item) else f"{page_probe} {item}"
        photos.append(cfg.photo_for(probe, idx + i))
    return photos


def _card_number_badge(
    slide: Any, cfg: PromoTheme, x: float, y: float, d: float, i: int, accent: tuple[int, int, int],
    *, dark_text: bool = False,
) -> None:
    add_circle(slide, x, y, d, accent)
    add_text(
        slide, f"{i + 1:02d}", x, y + 0.02, d, d - 0.04,
        size=12.5 if d >= 0.44 else 10.5, color=cfg.dark if dark_text else (255, 255, 255),
        bold=True, align=PP_ALIGN.CENTER, minimum=8.5,
    )


def _draw_horizontal_card(
    slide: Any, cfg: PromoTheme, x: float, y: float, w: float, h: float,
    i: int, item: str, photo: Photo, *, compact: bool = False, photo_full: bool = False,
) -> None:
    """左图右文卡片：图片嵌在卡片内部，文字区铺主题淡色，整张卡无大片空白。"""
    accent = cfg.primary if i % 2 == 0 else cfg.accent
    fill = _card_fill(cfg, i)
    add_rect(slide, x, y, w, h, fill=fill, line=cfg.tint, line_pt=1.1, radius=0.08, name="content_card")
    add_rect(slide, x, y + 0.14, 0.075, h - 0.28, fill=accent, rounded=True, radius=0.5, name="card_accent_bar")
    pad = 0.08 if compact else 0.11
    if w >= 8.2:
        pw = min(3.05, w * 0.27)
    elif w >= 5.0:
        pw = min(2.05, w * 0.35)
    else:
        pw = min(1.35, w * 0.34)
    if compact and w < 8.0:
        pw = min(pw, max(0.95, h - 0.16))
    ph = h - pad * 2
    px = x + pad + 0.025
    py = y + pad
    add_masked_picture(
        slide, str(photo.path), px, py, pw, ph,
        mask="roundRect", radius=0.07, border=(255, 255, 255), border_pt=1.3, name="card_photo",
    )
    tx = px + pw + (0.14 if compact else 0.18)
    tw = x + w - tx - 0.14
    label, body = _split_item(item)
    if compact:
        big_row = h >= 1.34
        d = 0.44 if big_row else 0.36
        badge_y = y + pad + (0.05 if big_row else 0.02)
        _card_number_badge(slide, cfg, tx, badge_y, d, i, accent, dark_text=(accent == cfg.accent))
        title_y = y + pad + (0.03 if big_row else 0.0)
        add_text(slide, label, tx + d + 0.12, title_y, max(0.6, tw - d - 0.12), 0.42 if big_row else 0.38,
                 size=18.5 if big_row else 16.0, color=cfg.ink, bold=True, minimum=13.5, line_spacing=1.04, clip_limit=24)
        if body:
            body_dy = 0.54 if big_row else 0.42
            add_text(slide, body, tx, y + pad + body_dy, tw, max(0.28, h - pad - body_dy - 0.04),
                     size=14.2 if big_row else 12.6, color=cfg.muted, minimum=11.2, line_spacing=1.1, clip_limit=60)
        return
    d = 0.46
    _card_number_badge(slide, cfg, tx, y + pad + 0.03, d, i, accent, dark_text=(accent == cfg.accent))
    add_text(slide, label, tx + d + 0.14, y + pad, max(0.8, tw - d - 0.14), 0.46,
             size=19.0, color=cfg.ink, bold=True, minimum=14.5, line_spacing=1.04, clip_limit=28)
    if body:
        body_y = y + pad + 0.54
        body_h = max(0.4, y + h - pad - body_y - 0.03)
        add_text(slide, body, tx, body_y, tw, body_h, size=14.8, color=cfg.muted,
                 minimum=11.8, line_spacing=1.12, clip_limit=84)


def _draw_top_card(
    slide: Any, cfg: PromoTheme, x: float, y: float, w: float, h: float,
    i: int, item: str, photo: Photo,
) -> None:
    """上图下文卡片：适合竖长栏位，照片占上半部，主题淡色托住文字区。"""
    accent = cfg.primary if i % 2 == 0 else cfg.accent
    add_rect(slide, x, y, w, h, fill=_card_fill(cfg, i), line=cfg.tint, line_pt=1.1, radius=0.08, name="content_card")
    add_rect(slide, x, y + 0.14, 0.075, h - 0.28, fill=accent, rounded=True, radius=0.5, name="card_accent_bar")
    pad = 0.13
    ph = max(1.2, h * 0.49)
    add_masked_picture(
        slide, str(photo.path), x + pad, y + pad, w - pad * 2, ph,
        mask="roundRect", radius=0.07, border=(255, 255, 255), border_pt=1.4, name="card_photo",
    )
    body_top = y + pad + ph + 0.16
    label, body = _split_item(item)
    d = 0.5
    _card_number_badge(slide, cfg, x + pad + 0.04, body_top, d, i, accent, dark_text=(accent == cfg.accent))
    add_text(slide, label, x + pad + 0.64, body_top - 0.02, w - pad * 2 - 0.68, 0.52,
             size=20.0 if w >= 4.5 else 17.5, color=cfg.ink, bold=True, minimum=14.5, line_spacing=1.05, clip_limit=26)
    if body:
        body_y = body_top + 0.62
        body_h = max(0.4, y + h - pad - body_y)
        add_text(slide, body, x + pad + 0.04, body_y, w - pad * 2 - 0.08, body_h,
                 size=15.4 if w >= 4.5 else 14.0, color=cfg.muted, minimum=11.8, line_spacing=1.14, clip_limit=88)


def _draw_feature_card(
    slide: Any, cfg: PromoTheme, x: float, y: float, w: float, h: float,
    i: int, item: str, photo: Photo,
) -> None:
    accent = cfg.primary if i % 2 == 0 else cfg.accent
    add_rect(slide, x, y, w, h, fill=_card_fill(cfg, i), line=cfg.tint, line_pt=1.2, radius=0.09, name="content_card")
    pad = 0.14
    ph = h * 0.60
    add_masked_picture(
        slide, str(photo.path), x + pad, y + pad, w - pad * 2, ph,
        mask="roundRect", radius=0.08, border=(255, 255, 255), border_pt=1.5, name="card_photo",
    )
    body_top = y + pad + ph + 0.16
    label, body = _split_item(item)
    d = 0.56
    _card_number_badge(slide, cfg, x + pad + 0.06, body_top + 0.02, d, i, accent, dark_text=(accent == cfg.accent))
    add_text(slide, label, x + pad + 0.74, body_top, w - pad * 2 - 0.78, 0.54,
             size=23.0, color=cfg.ink, bold=True, minimum=16.0, line_spacing=1.05, clip_limit=26)
    if body:
        body_y = body_top + 0.64
        body_h = max(0.4, y + h - pad - body_y)
        add_text(slide, body, x + pad + 0.06, body_y, w - pad * 2 - 0.12, body_h,
                 size=15.6, color=cfg.muted, minimum=12.2, line_spacing=1.16, clip_limit=96)


def _focus_key(cfg: PromoTheme, page: dict[str, Any]) -> str:
    # 只有整页（标题+副题+所有条目）确实都围绕同一个维度/对象时才走「双图聚焦页」；
    # 页面里出现多个维度标签时走普通多卡页，避免把汇总页误判成单对象页。
    parts: list[str] = [str(page.get("title") or ""), str(page.get("subtitle") or "")]
    for key in ("cards", "bullets", "kpis"):
        for item in page.get(key) or []:
            parts.append(str(item or ""))
    return cfg.focus_match(" ".join(parts))


def _draw_focus_feature(
    slide: Any, cfg: PromoTheme, page: dict[str, Any], idx: int, items: list[str], focus_key: str,
) -> None:
    """单对象/单维度聚焦页：两张对应实拍压阵，右侧信息改成满填淡色条。"""
    x0, y0, total_w, total_h = 0.62, 2.08, 12.1, 4.92
    lw = 5.35
    probe = f"{page.get('title') or ''} {page.get('subtitle') or ''} {focus_key}"
    photos: list[Photo] = []
    for k in range(2):
        p = cfg.photo_for_related(probe, idx + k)
        if p is not None and p.path not in [q.path for q in photos]:
            photos.append(p)
    if photos:
        if len(photos) >= 2:
            add_photo(slide, photos[0], x0, y0, lw, 3.18, caption=True)
            add_photo(slide, photos[1], x0, y0 + 3.34, lw, 1.58, caption=False)
        else:
            add_photo(slide, photos[0], x0, y0, lw, total_h, caption=True)
    else:
        add_rect(slide, x0, y0, lw, total_h, fill=cfg.primary, line=cfg.tint, line_pt=1.0, radius=0.09, name="focus_fallback_panel")
    rx = x0 + lw + 0.2
    rw = total_w - lw - 0.2
    n = max(1, len(items))
    gap = 0.14
    row_h = (total_h - gap * (n - 1)) / n
    for i, item in enumerate(items):
        cy = y0 + i * (row_h + gap)
        accent = cfg.primary if i % 2 == 0 else cfg.accent
        add_rect(slide, rx, cy, rw, row_h, fill=_card_fill(cfg, i), line=cfg.tint, line_pt=1.05, radius=0.08, name="content_card")
        add_rect(slide, rx, cy + 0.14, 0.085, row_h - 0.28, fill=accent, rounded=True, radius=0.5, name="card_accent_bar")
        d = 0.56 if row_h >= 1.35 else 0.44
        _card_number_badge(slide, cfg, rx + 0.23, cy + (row_h - d) / 2, d, i, accent, dark_text=(accent == cfg.accent))
        label, body = _split_item(item)
        tx = rx + 0.23 + d + 0.16
        tw = rw - (tx - rx) - 0.18
        if row_h >= 1.35:
            add_text(slide, label, tx, cy + 0.12, tw, 0.48, size=20.0, color=cfg.ink, bold=True,
                     minimum=15.0, line_spacing=1.04, clip_limit=26)
            if body:
                add_text(slide, body, tx, cy + 0.62, tw, max(0.32, row_h - 0.72), size=14.8, color=cfg.muted,
                         minimum=11.8, line_spacing=1.14, clip_limit=96)
        else:
            add_text(slide, label, tx, cy + 0.08, tw, 0.34, size=16.2, color=cfg.ink, bold=True,
                     minimum=13.0, line_spacing=1.02, clip_limit=24)
            if body:
                add_text(slide, body, tx, cy + 0.43, tw, max(0.24, row_h - 0.48), size=12.5, color=cfg.muted,
                         minimum=10.6, line_spacing=1.06, clip_limit=58)
    _page_note(slide, cfg, page)


def _draw_overlay_card(
    slide: Any, cfg: PromoTheme, x: float, y: float, w: float, h: float,
    i: int, item: str, photo: Photo,
) -> None:
    """满幅图片卡：照片铺满整卡，底部深色渐变压字，不再使用浅色卡片底板。"""
    add_masked_picture(
        slide, str(photo.path), x, y, w, h,
        mask="roundRect", radius=0.07, border=(255, 255, 255), border_pt=1.0,
        scrim=(90, [(0.0, cfg.dark, 0.12), (0.4, (0, 0, 0), 0.2), (1.0, cfg.dark, 0.9)]),
        name="card_photo",
    )
    accent = cfg.accent if i % 2 else cfg.primary
    add_mask_overlay(slide, x + 0.16, y + 0.16, 0.6, 0.34, mask="roundRect", radius=0.5,
                     fill=cfg.dark, alpha=0.62, name="overlay_badge_bg")
    add_text(slide, f"{i + 1:02d}", x + 0.16, y + 0.18, 0.6, 0.29, size=11.5, color=(255, 255, 255),
             bold=True, align=PP_ALIGN.CENTER, minimum=9)
    label, body = _split_item(item)
    has_body = bool(body) and h >= 1.85
    footer_h = min(1.38 if has_body else 0.9, h - 0.18)
    add_mask_overlay(slide, x, y + h - footer_h, w, footer_h, mask="roundRect", radius=0.07,
                     fill=cfg.dark, alpha=0.84, name="overlay_card_footer")
    if has_body:
        add_rect(slide, x + 0.2, y + h - 1.28, 0.5, 0.06, fill=accent, rounded=False, name="card_accent_bar")
        add_text(slide, label, x + 0.2, y + h - 1.18, w - 0.4, 0.46,
                 size=21 if w >= 3.2 else 18.5, color=(255, 255, 255), bold=True,
                 minimum=14.5, line_spacing=1.02, clip_limit=26)
        add_text(slide, body, x + 0.2, y + h - 0.64, w - 0.4, 0.44,
                 size=13.2 if w >= 3.2 else 12.2, color=_mix_rgb((255, 255, 255), cfg.tint, 0.12),
                 minimum=10.8, line_spacing=1.08, clip_limit=44)
    else:
        add_rect(slide, x + 0.2, y + h - 0.78, 0.5, 0.06, fill=accent, rounded=False, name="card_accent_bar")
        add_text(slide, label, x + 0.2, y + h - 0.68, w - 0.4, 0.46,
                 size=21 if w >= 3.2 else 18.5, color=(255, 255, 255), bold=True,
                 minimum=14.5, line_spacing=1.02, clip_limit=26)


def _cards(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    """图片卡：实拍图嵌进卡片内部，构图随条目数量/内容/文稿风格动态切换。"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.bg)
    add_brand_mark(slide, cfg)
    _page_title(slide, cfg, str(page.get("title") or ""), str(page.get("subtitle") or ""))
    items = [_clean(x) for x in (page.get("cards") or page.get("bullets") or []) if _clean(x)][:6]
    if not items:
        items = [cfg.name or _clean(page.get("title") or cfg.title)]
    focus_key = _focus_key(cfg, page) if page.get("focus") else ""
    if focus_key and 2 <= len(items) <= 4:
        _draw_focus_feature(slide, cfg, page, idx, items, focus_key)
        return
    photos = _pick_card_photos(cfg, page, items, idx)
    x0, y0, total_w, total_h = 0.62, 2.08, 12.1, 4.92
    gap = 0.18
    n = len(items)
    if n == 1:
        _draw_horizontal_card(slide, cfg, x0, y0, total_w, total_h, 0, items[0], photos[0], photo_full=True)
    elif n == 2:
        variant = _pick_variant(cfg, 2, page, idx, ("duo-split", "top-columns", "overlay-duo"))
        cw = (total_w - gap) / 2
        for i in range(2):
            cx = x0 + i * (cw + gap)
            if variant == "overlay-duo":
                _draw_overlay_card(slide, cfg, cx, y0, cw, total_h, i, items[i], photos[i])
            elif variant == "top-columns":
                _draw_top_card(slide, cfg, cx, y0, cw, total_h, i, items[i], photos[i])
            else:
                _draw_horizontal_card(slide, cfg, cx, y0, cw, total_h, i, items[i], photos[i])
    elif n == 3:
        variant = _pick_variant(cfg, 3, page, idx, ("columns", "hero-stack", "overlay-trio", "overlay-hero"))
        cw = (total_w - gap * 2) / 3
        if variant == "columns":
            for i in range(3):
                _draw_top_card(slide, cfg, x0 + i * (cw + gap), y0, cw, total_h, i, items[i], photos[i])
        elif variant == "overlay-trio":
            for i in range(3):
                _draw_overlay_card(slide, cfg, x0 + i * (cw + gap), y0, cw, total_h, i, items[i], photos[i])
        elif variant == "overlay-hero":
            lw = 6.2
            _draw_overlay_card(slide, cfg, x0, y0, lw, total_h, 0, items[0], photos[0])
            rx = x0 + lw + gap
            rw = total_w - lw - gap
            ch = (total_h - gap) / 2
            for j in range(2):
                _draw_overlay_card(slide, cfg, rx, y0 + j * (ch + gap), rw, ch, j + 1, items[j + 1], photos[j + 1])
        else:
            lw = 5.72
            _draw_feature_card(slide, cfg, x0, y0, lw, total_h, 0, items[0], photos[0])
            rx = x0 + lw + gap
            rw = total_w - lw - gap
            ch = (total_h - gap) / 2
            for j in range(2):
                _draw_horizontal_card(slide, cfg, rx, y0 + j * (ch + gap), rw, ch, j + 1, items[j + 1], photos[j + 1])
    elif n == 4:
        variant = _pick_variant(cfg, 4, page, idx, ("grid-2x2", "feature-stack", "overlay-grid", "filmstrip"))
        if variant == "grid-2x2":
            cw = (total_w - gap) / 2
            ch = (total_h - gap) / 2
            for i in range(4):
                _draw_horizontal_card(
                    slide, cfg, x0 + (i % 2) * (cw + gap), y0 + (i // 2) * (ch + gap),
                    cw, ch, i, items[i], photos[i],
                )
        elif variant == "overlay-grid":
            cw = (total_w - gap) / 2
            ch = (total_h - gap) / 2
            for i in range(4):
                _draw_overlay_card(
                    slide, cfg, x0 + (i % 2) * (cw + gap), y0 + (i // 2) * (ch + gap),
                    cw, ch, i, items[i], photos[i],
                )
        elif variant == "filmstrip":
            eg = 0.14
            cw = (total_w - eg * 3) / 4
            for i in range(4):
                _draw_overlay_card(slide, cfg, x0 + i * (cw + eg), y0, cw, total_h, i, items[i], photos[i])
        else:
            lw = 5.95
            _draw_feature_card(slide, cfg, x0, y0, lw, total_h, 0, items[0], photos[0])
            rx = x0 + lw + gap
            rw = total_w - lw - gap
            ch = (total_h - gap * 2) / 3
            for j in range(3):
                _draw_horizontal_card(
                    slide, cfg, rx, y0 + j * (ch + gap), rw, ch, j + 1,
                    items[j + 1], photos[j + 1], compact=True,
                )
    elif n == 5:
        variant = _pick_variant(cfg, 5, page, idx, ("grid-bottom-wide", "feature-stack", "overlay-grid5"))
        if variant == "overlay-grid5":
            cw = (total_w - gap) / 2
            ch = (total_h - gap * 2) / 3
            for i in range(4):
                _draw_overlay_card(
                    slide, cfg, x0 + (i % 2) * (cw + gap), y0 + (i // 2) * (ch + gap),
                    cw, ch, i, items[i], photos[i],
                )
            _draw_overlay_card(slide, cfg, x0, y0 + (ch + gap) * 2, total_w, ch, 4, items[4], photos[4])
        elif variant == "grid-bottom-wide":
            cw = (total_w - gap) / 2
            ch = (total_h - gap * 2) / 3
            for i in range(4):
                _draw_horizontal_card(
                    slide, cfg, x0 + (i % 2) * (cw + gap), y0 + (i // 2) * (ch + gap),
                    cw, ch, i, items[i], photos[i], compact=True,
                )
            _draw_horizontal_card(
                slide, cfg, x0, y0 + (ch + gap) * 2, total_w, ch, 4, items[4], photos[4],
            )
        else:
            lw = 5.9
            _draw_feature_card(slide, cfg, x0, y0, lw, total_h, 0, items[0], photos[0])
            rx = x0 + lw + gap
            rw = total_w - lw - gap
            ch = (total_h - gap * 3) / 4
            for j in range(4):
                _draw_horizontal_card(
                    slide, cfg, rx, y0 + j * (ch + gap), rw, ch, j + 1,
                    items[j + 1], photos[j + 1], compact=True,
                )
    else:
        variant = _pick_variant(cfg, 6, page, idx, ("grid-3x2", "overlay-grid6"))
        cols = 3
        cw = (total_w - gap * (cols - 1)) / cols
        ch = (total_h - gap) / 2
        for i in range(min(n, 6)):
            cx, cy = x0 + (i % cols) * (cw + gap), y0 + (i // cols) * (ch + gap)
            if variant == "overlay-grid6":
                _draw_overlay_card(slide, cfg, cx, cy, cw, ch, i, items[i], photos[i])
            else:
                _draw_horizontal_card(slide, cfg, cx, cy, cw, ch, i, items[i], photos[i])
    _page_note(slide, cfg, page)


def _kpi_value_size(num: str, width: float, numeric: bool, base: float = 38) -> float:
    longest = _visual_len(num or "—")
    fit = width * 72.0 / (max(1.0, longest) * 1.06)
    floor = 24 if numeric else 20
    return max(floor, min(base, math.floor(fit * 2) / 2))


def _kpi_band(slide: Any, cfg: PromoTheme, page: dict[str, Any], idx: int, items: list[str]) -> None:
    """数字条 + 底部三联图：上方深色数据带，下方实拍横条，完全脱离数字卡片墙。"""
    x0, band_y, band_w, band_h = 0.62, 2.08, 12.1, 2.16
    add_rect(slide, x0, band_y, band_w, band_h, fill=_mix_rgb(cfg.dark, cfg.primary, 0.22),
             rounded=True, radius=0.08, name="kpi_band")
    add_rect(slide, x0, band_y + 0.16, 0.09, band_h - 0.32, fill=cfg.accent, rounded=True, radius=0.5, name="kpi_accent_bar")
    n = max(1, len(items))
    cw = (band_w - 0.3) / n
    for i, item in enumerate(items):
        num, label = _split_kpi(item)
        cx = x0 + 0.16 + i * cw
        if i:
            add_rect(slide, cx - 0.04, band_y + 0.3, 0.015, band_h - 0.6, fill=_mix_rgb(cfg.dark, (255, 255, 255), 0.22),
                     rounded=False, name="kpi_divider")
        numeric = bool(re.match(r"^[+\-¥￥$]?\s*\d", num)) and len(num) <= 14
        size = _kpi_value_size(num, cw - 0.35, numeric, base=40 if n <= 3 else 34)
        add_text(slide, num, cx + 0.14, band_y + 0.26, cw - 0.28, 0.86, size=size, color=(255, 255, 255),
                 bold=True, minimum=18, clip_limit=16)
        add_rect(slide, cx + 0.16, band_y + 1.18, 0.5, 0.055, fill=cfg.accent, rounded=False, name="kpi_rule")
        add_text(slide, label, cx + 0.14, band_y + 1.34, cw - 0.28, 0.64, size=14 if n >= 3 else 15.5,
                 color=_mix_rgb((255, 255, 255), cfg.tint, 0.2), bold=True, minimum=11, line_spacing=1.12, clip_limit=36)
    pics = cfg.pick_photos(_photo_pages_text(page), 3)
    py, ph = band_y + band_h + 0.2, 2.5
    gap = 0.14
    if len(pics) >= 3:
        widths = [5.3, 3.2, 3.32]
    elif len(pics) == 2:
        widths = [5.98, 5.98]
    else:
        widths = [12.1]
    px = x0
    for j, photo in enumerate(pics[:3]):
        wj = widths[j] if j < len(widths) else 3.2
        add_photo(slide, photo, px, py, wj, ph, caption=(j == 0))
        px += wj + gap


def _kpi_rail(slide: Any, cfg: PromoTheme, page: dict[str, Any], idx: int, items: list[str]) -> None:
    """左图右数字轨道：一张主视觉压阵，右侧大号数字纵向排列，替代 2×2 方块。"""
    x0, y0, total_w, total_h = 0.62, 2.08, 12.1, 4.86
    photo = cfg.photo_for(_photo_pages_text(page), idx)
    add_photo(slide, photo, x0, y0, 4.75, total_h, caption=True)
    rx = x0 + 4.95
    rw = total_w - 4.95
    n = max(1, len(items))
    gap = 0.14
    row_h = (total_h - gap * (n - 1)) / n
    for i, item in enumerate(items):
        num, label = _split_kpi(item)
        ry = y0 + i * (row_h + gap)
        accent = cfg.primary if i % 2 == 0 else cfg.accent
        add_rect(slide, rx, ry, rw, row_h, fill=_card_fill(cfg, i + idx), line=cfg.tint, line_pt=1.05,
                 radius=0.08, name="kpi_tile")
        add_rect(slide, rx, ry + 0.16, 0.085, row_h - 0.32, fill=accent, rounded=True, radius=0.5, name="kpi_accent_bar")
        numeric = bool(re.match(r"^[+\-¥￥$]?\s*\d", num)) and len(num) <= 14
        nw = min(2.35, rw * 0.34)
        size = _kpi_value_size(num, nw - 0.2, numeric, base=34 if n <= 3 else 28)
        add_text(slide, num, rx + 0.24, ry + (row_h - 0.72) / 2, nw, 0.72, size=size, color=cfg.primary,
                 bold=True, minimum=14, clip_limit=16)
        add_text(slide, label, rx + 0.3 + nw, ry + 0.12, rw - nw - 0.5, row_h - 0.24, size=15.5 if row_h >= 1.1 else 14,
                 color=cfg.ink, bold=True, minimum=11.5, line_spacing=1.12, clip_limit=48)


def _kpi(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    """关键数字页：按文稿风格在 2×2 图卡 / 数据条 / 左图右轨之间切换。"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.bg)
    add_brand_mark(slide, cfg)
    _page_title(slide, cfg, str(page.get("title") or ""), str(page.get("subtitle") or ""))
    items = [_clean(x) for x in (page.get("kpis") or page.get("bullets") or []) if _clean(x)][:4]
    if not items:
        items = [_clean(page.get("title") or cfg.title)]
    kpi_kind = int((cfg.dna or {}).get("cards", 0) or 0)
    if kpi_kind == 1:
        _kpi_band(slide, cfg, page, idx, items)
        _page_note(slide, cfg, page)
        return
    if kpi_kind == 2:
        _kpi_rail(slide, cfg, page, idx, items)
        _page_note(slide, cfg, page)
        return
    x0, y0, total_w, total_h = 0.62, 2.08, 12.1, 4.86
    gx, gy = 0.22, 0.2
    n = len(items)
    cols = 1 if n == 1 else 2
    rows = 1 if n <= 2 else 2
    boxes: list[tuple[int, float, float, float, float]] = []
    if n == 3:
        cw = (total_w - gx) / 2
        ch = (total_h - gy) / 2
        boxes = [(0, 0.0, 0.0, cw, ch), (1, cw + gx, 0.0, cw, ch), (2, 0.0, ch + gy, total_w, ch)]
    else:
        cw = (total_w - gx * (cols - 1)) / cols
        ch = (total_h - gy * (rows - 1)) / max(1, rows)
        for i in range(n):
            c, r = i % cols, i // cols
            boxes.append((i, c * (cw + gx), r * (ch + gy), cw, ch))
    focus_key = _focus_key(cfg, page) if page.get("focus") else ""
    focus_probe = f"{page.get('title') or ''} {page.get('subtitle') or ''} {focus_key}" if focus_key else ""
    for i, ox, oy, cw, ch in boxes:
        tx, ty = x0 + ox, y0 + oy
        num, label = _split_kpi(items[i])
        accent = cfg.primary if i % 2 == 0 else cfg.accent
        add_rect(slide, tx, ty, cw, ch, fill=_card_fill(cfg, i + idx), line=cfg.tint, line_pt=1.15, radius=0.09, name="kpi_tile")
        add_rect(slide, tx, ty + 0.22, 0.1, ch - 0.44, fill=accent, rounded=True, radius=0.5, name="kpi_accent_bar")
        photo: Photo | None = None
        if focus_key:
            # 单对象页只配该维度的实拍；条目多于该维度图片数时不拿别的维度凑数，右侧改做主题徽章
            photo = cfg.photo_for_related(focus_probe, idx + i)
        if photo is None and not focus_key:
            photo = cfg.photo_for(_photo_probe(cfg, page, items[i]), idx + i)
        pad = 0.12
        if cw >= 8.0:
            pw = min(3.55, cw * 0.30)
        elif cw >= 5.0:
            pw = min(1.92, cw * 0.34)
        else:
            pw = max(1.6, cw * 0.36)
        px = tx + cw - pad - pw
        if photo is not None:
            add_masked_picture(
                slide, str(photo.path), px, ty + pad, pw, ch - pad * 2,
                mask="roundRect", radius=0.08, border=(255, 255, 255), border_pt=1.4, name="kpi_photo",
            )
        else:
            panel_h = ch - pad * 2
            add_rect(slide, px, ty + pad, pw, panel_h, fill=accent, line=(255, 255, 255), line_pt=1.4, radius=0.08, name="kpi_badge_panel")
            joined = f"{num}{label}"
            badge = (num or label or cfg.name)[:2]
            cy = ty + pad + panel_h / 2
            add_text(slide, badge, px, cy - 0.62, pw, 1.04, size=36 if len(badge) == 2 else 26, color=(255, 255, 255),
                     bold=True, minimum=22, line_spacing=1.0, align=PP_ALIGN.CENTER, clip_limit=6)
            add_rect(slide, px + pw / 2 - 0.3, cy + 0.52, 0.6, 0.055, fill=(255, 255, 255), rounded=False, name="kpi_badge_rule")
        content_x = tx + 0.42
        content_w = max(1.9, px - content_x - 0.2)
        is_numeric = bool(re.match(r"^[+\-¥￥$]?\s*\d", num)) and len(num) <= 14
        num_size = 46 if cw >= 8.0 and is_numeric else (38 if is_numeric else 27)
        num_y = ty + (0.22 if ch >= 2.6 else 0.28)
        num_h = 0.82 if ch >= 2.6 else 0.78
        add_text(slide, num, content_x, num_y, content_w, num_h, size=num_size, color=cfg.primary,
                 bold=True, minimum=20, clip_limit=16)
        rule_y = num_y + num_h + 0.04
        add_rect(slide, content_x + 0.02, rule_y, 0.56, 0.06, fill=cfg.accent, rounded=False, name="kpi_rule")
        label_y = rule_y + 0.12
        add_text(slide, label, content_x, label_y, content_w, max(0.42, ty + ch - label_y - 0.12), size=16.5,
                 color=cfg.ink, bold=True, minimum=12.5, line_spacing=1.14, clip_limit=52)
    _page_note(slide, cfg, page)


def _timeline(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.bg)
    add_brand_mark(slide, cfg)
    _page_title(slide, cfg, str(page.get("title") or ""), str(page.get("subtitle") or ""))
    photo = cfg.photo_for(_photo_pages_text(page), idx)
    add_photo(slide, photo, 0.62, 2.08, 4.72, 4.92, caption=True)
    raw_items = page.get("items") or page.get("bullets") or []
    parsed: list[tuple[str, str, str]] = []
    for it in raw_items:
        if isinstance(it, dict):
            parsed.append(
                (_clip(it.get("time") or "", 8), _clean(it.get("title") or ""), _clean(it.get("desc") or ""))
            )
        else:
            t = _clean(it)
            m = re.match(r"^(19|20)\d{2}[年.]?\s*[｜|：:\s-]*\s*(.*)$", t)
            if m:
                parsed.append((m.group(0)[:4], m.group(2), ""))
            else:
                label, desc = _split_item(t)
                parsed.append(("", label, desc))
    parsed = [(a, b, c) for a, b, c in parsed if b or c][:5]
    if not parsed:
        parsed = [("01", cfg.title, "")]
    # 规整：没有年份的「至今/现在」直接当时间标签；整句叙述且无短标题时整句放进说明区换行显示
    tidy: list[tuple[str, str, str]] = []
    era_re = re.compile(
        r"^(?:1\d{3}|20\d{2})年?$|^[\u4e00-\u9fff]{1,4}(?:朝|代|年间|时期)$|"
        r"^(?:今天|当前|至今|现在|目前|未来|如今)$"
    )
    for time_text, title, desc in parsed:
        time_text, title, desc = _clean(time_text), _clean(title), _clean(desc)
        if not time_text and title and desc and era_re.match(title):
            # 年份/朝代被模型写进标题而 time 为空：把它当大号时间标签，说明另起一行
            time_text, title = title, ""
        if not desc and len(title) > 16:
            title, desc = "", title
        tidy.append((time_text, title, desc))
    parsed = tidy
    x0, y0, total_h = 0.62, 2.08, 4.92
    lw = 4.34
    add_photo(slide, photo, x0, y0, lw, total_h, caption=True)
    rx = x0 + lw + 0.18
    rw = 12.72 - rx
    n = len(parsed)
    gap = 0.12
    row_h = (total_h - gap * (n - 1)) / n
    compact = row_h < 1.15
    for i, (time_text, title, desc) in enumerate(parsed):
        ry = y0 + i * (row_h + gap)
        accent = cfg.accent if i % 2 else cfg.primary
        add_rect(slide, rx, ry, rw, row_h, fill=_card_fill(cfg, i), line=cfg.tint, line_pt=1.1, radius=0.09, name="timeline_row")
        add_rect(slide, rx, ry + 0.13, 0.085, row_h - 0.26, fill=accent, rounded=True, radius=0.5, name="timeline_accent")
        pad = 0.09
        pw = min(0.78 if compact else 1.04, row_h - pad * 2)
        photo_i = cfg.photo_for(_photo_probe(cfg, page, f"{time_text} {title} {desc}"), idx + i)
        add_masked_picture(
            slide, str(photo_i.path), rx + rw - pad - pw, ry + pad, pw, row_h - pad * 2,
            mask="roundRect", radius=0.07, border=(255, 255, 255), border_pt=1.2, name="timeline_photo",
        )
        tx = rx + 0.3
        time_w = 1.02 if compact else 1.26
        text_x = tx + time_w
        text_w = rx + rw - pad - pw - 0.14 - text_x
        add_text(slide, time_text or f"{i + 1:02d}", tx, ry + (0.1 if compact else 0.14), time_w,
                 min(0.46, row_h - 0.16), size=17.5 if compact else 21, color=cfg.primary, bold=True,
                 minimum=13.5, line_spacing=1.0, align=PP_ALIGN.LEFT, clip_limit=6 if len(time_text or "") > 4 else None)
        if title:
            add_text(slide, title, text_x, ry + (0.08 if compact else 0.11), text_w, 0.38 if compact else 0.48,
                     size=15.6 if compact else 18.0, color=cfg.ink, bold=True, minimum=13.0, line_spacing=1.04, clip_limit=30)
            if desc:
                desc_y = ry + (0.44 if compact else 0.58)
                add_text(slide, desc, text_x, desc_y, text_w, max(0.26, ry + row_h - desc_y - 0.08),
                         size=12.2 if compact else 14.2, color=cfg.muted, minimum=10.6, line_spacing=1.1, clip_limit=52)
        elif desc:
            # 整句叙述（无短标题）：在时间右侧用正常字号换行铺开
            add_text(slide, desc, text_x, ry + 0.09, text_w, max(0.3, row_h - 0.18),
                     size=13.4 if compact else 15.2, color=cfg.ink, bold=False, minimum=11.5, line_spacing=1.16, clip_limit=64)


def _image_fullbleed(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    """满幅实拍 + 右侧半透明要点板：整页不再留白底，标题与图片融合。"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.dark)
    photo = cfg.photo_for(_photo_pages_text(page), idx)
    add_masked_picture(
        slide, str(photo.path), 0, 0, SLIDE_W, SLIDE_H, mask="rect", radius=0, name="cover_photo",
        scrim=(0, [(0.0, cfg.dark, 0.74), (0.5, cfg.dark, 0.42), (0.72, (0, 0, 0), 0.16), (1.0, (0, 0, 0), 0.24)]),
    )
    add_rect(slide, 0, 0, 4.6, 0.92, fill=cfg.dark, rounded=False, name="cover_brand_bar")
    add_brand_mark(slide, cfg, on_dark=True)
    title = _clean(page.get("title") or cfg.title)
    lines, size = _cover_title_plan(title, 6.25, base=34, minimum=23)
    sub = _clean(page.get("subtitle") or "")
    card_h = 0.76 + len(lines) * 0.64 + (0.62 if sub else 0.12)
    add_rect(slide, 0.5, 1.16, 6.65, card_h, fill=_mix_rgb(cfg.dark, cfg.primary, 0.15),
             line=_mix_rgb(cfg.primary, cfg.dark, 0.45), line_pt=1.0, rounded=True, radius=0.06, name="title_panel")
    add_rect(slide, 0.72, 1.36, 0.56, 0.07, fill=cfg.accent, rounded=False, name="accent_bar")
    _draw_title_lines(slide, lines, 0.72, 1.54, 6.25, 0.64, size, (255, 255, 255), minimum=22)
    if sub:
        add_text(slide, sub, 0.72, 1.54 + len(lines) * 0.64 + 0.02, 6.15, 0.56,
                 size=13.5, color=_mix_rgb((255, 255, 255), cfg.tint, 0.2),
                 bold=False, minimum=11.5, line_spacing=1.15, clip_limit=64)
    cap_w = min(max(1.8, len(photo.caption) * 0.2 + 0.5), 3.8)
    add_rect(slide, 0.68, 6.55, cap_w, 0.4, fill=cfg.dark, rounded=True, radius=0.5, name="cover_cap_bg")
    add_text(slide, photo.caption, 0.82, 6.59, cap_w - 0.3, 0.32, size=10.8, color=(255, 255, 255),
             bold=True, minimum=9.5)
    bullets = [_clean(x) for x in (page.get("bullets") or []) if _clean(x)][:5]
    if not bullets:
        bullets = cfg.tags or ([sub] if sub else [title])
    px, py, pw, ph = 7.72, 1.28, 5.0, 5.56
    add_rect(slide, px, py, pw, ph, fill=_mix_rgb(cfg.dark, cfg.primary, 0.3), line=_mix_rgb(cfg.primary, cfg.dark, 0.35),
             line_pt=1.0, radius=0.09, name="side_note_panel")
    add_rect(slide, px, py + 0.22, 0.08, 0.56, fill=cfg.accent, rounded=True, radius=0.5, name="side_note_bar")
    add_text(slide, "要 点", px + 0.24, py + 0.24, 2.2, 0.4, size=14, color=cfg.accent, bold=True, minimum=11.5)
    n = len(bullets)
    gap = 0.1
    row_h = min(1.08, (ph - 0.86 - gap * (n - 1)) / n)
    start_y = py + 0.82
    for i, item in enumerate(bullets):
        ry = start_y + i * (row_h + gap)
        add_circle(slide, px + 0.24, ry + 0.05, 0.34, cfg.primary if i % 2 == 0 else cfg.accent)
        add_text(slide, str(i + 1), px + 0.24, ry + 0.07, 0.34, 0.3, size=10.5, color=(255, 255, 255),
                 bold=True, align=PP_ALIGN.CENTER, minimum=8.5)
        label, body = _split_item(item)
        add_rich_bullet(slide, label, body, px + 0.7, ry, pw - 0.92, row_h - 0.04,
                        size=15.5 if row_h >= 0.98 else 14.2, color=(255, 255, 255),
                        muted=_mix_rgb((255, 255, 255), cfg.tint, 0.24))


def _image_topband(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    """顶部通栏实拍 + 底部多列要点：与左右分栏完全不同的横向骨架。"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.bg)
    add_brand_mark(slide, cfg)
    _page_title(slide, cfg, str(page.get("title") or ""), str(page.get("subtitle") or ""))
    photo = cfg.photo_for(_photo_pages_text(page), idx)
    bullets = [_clean(x) for x in (page.get("bullets") or []) if _clean(x)][:5]
    if not bullets:
        bullets = cfg.tags or [_clean(page.get("subtitle") or page.get("title") or cfg.title)]
    if not bullets:
        add_photo(slide, photo, 0.62, 2.08, 12.1, 4.92, caption=True)
        return
    add_photo(slide, photo, 0.62, 2.02, 12.1, 2.56, caption=True)
    n = len(bullets)
    cols = min(3, max(1, n))
    rows = math.ceil(n / cols)
    x0, y0, total_w, total_h = 0.62, 4.78, 12.1, 2.22
    gap = 0.14
    cw = (total_w - gap * (cols - 1)) / cols
    ch = (total_h - gap * (rows - 1)) / rows
    for i, item in enumerate(bullets):
        cx = x0 + (i % cols) * (cw + gap)
        cy = y0 + (i // cols) * (ch + gap)
        add_rect(slide, cx, cy, cw, ch, fill=_card_fill(cfg, i + idx), line=cfg.tint, line_pt=1.0, radius=0.08, name="side_note")
        add_rect(slide, cx + 0.16, cy + 0.14, 0.42, 0.055, fill=cfg.accent if i % 2 else cfg.primary, rounded=False, name="side_note_bar")
        add_text(slide, f"{i + 1:02d}", cx + 0.16, cy + 0.24, 0.5, 0.3, size=12, color=cfg.primary if i % 2 == 0 else cfg.accent,
                 bold=True, minimum=9.5)
        label, body = _split_item(item)
        add_rich_bullet(slide, label, body, cx + 0.16, cy + 0.54, cw - 0.32, ch - 0.64,
                        size=15.0 if rows == 1 and n <= 3 else 13.6, color=cfg.ink, muted=cfg.muted)


def _image_split(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.bg)
    add_brand_mark(slide, cfg)
    _page_title(slide, cfg, str(page.get("title") or ""), str(page.get("subtitle") or ""))
    bullets = [_clean(x) for x in (page.get("bullets") or []) if _clean(x)][:5]
    photo = cfg.photo_for(_photo_pages_text(page), idx)
    add_photo(slide, photo, 0.62, 2.08, 7.15, 4.92, caption=True)
    if bullets:
        x = 8.12
        w = 4.55
        n = len(bullets)
        row_h = min(1.5, (4.92 - 0.16 * (n - 1)) / n)
        total_h = row_h * n + 0.16 * (n - 1)
        start_y = 2.1 + max(0.0, (4.92 - total_h) / 2)
        for i, b in enumerate(bullets):
            ry = start_y + i * (row_h + 0.16)
            add_rect(slide, x, ry, w, row_h, fill=_card_fill(cfg, i), line=cfg.tint, line_pt=1.0, radius=0.14, name="side_note")
            add_rect(slide, x, ry + 0.18, 0.075, row_h - 0.36, fill=cfg.accent if i % 2 else cfg.primary, rounded=False, name="side_note_bar")
            add_circle(slide, x + 0.24, ry + (row_h - 0.36) / 2, 0.36, cfg.primary if i % 2 == 0 else cfg.accent)
            add_text(slide, str(i + 1), x + 0.24, ry + (row_h - 0.36) / 2 + 0.02, 0.36, 0.32, size=11.5, color=(255, 255, 255), bold=True, align=PP_ALIGN.CENTER, minimum=9.5)
            label, body = _split_item(b)
            add_rich_bullet(slide, label, body, x + 0.74, ry + 0.06, w - 0.9, row_h - 0.12, size=16.5 if row_h > 1.15 else 15, color=cfg.ink, muted=cfg.muted)


def _image(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    i_kind = int((cfg.dna or {}).get("cards", 0) or 0)
    if i_kind == 1:
        _image_fullbleed(prs, cfg, page, idx)
    elif i_kind == 2:
        _image_topband(prs, cfg, page, idx)
    else:
        _image_split(prs, cfg, page, idx)


def _gallery(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.bg)
    add_brand_mark(slide, cfg)
    _page_title(slide, cfg, str(page.get("title") or ""), str(page.get("subtitle") or ""), w=8.6)
    photos = cfg.pick_photos(_photo_pages_text(page), 3)
    if len(photos) < 3:
        photos = [cfg.photo_for(_photo_pages_text(page), i) for i in range(3)]
    chosen = photos[:3]
    if len(chosen) < 3:
        chosen = [cfg.photos[i % len(cfg.photos)] for i in range(3)]
    x0, y0, total_w, total_h = 0.62, 2.08, 12.1, 4.92
    gap = 0.2
    if (cfg.seed + idx) % 2 == 0:
        add_photo(slide, chosen[0], x0, y0, 7.0, total_h, caption=True)
        side_x = x0 + 7.0 + gap
        side_w = total_w - 7.0 - gap
    else:
        side_x = x0
        side_w = total_w - 7.0 - gap
        add_photo(slide, chosen[0], x0 + side_w + gap, y0, 7.0, total_h, caption=True)
    add_photo(slide, chosen[1], side_x, y0, side_w, (total_h - gap) / 2, caption=True)
    add_photo(slide, chosen[2], side_x, y0 + (total_h - gap) / 2 + gap, side_w, (total_h - gap) / 2, caption=True)


def _two_col(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.bg)
    add_brand_mark(slide, cfg)
    _page_title(slide, cfg, str(page.get("title") or ""), str(page.get("subtitle") or ""))
    cols = page.get("columns") or []
    if len(cols) < 2:
        bullets = [_clean(x) for x in (page.get("bullets") or [])][:6]
        half = (len(bullets) + 1) // 2
        cols = [{"title": "", "items": bullets[:half]}, {"title": "", "items": bullets[half:]}]
    for i, col in enumerate(cols[:2]):
        cx = 0.62 + i * 6.16
        add_rect(slide, cx, 2.08, 5.94, 4.92, fill=_mix_rgb(cfg.tint, (255, 255, 255), 0.46), line=cfg.tint, line_pt=1.2, radius=0.07, name="column_card")
        title = _clean(col.get("title") or f"板块 {i + 1}")
        items = [_clean(x) for x in (col.get("items") or []) if _clean(x)][:3]
        # 先看这一栏自己的标题/要点命中什么主题，再看整页主题，
        # 避免双栏页的两栏被页面标题统一配成同一个对象。
        photo = cfg.photo_for(_photo_probe(cfg, page, title, " ".join(items)), i + idx)
        add_photo(slide, photo, cx + 0.12, 2.2, 5.7, 2.18, caption=False)
        add_text(slide, title, cx + 0.28, 4.46, 5.4, 0.5, size=20, color=cfg.ink, bold=True, minimum=15)
        if items:
            avail = 6.88 - 5.0
            gap = 0.07
            row_h = min(0.60, (avail - gap * (len(items) - 1)) / len(items))
            for j, it in enumerate(items):
                yy = 5.0 + j * (row_h + gap)
                add_rect(slide, cx + 0.22, yy, 5.5, row_h, fill=_card_fill(cfg, j), rounded=True, radius=0.22, name="col_item_bg")
                add_circle(slide, cx + 0.36, yy + row_h / 2 - 0.07, 0.14, cfg.accent)
                label, body = _split_item(it)
                add_rich_bullet(slide, label, body, cx + 0.62, yy + 0.02, 4.98, row_h - 0.04, size=15, color=cfg.ink, muted=cfg.muted)


def _matrix(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    """四象限矩阵：每格右侧内嵌一张实拍图，左侧信息块铺淡色，避免白格空洞。"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.bg)
    add_brand_mark(slide, cfg)
    _page_title(slide, cfg, str(page.get("title") or ""), str(page.get("subtitle") or ""))
    cells = page.get("cells") or []
    items = cells[:4] if len(cells) >= 2 else [{"title": _clean(x), "items": []} for x in (page.get("bullets") or [])[:4]]
    for i, cell in enumerate(items):
        c, r = i % 2, i // 2
        cx = 0.62 + c * 6.16
        cy = 2.08 + r * 2.52
        label = _clean(cell.get("title") or f"要点 {i + 1}")
        sub_items = [_clean(x) for x in (cell.get("items") or []) if _clean(x)][:3]
        accent_color = cfg.primary if i in (0, 3) else cfg.accent
        add_rect(slide, cx, cy, 5.94, 2.32, fill=_card_fill(cfg, i), line=cfg.tint, line_pt=1.15, radius=0.08, name="matrix_card")
        add_rect(slide, cx + 0.22, cy + 0.22, 0.56, 0.07, fill=accent_color, rounded=False, name="matrix_accent")
        photo = cfg.photo_for(_photo_probe(cfg, page, label, " ".join(sub_items)), idx + i)
        add_masked_picture(
            slide, str(photo.path), cx + 5.94 - 1.48, cy + 0.12, 1.36, 2.08,
            mask="roundRect", radius=0.07, border=(255, 255, 255), border_pt=1.3, name="matrix_photo",
        )
        text_w = 5.94 - 1.48 - 0.36
        add_text(slide, f"0{i + 1}", cx + 0.22, cy + 0.32, 0.62, 0.48, size=22, color=accent_color, bold=True, minimum=16)
        add_text(slide, label, cx + 0.84, cy + 0.32, text_w - 0.76, 0.5, size=19.5, color=cfg.ink, bold=True,
                 minimum=14.5, line_spacing=1.04, clip_limit=22)
        if sub_items:
            jy = cy + 0.92
            row_h = min(0.42, (2.18 - 0.92) / len(sub_items))
            for j, it in enumerate(sub_items):
                yy = jy + j * row_h
                add_circle(slide, cx + 0.24, yy + row_h / 2 - 0.055, 0.11, accent_color)
                add_text(slide, it, cx + 0.46, yy, text_w - 0.28, row_h, size=13.2, color=cfg.muted,
                         minimum=10.8, line_spacing=1.08, clip_limit=38)


def _table(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.bg)
    add_brand_mark(slide, cfg)
    _page_title(slide, cfg, str(page.get("title") or ""), str(page.get("subtitle") or ""))
    table = page.get("table") or {}
    header = [str(h).strip() for h in (table.get("header") or [])]
    rows = [[str(c).strip() for c in row] for row in (table.get("rows") or [])]
    if not header and not rows:
        _bullets(prs, cfg, page, idx)
        return
    cols = max(len(header), max((len(r) for r in rows), default=0))
    # 列太多会挤到不可读：只保留前 4 列并提示列宽
    keep = min(cols, 4)
    header = (header + [""] * keep)[:keep]
    rows = [(r + [""] * keep)[:keep] for r in rows[:7]]
    # 表格页统一占满整行，数据对照更清楚，也避免右侧硬塞一张无关图片
    table_w = 12.1
    x0, y0 = 0.62, 2.12
    nrows = len(rows) + 1
    row_h = min(1.15, 4.7 / nrows)
    if row_h * nrows < 4.5:
        # 行数少时把整张表在内容区里垂直居中并适当加高行距，避免表格缩在顶部、下半页大片空白
        y0 = 2.12 + (4.78 - row_h * nrows) / 2
    shape = slide.shapes.add_table(nrows, keep, Inches(x0), Inches(y0), Inches(table_w), Inches(row_h * nrows))
    tbl = shape.table
    # 列宽按内容长度分配，不再平均分：短标签列收窄，长说明列加宽，避免表格里再出现省略号
    weights: list[float] = []
    for c in range(keep):
        vals = [(header[c] if c < len(header) else "")] + [(r[c] if c < len(r) else "") for r in rows]
        longest = max((_visual_len(_clean(v)) for v in vals), default=4.0)
        weights.append(max(5.0, min(34.0, longest)))
    total_w_weight = sum(weights) or 1.0
    col_widths = [max(0.22, w / total_w_weight) for w in weights]
    # 归一化并确保每列最少 22% 只针对 2 列，其他列按原比例铺满
    if keep == 2:
        c0 = min(0.34, max(0.22, col_widths[0]))
        col_widths = [c0, 1.0 - c0]
    else:
        s = sum(col_widths)
        col_widths = [w / s for w in col_widths]
    for c in range(keep):
        tbl.columns[c].width = Inches(table_w * col_widths[c])
    for r in range(len(rows) + 1):
        tbl.rows[r].height = Inches(row_h)
        values = header if r == 0 else rows[r - 1]
        for c in range(keep):
            cell = tbl.cell(r, c)
            cell.margin_left = Inches(0.1)
            cell.margin_right = Inches(0.08)
            cell.margin_top = Inches(0.03)
            cell.margin_bottom = Inches(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            if r == 0:
                cell.fill.fore_color.rgb = _rgb(cfg.primary)
            else:
                cell.fill.fore_color.rgb = _rgb((255, 255, 255) if r % 2 else cfg.tint)
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if c == 0 else PP_ALIGN.CENTER
            p.line_spacing = 1.05
            run = p.add_run()
            run.text = _clean(values[c] if c < len(values) else "")
            _set_run_font(run, 14.5 if c == 0 else 13.5, (255, 255, 255) if r == 0 else cfg.ink, r == 0 or c == 0)
    _page_note(slide, cfg, page)


def _chart_palette(cfg: PromoTheme) -> list[tuple[int, int, int]]:
    """图表色板全部由当前主题主色/强调色/底色推导，不再附加固定备选色。"""
    return [
        cfg.primary,
        cfg.accent,
        _mix_rgb(cfg.primary, cfg.accent, 0.46),
        _mix_rgb(cfg.accent, cfg.bg, 0.32),
        _mix_rgb(cfg.primary, cfg.dark, 0.38),
        _mix_rgb(cfg.accent, cfg.dark, 0.36),
    ]


def _fmt_number(v: float) -> str:
    if abs(v - round(v)) < 1e-9:
        return f"{int(round(v)):,}"
    return f"{v:,.2f}".rstrip("0").rstrip(".")


def _unit_from_chart(name: str, raw_texts: list[str]) -> str:
    known = ("亿元", "万元", "道", "个", "项", "人", "年", "所", "家", "门", "种", "篇", "条", "座", "册", "%", "％")
    for text in raw_texts:
        m = re.search(r"\d+(?:\.\d+)?\s*([^\d\s.,，。；;、]{1,2})", str(text))
        if m and m.group(1) in known:
            return "" if m.group(1) == "％" else m.group(1)
    m = re.search(r"[（(]([^）)]{1,6})[）)]", name)
    if m and m.group(1).strip() in known:
        return m.group(1).strip()
    for unit in ("亿元", "万元", "道", "项", "个", "所", "家", "门", "种", "条", "座"):
        if unit in name:
            return unit
    return ""


def _chart(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    """图表页：占比/饼图改为「左侧圆环 + 右侧大号占比条卡」，普通柱线图占满整行。"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.bg)
    add_brand_mark(slide, cfg)
    _page_title(slide, cfg, str(page.get("title") or ""), str(page.get("subtitle") or ""))
    table = page.get("table") or {}
    header = [str(h).strip() for h in (table.get("header") or [])]
    rows = [[str(c).strip() for c in row] for row in (table.get("rows") or [])]
    chart_type = str(page.get("chart_type") or "bar").lower()
    try:
        if not rows:
            raise ValueError("no rows")
        cats = [_clean(r[0]) for r in rows[:8]]
        data = CategoryChartData()
        data.categories = cats
        series_count = min(2, max(1, max(len(r) for r in rows) - 1))
        series_candidates: list[tuple[int, list[float], list[str], str]] = []
        for ci in range(1, max(len(r) for r in rows)):
            head = header[ci] if ci < len(header) else ""
            raw_texts = [(r[ci] if ci < len(r) else "") for r in rows[:8]]
            time_head = any(k in head for k in ("起止", "年份", "年度", "日期", "时间", "区间")) and not any(
                k in head for k in ("历时", "时长", "年数", "总数", "数量", "人数", "收入", "金额", "占比", "增长")
            )
            range_like = sum(1 for t in raw_texts if re.search(r"\d{4}\s*年?\s*[—–\-~～至到]\s*\d{2,4}", t))
            if time_head or range_like >= max(1, len(rows) // 2):
                continue
            vals: list[float] = []
            for raw in raw_texts:
                m = re.search(r"-?\d+(?:\.\d+)?", raw.replace(",", ""))
                vals.append(float(m.group(0)) if m else 0.0)
            if any(vals):
                series_candidates.append((ci, vals, raw_texts, head or f"系列{ci}"))
            if len(series_candidates) >= series_count:
                break
        if not series_candidates:
            raise ValueError("no numeric")
        palette = _chart_palette(cfg)

        if chart_type.startswith("pie") or chart_type.startswith("donut"):
            ci, vals, raw_texts, name = series_candidates[0]
            vals = vals[:6]
            cats = cats[: len(vals)]
            total = sum(vals)
            if total <= 0:
                raise ValueError("pie total <=0")
            unit = _unit_from_chart(name, raw_texts)
            # 左侧圆环图面板（淡色衬底，不再整块纯白）
            add_rect(slide, 0.62, 2.08, 5.05, 4.86, fill=_mix_rgb(cfg.tint, (255, 255, 255), 0.30), line=cfg.tint, line_pt=1.2, radius=0.08, name="ratio_panel")
            data.add_series(_clean(name), vals)
            chart = slide.shapes.add_chart(
                XL_CHART_TYPE.DOUGHNUT, Inches(0.82), Inches(2.26), Inches(4.65), Inches(4.46), data
            ).chart
            chart.has_title = False
            chart.has_legend = False
            chart.font.name = FONT
            chart.font.size = Pt(11)
            chart.font.color.rgb = _rgb(cfg.ink)
            plot = chart.plots[0]
            plot.has_data_labels = False
            try:
                doughnut = chart._chartSpace.find(".//" + qn("c:doughnutChart"))
                hole = doughnut.find(qn("c:holeSize")) if doughnut is not None else None
                if hole is not None:
                    hole.set("val", "64")
            except Exception:  # noqa: BLE001
                pass
            for i, pt in enumerate(plot.series[0].points):
                color = palette[i % len(palette)]
                pt.format.fill.solid()
                pt.format.fill.fore_color.rgb = _rgb(color)
                pt.format.line.color.rgb = _rgb((255, 255, 255))
                pt.format.line.width = Pt(2.0)
            # 圆环中心大字：总量 + 指标名
            add_text(slide, f"{_fmt_number(total)}{unit}", 1.1, 3.94, 4.1, 0.72, size=38, color=cfg.primary,
                     bold=True, align=PP_ALIGN.CENTER, minimum=24, clip_limit=12)
            add_text(slide, _clip(name, 12), 1.1, 4.66, 4.1, 0.34, size=12.5, color=cfg.muted,
                     bold=True, align=PP_ALIGN.CENTER, minimum=10)
            # 右侧大号占比行卡：每行内嵌同主题实拍图，淡色满铺，不留白卡
            n = len(vals)
            # 原表若有「占比/比例」列，优先用原口径百分比；没有才按数值计算
            pct_col = next(
                (ci for ci, h in enumerate(header) if any(k in h for k in ("占比", "比例", "百分比"))),
                None,
            )
            right_x, right_w, total_h = 5.90, 6.82, 4.86
            gap = 0.14
            row_h = (total_h - gap * (n - 1)) / n if n == 1 else min(2.36, (total_h - gap * (n - 1)) / n)
            block_h = row_h * n + gap * (n - 1)
            start_y = 2.08 + max(0.0, (total_h - block_h) / 2)
            for i, val in enumerate(vals):
                yy = start_y + i * (row_h + gap)
                color = palette[i % len(palette)]
                pct: float | None = None
                if pct_col is not None:
                    raw_pct = rows[i][pct_col] if i < len(rows) and pct_col < len(rows[i]) else ""
                    m = re.search(r"(\d+(?:\.\d+)?)\s*%", str(raw_pct))
                    if m:
                        pct = float(m.group(1))
                        pct_text = f"{m.group(1)}%"
                if pct is None:
                    pct = val / total * 100.0
                    pct_text = f"{pct:.0f}%" if abs(pct - round(pct)) < 0.45 else f"{pct:.1f}%"
                add_rect(slide, right_x, yy, right_w, row_h, fill=_card_fill(cfg, i + idx), line=cfg.tint, line_pt=1.2, radius=0.09, name="ratio_row")
                add_rect(slide, right_x, yy + 0.16, 0.12, row_h - 0.32, fill=color, rounded=True, radius=0.5, name="ratio_bar_mark")
                photo = cfg.photo_for(f"{page.get('title') or ''} {cats[i] if i < len(cats) else ''}", idx + i)
                pw = 1.92 if row_h >= 1.75 else (1.4 if row_h >= 1.25 else 1.08)
                pad = 0.1
                add_masked_picture(
                    slide, str(photo.path), right_x + right_w - pad - pw, yy + pad, pw, row_h - pad * 2,
                    mask="roundRect", radius=0.07, border=(255, 255, 255), border_pt=1.3, name="ratio_photo",
                )
                text_w = right_w - pw - 0.58
                cat_size = 20 if n <= 3 else 17.5
                val_size = 25 if n <= 3 else 20
                add_text(slide, cats[i] if i < len(cats) else f"项目{i + 1}", right_x + 0.32, yy + 0.12,
                         text_w, 0.44, size=cat_size, color=cfg.ink, bold=True, minimum=13.5, clip_limit=18)
                add_text(slide, f"{_fmt_number(val)}{unit}  ·  {pct_text}", right_x + 0.32, yy + 0.56,
                         text_w, 0.48, size=val_size, color=cfg.primary, bold=True, minimum=14.5, clip_limit=24)
                bar_x = right_x + 0.32
                bar_w = max(0.9, text_w - 0.08)
                bar_y = yy + row_h - 0.27
                add_rect(slide, bar_x, bar_y, bar_w, 0.105, fill=(255, 255, 255), rounded=True, radius=0.5, name="ratio_track")
                add_rect(slide, bar_x, bar_y, max(0.14, bar_w * val / total), 0.105, fill=color, rounded=True, radius=0.5, name="ratio_fill")
            _page_note(slide, cfg, page)
            return

        numeric_cols = [ci for ci, _v, _r, _n in series_candidates]
        for ci, vals, _raw, name in series_candidates:
            data.add_series(_clean(name), vals)
        xl = XL_CHART_TYPE.LINE_MARKERS if chart_type.startswith("line") else XL_CHART_TYPE.COLUMN_CLUSTERED
        add_rect(slide, 0.62, 2.08, 12.1, 4.86, fill=_mix_rgb(cfg.tint, (255, 255, 255), 0.42), line=cfg.tint, line_pt=1.2, radius=0.08, name="chart_panel")
        chart = slide.shapes.add_chart(xl, Inches(0.84), Inches(2.22), Inches(11.66), Inches(4.58), data).chart
        chart.font.name = FONT
        chart.font.size = Pt(11.5)
        chart.font.color.rgb = _rgb(cfg.ink)
        chart.has_legend = len(numeric_cols) > 1
        if chart.has_legend:
            chart.legend.position = XL_LEGEND_POSITION.BOTTOM
            chart.legend.include_in_layout = False
        plot = chart.plots[0]
        plot.has_data_labels = True
        plot.data_labels.font.size = Pt(11)
        if xl == XL_CHART_TYPE.COLUMN_CLUSTERED:
            plot.gap_width = 70
        for si, series in enumerate(plot.series):
            try:
                series.format.fill.solid()
                series.format.fill.fore_color.rgb = _rgb(palette[si % len(palette)])
            except Exception:  # noqa: BLE001
                pass
            try:
                series.format.line.color.rgb = _rgb(palette[si % len(palette)])
                series.format.line.width = Pt(2.2)
            except Exception:  # noqa: BLE001
                pass
        try:
            chart.category_axis.tick_labels.font.size = Pt(11)
            chart.category_axis.tick_labels.font.name = FONT
        except Exception:  # noqa: BLE001
            pass
        try:
            chart.value_axis.tick_labels.font.size = Pt(11)
            chart.value_axis.has_major_gridlines = True
        except Exception:  # noqa: BLE001
            pass
        _page_note(slide, cfg, page)
    except Exception:  # noqa: BLE001
        # 数据不成表时退回大字要点，不画空图
        bullets = [_clean(x) for x in (page.get("bullets") or []) if _clean(x)][:4] or [str(page.get("title") or "")]
        for i, b in enumerate(bullets):
            yy = 2.2 + i * 1.15
            label, body = _split_item(b)
            add_text(slide, label, 0.9, yy, 11.4, 0.5, size=20, color=cfg.ink, bold=True, minimum=16, clip_limit=32)
            if body:
                add_text(slide, body, 0.9, yy + 0.52, 11.4, 0.55, size=14.5, color=cfg.muted, minimum=12.5, clip_limit=60)


def _quote(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.dark)
    photo = cfg.photo_for(_photo_pages_text(page), idx)
    add_masked_picture(
        slide, str(photo.path), 0, 0, SLIDE_W, SLIDE_H, mask="rect", radius=0,
        name="quote_photo",
        scrim=(0, [(0.0, cfg.dark, 0.78), (0.5, cfg.dark, 0.55), (1.0, cfg.dark, 0.8)]),
    )
    add_brand_mark(slide, cfg, on_dark=True)
    add_text(slide, "“", 0.55, 1.05, 1.4, 1.2, size=72, color=cfg.accent, bold=True, minimum=60)
    quote = _clean(page.get("quote") or page.get("statement") or page.get("title") or "")
    add_text(slide, quote, 1.2, 2.05, 10.9, 2.6, size=32, color=(255, 255, 255), bold=True, minimum=22, line_spacing=1.2, clip_limit=84)
    attribution = _clean(page.get("attribution") or page.get("subtitle") or "")
    if attribution:
        add_rect(slide, 1.24, 4.86, 0.82, 0.065, fill=cfg.accent, rounded=False, name="quote_rule")
        add_text(slide, attribution, 1.2, 5.08, 10.4, 0.6, size=16.5, color=_mix_rgb((255, 255, 255), cfg.tint, 0.20), minimum=13.5, clip_limit=48)


def _closing(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    kind = int((cfg.dna or {}).get("closing", 0) or 0)
    if kind == 1:
        _closing_split(prs, cfg, page, idx)
    elif kind == 2:
        _closing_band(prs, cfg, page, idx)
    elif kind == 3:
        _closing_quote(prs, cfg, page, idx)
    elif kind == 4:
        _closing_ribbon(prs, cfg, page, idx)
    else:
        _closing_center(prs, cfg, page, idx)


def _closing_center(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.dark)
    photo = cfg.photo_for(_photo_pages_text(page), idx)
    add_masked_picture(
        slide, str(photo.path), 0, 0, SLIDE_W, SLIDE_H, mask="rect", radius=0,
        name="closing_photo",
        scrim=(0, [(0.0, cfg.dark, 0.8), (0.55, cfg.dark, 0.58), (1.0, cfg.dark, 0.82)]),
    )
    add_brand_mark(slide, cfg, on_dark=True)
    title = _clean(page.get("title") or cfg.closing)
    sub = _clean(page.get("subtitle") or "")
    add_rect(slide, 6.25, 2.28, 0.84, 0.075, fill=cfg.accent, rounded=False, name="closing_rule")
    add_text(slide, title, 1.0, 2.62, 11.33, 1.42, size=40, color=(255, 255, 255), bold=True, align=PP_ALIGN.CENTER, minimum=28, line_spacing=1.12, clip_limit=40)
    if sub:
        add_text(slide, sub, 1.7, 4.18, 9.93, 0.82, size=18, color=_mix_rgb((255, 255, 255), cfg.tint, 0.18), align=PP_ALIGN.CENTER, minimum=14.5, line_spacing=1.2, clip_limit=60)
    sign = f"{cfg.name} · {cfg.english}" if cfg.english and cfg.english != cfg.name else cfg.name
    add_text(slide, sign, 2.2, 6.55, 8.93, 0.38, size=12, color=_mix_rgb((255, 255, 255), cfg.tint, 0.32), align=PP_ALIGN.CENTER, minimum=10)


def _closing_split(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    """左文右图收尾：不再居中压字，品牌落款与实拍分栏排布。"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.dark)
    photo = cfg.photo_for(_photo_pages_text(page), idx)
    add_masked_picture(
        slide, str(photo.path), 6.42, 0, SLIDE_W - 6.42, SLIDE_H, mask="rect", radius=0,
        name="closing_photo",
        scrim=(0, [(0.0, cfg.dark, 0.62), (0.3, cfg.dark, 0.12), (1.0, (0, 0, 0), 0.24)]),
    )
    add_rect(slide, 0, 0, 6.44, SLIDE_H, fill=cfg.dark, rounded=False, name="closing_panel")
    add_brand_mark(slide, cfg, on_dark=True)
    add_rect(slide, 0.72, 2.14, 0.9, 0.08, fill=cfg.accent, rounded=False, name="closing_rule")
    title = _clean(page.get("title") or cfg.closing)
    lines, size = _cover_title_plan(title, 5.1, base=40, minimum=27)
    _draw_title_lines(slide, lines, 0.7, 2.42, 5.2, 0.9, size, (255, 255, 255), minimum=26)
    sub = _clean(page.get("subtitle") or "")
    sy = 2.42 + len(lines) * 0.82 + 0.12
    if sub:
        add_text(slide, sub, 0.72, sy, 5.0, 0.85, size=16.5, color=_mix_rgb((255, 255, 255), cfg.tint, 0.2),
                 minimum=13.5, line_spacing=1.2, clip_limit=64)
    sign = f"{cfg.name} · {cfg.english}" if cfg.english and cfg.english != cfg.name else cfg.name
    add_text(slide, sign, 0.72, 6.52, 5.1, 0.36, size=12, color=_mix_rgb((255, 255, 255), cfg.tint, 0.34), minimum=10)
    cap_w = min(max(1.8, len(photo.caption) * 0.2 + 0.5), 4.0)
    add_mask_overlay(slide, 12.32 - cap_w, 6.5, cap_w, 0.4, mask="roundRect", radius=0.5,
                     fill=cfg.dark, alpha=0.7, name="closing_cap_bg")
    add_text(slide, photo.caption, 12.44 - cap_w, 6.54, cap_w - 0.3, 0.32, size=10.8, color=(255, 255, 255),
             bold=True, minimum=9.5)


def _closing_band(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    """满版实拍 + 底部品牌色横幅：标题与落款放在横幅里，左对齐。"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.dark)
    photo = cfg.photo_for(_photo_pages_text(page), idx)
    add_masked_picture(
        slide, str(photo.path), 0, 0, SLIDE_W, SLIDE_H, mask="rect", radius=0,
        name="closing_photo",
        scrim=(0, [(0.0, cfg.dark, 0.18), (0.55, (0, 0, 0), 0.16), (1.0, cfg.dark, 0.5)]),
    )
    add_brand_mark(slide, cfg, on_dark=True)
    band_y, band_h = 4.72, 2.78
    add_rect(slide, 0, band_y, SLIDE_W, band_h, fill=_mix_rgb(cfg.dark, cfg.primary, 0.2), rounded=False, name="closing_band")
    add_rect(slide, 0, band_y, SLIDE_W, 0.09, fill=cfg.accent, rounded=False, name="closing_rule")
    title = _clean(page.get("title") or cfg.closing)
    lines, size = _cover_title_plan(title, 10.5, base=38, minimum=26)
    _draw_title_lines(slide, lines, 0.8, band_y + 0.3, 8.6, 0.72, size, (255, 255, 255), minimum=24)
    sub = _clean(page.get("subtitle") or "")
    if sub:
        add_text(slide, sub, 0.82, band_y + 0.34 + len(lines) * 0.68 + 0.04, 8.2, 0.56, size=14.5,
                 color=_mix_rgb((255, 255, 255), cfg.tint, 0.22), minimum=12, clip_limit=48)
    sign = f"{cfg.name} · {cfg.english}" if cfg.english and cfg.english != cfg.name else cfg.name
    add_text(slide, sign, 8.8, band_y + band_h - 0.64, 3.9, 0.36, size=12,
             color=_mix_rgb((255, 255, 255), cfg.tint, 0.34), align=PP_ALIGN.RIGHT, minimum=10)


def _closing_quote(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    """浅底大字收尾：左侧巨型引号装饰 + 底部一条主题色窄带，不使用满版图。"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.bg)
    add_brand_mark(slide, cfg)
    add_rect(slide, 0, 0, SLIDE_W, 0.18, fill=cfg.primary, rounded=False, name="closing_top_rule")
    add_text(slide, "“", 0.66, 1.1, 2.0, 2.2, size=150, color=_mix_rgb(cfg.primary, cfg.bg, 0.62), bold=True, minimum=110)
    title = _clean(page.get("title") or cfg.closing)
    add_text(slide, title, 2.0, 2.0, 10.4, 1.7, size=40, color=cfg.ink, bold=True, minimum=28, line_spacing=1.08, clip_limit=46)
    sub = _clean(page.get("subtitle") or "")
    if sub:
        add_text(slide, sub, 2.04, 3.95, 9.7, 0.9, size=17, color=cfg.muted, minimum=14, line_spacing=1.2, clip_limit=70)
    add_rect(slide, 2.04, 5.18, 1.2, 0.075, fill=cfg.accent, rounded=False, name="closing_rule")
    sign = f"{cfg.name} · {cfg.english}" if cfg.english and cfg.english != cfg.name else cfg.name
    add_text(slide, sign, 2.04, 5.42, 8.0, 0.38, size=12.5, color=cfg.primary, bold=True, minimum=10)
    add_rect(slide, 0, SLIDE_H - 0.32, SLIDE_W, 0.32, fill=cfg.tint, rounded=False, name="closing_bottom_band")
    add_rect(slide, 0, SLIDE_H - 0.32, 3.6, 0.32, fill=cfg.accent, rounded=False, name="closing_bottom_accent")


def _closing_ribbon(prs: Any, cfg: PromoTheme, page: dict[str, Any], idx: int) -> None:
    """斜切双色收尾：左侧主色斜边色块压满，右侧小画幅实拍，中间落款。"""
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_bg(slide, cfg.dark)
    photo = cfg.photo_for(_photo_pages_text(page), idx)
    mask = (cfg.dna or {}).get("mask", "parallelogram")
    add_masked_picture(
        slide, str(photo.path), 8.05, 0.78, 4.6, 5.94, mask=mask, radius=0.08,
        border=_mix_rgb((255, 255, 255), cfg.accent, 0.25), border_pt=1.4, name="closing_photo",
        scrim=(0, [(0.0, cfg.dark, 0.25), (0.6, (0, 0, 0), 0.12), (1.0, cfg.dark, 0.35)]),
    )
    band = add_mask_overlay(
        slide, -0.7, 0, 9.1, SLIDE_H, mask="parallelogram", radius=0.0,
        gradient=(0, [(0.0, _mix_rgb(cfg.dark, cfg.primary, 0.55), 1.0), (1.0, cfg.dark, 1.0)]),
        name="closing_ribbon",
    )
    if band is None:
        add_rect(slide, 0, 0, 8.2, SLIDE_H, fill=_mix_rgb(cfg.dark, cfg.primary, 0.35), rounded=False, name="closing_ribbon")
    add_brand_mark(slide, cfg, on_dark=True)
    add_rect(slide, 0.78, 2.24, 1.1, 0.075, fill=cfg.accent, rounded=False, name="closing_rule")
    title = _clean(page.get("title") or cfg.closing)
    lines, size = _cover_title_plan(title, 6.4, base=40, minimum=27)
    _draw_title_lines(slide, lines, 0.78, 2.5, 6.5, 0.88, size, (255, 255, 255), minimum=26)
    sub = _clean(page.get("subtitle") or "")
    if sub:
        add_text(slide, sub, 0.8, 2.5 + len(lines) * 0.8 + 0.16, 6.2, 0.86, size=16, color=_mix_rgb((255, 255, 255), cfg.tint, 0.2), minimum=13, clip_limit=64)
    sign = f"{cfg.name} · {cfg.english}" if cfg.english and cfg.english != cfg.name else cfg.name
    add_text(slide, sign, 0.8, 6.5, 5.8, 0.36, size=12, color=_mix_rgb((255, 255, 255), cfg.tint, 0.34), minimum=10)


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------


_KPI_TOKEN_RE = re.compile(
    r"(?:(?:19|20)\d{2}\s*年\s+|\d[\d.,]*\s*(?:余|多)?\s*(?:亿元|万元|亿|万|%|％|元|亩|年|个|项|道|名|人|所|家|位|座|种|层|册|台|套|篇|章)\s+)"
)


def _split_kpi_blob(line: str) -> list[str]:
    """把被压成一行的多个「数字+单位 说明」拆回独立条目（例如 1953年…2002年…）。"""
    starts = [m.start() for m in _KPI_TOKEN_RE.finditer(line) if m.group(0).strip()]
    if len(starts) < 2:
        return [line]
    # 若第一个指标没有从行首开始（前面是说明文字），只从第一个数字 token 处开始拆
    if starts[0] == 0:
        cuts = starts + [len(line)]
        parts = [line[cuts[i] : cuts[i + 1]].strip() for i in range(len(starts))]
        return [p for p in parts if p]
    return [line]


def _normalized_kpi_items(page: dict[str, Any]) -> list[str]:
    """KPI 页清理：把多行段落拆成独立条目，剔除混进来的说明句，保留 2-4 个真正以数字开头的指标。"""
    raw = page.get("kpis") or page.get("bullets") or []
    lines: list[str] = []
    for item in raw:
        for part in re.split(r"[\r\n]+", str(item or "")):
            c = _clean(part)
            if c:
                lines.extend(_split_kpi_blob(c))
    numeric = [ln for ln in lines if re.match(r"^[+\-¥￥$]?\s*\d", ln)]
    numeric = [ln for ln in numeric if not (ln.endswith("。") and len(ln) > 14)]
    if len(numeric) >= 2:
        # 去重（同一指标重复出现只保留首次），保持原顺序
        seen: set[str] = set()
        uniq: list[str] = []
        for ln in numeric:
            key = re.sub(r"\s+", "", ln)[:18]
            if key not in seen:
                seen.add(key)
                uniq.append(ln)
        return uniq[:4]
    return lines[:4]


_PLACEHOLDER_RE = re.compile(
    r"^(?:!?\s*)?(?:图片素材缺失|素材缺失|暂无图片|图片待补充|配图缺失|无图片|图片缺失|"
    r"待补充图片|请补充图片|此处配图|图片占位|插图待补|暂无配图|图片未能加载)[。.!！?？]*$"
)


def _is_placeholder(text: str) -> bool:
    t = _clean(str(text or ""))
    return bool(t) and bool(_PLACEHOLDER_RE.match(t))


_FIELD_LABEL_RE = re.compile(
    r"^\s*(?:副题|副标题|主标题|小标题|标题|导语|摘要|总结|结语|结语页|文案|要点)\s*[:：]"
)


def _drop_placeholders(seq: Any) -> list[Any]:
    return [
        x for x in (seq or [])
        if not _is_placeholder(str(x)) and not _FIELD_LABEL_RE.match(str(x or ""))
    ]


def _normalize_pages(pages: Sequence[dict[str, Any]], cfg: PromoTheme) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for p in pages:
        if not isinstance(p, dict):
            continue
        item = dict(p)
        for key in ("bullets", "cards"):
            if isinstance(item.get(key), list):
                item[key] = _drop_placeholders(item[key])
        if str(item.get("layout") or "").lower() in ("cards", "image") and not (
            item.get("cards") or item.get("bullets")
        ):
            # 模型只塞了「图片素材缺失」之类占位词时，改走图文陈述页，绝不把占位词印到成稿上
            item["layout"] = "statement"
        if str(item.get("layout") or "").lower() == "kpi":
            item["kpis"] = _normalized_kpi_items(item)
            if not item["kpis"]:
                # 模型没给出可核实的数字时，不套用任何硬编码指标，退回陈述页
                item["layout"] = "statement"
        out.append(item)
    if not out:
        out = [{"layout": "cover", "title": cfg.title, "subtitle": cfg.name}]
    if str(out[0].get("layout") or "") != "cover":
        out.insert(0, {"layout": "cover", "title": cfg.title, "subtitle": cfg.name})
    # 目录页没写条目时，用后续内容页的真实标题动态填充，不套固定目录模板。
    for i, item in enumerate(out):
        if str(item.get("layout") or "").lower() != "toc":
            continue
        if item.get("items") or item.get("bullets"):
            continue
        derived: list[str] = []
        for p in out[i + 1:]:
            if str(p.get("layout") or "").lower() in ("closing", "quote", "cover", "toc"):
                continue
            title = _clean(p.get("title") or "")
            if title and 2 <= len(title) <= 24 and title not in derived:
                derived.append(title)
        item["items"] = derived[:8] or [t for t in ([cfg.name] + cfg.tags) if t][:5]
    # 去掉「目录」页后若内容过少，保留；太多页时最多 16 页
    if len(out) > 16:
        head, tail = out[:15], out[-1:]
        out = head + tail
    last_layout = str(out[-1].get("layout") or "")
    if last_layout not in ("closing", "quote"):
        out.append({"layout": "closing", "title": cfg.closing or f"谢谢 · {cfg.name}", "subtitle": ""})
    return out


def build_promo_deck(
    pages: Sequence[dict[str, Any]],
    path: str | Path,
    *,
    title: str = "",
    subtitle: str = "",
    body: str = "",
    template_query: str = "",
    profile: dict[str, Any] | None = None,
    style: str = "",
) -> dict[str, Any] | None:
    """按任意输入动态生成图片杂志风 PPTX：主体/维度/检索词/素材全部现场提取。

    不限制题材范围；只要本次输入能检索到可用实拍就渲染，检索不到则返回 None
    交由其它版式引擎处理，不套静态占位内容。
    """
    if profile is None:
        profile = build_topic_profile(
            title=title, subtitle=subtitle, body=body,
            template_query=template_query, pages=pages, max_photos=8,
        )
    if style:
        profile = {**profile, "style": style}
    cfg = _theme_from_profile(profile)
    if not cfg.photos:
        return None
    normalized = _normalize_pages(pages, cfg)
    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W)
    prs.slide_height = Inches(SLIDE_H)
    blank = prs.slide_layouts[6]

    renderers = {
        "cover": _cover,
        "toc": _toc,
        "section": _section,
        "statement": _statement,
        "bullets": _bullets,
        "cards": _cards,
        "kpi": _kpi,
        "timeline": _timeline,
        "image": _image,
        "gallery": _gallery,
        "two_col": _two_col,
        "matrix": _matrix,
        "table": _table,
        "chart": _chart,
        "quote": _quote,
        "closing": _closing,
    }
    content_no = 0
    used_layouts: list[str] = []
    cfg_token = _CURRENT_CFG.set(cfg)
    try:
        for idx, page in enumerate(normalized):
            cfg.begin_page(idx)
            layout = str(page.get("layout") or "").lower()
            if layout in ("cover", "closing", "toc", "section", "quote"):
                fn = renderers.get(layout, _statement)
            else:
                content_no += 1
                page = {**page, "kicker": page.get("kicker") or f"{content_no:02d}"}
                fn = renderers.get(layout)
                if fn is None:
                    # 没有显式版式时按内容形态分流
                    if page.get("cards") or page.get("kpis"):
                        fn = _cards
                    elif len(_clean(page.get("subtitle") or "")) < 12 and not page.get("bullets"):
                        fn = _statement
                    else:
                        fn = _bullets
            used_layouts.append(layout or "auto")
            if layout in ("image", "bullets", "bullets_alt_card") and len([x for x in (page.get("bullets") or []) if _clean(str(x))]) <= 1:
                # 单条要点的图文/要点页会空半页，改走图文陈述页
                fn = _statement
                used_layouts[-1] = "statement(auto:sparse_image)"
            elif layout == "cards" and len([x for x in (page.get("cards") or page.get("bullets") or []) if _clean(str(x))]) <= 1:
                fn = _statement
                used_layouts[-1] = "statement(auto:sparse_cards)"
            fn(prs, cfg, page, idx)
    finally:
        _CURRENT_CFG.reset(cfg_token)

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(path)
    return {
        "builder": "promo_photo_magazine_dynamic",
        "style": cfg.style,
        "style_label": str((cfg.dna or {}).get("label") or cfg.style),
        "style_count": len(style_names()),
        "style_dna": dict(cfg.dna or {}),
        "subject": cfg.name,
        "theme_name": cfg.name,
        "aspects": list(cfg.tags),
        "slides": len(normalized),
        "layouts": used_layouts,
        "photo_assets": len(cfg.photos),
        "source": cfg.source or "web_dynamic",
        "queries": cfg.queries[:12],
    }