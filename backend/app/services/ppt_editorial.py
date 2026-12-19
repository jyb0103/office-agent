"""在线图片驱动的演示文稿排版引擎（无题材分支、无固定模板）。

设计原则：
1. 每一页的配图按内容现场检索（`web_images`）：优先用显式 `![图注](img:检索词)`；
   否则从当前输入抽取主体，再拼页面标题/条目标题形成检索词，不维护题材词表。
2. 视觉体系完全由当前输入决定：配色优先取封面图主色，取不到时按输入文本哈希
   生成稳定配色；封面构图按输入哈希在多种几何之间切换，不设数学/非数学分支。
3. 所有信息区都带图片、染色底板或色块，不使用大片纯白空卡片。

本模块只负责排版；图片失败时返回 None，让 `render_pptx` 回退到旧引擎。
"""

from __future__ import annotations

import hashlib
import io
import re
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from PIL import Image
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

from .ppt_brand import extract_subject, hash_palette
from .ppt_masks import genome_space, style_dna, style_names
from .web_images import get_web_image, palette_from_image

__all__ = ["build_editorial_deck", "resolve_web_images"]

W, H = 13.333, 7.5
M = 0.62
FONT = "Microsoft YaHei"

#: surface 基因的纸面底色（bg）与浅色底板（tint）；全部保持深色文字可读。
_SURFACES: dict[str, tuple[tuple[int, int, int], tuple[int, int, int]]] = {
    "paper": ((247, 248, 251), (229, 236, 245)),
    "ivory": ((250, 247, 240), (240, 232, 214)),
    "mist": ((239, 246, 249), (219, 234, 240)),
    "blush": ((251, 241, 238), (243, 222, 216)),
    "sage": ((241, 247, 241), (221, 235, 222)),
    "sand": ((248, 243, 234), (235, 223, 203)),
}


# ---------------------------------------------------------------------------
# 基础绘图工具
# ---------------------------------------------------------------------------


def _rgb(c: tuple[int, int, int]) -> RGBColor:
    return RGBColor(int(c[0]), int(c[1]), int(c[2]))


def _mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))  # type: ignore[return-value]


def _palette_axis(pal: dict[str, tuple[int, int, int]], mode: str, seed: str) -> dict[str, tuple[int, int, int]]:
    """palette 基因：在取图配色基础上派生暖/冷/单色/强对比/哈希配色。"""
    mode = str(mode or "photo").lower()
    if mode == "hash":
        return hash_palette(seed)
    out = dict(pal)
    if mode == "warm":
        warm = (196, 92, 48)
        cool_w = (245, 226, 204)
        out["primary"] = _mix(out["primary"], warm, 0.45)
        out["accent"] = _mix(out["accent"], (226, 132, 54), 0.55)
        out["dark"] = _mix(out["dark"], (52, 28, 18), 0.42)
        out["bg"] = _mix(out["bg"], cool_w, 0.55)
        out["tint"] = _mix(out["tint"], (236, 214, 188), 0.5)
        out["ink"] = _mix(out["ink"], (40, 26, 18), 0.4)
    elif mode == "cool":
        out["primary"] = _mix(out["primary"], (28, 96, 142), 0.48)
        out["accent"] = _mix(out["accent"], (30, 166, 184), 0.55)
        out["dark"] = _mix(out["dark"], (12, 30, 48), 0.42)
        out["bg"] = _mix(out["bg"], (234, 244, 250), 0.5)
        out["tint"] = _mix(out["tint"], (208, 228, 240), 0.5)
        out["ink"] = _mix(out["ink"], (14, 28, 42), 0.4)
    elif mode == "accent":
        out["accent"] = _mix(out["accent"], (242, 68, 52), 0.58)
        out["primary"] = _mix(out["primary"], out["dark"], 0.25)
        out["tint"] = _mix(out["tint"], out["accent"], 0.14)
    elif mode == "mono":
        def gray(c: tuple[int, int, int]) -> tuple[int, int, int]:
            g = int(0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2])
            return (g, g, min(255, g + 4))
        out["primary"] = gray(out["primary"])
        out["dark"] = _mix(gray(out["dark"]), (16, 18, 22), 0.35)
        out["accent"] = _mix(gray(out["primary"]), (198, 48, 42), 0.55)
        out["bg"] = _mix(out["bg"], (246, 246, 244), 0.5)
        out["tint"] = _mix(out["tint"], (226, 226, 222), 0.5)
        out["ink"] = _mix(out["ink"], (20, 20, 22), 0.45)
        out["muted"] = gray(out["muted"])
    elif mode == "earth":
        out["primary"] = _mix(out["primary"], (94, 82, 54), 0.5)
        out["accent"] = _mix(out["accent"], (176, 104, 52), 0.55)
        out["dark"] = _mix(out["dark"], (42, 36, 26), 0.45)
        out["bg"] = _mix(out["bg"], (247, 242, 231), 0.55)
        out["tint"] = _mix(out["tint"], (232, 221, 201), 0.5)
        out["ink"] = _mix(out["ink"], (35, 30, 22), 0.4)
    elif mode == "vivid":
        out["primary"] = _mix(out["primary"], (24, 78, 196), 0.5)
        out["accent"] = _mix(out["accent"], (244, 72, 64), 0.58)
        out["dark"] = _mix(out["dark"], (12, 20, 48), 0.4)
        out["bg"] = _mix(out["bg"], (248, 250, 255), 0.5)
        out["tint"] = _mix(out["tint"], (222, 232, 252), 0.5)
        out["ink"] = _mix(out["ink"], (14, 20, 38), 0.45)
    return out


_GLYPH_SAFE = str.maketrans(
    {
        "₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4", "₅": "5", "₆": "6", "₇": "7", "₈": "8", "₉": "9",
        "ₐ": "_a", "ₑ": "_e", "ₒ": "_o", "ₓ": "_x", "ₕ": "_h", "ₖ": "_k", "ₗ": "_l", "ₘ": "_m",
        "ₙ": "_n", "ₚ": "_p", "ₛ": "_s", "ₜ": "_t", "ᵢ": "_i", "ᵣ": "_r", "ᵤ": "_u", "ᵥ": "_v",
        "⁰": "^0", "¹": "^1", "²": "^2", "³": "^3", "⁴": "^4", "⁵": "^5", "⁶": "^6", "⁷": "^7",
        "⁸": "^8", "⁹": "^9", "⁻": "^-", "⁺": "^+", "⁼": "^=", "⁽": "^(", "⁾": "^)",
        "ⁿ": "^n", "ˣ": "^x", "ᵏ": "^k", "ⁱ": "^i", "ᵐ": "^m", "ᵉ": "^e", "ᵇ": "^b", "ᵈ": "^d", "ᶜ": "^c", "ʳ": "^r", "ˢ": "^s", "ᵗ": "^t",
        "′": "'", "″": "''", "‴": "'''", "−": "-", "﹣": "-", "－": "-",
        "∅": "空集", "∞": "∞",
        "⇒": "→", "⇐": "←", "⇔": "↔", "⇄": "↔", "⟺": "↔", "⟹": "→",
    }
)


def _clean(text: Any) -> str:
    s = str(text or "")
    s = s.replace("**", "").replace("__", "").replace("`", "").replace("#", "")
    # 通用编辑式正文用微软雅黑：把雅黑缺字形的下标/上标/数学撇号换成 ASCII，避免幻灯片上出现方框
    s = s.translate(_GLYPH_SAFE)
    return re.sub(r"\s+", " ", s).strip()


def _split_item(text: str) -> tuple[str, str]:
    """把 `短标题：说明` / `短标题，说明` 拆成标题与说明。"""
    s = _clean(text)
    for sep in ("：", ":"):
        if sep in s:
            head, tail = s.split(sep, 1)
            if 1 < len(head.strip()) <= 18 and tail.strip():
                return head.strip(), tail.strip()
    if len(s) > 16:
        for sep in ("，", ",", "。", "；", ";", "——"):
            if sep in s:
                head, tail = s.split(sep, 1)
                if 2 <= len(head.strip()) <= 16:
                    return head.strip(), tail.strip()
    return s[:24], "" if len(s) <= 24 else s[24:]


def _split_kpi(text: str) -> tuple[str, str]:
    s = _clean(text)
    m = re.match(
        r"^([+\-¥￥$]?\s*\d[\d,.]*\s*(?:%|‰|万|亿|元|万元|人|项|天|小时|h|次|单|倍|pt|ms)?)\s*[\s，,：:\-—·]*(.*)$",
        s,
    )
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return _split_item(s)


def _set_bg(slide, color: tuple[int, int, int]) -> None:
    bg = slide.background
    bg.fill.solid()
    bg.fill.fore_color.rgb = _rgb(color)


def _rect(
    slide,
    x: float,
    y: float,
    w: float,
    h: float,
    fill: tuple[int, int, int],
    *,
    line: tuple[int, int, int] | None = None,
    rounded: bool = False,
    radius: float = 0.05,
):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
    if rounded:
        try:
            shp.adjustments[0] = min(0.5, max(0.01, radius))
        except Exception:  # noqa: BLE001
            pass
    shp.fill.solid()
    shp.fill.fore_color.rgb = _rgb(fill)
    if line is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = _rgb(line)
        shp.line.width = Pt(0.75)
    try:
        shp.shadow.inherit = False
    except Exception:  # noqa: BLE001
        pass
    return shp


def _text(
    slide,
    x: float,
    y: float,
    w: float,
    h: float,
    text: str,
    *,
    size: float = 14,
    color: tuple[int, int, int] = (24, 28, 34),
    bold: bool = False,
    font: str = FONT,
    align=PP_ALIGN.LEFT,
    anchor=MSO_ANCHOR.TOP,
    spacing: float = 1.12,
    italic: bool = False,
    space_after: float = 0,
):
    # 统一抬升小字号：幻灯片是投影/全屏观看，小于 14pt 的正文在屏幕上非常吃力
    size = float(size)
    if size < 10.5:
        size = 11.5
    elif size < 12.0:
        size = 13.0
    elif size < 13.5:
        size = 14.0
    has_cjk = bool(re.search(r"[\u3400-\u9fff]", str(text or "")))
    ea_font = "Microsoft YaHei" if (has_cjk and font in ("Cambria Math", "Times New Roman")) else font
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    lines = str(text or "").split("\n") or [""]
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        if space_after:
            p.space_after = Pt(space_after)
        run = p.add_run()
        run.text = line
        run.font.name = font
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.italic = italic
        run.font.color.rgb = _rgb(color)
        # 中文用 ea 字体：Cambria Math / Times New Roman 不含汉字时自动回退到微软雅黑
        rPr = run._r.get_or_add_rPr()
        ea = rPr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}ea")
        if ea is None:
            from lxml import etree

            ea = etree.SubElement(rPr, "{http://schemas.openxmlformats.org/drawingml/2006/main}ea")
        ea.set("typeface", ea_font)
    return tb


def _fit_cover(im: Image.Image, w: int, h: int) -> Image.Image:
    src_ratio = im.width / max(im.height, 1)
    dst_ratio = w / max(h, 1)
    if src_ratio > dst_ratio:
        new_w = int(im.height * dst_ratio)
        left = (im.width - new_w) // 2
        im = im.crop((left, 0, left + new_w, im.height))
    else:
        new_h = int(im.width / dst_ratio)
        top = (im.height - new_h) // 2
        im = im.crop((0, top, im.width, top + new_h))
    return im.resize((w, h), Image.Resampling.LANCZOS)


def _darken_image(
    src: Path,
    dst: Path,
    *,
    side: str = "left",
    strength: int = 225,
    w: int = 1600,
    h: int = 900,
) -> Path:
    try:
        im = _fit_cover(Image.open(src).convert("RGB"), w, h)
        mask = Image.new("L", (w, 1), 0)
        for x in range(w):
            if side == "left":
                t = max(0.0, 1.0 - x / (w * 0.72))
            elif side == "right":
                t = max(0.0, 1.0 - (w - x) / (w * 0.72))
            else:
                t = 0.8
            mask.putpixel((x, 0), int(strength * t))
        mask = mask.resize((w, h))
        black = Image.new("RGB", (w, h), (8, 12, 18))
        out = Image.composite(black, im, mask)
        dst.parent.mkdir(parents=True, exist_ok=True)
        out.save(dst, format="JPEG", quality=88)
        return dst
    except Exception:  # noqa: BLE001
        return src


def _add_pic_cover(slide, src: str | Path, x: float, y: float, w: float, h: float):
    try:
        with Image.open(src) as im:
            iw, ih = im.size
    except Exception:  # noqa: BLE001
        return None
    pic = slide.shapes.add_picture(str(src), Inches(x), Inches(y), Inches(w), Inches(h))
    src_ratio = iw / max(ih, 1)
    dst_ratio = w / max(h, 1)
    if src_ratio > dst_ratio:
        excess = 1 - dst_ratio / src_ratio
        pic.crop_left = excess / 2
        pic.crop_right = excess / 2
    else:
        excess = 1 - src_ratio / dst_ratio
        pic.crop_top = excess / 2
        pic.crop_bottom = excess / 2
    return pic


def _add_pic_contain(slide, src: str | Path, x: float, y: float, w: float, h: float, bg=None) -> None:
    try:
        with Image.open(src) as im:
            iw, ih = im.size
    except Exception:  # noqa: BLE001
        return
    if bg is not None:
        _rect(slide, x, y, w, h, bg)
    ratio = min(w / max(iw, 1), h / max(ih, 1))
    pw, ph = iw * ratio, ih * ratio
    px, py = x + (w - pw) / 2, y + (h - ph) / 2
    slide.shapes.add_picture(str(src), Inches(px), Inches(py), Inches(pw), Inches(ph))


def _accent_bar(slide, x: float, y: float, w: float, color: tuple[int, int, int], h: float = 0.075):
    _rect(slide, x, y, w, h, color)


# ---------------------------------------------------------------------------
# 检索词规划与并发下载
# ---------------------------------------------------------------------------

def _core_topic(title: str, template_query: str = "") -> str:
    """从本次输入抽取检索主体：只剥离请求/交付形态词，不做题材关键词映射。"""
    subject = extract_subject(title) or extract_subject(template_query)
    if subject:
        return subject[:24]
    raw = re.sub(r"[\s（）()·—\-_/]+", " ", str(title or template_query or "")).strip()
    return raw[:24]


def _auto_query(topic: str, page_title: str, item: str, index: int = 0) -> str:
    """用「主体 + 页面短标题 + 条目短词」组合检索词；所有词均来自本次输入。"""
    label, desc = _split_item(item)
    page = re.sub(r"（续）|\(续\)|[\s，、/]+", " ", _clean(page_title)).strip()[:12]
    text = desc if (desc and any(ch in label for ch in "？?为何为什么如何怎么")) else label
    text = re.sub(r"[，。；：:,.!?！？\"“”‘’（）()]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()[:12]
    parts = [topic]
    if page and len(page) <= 10 and page not in text and page != topic:
        parts.append(page)
    if text and len(text) >= 2 and text not in parts:
        parts.append(text)
    return " ".join(dict.fromkeys(parts))[:30]


def resolve_web_images(pages: list[dict[str, Any]], title: str, template_query: str = "") -> list[dict[str, Any]]:
    """给每页计划并下载配图：写回 `page["_web_images"]`，返回下载清单。

    有显式 `![图注](img:检索词)` 时优先使用（卡片/KPI 每张卡可各有一个检索词；
    只有一个时同词多候选按 slot 偏移取不同图）；没有显式检索词时才用
    `_core_topic + 短页名/条目标题` 自动拼一个短查询，绝不拼整句长标题。
    """
    topic = _core_topic(title, template_query)
    plan: list[tuple[int, int, str, bool, int]] = []
    for i, page in enumerate(pages):
        layout = str(page.get("layout") or "bullets")
        explicit = [str(f.get("query") or "").strip() for f in (page.get("web_figures") or []) if isinstance(f, dict) and str(f.get("query") or "").strip()]
        page_title = _clean(page.get("title"))
        short_title = re.split(r"[：:，,。；;]", page_title)[0].strip()[:12]
        if layout in ("cover", "toc"):
            counts = 1
            prefer_land = True
            items: list[str] = []
        elif layout == "cards":
            items = [str(x) for x in (page.get("cards") or page.get("bullets") or []) if str(x).strip()][:6]
            counts = max(1, min(6, len(items)))
            prefer_land = False
        elif layout == "kpi":
            items = [str(x) for x in (page.get("kpis") or page.get("bullets") or []) if str(x).strip()][:4]
            counts = max(1, min(4, len(items)))
            prefer_land = False
        elif layout in ("timeline", "table", "matrix", "two_col"):
            counts = 2
            prefer_land = False
            items = []
        elif layout in ("section", "closing", "quote", "statement"):
            counts = 1
            prefer_land = True
            items = []
        elif layout == "gallery":
            counts = 0
            prefer_land = False
            items = []
        else:
            counts = 2 if len(page.get("bullets") or []) >= 3 else 1
            prefer_land = False
            items = []
        page_plan: list[tuple[int, str, bool, int]] = []
        if layout == "cover":
            q = explicit[0] if explicit else (topic or title)
            page_plan.append((0, q, True, 0))
        elif layout in ("cards", "kpi"):
            shared = explicit[0] if explicit else ""
            for idx in range(counts):
                if idx < len(explicit):
                    q = explicit[idx]
                    cand_index = idx if (explicit and len(explicit) == 1) else 0
                elif shared:
                    q = shared
                    cand_index = idx
                else:
                    q = _auto_query(topic, page_title, items[idx] if idx < len(items) else "", idx)
                    cand_index = idx
                page_plan.append((idx, q, prefer_land, cand_index))
        else:
            for idx in range(counts):
                if idx < len(explicit):
                    q = explicit[idx]
                    cand_index = 0
                elif explicit:
                    q = explicit[0]
                    cand_index = idx
                elif layout == "statement":
                    q = f"{topic} {short_title}".strip() if short_title else topic
                    cand_index = 0
                else:
                    q = f"{topic} {short_title}".strip() if short_title else f"{topic} {idx + 1}"
                    cand_index = idx
                page_plan.append((idx, q, prefer_land, cand_index))
        if page_plan:
            page["_image_slots"] = len(page_plan)
            for slot, q, land, cand_index in page_plan:
                plan.append((i, slot, q, land, cand_index))

    used: set[str] = set()
    lock = threading.Lock()
    results: dict[tuple[int, int], dict[str, Any]] = {}

    def worker(job: tuple[int, int, str, bool, int]) -> None:
        pi, slot, query, land, base_index = job
        for attempt in range(4):
            with lock:
                exclude = set(used)
            got = get_web_image(query, index=base_index + attempt, exclude=exclude, prefer_landscape=land)
            if not got and topic and query != topic:
                # 显式检索词被搜索引擎误拆或没有相关标题时，退回核心主题再取一次，
                # 宁可换成主题相关的通用照片，也不塞进同字不同义的无关素材。
                got = get_web_image(topic, index=base_index + attempt, exclude=exclude, prefer_landscape=land)
            if not got:
                return
            with lock:
                digest = str(got.get("sha1") or "")
                if digest and digest in used:
                    continue
                if digest:
                    used.add(digest)
                results[(pi, slot)] = got
                return

    if plan:
        with ThreadPoolExecutor(max_workers=min(5, max(1, len(plan)))) as pool:
            list(pool.map(worker, plan))

    manifest: list[dict[str, Any]] = []
    for page_index, page in enumerate(pages):
        slots = int(page.get("_image_slots") or 0)
        imgs: list[dict[str, Any]] = []
        for slot in range(slots):
            got = results.get((page_index, slot))
            if got:
                imgs.append(got)
                manifest.append(
                    {
                        "slide": page_index + 1,
                        "page": str(page.get("title") or ""),
                        "query": got.get("query"),
                        "source": got.get("source"),
                        "caption": got.get("caption"),
                        "size": f"{got.get('width')}x{got.get('height')}",
                    }
                )
        page["_web_images"] = imgs
    return manifest


# ---------------------------------------------------------------------------
# 各版式绘制
# ---------------------------------------------------------------------------


class _Deck:
    def __init__(self, pages, title, subtitle, template_query, theme: str = "", style: str = ""):
        self.pages = pages
        self.title = _clean(title)
        self.subtitle = _clean(subtitle)
        self.template_query = _clean(template_query)
        self.prs = Presentation()
        self.prs.slide_width = Inches(W)
        self.prs.slide_height = Inches(H)
        self.blank = self.prs.slide_layouts[6]
        self.tmp = Path(tempfile.mkdtemp(prefix="oa_ppt_edit_"))
        self.cover_img: dict[str, Any] | None = None
        for p in pages:
            if p.get("layout") == "cover" and p.get("_web_images"):
                self.cover_img = p["_web_images"][0]
                break
        self.style = "dynamic"
        self._seed = int(hashlib.sha1(f"{self.title}|{self.template_query}".encode("utf-8")).hexdigest()[:8], 16)
        # 把风格看成 15 个正交基因：显式点名预设时作为底稿，未点名时逐基因哈希即兴组合。
        _style_key = style or f"{self.title}|{self.template_query}|{theme}"
        self.dna = style_dna(_style_key or "dynamic")
        self.axes = dict(self.dna.get("axes") or {})
        self.style = str(self.dna.get("id") or "dynamic")
        self.preset = str(self.dna.get("preset") or "")
        self.genome = str(self.dna.get("genome") or "")

        pal = palette_from_image(self.cover_img["path"]) if self.cover_img else None
        if not pal:
            pal = hash_palette(f"{self.title}|{self.subtitle}|{self.template_query}|{theme}")
        pal = _palette_axis(pal, str(self.axes.get("palette") or "photo"), f"{self.title}|{self.template_query}|{self._seed}")
        surface = str(self.axes.get("surface") or "")
        if surface in _SURFACES:
            s_bg, s_tint = _SURFACES[surface]
            # 取图暗色底仍保留取图 palette 的层次；surface 只重设浅底与浅色板。
            pal = {**pal, "bg": s_bg, "tint": s_tint}
        self.pal = pal
        self.primary = pal["primary"]
        self.dark = pal["dark"]
        self.accent = pal["accent"]
        self.bg = pal["bg"]
        self.tint = pal["tint"]
        self.ink = pal["ink"]
        self.muted = pal["muted"]
        self.line = _mix(self.primary, self.bg, 0.72)
        self.head_font = FONT
        self.title_align_mode = str(self.axes.get("title_align") or "left")
        self.title_align = {"left": PP_ALIGN.LEFT, "center": PP_ALIGN.CENTER, "right": PP_ALIGN.RIGHT}.get(self.title_align_mode, PP_ALIGN.LEFT)
        self.header_mode = str(self.axes.get("header") or "rule")
        self.accent_graphic = str(self.axes.get("accent") or "bar")
        self.density = str(self.axes.get("density") or "balanced")
        self.radius_mode = str(self.axes.get("radius") or "soft")
        self.texture = str(self.axes.get("texture") or "none")
        self.border_mode = str(self.axes.get("border") or "hairline")
        self.badge_mode = str(self.axes.get("badge") or "pill")
        self.gap_scale = {"compact": 0.78, "balanced": 1.0, "airy": 1.22}.get(self.density, 1.0)
        self.text_scale = {"compact": 0.94, "balanced": 1.0, "airy": 1.05}.get(self.density, 1.0)
        self._header_seq = 0
        self._layout_seq: dict[str, int] = {"toc": 0, "cards": 0, "closing": 0}
        self.used_variants: list[dict[str, Any]] = []

    def variant_for(self, key: str, base: int) -> int:
        """同一份演示文稿内，同类型页面按互质步长轮换构图，避免多页长得一模一样。"""
        ordinal = self._layout_seq.get(key, 0)
        self._layout_seq[key] = ordinal + 1
        steps = (1, 2, 4, 7, 8, 11, 13, 14)
        digest = hashlib.sha1(f"{self._seed}|{key}".encode("utf-8")).digest()
        step = steps[digest[0] % len(steps)]
        eff = (int(base) + ordinal * step) % 15
        self.used_variants.append({"kind": key, "base": int(base), "ordinal": ordinal, "effective": eff})
        return eff

    # ---- 设计基因小工具 -------------------------------------------------
    def r(self, base: float = 0.08) -> float:
        """radius 基因：sharp 近乎直角 / soft 原值 / round 更圆。"""
        if self.radius_mode == "sharp":
            return 0.015
        if self.radius_mode == "round":
            return min(0.5, max(0.12, base * 1.9))
        return base

    def _box(self, slide, x: float, y: float, w: float, h: float, fill: tuple[int, int, int], *, rounded: bool = True):
        """按 radius / border 基因绘制卡片底板。"""
        line = None
        if self.border_mode == "hairline":
            line = self.line
        _rect(slide, x, y, w, h, fill, rounded=rounded, radius=self.r(0.07), line=line)
        if self.border_mode == "top":
            _rect(slide, x, y, w, 0.055, self.accent)
        elif self.border_mode == "left":
            _rect(slide, x, y, 0.065, h, self.accent)
        return None

    def _draw_texture(self, slide) -> None:
        """texture 基因：在背景上叠极淡的网格/点阵/斜线，不干扰正文。"""
        mode = self.texture
        if mode == "none":
            return
        soft = _mix(self.line, self.bg, 0.78)
        if mode == "grid":
            for gx in range(1, 12):
                _rect(slide, gx * W / 12, 0, 0.012, H, soft)
            for gy in range(1, 8):
                _rect(slide, 0, gy * H / 8, W, 0.012, soft)
        elif mode == "dots":
            for row in range(1, 10):
                for col in range(1, 18):
                    if (row + col) % 2:
                        continue
                    shp = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(col * W / 18), Inches(row * H / 10), Inches(0.035), Inches(0.035))
                    shp.fill.solid()
                    shp.fill.fore_color.rgb = _rgb(soft)
                    shp.line.fill.background()
                    try:
                        shp.shadow.inherit = False
                    except Exception:  # noqa: BLE001
                        pass
        elif mode == "diagonal":
            for i in range(-4, 14):
                shp = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(i * 1.25), Inches(-0.8), Inches(0.03), Inches(H + 2.0))
                shp.rotation = 24
                shp.fill.solid()
                shp.fill.fore_color.rgb = _rgb(soft)
                shp.line.fill.background()
                try:
                    shp.shadow.inherit = False
                except Exception:  # noqa: BLE001
                    pass

    def _badge(self, slide, x: float, y: float, w: float, h: float, text: str, *, light: bool = False, fill=None, color=None):
        """badge 基因：pill 圆角胶囊 / box 方角标签 / dot 圆点+文字。"""
        if self.badge_mode == "dot":
            dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y + h / 2 - 0.055), Inches(0.11), Inches(0.11))
            dot.fill.solid()
            dot.fill.fore_color.rgb = _rgb(self.accent)
            dot.line.fill.background()
            _text(slide, x + 0.19, y + 0.03, max(0.5, w - 0.19), h - 0.04, text, size=11, color=color or (self.ink if light else (240, 244, 248)), bold=True)
            return
        bg = fill if fill is not None else (_mix(self.tint, self.primary, 0.16) if light else _mix(self.dark, self.primary, 0.5))
        rounded = self.badge_mode == "pill"
        _rect(slide, x, y, w, h, bg, rounded=rounded, radius=self.r(0.2), line=self.line if (light and self.border_mode == "hairline") else None)
        _text(slide, x + 0.1, y + max(0.04, (h - 0.3) / 2), max(0.4, w - 0.2), 0.28, text, size=11, color=color or (self.ink if light else (240, 244, 248)), bold=True, align=PP_ALIGN.CENTER if self.badge_mode == "pill" else PP_ALIGN.LEFT)

    def imgs(self, page) -> list[Path]:
        return [Path(x["path"]) for x in (page.get("_web_images") or []) if x.get("path") and Path(x["path"]).is_file()]

    def new_slide(self, bg=None):
        slide = self.prs.slides.add_slide(self.blank)
        color = bg or self.bg
        _set_bg(slide, color)
        # 深色图片底页不加底纹，避免干扰大图冲击力；只给浅色内容页叠极淡纹理。
        if sum(color) >= 420:
            self._draw_texture(slide)
        return slide

    def _header_mark(self, slide, x: float, y: float) -> None:
        mode = self.accent_graphic
        if mode == "bar":
            _accent_bar(slide, x, y + 0.02, 0.5, self.accent, h=0.085)
        elif mode == "rule":
            _rect(slide, x, y + 0.04, 1.35, 0.045, self.accent)
        elif mode == "block":
            _rect(slide, x, y + 0.02, 0.22, 0.16, self.accent)
        elif mode == "dot":
            shp = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y + 0.03), Inches(0.16), Inches(0.16))
            shp.fill.solid()
            shp.fill.fore_color.rgb = _rgb(self.accent)
            shp.line.fill.background()
            try:
                shp.shadow.inherit = False
            except Exception:  # noqa: BLE001
                pass

    def page_header(self, slide, title: str, subtitle: str = "", *, light=False, y: float = 0.46, w: float = 7.8):
        self._header_seq += 1
        color = (255, 255, 255) if light else self.ink
        sub_color = (226, 232, 240) if light else self.muted
        x = M
        align = self.title_align
        if self.header_mode == "number" and not light and self.title_align_mode == "left":
            _text(slide, M - 0.04, y - 0.06, 0.9, 0.9, f"{self._header_seq:02d}", size=38, color=_mix(self.primary, self.tint, 0.35), bold=True)
            x = M + 0.88
            w = max(3.0, w - 0.88)
            self._header_mark(slide, M, y + 0.8)
        else:
            self._header_mark(slide, x, y)
        if self.header_mode == "band" and not light:
            band_x = M - 0.18 if align == PP_ALIGN.LEFT else M - 0.18
            _rect(slide, band_x, y + 0.2, min(w + 0.36, W - 2 * M + 0.36), 0.98 if subtitle else 0.72, _mix(self.tint, self.bg, 0.25), rounded=True, radius=self.r(0.08))
        elif self.header_mode == "rule" and not light:
            _rect(slide, M, y + 1.36, W - 2 * M, 0.016, self.line)
        title_y = y + 0.18
        title_w = w if align != PP_ALIGN.LEFT else w
        tx = x
        if align == PP_ALIGN.CENTER:
            tx = M
            title_w = W - 2 * M
        elif align == PP_ALIGN.RIGHT:
            tx = W - M - title_w
        _text(slide, tx, title_y, title_w, 0.66, title, size=(27 if len(title) < 22 else 23) * self.text_scale, color=color, bold=True, align=align)
        if subtitle:
            _text(slide, tx, y + 0.9, title_w, 0.54, subtitle, size=13.5, color=sub_color, align=align, spacing=1.12)

    # ---- cover ---------------------------------------------------------
    def _cover_chips(self, slide, chips: list[str], x: float, y: float, *, light: bool = False, max_w: float = 11.0) -> None:
        cx = x
        for chip in chips:
            phrase = chip[:14]
            cw = max(1.15, 0.18 * len(phrase) + 0.45)
            if cx + cw > x + max_w:
                break
            if self.badge_mode == "dot":
                self._badge(slide, cx, y, cw, 0.46, phrase, light=light)
                cx += cw + 0.14
                continue
            fill = _mix(self.tint, self.primary, 0.16) if light else _mix(self.dark, self.primary, 0.55)
            border = _mix(self.primary, self.bg, 0.35) if (light and self.border_mode == "hairline") else None
            self._badge(slide, cx, y, cw, 0.46, phrase, light=light, fill=fill, color=self.ink if light else (240, 244, 248))
            cx += cw + 0.18

    def _cover_statement(self, page, idx, variant: int, imgs, chips, kicker, size, wrap_title):
        """第 4–15 套封面构图：右栏/文带/顶栏/圆形/拱门/缎带/双图/静默/折角/波浪/六边/票根。"""
        dark = self.dark
        acc = self.accent
        light_text = (255, 255, 255)
        soft = _mix(light_text, self.tint, 0.22)
        img0 = imgs[0] if imgs else None

        if variant == 3:  # 右栏深色 + 左图
            slide = self.new_slide(dark)
            if img0:
                _add_pic_cover(slide, _darken_image(img0, self.tmp / "cover_v3.jpg", side="left", strength=70), 0, 0, 6.55, H)
            else:
                _rect(slide, 0, 0, 6.55, H, _mix(dark, self.primary, 0.4))
            _rect(slide, 6.55, 0, W - 6.55, H, dark)
            _rect(slide, 7.0, 0, 0.075, H, acc)
            _text(slide, 7.22, 1.5, 5.2, 0.32, kicker.upper()[:26], size=10.5, color=_mix(acc, light_text, 0.35), bold=True)
            _text(slide, 7.2, 2.02, 5.4, 2.1, wrap_title(), size=size, color=light_text, bold=True, spacing=1.08)
            if self.subtitle:
                _text(slide, 7.22, 4.3, 5.2, 0.86, self.subtitle, size=14, color=soft, spacing=1.15)
            if chips:
                self._cover_chips(slide, chips, 7.22, 5.62, max_w=5.3)
            _text(slide, 7.22, H - 0.62, 5.0, 0.28, f"{len(self.pages):02d} 页 · 现场检索配图", size=9, color=soft)
            return

        if variant == 4:  # 上图 + 底部文带
            slide = self.new_slide(dark)
            if img0:
                _add_pic_cover(slide, img0, 0, 0, W, 4.55)
            else:
                _rect(slide, 0, 0, W, 4.55, _mix(dark, self.primary, 0.35))
            _rect(slide, 0, 4.55, W, H - 4.55, _mix(dark, self.primary, 0.2))
            _rect(slide, 0, 4.55, W, 0.09, acc)
            _text(slide, M, 4.86, 9.2, 1.4, wrap_title(), size=size, color=light_text, bold=True, spacing=1.06)
            if self.subtitle:
                _text(slide, 9.9, 5.0, 2.8, 1.3, self.subtitle, size=12, color=soft, spacing=1.16)
            _text(slide, M, H - 0.5, 5.0, 0.28, kicker.upper()[:28], size=9.5, color=soft)
            return

        if variant == 5:  # 顶栏 + 全景图
            slide = self.new_slide(self.bg)
            _rect(slide, 0, 0, W, 2.8, _mix(self.primary, dark, 0.38))
            if img0:
                _add_pic_cover(slide, img0, 0, 2.8, W, H - 2.8)
            else:
                _rect(slide, 0, 2.8, W, H - 2.8, self.tint)
            _text(slide, M, 0.4, 10.0, 0.34, kicker.upper()[:26], size=10.5, color=_mix(acc, light_text, 0.3), bold=True)
            _text(slide, M, 0.92, 11.8, 1.7, wrap_title(), size=size, color=light_text, bold=True, spacing=1.06)
            if self.subtitle:
                _text(slide, M, 2.14, 10.0, 0.4, self.subtitle, size=13, color=soft)
            return

        if variant == 6:  # 圆形聚焦
            slide = self.new_slide(self.bg)
            _rect(slide, 0, 0, W, 0.16, acc)
            if img0:
                _rect(slide, 7.9, 1.12, 4.92, 4.92, _mix(self.primary, self.bg, 0.82), rounded=True, radius=0.5)
                _add_pic_cover(slide, img0, 7.65, 0.95, 4.9, 5.5)
            _rect(slide, M, 1.5, 0.64, 0.09, acc)
            _text(slide, M, 1.72, 6.0, 0.34, kicker.upper()[:26], size=10.5, color=self.primary, bold=True)
            _text(slide, M, 2.16, 6.45, 2.1, wrap_title(), size=size, color=self.ink, bold=True, spacing=1.08)
            if self.subtitle:
                _text(slide, M, 4.42, 6.2, 0.84, self.subtitle, size=14, color=self.muted, spacing=1.18)
            if chips:
                self._cover_chips(slide, chips, M, 5.66, light=True, max_w=6.4)
            return

        if variant == 7:  # 拱形图录
            slide = self.new_slide(self.bg)
            _rect(slide, 0.62, 0.94, 6.85, 5.98, self.tint)
            if img0:
                _add_pic_cover(slide, img0, 7.72, 0.86, 4.98, 5.96)
                _rect(slide, 7.72, 0.86, 0.1, 5.96, self.primary)
            _text(slide, 0.98, 1.26, 5.8, 0.32, kicker.upper()[:26], size=10.5, color=self.primary, bold=True)
            _text(slide, 0.96, 1.7, 5.95, 2.4, wrap_title(), size=size + 2, color=self.ink, bold=True, spacing=1.08)
            _rect(slide, 1.0, 4.72, 0.95, 0.08, acc)
            if self.subtitle:
                _text(slide, 0.98, 4.98, 5.7, 0.9, self.subtitle, size=14, color=self.muted, spacing=1.18)
            if chips:
                self._cover_chips(slide, chips, 0.98, 6.12, light=True, max_w=5.9)
            return

        if variant == 8:  # 缎带现代
            slide = self.new_slide(dark)
            _rect(slide, 0, 0, 0.22, H, acc)
            _rect(slide, 0.22, 0, 1.28, H, _mix(self.primary, dark, 0.3))
            _text(slide, 0.5, 1.18, 1.0, 0.9, "01", size=44, color=_mix(acc, light_text, 0.2), bold=True)
            if img0:
                _add_pic_cover(slide, img0, 7.15, 0.7, 5.55, 6.1)
                _rect(slide, 7.15, 0.7, 5.55, 0.09, acc)
            _text(slide, 1.86, 1.5, 5.1, 0.34, kicker.upper()[:26], size=10.5, color=_mix(acc, light_text, 0.3), bold=True)
            _text(slide, 1.84, 2.02, 5.15, 2.1, wrap_title(), size=size, color=light_text, bold=True, spacing=1.08)
            if self.subtitle:
                _text(slide, 1.86, 4.3, 5.0, 0.86, self.subtitle, size=14, color=soft, spacing=1.18)
            _rect(slide, 1.88, 5.88, 1.0, 0.075, acc)
            _text(slide, 1.88, 6.12, 4.8, 0.32, kicker.upper()[:28], size=10, color=soft)
            return

        if variant == 9:  # 双图杂志
            slide = self.new_slide(_mix(self.tint, (255, 255, 255), 0.35))
            _rect(slide, 0, 0, 0.16, H, self.primary)
            if len(imgs) >= 2:
                _add_pic_cover(slide, imgs[0], 8.12, 0.82, 4.62, 3.22)
                _add_pic_cover(slide, imgs[1], 7.6, 3.72, 5.05, 3.04)
            elif img0:
                _add_pic_cover(slide, img0, 7.85, 0.86, 4.86, 5.82)
            _text(slide, 0.66, 0.5, 6.4, 0.34, kicker.upper()[:26], size=10.5, color=self.primary, bold=True)
            _text(slide, 0.64, 1.18, 6.75, 2.5, wrap_title(), size=size + 2, color=self.ink, bold=True, spacing=1.08)
            _rect(slide, 0.68, 3.62, 0.95, 0.08, acc)
            if self.subtitle:
                _text(slide, 0.66, 3.9, 6.55, 0.9, self.subtitle, size=14, color=self.muted, spacing=1.18)
            if chips:
                self._cover_chips(slide, chips, 0.68, 5.3, light=True, max_w=6.4)
            return

        if variant == 10:  # 静默字体
            slide = self.new_slide(dark)
            _rect(slide, 0, 0, W, H, dark)
            _text(slide, 8.2, 0.35, 4.4, 4.6, (self.title[:1] or "·"), size=240, color=_mix(dark, self.primary, 0.42), bold=True)
            _rect(slide, M, 1.78, 0.9, 0.08, acc)
            _text(slide, M, 2.02, 9.8, 0.34, kicker.upper()[:26], size=10.5, color=soft, bold=True)
            _text(slide, M, 2.5, 10.0, 2.2, wrap_title(), size=size + 8, color=light_text, bold=True, spacing=1.1)
            if self.subtitle:
                _text(slide, M, 5.0, 8.8, 0.8, self.subtitle, size=15, color=soft, spacing=1.18)
            if chips:
                self._cover_chips(slide, chips, M, 6.0, max_w=10.2)
            return

        if variant == 11:  # 折角纸感
            slide = self.new_slide(self.bg)
            if img0:
                _add_pic_cover(slide, img0, 0.62, 1.3, 5.85, 5.4)
                _rect(slide, 0.62, 1.3, 0.12, 5.4, acc)
            _rect(slide, 6.85, 1.02, 5.83, 5.84, self.tint)
            _rect(slide, 7.12, 1.3, 0.92, 0.08, acc)
            _text(slide, 7.12, 1.68, 5.1, 2.2, wrap_title(), size=size - 2, color=self.ink, bold=True, spacing=1.08)
            if self.subtitle:
                _text(slide, 7.14, 4.08, 5.05, 0.92, self.subtitle, size=14, color=self.muted, spacing=1.18)
            if chips:
                self._cover_chips(slide, chips, 7.14, 5.5, light=True, max_w=5.1)
            return

        if variant == 12:  # 波浪全景
            slide = self.new_slide(dark)
            if img0:
                _add_pic_cover(slide, _darken_image(img0, self.tmp / "cover_v12.jpg", side="bottom", strength=190), 0, 0, W, H)
            else:
                _rect(slide, 0, 0, W, H, dark)
            _rect(slide, 0, 5.86, W, 1.64, _mix(dark, self.primary, 0.35))
            _rect(slide, 0, 5.86, W, 0.08, acc)
            _text(slide, M, 1.1, 10.8, 0.34, kicker.upper()[:26], size=10.5, color=soft, bold=True)
            _text(slide, M, 1.56, 11.4, 2.2, wrap_title(), size=size + 4, color=light_text, bold=True, spacing=1.08)
            if self.subtitle:
                _text(slide, M, 3.82, 9.6, 0.86, self.subtitle, size=15, color=soft, spacing=1.18)
            _text(slide, M + 0.06, 6.18, 9.4, 0.36, " · ".join(chips[:3]) if chips else kicker.upper()[:34], size=11, color=_mix(light_text, self.tint, 0.2), bold=True)
            return

        if variant == 13:  # 六边未来
            slide = self.new_slide(dark)
            _rect(slide, 0, 0, 0.2, H, acc)
            if img0:
                _rect(slide, 7.22, 0.86, 5.66, 5.78, _mix(self.primary, dark, 0.2))
                _add_pic_cover(slide, img0, 7.48, 1.02, 5.14, 5.46)
                _rect(slide, 7.48, 1.02, 5.14, 0.09, acc)
            _text(slide, M, 1.28, 5.7, 0.34, kicker.upper()[:26], size=10.5, color=acc, bold=True)
            _text(slide, M, 1.74, 6.05, 2.2, wrap_title(), size=size, color=light_text, bold=True, spacing=1.08)
            if self.subtitle:
                _text(slide, M, 4.18, 5.85, 0.88, self.subtitle, size=14, color=soft, spacing=1.18)
            _rect(slide, 0.72, 5.42, 1.1, 0.075, acc)
            if chips:
                self._cover_chips(slide, chips, 0.72, 5.78, max_w=5.9)
            return

        # variant == 14 票根复古
        slide = self.new_slide(_mix(self.tint, (250, 244, 232), 0.55))
        if img0:
            _add_pic_cover(slide, img0, 7.4, 0.95, 5.32, 5.6)
            _rect(slide, 7.4, 0.95, 0.12, 5.6, self.primary)
        _text(slide, M + 0.08, 1.16, 6.0, 0.34, kicker.upper()[:26], size=10.5, color=self.primary, bold=True)
        _text(slide, M + 0.06, 1.58, 6.3, 2.3, wrap_title(), size=size + 2, color=self.ink, bold=True, spacing=1.08)
        _rect(slide, M + 0.1, 3.76, 5.8, 0.035, _mix(self.primary, self.bg, 0.45))
        if self.subtitle:
            _text(slide, M + 0.08, 4.02, 6.0, 0.92, self.subtitle, size=14, color=self.muted, spacing=1.18)
        if chips:
            self._cover_chips(slide, chips, M + 0.1, 5.52, light=True, max_w=6.0)

    def draw_cover(self, page):
        """封面：配色取首图/输入哈希；几何按 15 套风格 DNA 的 cover 序号切换。"""
        chips = []

        def _short_chip(raw: Any) -> str:
            s = re.sub(r"[*_`#]+", "", str(raw or "")).strip()
            s = re.split(r"[：:]", s)[0]
            s = re.split(r"[，,；;。]", s)[0].strip()
            return s[:10]

        for p in self.pages[1:]:
            p_title = _clean(p.get("title"))
            if p.get("layout") == "toc" or p_title.startswith(("目录", "内容目录")) or p_title.lower() in ("contents", "agenda"):
                raw_items = p.get("items") or p.get("cards") or p.get("bullets") or []
                for x in raw_items:
                    short = _short_chip(x.get("title") if isinstance(x, dict) else x)
                    if short and short not in chips:
                        chips.append(short)
                    if len(chips) >= 3:
                        break
        if not chips:
            for p in self.pages[1:]:
                if p.get("layout") in ("closing",):
                    continue
                short = _short_chip(p.get("title"))
                if short and len(short) <= 8 and short not in chips:
                    chips.append(short)
                if len(chips) >= 3:
                    break
        variant = int(self.dna.get("cover", self._seed % 3))
        imgs = self.imgs(page)
        kicker = self.template_query or "PRESENTATION"
        size = 42 if len(self.title) <= 16 else 34 if len(self.title) <= 26 else 28

        def _wrap_title(t: str) -> str:
            if len(t) <= 18:
                return t
            for sep in ("：", "与", "·"):
                if sep in t:
                    a, b = t.split(sep, 1)
                    if len(a) >= 4 and len(b) >= 4:
                        return a + (sep if sep != "·" else " · ") + "\n" + b
            mid = len(t) // 2
            return t[:mid].strip() + "\n" + t[mid:].strip()

        if variant >= 3:
            self._cover_statement(page, 0, variant, imgs, chips, kicker, size, lambda: _wrap_title(self.title))
            return

        if variant == 0:
            slide = self.new_slide(self.dark)
            if imgs:
                _add_pic_cover(
                    slide,
                    _darken_image(imgs[0], self.tmp / "cover.jpg", side="right", strength=176),
                    6.78,
                    0,
                    W - 6.78,
                    H,
                )
            else:
                _rect(slide, 6.9, 0, W - 6.9, H, _mix(self.dark, self.primary, 0.35))
            _rect(slide, 0, 0, 6.9, H, self.dark)
            _rect(slide, 0, H - 0.16, W, 0.16, self.accent)
            _rect(slide, M, 1.42, 0.64, 0.09, self.accent)
            _text(slide, M, 1.64, 5.8, 0.34, kicker.upper()[:26], size=10.5, color=(236, 240, 245), bold=True)
            _text(slide, M, 2.08, 5.75, 1.9, _wrap_title(self.title), size=size, color=(255, 255, 255), bold=True, spacing=1.08)
            if self.subtitle:
                _text(slide, M, 4.16, 5.7, 0.7, self.subtitle, size=14, color=_mix((255, 255, 255), self.tint, 0.2), spacing=1.15)
            if chips:
                self._cover_chips(slide, chips, M, 5.62, max_w=5.9)
            _text(slide, M, H - 0.62, 6.5, 0.28, f"{len(self.pages):02d} 页 · 现场检索配图", size=9, color=(205, 214, 224))
            return

        if variant == 1:
            slide = self.new_slide(self.dark)
            if imgs:
                bg_path = _darken_image(imgs[0], self.tmp / "cover_full.jpg", side="left", strength=224)
                _add_pic_cover(slide, bg_path, 0, 0, W, H)
            else:
                _rect(slide, 0, 0, W, H, self.dark)
                _rect(slide, 8.4, 0, W - 8.4, H, _mix(self.dark, self.primary, 0.35))
            _rect(slide, 0, H - 0.16, W, 0.16, self.accent)
            _rect(slide, M, 1.42, 0.64, 0.09, self.accent)
            _text(slide, M, 1.64, 8.2, 0.34, kicker.upper()[:26], size=10.5, color=(236, 240, 245), bold=True)
            _text(slide, M, 2.08, 10.4, 1.9, _wrap_title(self.title), size=size, color=(255, 255, 255), bold=True, spacing=1.08)
            if self.subtitle:
                _text(slide, M, 4.16, 8.6, 0.7, self.subtitle, size=14, color=(225, 232, 240), spacing=1.15)
            if chips:
                self._cover_chips(slide, chips, M, 5.62)
            _text(slide, M, H - 0.62, 6.5, 0.28, f"{len(self.pages):02d} 页 · 现场检索配图", size=9, color=(205, 214, 224))
            return

        # variant 2：浅色编辑式，右侧色框图片区
        slide = self.new_slide(self.bg)
        _rect(slide, 0, 0, 0.18, H, self.primary)
        if imgs:
            _rect(slide, 7.95, 0.95, 4.85, 5.6, _mix(self.primary, self.bg, 0.1))
            _add_pic_cover(slide, imgs[0], 8.08, 1.08, 4.59, 5.34)
            _rect(slide, 7.95, 6.45, 4.85, 0.16, self.accent)
        else:
            _rect(slide, 7.95, 0.95, 4.85, 5.6, self.tint, line=self.primary)
            _rect(slide, 10.0, 3.2, 0.75, 0.75, self.accent, rounded=True, radius=0.2)
        _rect(slide, M + 0.1, 1.42, 0.64, 0.09, self.accent)
        _text(slide, M + 0.1, 1.64, 6.7, 0.34, kicker.upper()[:26], size=10.5, color=self.primary, bold=True)
        _text(slide, M + 0.1, 2.08, 6.85, 1.95, _wrap_title(self.title), size=size - 2, color=self.ink, bold=True, spacing=1.1)
        if self.subtitle:
            _text(slide, M + 0.1, 4.2, 6.7, 0.8, self.subtitle, size=14, color=self.muted, spacing=1.18)
        if chips:
            self._cover_chips(slide, chips, M + 0.1, 5.62, light=True, max_w=7.0)
        _text(slide, M + 0.1, H - 0.62, 6.5, 0.28, f"{len(self.pages):02d} 页 · 现场检索配图", size=9, color=self.muted)

    # ---- section -------------------------------------------------------
    def draw_section(self, page, idx):
        slide = self.new_slide(self.dark)
        imgs = self.imgs(page)
        _rect(slide, 0, 0, W, H, self.dark)
        if imgs:
            _add_pic_cover(slide, imgs[0], 5.1, 0, W - 5.1, H)
            _rect(slide, 5.1, 0, 1.0, H, self.dark)
        _rect(slide, 0, 0, 5.9, H, self.dark)
        _rect(slide, M, 2.05, 0.7, 0.09, self.accent)
        _text(slide, M, 2.3, 4.5, 0.9, f"{idx:02d}", size=58, color=_mix(self.dark, self.primary, 0.75), bold=True)
        _text(slide, M, 3.28, 4.7, 1.5, _clean(page.get("title")), size=30, color=(255, 255, 255), bold=True)
        sub = _clean(page.get("subtitle"))
        if sub:
            _text(slide, M, 4.95, 4.5, 0.9, sub, size=12, color=(218, 226, 236), spacing=1.15)
        _text(slide, M, H - 0.62, 5.0, 0.28, f"{idx:02d} / {len(self.pages):02d}", size=9, color=(190, 200, 212))

    # ---- toc -----------------------------------------------------------
    def draw_toc(self, page):
        imgs = self.imgs(page)
        items = [_clean(x) for x in (page.get("items") or page.get("bullets") or []) if _clean(x)]
        kind = self.variant_for("toc", int(self.dna.get("toc", self._seed % 3)))
        heading = _clean(page.get("title")) or "目录"

        if kind == 1:  # 通栏双列：左侧标题块 + 右侧两列条目
            slide = self.new_slide(self.bg)
            _rect(slide, 0, 0, W, 0.16, self.accent)
            _rect(slide, M, 0.72, 3.25, 5.9, _mix(self.primary, self.dark, 0.35))
            if imgs:
                _add_pic_cover(slide, _darken_image(imgs[0], self.tmp / "toc1.jpg", side="all", strength=220), M, 0.72, 3.25, 5.9)
            _text(slide, M + 0.28, 1.15, 2.7, 0.4, "CONTENTS", size=11.5, color=_mix(self.accent, (255, 255, 255), 0.6), bold=True)
            _text(slide, M + 0.28, 1.66, 2.7, 1.2, heading, size=34, color=(255, 255, 255), bold=True)
            _text(slide, M + 0.28, 2.96, 2.6, 0.4, f"{len(items):02d} 个章节", size=12, color=(225, 232, 240))
            col_w = (W - M - (M + 3.25) - 0.45 - 0.24) / 2
            col_x = M + 3.25 + 0.45
            per_col = max(1, (len(items[:8]) + 1) // 2)
            for i, item in enumerate(items[:8]):
                c, r = divmod(i, per_col)
                x = col_x + c * (col_w + 0.24)
                y = 0.86 + r * 1.12
                _rect(slide, x, y, col_w, 0.94, _mix(self.tint, (255, 255, 255), 0.35), rounded=True, radius=0.08)
                _rect(slide, x, y, 0.09, 0.94, self.accent if i == 0 else self.primary)
                _text(slide, x + 0.22, y + 0.12, 0.6, 0.34, f"{i + 1:02d}", size=13, color=self.primary, bold=True)
                _text(slide, x + 0.8, y + 0.1, col_w - 0.95, 0.72, item[:30], size=15.5, color=self.ink, bold=True)
            return

        if kind == 2:  # 顶栏 + 编号网格
            slide = self.new_slide(self.bg)
            _rect(slide, 0, 0, W, 1.9, _mix(self.primary, self.dark, 0.35))
            _text(slide, M, 0.42, 3.0, 0.34, "CONTENTS", size=10.5, color=_mix(self.accent, (255, 255, 255), 0.55), bold=True)
            _text(slide, M, 0.82, 6.4, 0.86, heading, size=34, color=(255, 255, 255), bold=True)
            if imgs:
                _add_pic_cover(slide, imgs[0], W - 4.3, 0, 4.3, 1.9)
            cols = 2
            gap = 0.22
            cw = (W - 2 * M - gap) / cols
            per_col = max(1, (len(items[:8]) + 1) // 2)
            for i, item in enumerate(items[:8]):
                c, r = divmod(i, per_col)
                x = M + c * (cw + gap)
                y = 2.28 + r * 1.14
                _rect(slide, x, y, cw, 0.94, _mix(self.tint, (255, 255, 255), 0.35), rounded=True, radius=0.08)
                _text(slide, x + 0.24, y + 0.2, 0.7, 0.5, f"{i + 1:02d}", size=22, color=self.primary, bold=True)
                _text(slide, x + 1.06, y + 0.2, cw - 1.24, 0.6, item[:32], size=16.5, color=self.ink, bold=True)
            return

        if kind >= 3:
            return self._draw_toc_ext(page, kind % 15, items, imgs, heading)

        # kind == 0 左侧暗色面板
        slide = self.new_slide(self.bg)
        if imgs:
            toc_bg = _darken_image(imgs[0], self.tmp / "toc.jpg", side="all", strength=243)
            _add_pic_cover(slide, toc_bg, 0, 0, 4.3, H)
            _rect(slide, 0, 0, 0.12, H, self.primary)
        else:
            _rect(slide, 0, 0, 4.3, H, self.dark)
        _text(slide, M, 2.3, 3.2, 0.5, "CONTENTS", size=12, color=_mix(self.accent, (255, 255, 255), 0.55), bold=True)
        _text(slide, M, 2.85, 3.2, 1.0, heading, size=36, color=(255, 255, 255), bold=True)
        _text(slide, M, 3.95, 3.2, 0.4, "本演示文稿结构", size=13, color=(225, 232, 240))
        y = 0.9
        for i, item in enumerate(items[:7]):
            row_h = 0.74
            _rect(slide, 5.1, y, 7.6, row_h, _mix(self.tint, (255, 255, 255), 0.35), rounded=True, radius=0.08)
            _rect(slide, 5.1, y, 0.64, row_h, self.primary, rounded=True, radius=0.08)
            _text(slide, 5.1, y + 0.17, 0.64, 0.4, f"{i + 1:02d}", size=14, color=(255, 255, 255), bold=True, align=PP_ALIGN.CENTER)
            _text(slide, 5.92, y + 0.16, 6.5, 0.44, item[:34], size=17, color=self.ink, bold=True)
            y += row_h + 0.14

    def _draw_toc_ext(self, page, kind: int, items: list[str], imgs: list[Path], heading: str) -> None:
        """目录基因 3–14：右帘/阶梯/书签/网格/时间轴/巨号/横幅/叠卡/主次/拱门/社论/票夹。"""
        items = items[:8]
        n = max(1, len(items))
        white = (255, 255, 255)
        soft = _mix(white, self.tint, 0.22)
        img0 = imgs[0] if imgs else None

        if kind == 3:  # 右帘导览：左图 + 右侧色帘与列表
            slide = self.new_slide(self.bg)
            if img0:
                _add_pic_cover(slide, _darken_image(img0, self.tmp / "toc3.jpg", side="all", strength=165), 0, 0, 4.45, H)
            else:
                _rect(slide, 0, 0, 4.45, H, _mix(self.primary, self.dark, 0.3))
            _rect(slide, W - 0.46, 0, 0.46, H, self.accent)
            _text(slide, M, 1.1, 3.2, 0.36, "CONTENTS", size=11.5, color=_mix(self.accent, white, 0.45), bold=True)
            _text(slide, M, 1.56, 3.3, 1.5, heading, size=36, color=white, bold=True)
            _text(slide, M, 3.24, 3.0, 0.4, f"{n:02d} 个章节", size=12.5, color=soft)
            top, bottom = 0.82, 6.82
            row_h = min(0.9, (bottom - top) / max(n, 1))
            for i, item in enumerate(items):
                y = top + i * row_h
                _text(slide, 4.95, y + 0.08, 0.78, 0.55, f"{i + 1:02d}", size=24, color=self.primary, bold=True)
                _text(slide, 5.82, y + 0.16, 6.0, min(0.56, row_h - 0.22), item[:30], size=17 if row_h > 0.75 else 15, color=self.ink, bold=True)
                if i < n - 1:
                    _rect(slide, 4.95, y + row_h - 0.04, 6.9, 0.015, self.line)
            return

        if kind == 4:  # 阶梯图录：逐条缩进
            slide = self.new_slide(self.bg)
            _text(slide, M, 0.55, 6.0, 0.36, "CONTENTS / 阶梯索引", size=11.5, color=self.primary, bold=True)
            _text(slide, M, 0.98, 7.4, 0.9, heading, size=34, color=self.ink, bold=True, align=self.title_align)
            if img0:
                _add_pic_cover(slide, img0, 9.35, 0.55, 3.36, 1.76)
                _rect(slide, 9.35, 2.31, 3.36, 0.08, self.accent)
            top = 2.62
            row_h = min(0.74, (6.95 - top) / max(n, 1) - 0.1)
            for i, item in enumerate(items):
                indent = (i % 3) * 0.48
                x, y = M + indent, top + i * (row_h + 0.1)
                w = W - M - x - 0.55
                self._box(slide, x, y, w, row_h, _mix(self.tint, white, 0.3))
                _rect(slide, x, y, 0.52, row_h, self.accent if i == 0 else self.primary, rounded=True, radius=self.r(0.06))
                _text(slide, x, y + max(0.06, (row_h - 0.36) / 2), 0.52, 0.36, f"{i + 1:02d}", size=13, color=white, bold=True, align=PP_ALIGN.CENTER)
                _text(slide, x + 0.72, y + max(0.08, (row_h - 0.36) / 2), w - 0.9, 0.42, item[:34], size=16 if row_h > 0.66 else 14.5, color=self.ink, bold=True)
            return

        if kind == 5:  # 纵轴书签：左侧暗栏 + 纵向节点
            slide = self.new_slide(self.bg)
            panel_w = 3.6
            _rect(slide, 0, 0, panel_w, H, _mix(self.dark, self.primary, 0.25))
            if img0:
                _add_pic_cover(slide, _darken_image(img0, self.tmp / "toc5.jpg", side="bottom", strength=100), 0, 3.65, panel_w, H - 3.65)
            _text(slide, M, 0.95, 2.6, 0.4, "CONTENTS", size=11.5, color=_mix(self.accent, white, 0.45), bold=True)
            _text(slide, M, 1.42, 2.5, 1.5, heading, size=36, color=white, bold=True)
            _rect(slide, panel_w - 0.08, 0, 0.08, H, self.accent)
            top, bottom = 0.95, 6.72
            row_h = min(1.0, (bottom - top) / max(n, 1))
            _rect(slide, panel_w + 0.48, top + 0.18, 0.035, min(bottom - top - 0.3, row_h * n - 0.2), self.line)
            for i, item in enumerate(items):
                y = top + i * row_h
                cy = y + row_h / 2
                dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(panel_w + 0.35), Inches(cy - 0.16), Inches(0.3), Inches(0.3))
                dot.fill.solid()
                dot.fill.fore_color.rgb = _rgb(self.accent if i == 0 else self.primary)
                dot.line.fill.background()
                _text(slide, panel_w + 0.95, cy - 0.28, 0.7, 0.5, f"{i + 1:02d}", size=19, color=self.primary, bold=True)
                _text(slide, panel_w + 1.72, cy - 0.28, W - panel_w - 2.3, 0.56, item[:34], size=17 if row_h > 0.8 else 15, color=self.ink, bold=True)
            return

        if kind == 6:  # 四宫格/六宫格图录
            slide = self.new_slide(self.bg)
            _text(slide, M, 0.52, 8.0, 0.7, heading, size=34, color=self.ink, bold=True, align=self.title_align)
            _text(slide, W - M - 1.7, 0.66, 1.7, 0.4, f"{n:02d} 章", size=12.5, color=self.primary, bold=True, align=PP_ALIGN.RIGHT)
            cols = 3 if n > 4 else 2
            rows = (n + cols - 1) // cols
            gap = 0.22 * self.gap_scale
            top, bottom = 1.62, 7.02
            cw = (W - 2 * M - gap * (cols - 1)) / cols
            ch = (bottom - top - gap * (rows - 1)) / max(rows, 1)
            for i, item in enumerate(items):
                r, c = divmod(i, cols)
                x, y = M + c * (cw + gap), top + r * (ch + gap)
                self._box(slide, x, y, cw, ch, _mix(self.tint, white, 0.25))
                if img0 and i < 3:
                    _add_pic_cover(slide, img0, x, y, cw, ch * 0.42)
                    _rect(slide, x, y, cw, 0.06, self.accent if i == 0 else self.primary)
                    _text(slide, x + 0.2, y + ch * 0.42 + 0.12, cw - 0.4, 0.36, f"{i + 1:02d}", size=14, color=self.primary, bold=True)
                    _text(slide, x + 0.2, y + ch * 0.42 + 0.5, cw - 0.4, ch * 0.42, item[:24], size=16 if len(item) < 15 else 14.5, color=self.ink, bold=True)
                else:
                    _text(slide, x + 0.22, y + 0.12, cw - 0.44, 0.7, f"{i + 1:02d}", size=30, color=_mix(self.primary, self.tint, 0.25), bold=True)
                    _rect(slide, x + 0.22, y + ch * 0.46, 0.8, 0.055, self.accent if i == 0 else self.primary)
                    _text(slide, x + 0.22, y + ch * 0.46 + 0.2, cw - 0.44, ch * 0.48, item[:26], size=18 if len(item) < 15 else 16, color=self.ink, bold=True)
            return

        if kind == 7:  # 时间轴索引：横向节点上下交错
            slide = self.new_slide(self.bg)
            _text(slide, M, 0.55, 8.0, 0.7, heading, size=34, color=self.ink, bold=True, align=self.title_align)
            _text(slide, M, 1.28, 8.0, 0.4, "CONTENTS / 时间轴", size=11.5, color=self.primary, bold=True)
            axis_y = 3.78
            _rect(slide, M, axis_y, W - 2 * M, 0.04, self.line)
            span = W - 2 * M
            step = span / max(n, 1)
            for i, item in enumerate(items):
                cx = M + step * (i + 0.5)
                node = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(cx - 0.19), Inches(axis_y - 0.17), Inches(0.38), Inches(0.38))
                node.fill.solid()
                node.fill.fore_color.rgb = _rgb(self.accent if i == 0 else self.primary)
                node.line.fill.background()
                _text(slide, cx - 0.22, axis_y - 0.135, 0.44, 0.3, f"{i + 1}", size=12, color=white, bold=True, align=PP_ALIGN.CENTER)
                up = i % 2 == 0
                bw = min(2.35, step - 0.16)
                bx = max(M, min(W - M - bw, cx - bw / 2))
                if up:
                    _rect(slide, cx, axis_y - 0.38, 0.025, 0.24, self.primary)
                    self._box(slide, bx, 2.1, bw, 1.42, _mix(self.tint, white, 0.25))
                    _text(slide, bx + 0.14, 2.22, bw - 0.28, 1.15, item[:30], size=14.5, color=self.ink, bold=True)
                else:
                    _rect(slide, cx, axis_y + 0.2, 0.025, 0.24, self.primary)
                    self._box(slide, bx, 4.35, bw, 1.42, _mix(self.tint, white, 0.25))
                    _text(slide, bx + 0.14, 4.47, bw - 0.28, 1.15, item[:30], size=14.5, color=self.ink, bold=True)
            if img0:
                _add_pic_cover(slide, img0, M, 6.08, W - 2 * M, 0.82)
            return

        if kind == 8:  # 巨号数字目录
            slide = self.new_slide(self.bg)
            _text(slide, M, 0.58, 4.8, 0.4, "INDEX / 目录", size=12, color=self.primary, bold=True)
            _text(slide, 6.2, 0.3, 6.5, 2.5, f"{n:02d}", size=118, color=_mix(self.primary, self.bg, 0.84), bold=True, align=PP_ALIGN.RIGHT)
            _text(slide, M, 1.12, 7.0, 1.1, heading, size=42, color=self.ink, bold=True)
            top = 2.72
            row_h = min(0.68, (6.95 - top) / max(n, 1))
            for i, item in enumerate(items):
                y = top + i * row_h
                _text(slide, M, y + 0.06, 0.8, 0.46, f"{i + 1:02d}", size=20, color=self.accent if i == 0 else self.primary, bold=True)
                _text(slide, M + 0.95, y + 0.1, W - 2 * M - 1.1, 0.46, item[:38], size=19, color=self.ink, bold=True)
                _rect(slide, M, y + row_h - 0.05, W - 2 * M, 0.018, self.line)
            return

        if kind == 9:  # 底部横幅：上图下条目带
            slide = self.new_slide(self.bg)
            if img0:
                _add_pic_cover(slide, _darken_image(img0, self.tmp / "toc9.jpg", side="all", strength=150), 0, 0, W, 3.15)
            else:
                _rect(slide, 0, 0, W, 3.15, _mix(self.primary, self.dark, 0.35))
            _text(slide, M, 0.55, 4.0, 0.36, "CONTENTS", size=11.5, color=_mix(self.accent, white, 0.45), bold=True)
            _text(slide, M, 1.0, 9.0, 1.3, heading, size=38, color=white, bold=True)
            _rect(slide, 0, 3.15, W, 0.09, self.accent)
            cols = 3 if n > 4 else 2
            rows = (n + cols - 1) // cols
            gap = 0.18
            top = 3.62
            cw = (W - 2 * M - gap * (cols - 1)) / cols
            ch = min(1.18, (6.95 - top - gap * (rows - 1)) / max(rows, 1))
            for i, item in enumerate(items):
                r, c = divmod(i, cols)
                x, y = M + c * (cw + gap), top + r * (ch + gap)
                self._box(slide, x, y, cw, ch, _mix(self.tint, white, 0.3))
                _rect(slide, x, y, 0.07, ch, self.accent if i == 0 else self.primary)
                _text(slide, x + 0.2, y + 0.14, 0.6, 0.42, f"{i + 1:02d}", size=15, color=self.primary, bold=True)
                _text(slide, x + 0.82, y + 0.16, cw - 0.98, ch - 0.28, item[:30], size=15.5, color=self.ink, bold=True)
            return

        if kind == 10:  # 整图叠卡
            slide = self.new_slide(self.dark)
            if img0:
                _add_pic_cover(slide, _darken_image(img0, self.tmp / "toc10.jpg", side="all", strength=205), 0, 0, W, H)
            else:
                _rect(slide, 0, 0, W, H, self.dark)
            _text(slide, M, 0.58, 8.0, 1.0, heading, size=36, color=white, bold=True)
            _text(slide, M, 1.34, 3.0, 0.34, "CONTENTS", size=11, color=soft, bold=True)
            cols = 3 if n > 4 else 2
            rows = (n + cols - 1) // cols
            gap = 0.2
            top, bottom = 1.92, 6.95
            cw = (W - 2 * M - gap * (cols - 1)) / cols
            ch = (bottom - top - gap * (rows - 1)) / max(rows, 1)
            for i, item in enumerate(items):
                r, c = divmod(i, cols)
                x, y = M + c * (cw + gap), top + r * (ch + gap)
                _rect(slide, x, y, cw, ch, _mix(self.dark, self.primary, 0.26), rounded=True, radius=self.r(0.07), line=_mix(self.dark, white, 0.24))
                _rect(slide, x + 0.2, y + 0.22, 0.68, 0.06, self.accent if i == 0 else self.primary)
                _text(slide, x + 0.2, y + 0.38, 0.9, 0.54, f"{i + 1:02d}", size=21, color=_mix(self.accent, white, 0.4), bold=True)
                _text(slide, x + 0.2, y + 1.0, cw - 0.4, ch - 1.12, item[:30], size=17.5 if len(item) < 16 else 15.5, color=white, bold=True)
            return

        if kind == 11:  # 左小右大
            slide = self.new_slide(self.bg)
            _text(slide, M, 0.58, 0.4, 3.0, heading[0] if heading else "目", size=88, color=self.primary, bold=True)
            _text(slide, M + 0.06, 2.95, 3.2, 0.8, heading, size=30, color=self.ink, bold=True)
            _text(slide, M + 0.08, 3.82, 2.8, 0.36, f"CONTENTS / {n:02d} 章", size=11.5, color=self.primary, bold=True)
            if img0:
                _add_pic_cover(slide, img0, M, 4.36, 3.35, 2.46)
            else:
                _rect(slide, M, 4.36, 3.35, 2.46, self.tint, rounded=True, radius=self.r(0.08))
            top, bottom = 0.72, 6.95
            row_h = min(0.94, (bottom - top) / max(n, 1))
            for i, item in enumerate(items):
                y = top + i * row_h
                _text(slide, 4.75, y + 0.06, 1.25, 0.68, f"{i + 1:02d}", size=34, color=_mix(self.primary, self.bg, 0.2), bold=True)
                _text(slide, 6.05, y + 0.2, W - M - 6.2, min(0.56, row_h - 0.22), item[:30], size=19 if row_h > 0.8 else 15.5, color=self.ink, bold=True)
                _rect(slide, 4.75, y + row_h - 0.05, W - M - 4.75, 0.018, self.line)
            return

        if kind == 12:  # 拱门索引
            slide = self.new_slide(self.bg)
            _text(slide, M, 0.55, 6.0, 0.36, "CONTENTS / 拱门索引", size=11.5, color=self.primary, bold=True)
            _text(slide, M, 0.98, 8.0, 0.9, heading, size=34, color=self.ink, bold=True, align=self.title_align)
            cols = min(max(n, 1), 6)
            gap = 0.18 * self.gap_scale
            cw = (W - 2 * M - gap * (cols - 1)) / cols
            top, bottom = 2.15, 6.9
            for i, item in enumerate(items[:cols]):
                x = M + i * (cw + gap)
                fill = _mix(self.tint, white, 0.25)
                _rect(slide, x, top + 0.45, cw, bottom - top - 0.45, fill, rounded=True, radius=self.r(0.12), line=self.line)
                d = min(1.15, cw - 0.4)
                arch = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x + (cw - d) / 2), Inches(top), Inches(d), Inches(d))
                arch.fill.solid()
                arch.fill.fore_color.rgb = _rgb(self.accent if i == 0 else self.primary)
                arch.line.fill.background()
                _text(slide, x + (cw - d) / 2, top + d * 0.2, d, d * 0.55, f"{i + 1:02d}", size=24 if cols > 4 else 28, color=white, bold=True, align=PP_ALIGN.CENTER)
                _text(slide, x + 0.12, top + 1.45, cw - 0.24, bottom - top - 1.6, item[:26], size=16 if cols <= 4 else 14.5, color=self.ink, bold=True, align=PP_ALIGN.CENTER)
            return

        if kind == 13:  # 三栏社论
            slide = self.new_slide(self.bg)
            _text(slide, M, 0.52, 6.0, 0.34, "CONTENTS", size=11.5, color=self.primary, bold=True)
            _text(slide, M, 0.92, 8.4, 0.9, heading, size=36, color=self.ink, bold=True)
            _rect(slide, M, 1.86, W - 2 * M, 0.03, self.ink)
            cols = min(max(n, 1), 3)
            gap = 0.34
            cw = (W - 2 * M - gap * (cols - 1)) / cols
            per_col = (n + cols - 1) // cols
            for c in range(cols):
                x = M + c * (cw + gap)
                _rect(slide, x, 2.2, 0.62, 0.075, self.accent if c == 0 else self.primary)
                part = items[c * per_col : (c + 1) * per_col]
                row_h = min(1.35, (6.85 - 2.55) / max(len(part), 1))
                for r, item in enumerate(part):
                    i = c * per_col + r
                    y = 2.55 + r * row_h
                    _text(slide, x, y, 0.9, 0.54, f"{i + 1:02d}", size=22, color=self.primary, bold=True)
                    _text(slide, x, y + 0.58, cw, row_h - 0.62, item[:40], size=17 if len(item) < 20 else 15.5, color=self.ink, bold=True, spacing=1.18)
                    if r < len(part) - 1:
                        _rect(slide, x, y + row_h - 0.14, cw, 0.015, self.line)
            return

        # kind == 14 票根票夹
        slide = self.new_slide(_mix(self.tint, (248, 240, 226), 0.5))
        _text(slide, M, 0.55, 8.0, 0.85, heading, size=36, color=self.ink, bold=True)
        _text(slide, M, 1.34, 3.0, 0.36, "CONTENTS / TICKET", size=11.5, color=self.primary, bold=True)
        _rect(slide, M, 1.78, 1.3, 0.07, self.accent)
        cols = 2 if n > 3 else 1
        rows = (n + cols - 1) // cols
        gap_x, gap_y = 0.34, 0.24
        top, bottom = 2.12, 6.94
        cw = (W - 2 * M - gap_x * (cols - 1)) / cols
        ch = min(1.38, (bottom - top - gap_y * (rows - 1)) / max(rows, 1))
        for i, item in enumerate(items):
            c, r = divmod(i, rows)
            x, y = M + c * (cw + gap_x), top + r * (ch + gap_y)
            _rect(slide, x, y, cw, ch, _mix(white, self.tint, 0.45), rounded=True, radius=self.r(0.06), line=self.line)
            _rect(slide, x, y, 0.78, ch, self.accent if i == 0 else self.primary, rounded=True, radius=self.r(0.06))
            _text(slide, x, y + ch / 2 - 0.26, 0.78, 0.5, f"{i + 1:02d}", size=20, color=white, bold=True, align=PP_ALIGN.CENTER)
            _rect(slide, x + 0.92, y + 0.12, 0.016, ch - 0.24, self.line)
            _text(slide, x + 1.1, y + 0.14, cw - 1.3, ch - 0.26, item[:36], size=17 if ch > 1.05 else 15, color=self.ink, bold=True)

    # ---- cards ---------------------------------------------------------
    def draw_cards(self, page, idx):
        slide = self.new_slide(self.bg)
        items = [str(x) for x in (page.get("cards") or page.get("bullets") or []) if str(x).strip()][:6]
        if not items:
            return self.draw_bullets(page, idx)
        imgs = self.imgs(page)
        sub = _clean(page.get("subtitle"))
        self.page_header(slide, _clean(page.get("title")), sub, w=10.6)
        top = 1.72 if sub else 1.38
        bottom = 7.02
        n = len(items)
        # 图片不齐时统一走纯排版卡片：宁可不配图，也不要在卡片里留一半纯色空块
        use_imgs = imgs[:n] if len(imgs) >= n else []
        has_imgs = bool(use_imgs)
        card_kind = self.variant_for("cards", int(self.dna.get("cards", 0)) % 15)
        if card_kind >= 3:
            self._draw_cards_ext(slide, items, use_imgs, top, bottom, card_kind)
            return
        if n <= 3:
            cols = n
            gap = 0.24
            cw = (W - 2 * M - gap * (cols - 1)) / cols
            for i, item in enumerate(items):
                x = M + i * (cw + gap)
                y = top
                ch = bottom - y
                _rect(slide, x, y, cw, ch, _mix(self.tint, (255, 255, 255), 0.22), rounded=True, radius=0.045)
                _rect(slide, x, y, cw, 0.09, self.accent if i == 0 else self.primary)
                label, desc = _split_item(item)
                if has_imgs:
                    image_h = ch * 0.47
                    _add_pic_cover(slide, use_imgs[i], x, y, cw, image_h)
                    ty = y + image_h + 0.24
                    _text(slide, x + 0.24, ty, cw - 0.48, 0.72, label, size=21 if len(label) < 15 else 18, color=self.ink, bold=True, spacing=1.08)
                    if desc:
                        _text(slide, x + 0.24, ty + 0.8, cw - 0.48, ch - image_h - 1.04, desc, size=15 if len(desc) < 46 else 13.5, color=self.muted, spacing=1.2)
                else:
                    # 无图：大序号 + 大标题 + 大正文，版面仍然饱满，不画整块深色占位板
                    _text(slide, x + 0.24, y + 0.24, 1.3, 0.72, f"{i + 1:02d}", size=32, color=_mix(self.primary, self.tint, 0.25), bold=True)
                    _text(slide, x + 0.24, y + 1.02, cw - 0.48, 0.9, label, size=23 if len(label) < 14 else 20, color=self.ink, bold=True, spacing=1.08)
                    _rect(slide, x + 0.24, y + 2.0, 0.86, 0.06, self.accent if i == 0 else self.primary)
                    if desc:
                        _text(slide, x + 0.24, y + 2.24, cw - 0.48, ch - 2.46, desc, size=16 if len(desc) < 52 else 14.5, color=self.muted, spacing=1.26)
        elif n == 4:
            gap = 0.22
            cw = (W - 2 * M - gap) / 2
            ch = (bottom - top - gap) / 2
            card_mode = card_kind
            horiz = has_imgs and (card_mode == 0 or (card_mode == 2 and idx % 2 == 0))
            for i, item in enumerate(items):
                r, c = divmod(i, 2)
                x = M + c * (cw + gap)
                y = top + r * (ch + gap)
                _rect(slide, x, y, cw, ch, _mix(self.tint, (255, 255, 255), 0.25), rounded=True, radius=0.05)
                label, desc = _split_item(item)
                if has_imgs and horiz:
                    iw = cw * 0.40
                    _add_pic_cover(slide, use_imgs[i], x, y, iw, ch)
                    _rect(slide, x, y, 0.07, ch, self.accent if i == 0 else self.primary)
                    tx = x + iw + 0.24
                    tw = cw - iw - 0.46
                    _text(slide, tx, y + 0.24, tw, 0.7, label, size=20 if len(label) < 13 else 17.5, color=self.ink, bold=True, spacing=1.08)
                    if desc:
                        _text(slide, tx, y + 0.98, tw, ch - 1.16, desc, size=14.5 if len(desc) < 44 else 13, color=self.muted, spacing=1.2)
                elif has_imgs:
                    ih = ch * 0.43
                    _add_pic_cover(slide, use_imgs[i], x, y, cw, ih)
                    _rect(slide, x, y, cw, 0.07, self.accent if i == 0 else self.primary)
                    _text(slide, x + 0.24, y + ih + 0.16, cw - 0.48, 0.5, label, size=19 if len(label) < 14 else 17, color=self.ink, bold=True)
                    if desc:
                        _text(slide, x + 0.24, y + ih + 0.72, cw - 0.48, ch - ih - 0.86, desc, size=14 if len(desc) < 44 else 13, color=self.muted, spacing=1.16)
                else:
                    # 纯排版 2×2：左侧色条 + 大序号，标题 20pt / 正文 15pt 起
                    _rect(slide, x, y, 0.09, ch, self.accent if i == 0 else self.primary)
                    _text(slide, x + 0.28, y + 0.18, 1.1, 0.5, f"{i + 1:02d}", size=22, color=_mix(self.primary, self.tint, 0.2), bold=True)
                    _text(slide, x + 1.18, y + 0.2, cw - 1.42, 0.6, label, size=21 if len(label) < 13 else 18.5, color=self.ink, bold=True, spacing=1.06)
                    if desc:
                        _text(slide, x + 0.32, y + 0.86, cw - 0.62, ch - 0.98, desc, size=15.5 if len(desc) < 48 else 14, color=self.muted, spacing=1.22)
        else:
            cols = 3
            rows = (n + cols - 1) // cols
            gap = 0.2
            cw = (W - 2 * M - gap * (cols - 1)) / cols
            ch = (bottom - top - gap * (rows - 1)) / rows
            for i, item in enumerate(items):
                r, c = divmod(i, cols)
                x = M + c * (cw + gap)
                y = top + r * (ch + gap)
                _rect(slide, x, y, cw, ch, _mix(self.tint, (255, 255, 255), 0.25), rounded=True, radius=0.05)
                _rect(slide, x, y, cw, 0.07, self.accent if i == 0 else self.primary)
                label, desc = _split_item(item)
                if has_imgs:
                    ih = ch * 0.38
                    _add_pic_cover(slide, use_imgs[i], x, y, cw, ih)
                    _text(slide, x + 0.2, y + ih + 0.14, cw - 0.4, 0.46, label, size=16.5 if len(label) < 13 else 15, color=self.ink, bold=True)
                    if desc:
                        _text(slide, x + 0.2, y + ih + 0.64, cw - 0.4, ch - ih - 0.78, desc, size=13 if len(desc) < 38 else 12.5, color=self.muted, spacing=1.16)
                else:
                    _text(slide, x + 0.22, y + 0.2, 0.9, 0.42, f"{i + 1:02d}", size=19, color=_mix(self.primary, self.tint, 0.2), bold=True)
                    _text(slide, x + 0.22, y + 0.66, cw - 0.44, 0.5, label, size=18 if len(label) < 13 else 16.5, color=self.ink, bold=True, spacing=1.04)
                    if desc:
                        _text(slide, x + 0.22, y + 1.2, cw - 0.44, ch - 1.34, desc, size=14 if len(desc) < 42 else 13, color=self.muted, spacing=1.2)

    def _draw_cards_ext(self, slide, items: list[str], use_imgs: list[Path], top: float, bottom: float, kind: int) -> None:
        """卡片基因 3–14：大序号/右图/压字/主副/主横卡/交替横条/棋盘/主图列表/竖栏/马赛克/暗海报/票根。"""
        white = (255, 255, 255)
        soft = _mix(white, self.tint, 0.22)
        n = len(items)
        has_imgs = bool(use_imgs)
        gap0 = 0.22 * self.gap_scale

        if kind == 3:  # 大序号纯文字录
            row_h = (bottom - top) / max(n, 1)
            compact = row_h < 1.05
            for i, item in enumerate(items):
                label, desc = _split_item(item)
                y = top + i * row_h
                _text(slide, M, y + 0.08, 1.25, 0.72, f"{i + 1:02d}", size=30 if compact else 40, color=_mix(self.primary, self.bg, 0.12), bold=True)
                _text(slide, M + 1.42, y + (0.16 if not compact else 0.1), 3.2, min(0.6, row_h - 0.16), label, size=17 if compact else 22, color=self.ink, bold=True)
                if desc:
                    _text(slide, M + 4.85, y + (0.18 if not compact else 0.12), W - M - 4.85 - 0.2, row_h - 0.2, desc, size=15 if not compact else 14, color=self.muted, spacing=1.18)
                if i < n - 1:
                    _rect(slide, M, y + row_h - 0.035, W - 2 * M, 0.016, self.line)
            return

        if kind == 4:  # 右图左文
            cols = n if n <= 3 else (2 if n == 4 else 3)
            rows = (n + cols - 1) // cols
            cw = (W - 2 * M - gap0 * (cols - 1)) / cols
            ch = (bottom - top - gap0 * (rows - 1)) / max(rows, 1)
            for i, item in enumerate(items):
                r, c = divmod(i, cols)
                x, y = M + c * (cw + gap0), top + r * (ch + gap0)
                self._box(slide, x, y, cw, ch, _mix(self.tint, white, 0.25))
                label, desc = _split_item(item)
                tw = cw - 0.4
                if has_imgs:
                    iw = cw * 0.42
                    _add_pic_cover(slide, use_imgs[i], x + cw - iw, y, iw, ch)
                    tw = cw - iw - 0.48
                    _rect(slide, x, y, 0.065, ch, self.accent if i == 0 else self.primary)
                _text(slide, x + 0.24, y + 0.22, tw, min(0.9, ch * 0.46), label, size=19 if len(label) < 12 else 16.5, color=self.ink, bold=True, spacing=1.08)
                if desc:
                    _text(slide, x + 0.24, y + min(1.08, ch * 0.48), tw, ch - min(1.2, ch * 0.52), desc, size=14.5 if len(desc) < 40 else 13.5, color=self.muted, spacing=1.18)
            return

        if kind == 5:  # 整图压字
            cols = n if n <= 3 else (2 if n == 4 else 3)
            rows = (n + cols - 1) // cols
            cw = (W - 2 * M - gap0 * (cols - 1)) / cols
            ch = (bottom - top - gap0 * (rows - 1)) / max(rows, 1)
            for i, item in enumerate(items):
                r, c = divmod(i, cols)
                x, y = M + c * (cw + gap0), top + r * (ch + gap0)
                if has_imgs:
                    tag = hashlib.sha1(f"{use_imgs[i]}|{i}".encode("utf-8")).hexdigest()[:10]
                    _add_pic_cover(slide, _darken_image(use_imgs[i], self.tmp / f"cardbg_{tag}.jpg", side="bottom", strength=205), x, y, cw, ch)
                else:
                    _rect(slide, x, y, cw, ch, _mix(self.dark, self.primary, 0.3), rounded=True, radius=self.r(0.06))
                _rect(slide, x, y, 0.9 if i == 0 else 0.55, 0.07, self.accent)
                label, desc = _split_item(item)
                ty = y + ch * 0.58
                _text(slide, x + 0.24, ty, cw - 0.48, min(0.72, ch * 0.28), label, size=20 if len(label) < 14 else 17, color=white, bold=True, spacing=1.06)
                if desc:
                    _text(slide, x + 0.24, ty + min(0.78, ch * 0.3), cw - 0.48, ch * 0.36, desc, size=14 if len(desc) < 42 else 13, color=soft, spacing=1.16)
            return

        if kind == 6:  # 主卡 + 副卡列
            if n == 1:
                self._box(slide, M, top, W - 2 * M, bottom - top, _mix(self.tint, white, 0.25))
                if has_imgs:
                    _add_pic_cover(slide, use_imgs[0], M, top, (W - 2 * M) * 0.52, bottom - top)
                label, desc = _split_item(items[0])
                _text(slide, M + ((W - 2 * M) * 0.52 if has_imgs else 0) + 0.3, top + 0.5, 5.6, 1.2, label, size=26, color=self.ink, bold=True)
                if desc:
                    _text(slide, M + ((W - 2 * M) * 0.52 if has_imgs else 0) + 0.3, top + 1.9, 5.6, 2.3, desc, size=16, color=self.muted, spacing=1.24)
                return
            lw = 6.45
            rw = W - M - (M + lw + 0.26)
            rx = M + lw + 0.26
            self._box(slide, M, top, lw, bottom - top, _mix(self.tint, white, 0.22))
            label0, desc0 = _split_item(items[0])
            if has_imgs:
                ih = (bottom - top) * 0.55
                _add_pic_cover(slide, use_imgs[0], M, top, lw, ih)
                _rect(slide, M, top, lw, 0.08, self.accent)
                ty = top + ih + 0.26
                _text(slide, M + 0.26, ty, lw - 0.52, 0.86, label0, size=25 if len(label0) < 15 else 21, color=self.ink, bold=True)
                if desc0:
                    _text(slide, M + 0.26, ty + 0.96, lw - 0.52, bottom - ty - 1.12, desc0, size=16 if len(desc0) < 46 else 14.5, color=self.muted, spacing=1.2)
            else:
                _rect(slide, M, top, 0.08, bottom - top, self.accent)
                _text(slide, M + 0.34, top + 0.3, 1.5, 0.9, "01", size=48, color=_mix(self.primary, self.tint, 0.2), bold=True)
                _text(slide, M + 0.36, top + 1.35, lw - 0.7, 1.1, label0, size=27 if len(label0) < 14 else 23, color=self.ink, bold=True)
                if desc0:
                    _text(slide, M + 0.36, top + 2.55, lw - 0.72, bottom - top - 2.8, desc0, size=17, color=self.muted, spacing=1.24)
            rest = items[1:5]
            m = len(rest)
            sg = 0.18
            sh = (bottom - top - sg * (m - 1)) / max(m, 1)
            for j, item in enumerate(rest):
                y = top + j * (sh + sg)
                self._box(slide, rx, y, rw, sh, _mix(self.tint, white, 0.32))
                label, desc = _split_item(item)
                if has_imgs and j + 1 < len(use_imgs):
                    iw = 1.55
                    _add_pic_cover(slide, use_imgs[j + 1], rx + rw - iw, y, iw, sh)
                    tw = rw - iw - 0.55
                else:
                    tw = rw - 0.42
                _text(slide, rx + 0.22, y + 0.18, 0.6, 0.38, f"{j + 2:02d}", size=14, color=self.primary, bold=True)
                _text(slide, rx + 0.22, y + 0.58 if sh < 1.35 else y + 0.7, tw, sh * 0.36, label, size=16 if len(label) < 12 else 14.5, color=self.ink, bold=True)
                if desc:
                    _text(slide, rx + 0.22, y + (1.0 if sh < 1.35 else 1.22), tw, sh - (1.06 if sh < 1.35 else 1.3), desc[:40], size=13.5, color=self.muted, spacing=1.12)
            return

        if kind == 7:  # 顶部横主卡 + 底部小卡
            if n == 1:
                return self._draw_cards_ext(slide, items, use_imgs, top, bottom, 6)
            fh = min(2.95, (bottom - top) * 0.5)
            self._box(slide, M, top, W - 2 * M, fh, _mix(self.tint, white, 0.22))
            label0, desc0 = _split_item(items[0])
            if has_imgs:
                iw = 5.3
                _add_pic_cover(slide, use_imgs[0], M, top, iw, fh)
                _text(slide, M + iw + 0.32, top + 0.3, W - 2 * M - iw - 0.62, 0.8, label0, size=24 if len(label0) < 15 else 20, color=self.ink, bold=True)
                if desc0:
                    _text(slide, M + iw + 0.32, top + 1.18, W - 2 * M - iw - 0.64, fh - 1.32, desc0, size=15.5, color=self.muted, spacing=1.18)
            else:
                _text(slide, M + 0.28, top + 0.2, 1.4, 0.6, "01", size=34, color=_mix(self.primary, self.tint, 0.2), bold=True)
                _text(slide, M + 0.3, top + 0.86, 4.6, 0.85, label0, size=24, color=self.ink, bold=True)
                if desc0:
                    _text(slide, M + 5.4, top + 0.3, W - 2 * M - 5.6, fh - 0.5, desc0, size=15.5, color=self.muted, spacing=1.2)
            rest = items[1:5]
            m = len(rest)
            sg = 0.18
            top2 = top + fh + 0.2
            cw = (W - 2 * M - sg * (m - 1)) / max(m, 1)
            for j, item in enumerate(rest):
                x = M + j * (cw + sg)
                self._box(slide, x, top2, cw, bottom - top2, _mix(self.tint, white, 0.3))
                label, desc = _split_item(item)
                _text(slide, x + 0.2, top2 + 0.14, 0.8, 0.42, f"{j + 2:02d}", size=17, color=self.accent if j == 0 else self.primary, bold=True)
                _text(slide, x + 0.2, top2 + 0.6, cw - 0.4, 0.76, label, size=17 if len(label) < 12 else 15.5, color=self.ink, bold=True)
                if desc:
                    _text(slide, x + 0.2, top2 + 1.4, cw - 0.4, bottom - top2 - 1.55, desc[:50], size=14, color=self.muted, spacing=1.16)
            return

        if kind == 8:  # 横条左右交替
            gap = 0.14 * self.gap_scale
            row_h = min(1.45, (bottom - top - gap * (n - 1)) / max(n, 1))
            for i, item in enumerate(items):
                y = top + i * (row_h + gap)
                self._box(slide, M, y, W - 2 * M, row_h, _mix(self.tint, white, 0.28))
                label, desc = _split_item(item)
                img_left = i % 2 == 0
                iw = 2.65 if has_imgs else 1.55
                if has_imgs:
                    _add_pic_cover(slide, use_imgs[i], M if img_left else W - M - iw, y, iw, row_h)
                else:
                    bx = M if img_left else W - M - iw
                    _rect(slide, bx, y, iw, row_h, _mix(self.primary, self.dark, 0.2))
                    _text(slide, bx, y + row_h / 2 - 0.35, iw, 0.7, f"{i + 1:02d}", size=26, color=white, bold=True, align=PP_ALIGN.CENTER)
                tx = M + iw + 0.3 if img_left else M + 0.3
                tw = W - 2 * M - iw - 0.6
                _text(slide, tx, y + 0.18, tw, 0.62, label, size=20 if len(label) < 15 else 17, color=self.ink, bold=True)
                if desc:
                    _text(slide, tx, y + 0.84, tw, row_h - 0.98, desc, size=14.5 if len(desc) < 46 else 13.5, color=self.muted, spacing=1.18)
            return

        if kind == 9:  # 棋盘格徽章
            cols = 2 if n <= 4 else 3
            rows = (n + cols - 1) // cols
            cw = (W - 2 * M - gap0 * (cols - 1)) / cols
            ch = (bottom - top - gap0 * (rows - 1)) / max(rows, 1)
            for i, item in enumerate(items):
                r, c = divmod(i, cols)
                x, y = M + c * (cw + gap0), top + r * (ch + gap0)
                fill = _mix(self.primary if (r + c) % 2 == 0 else self.accent, white, 0.82)
                self._box(slide, x, y, cw, ch, fill)
                label, desc = _split_item(item)
                dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x + 0.26), Inches(y + 0.24), Inches(0.78), Inches(0.78))
                dot.fill.solid()
                dot.fill.fore_color.rgb = _rgb(self.accent if i == 0 else self.primary)
                dot.line.fill.background()
                _text(slide, x + 0.26, y + 0.4, 0.78, 0.44, f"{i + 1:02d}", size=16, color=white, bold=True, align=PP_ALIGN.CENTER)
                _text(slide, x + 1.22, y + 0.26, cw - 1.42, 0.78 if ch > 1.8 else 0.62, label, size=20 if len(label) < 12 else 17, color=self.ink, bold=True, spacing=1.06)
                if desc:
                    _text(slide, x + 0.28, y + 1.2, cw - 0.56, ch - 1.34, desc, size=15 if ch > 1.9 else 14, color=self.muted, spacing=1.2)
            return

        if kind == 10:  # 左大图 + 右列表
            lw = 5.05
            if has_imgs:
                _add_pic_cover(slide, use_imgs[0], M, top, lw, bottom - top)
                _rect(slide, M, top, lw, 0.08, self.accent)
            else:
                _rect(slide, M, top, lw, bottom - top, _mix(self.dark, self.primary, 0.28), rounded=True, radius=self.r(0.08))
                _text(slide, M + 0.3, top + 0.3, lw - 0.6, 1.6, "01", size=88, color=_mix(self.accent, white, 0.3), bold=True)
            rx = M + lw + 0.38
            rw = W - M - rx
            row_h = min(1.22, (bottom - top) / max(n, 1))
            for i, item in enumerate(items):
                y = top + i * row_h
                label, desc = _split_item(item)
                _text(slide, rx, y + 0.08, 0.62, 0.48, f"{i + 1:02d}", size=19, color=self.accent if i == 0 else self.primary, bold=True)
                _text(slide, rx + 0.72, y + 0.04, rw - 0.72, 0.5, label, size=18.5 if len(label) < 15 else 16, color=self.ink, bold=True)
                if desc:
                    _text(slide, rx + 0.72, y + 0.56, rw - 0.72, row_h - 0.64, desc, size=14.5 if len(desc) < 42 else 13.5, color=self.muted, spacing=1.16)
                if i < n - 1:
                    _rect(slide, rx, y + row_h - 0.04, rw, 0.015, self.line)
            return

        if kind == 11:  # 四竖栏
            cols = min(n, 5)
            gap = 0.18 * self.gap_scale
            cw = (W - 2 * M - gap * (cols - 1)) / cols
            for i, item in enumerate(items[:cols]):
                x = M + i * (cw + gap)
                self._box(slide, x, top, cw, bottom - top, _mix(self.tint, white, 0.24))
                label, desc = _split_item(item)
                if has_imgs:
                    ih = min(2.65, (bottom - top) * 0.45)
                    _add_pic_cover(slide, use_imgs[i], x, top, cw, ih)
                    _rect(slide, x, top + ih, cw, 0.06, self.accent if i == 0 else self.primary)
                    ty = top + ih + 0.24
                else:
                    _rect(slide, x, top, cw, 1.28, _mix(self.primary if i % 2 == 0 else self.dark, self.tint, 0.15))
                    _text(slide, x, top + 0.22, cw, 0.8, f"{i + 1:02d}", size=38, color=white, bold=True, align=PP_ALIGN.CENTER)
                    ty = top + 1.52
                _text(slide, x + 0.18, ty, cw - 0.36, 1.0, label, size=20 if len(label) < 11 else 17, color=self.ink, bold=True, spacing=1.08)
                if desc:
                    _text(slide, x + 0.18, ty + 1.06, cw - 0.36, bottom - ty - 1.22, desc[:60], size=15 if len(desc) < 40 else 14, color=self.muted, spacing=1.22)
            return

        if kind == 12:  # 错位马赛克
            cols = 2 if n <= 4 else 3
            rows = (n + cols - 1) // cols
            gap = 0.2
            cw = (W - 2 * M - gap * (cols - 1)) / cols
            base_h = (bottom - top - gap * (rows - 1)) / max(rows, 1)
            ch = max(1.4, base_h - 0.24)
            for i, item in enumerate(items):
                r, c = divmod(i, cols)
                x = M + c * (cw + gap)
                y = top + r * (base_h + gap) + (0.24 if c % 2 else 0)
                y = min(y, bottom - ch)
                self._box(slide, x, y, cw, ch, _mix(self.tint, white, 0.26))
                label, desc = _split_item(item)
                if has_imgs:
                    ih = ch * 0.5
                    _add_pic_cover(slide, use_imgs[i], x, y, cw, ih)
                    _rect(slide, x, y, cw, 0.065, self.accent if i == 0 else self.primary)
                    _text(slide, x + 0.22, y + ih + 0.18, cw - 0.44, 0.6, label, size=19 if len(label) < 14 else 16.5, color=self.ink, bold=True)
                    if desc:
                        _text(slide, x + 0.22, y + ih + 0.84, cw - 0.44, ch - ih - 0.98, desc, size=14, color=self.muted, spacing=1.14)
                else:
                    _text(slide, x + 0.22, y + 0.2, 1.0, 0.6, f"{i + 1:02d}", size=30, color=_mix(self.primary, self.tint, 0.25), bold=True)
                    _text(slide, x + 0.22, y + 0.94, cw - 0.44, 0.76, label, size=21 if len(label) < 12 else 18, color=self.ink, bold=True)
                    if desc:
                        _text(slide, x + 0.22, y + 1.74, cw - 0.44, ch - 1.9, desc[:56], size=15, color=self.muted, spacing=1.2)
            return

        if kind == 13:  # 暗底海报卡
            cols = 2 if n <= 4 else 3
            rows = (n + cols - 1) // cols
            cw = (W - 2 * M - gap0 * (cols - 1)) / cols
            ch = (bottom - top - gap0 * (rows - 1)) / max(rows, 1)
            for i, item in enumerate(items):
                r, c = divmod(i, cols)
                x, y = M + c * (cw + gap0), top + r * (ch + gap0)
                _rect(slide, x, y, cw, ch, _mix(self.dark, self.primary, 0.22), rounded=True, radius=self.r(0.07), line=_mix(self.dark, white, 0.2))
                label, desc = _split_item(item)
                if has_imgs:
                    ih = ch * 0.47
                    _add_pic_cover(slide, _darken_image(use_imgs[i], self.tmp / f"poster_{i}_{hashlib.sha1(str(use_imgs[i]).encode()).hexdigest()[:6]}.jpg", side="bottom", strength=150), x, y, cw, ih)
                    _rect(slide, x, y, cw, 0.07, self.accent)
                    ty = y + ih + 0.18
                    _text(slide, x + 0.22, ty, cw - 0.44, 0.58, label, size=19 if len(label) < 14 else 16.5, color=white, bold=True)
                    if desc:
                        _text(slide, x + 0.22, ty + 0.66, cw - 0.44, ch - ih - 0.86, desc[:56], size=14, color=soft, spacing=1.16)
                else:
                    _text(slide, x + 0.22, y + 0.14, 1.2, 0.8, f"{i + 1:02d}", size=36, color=_mix(self.accent, white, 0.35), bold=True)
                    _rect(slide, x + 0.22, y + 1.02, 0.7, 0.065, self.accent if i == 0 else self.primary)
                    _text(slide, x + 0.22, y + 1.24, cw - 0.44, 0.85, label, size=21 if len(label) < 13 else 18, color=white, bold=True)
                    if desc:
                        _text(slide, x + 0.22, y + 2.14, cw - 0.44, ch - 2.3, desc[:56], size=14.5, color=soft, spacing=1.18)
            return

        # kind == 14 票根横条
        gap = 0.15
        row_h = min(1.06, (bottom - top - gap * (n - 1)) / max(n, 1))
        for i, item in enumerate(items):
            y = top + i * (row_h + gap)
            _rect(slide, M, y, W - 2 * M, row_h, _mix(white, self.tint, 0.5), rounded=True, radius=self.r(0.05), line=self.line)
            _rect(slide, M, y, 1.05, row_h, self.accent if i == 0 else self.primary, rounded=True, radius=self.r(0.05))
            _text(slide, M, y + row_h / 2 - 0.3, 1.05, 0.6, f"{i + 1:02d}", size=23, color=white, bold=True, align=PP_ALIGN.CENTER)
            _rect(slide, M + 1.22, y + 0.12, 0.016, row_h - 0.24, self.line)
            for ny in (y - 0.055, y + row_h - 0.055):
                notch = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(M + 1.15), Inches(ny), Inches(0.16), Inches(0.16))
                notch.fill.solid()
                notch.fill.fore_color.rgb = _rgb(self.bg)
                notch.line.fill.background()
            label, desc = _split_item(item)
            _text(slide, M + 1.45, y + 0.12, W - 2 * M - 1.7, min(0.56, row_h * 0.46), label, size=19 if len(label) < 16 else 16.5, color=self.ink, bold=True)
            if desc:
                _text(slide, M + 1.45, y + (0.52 if row_h < 0.9 else 0.62), W - 2 * M - 1.7, row_h - 0.62, desc, size=14 if len(desc) < 50 else 13, color=self.muted, spacing=1.1)

    # ---- kpi -----------------------------------------------------------
    def draw_kpi(self, page, idx):
        slide = self.new_slide(self.bg)
        items = [str(x) for x in (page.get("kpis") or page.get("bullets") or []) if str(x).strip()][:4]
        if not items:
            return self.draw_bullets(page, idx)
        imgs = self.imgs(page)
        sub = _clean(page.get("subtitle"))
        self.page_header(slide, _clean(page.get("title")), sub, w=10.6)
        top = 1.72 if sub else 1.38
        bottom = 7.02
        n = len(items)
        use_imgs = imgs if len(imgs) >= n else []
        if n >= 3 and use_imgs:
            # 左大图 + 右侧数字条（仅当每一条都有图时）
            _add_pic_cover(slide, use_imgs[0], M, top, 4.35, bottom - top)
            _rect(slide, M, top, 4.35, 0.09, self.accent)
            x0 = M + 4.62
            w = W - M - x0
            gap = 0.18
            rh = (bottom - top - gap * (n - 1)) / n
            for i, item in enumerate(items):
                y = top + i * (rh + gap)
                _rect(slide, x0, y, w, rh, _mix(self.tint, (255, 255, 255), 0.25), rounded=True, radius=0.06)
                if i + 1 < len(use_imgs):
                    _add_pic_cover(slide, use_imgs[i + 1], x0, y, 1.55, rh)
                else:
                    _rect(slide, x0, y, 1.55, rh, _mix(self.primary, self.dark, 0.22 + i * 0.06))
                    _text(slide, x0 + 0.16, y + rh / 2 - 0.28, 1.2, 0.5, f"{i + 1:02d}", size=22, color=(255, 255, 255), bold=True, align=PP_ALIGN.CENTER)
                num, desc = _split_kpi(item)
                _text(slide, x0 + 1.78, y + 0.18, 1.55, 0.62, num, size=27 if len(num) <= 6 else 22, color=self.primary, bold=True)
                label, subdesc = _split_item(desc)
                _text(slide, x0 + 3.4, y + 0.16, w - 3.58, 0.52, label or desc, size=16, color=self.ink, bold=True)
                if subdesc:
                    _text(slide, x0 + 3.4, y + 0.7, w - 3.58, rh - 0.82, subdesc, size=13.5, color=self.muted, spacing=1.18)
        else:
            # 纯排版数字卡：上半屏大数字 + 下半屏大说明，拒绝 2.2 英寸纯色空块
            cols = min(n, 4)
            gap = 0.22
            cw = (W - 2 * M - gap * (cols - 1)) / cols
            for i, item in enumerate(items):
                x = M + i * (cw + gap)
                _rect(slide, x, top, cw, bottom - top, _mix(self.tint, (255, 255, 255), 0.22), rounded=True, radius=0.05)
                _rect(slide, x, top, cw, 0.09, self.accent if i == 0 else self.primary)
                num, desc = _split_kpi(item)
                label, subdesc = _split_item(desc)
                _text(slide, x + 0.26, top + 0.38, cw - 0.52, 1.0, num, size=44 if len(num) <= 5 else (34 if len(num) <= 8 else 28), color=self.primary, bold=True)
                _rect(slide, x + 0.26, top + 1.48, 0.82, 0.06, self.accent)
                _text(slide, x + 0.26, top + 1.74, cw - 0.52, 0.86, label or desc, size=18 if len(label or desc) < 18 else 16, color=self.ink, bold=True, spacing=1.16)
                if subdesc:
                    _text(slide, x + 0.26, top + 2.68, cw - 0.52, bottom - top - 2.92, subdesc, size=14.5, color=self.muted, spacing=1.24)

    # ---- bullets / two_col --------------------------------------------
    def draw_bullets(self, page, idx):
        slide = self.new_slide(self.bg)
        imgs = self.imgs(page)
        rows = [_clean(x) for x in (page.get("bullets") or []) if _clean(x)] or [
            _clean(x) for x in (page.get("paras") or []) if _clean(x)
        ]
        sub = _clean(page.get("subtitle"))
        if not rows and sub:
            rows = [sub]
        if not imgs:
            # 无图：直接用满整页宽度，4 条以上分两栏卡片，拒绝右侧整条纯色占位
            self.page_header(slide, _clean(page.get("title")), sub, w=W - 2 * M)
            if not rows:
                return
            y = 1.82 if sub else 1.46
            avail_h = H - 0.58 - y
            tw = W - 2 * M
            if len(rows) >= 4 and int(self.dna.get("cards", 0)) != 1:
                split = (len(rows) + 1) // 2
                columns = [rows[:split], rows[split:]]
                gap = 0.2
                col_w = (tw - gap) / 2
                for c, col_rows in enumerate(columns):
                    if not col_rows:
                        continue
                    x = M + c * (col_w + gap)
                    rh = (avail_h - gap * (len(col_rows) - 1)) / len(col_rows)
                    for r, row in enumerate(col_rows):
                        ry = y + r * (rh + gap)
                        _rect(slide, x, ry, col_w, rh, _mix(self.tint, (255, 255, 255), 0.24), rounded=True, radius=0.05)
                        _rect(slide, x, ry, 0.085, rh, self.accent if (c == 0 and r == 0) else self.primary)
                        label, desc = _split_item(row)
                        if desc:
                            _text(slide, x + 0.3, ry + 0.18, col_w - 0.52, 0.52, label, size=19 if len(label) < 15 else 17, color=self.ink, bold=True)
                            _text(slide, x + 0.3, ry + 0.78, col_w - 0.52, rh - 0.92, desc, size=14.5 if len(desc) < 38 else 13.5, color=self.muted, spacing=1.2)
                        else:
                            _text(slide, x + 0.3, ry + 0.16, col_w - 0.52, rh - 0.3, row, size=17, color=self.ink, spacing=1.18)
            else:
                _rect(slide, M - 0.14, y - 0.14, tw + 0.28, avail_h + 0.24, _mix(self.tint, (255, 255, 255), 0.25), rounded=True, radius=0.04)
                row_h = avail_h / max(1, len(rows))
                for i, row in enumerate(rows):
                    ry = y + i * row_h
                    _rect(slide, M + 0.12, ry + 0.1, 0.16, 0.16, self.accent if i == 0 else self.primary, rounded=True, radius=0.5)
                    label, desc = _split_item(row)
                    if desc:
                        _text(slide, M + 0.46, ry + 0.02, tw - 0.7, 0.48, label, size=22 if len(label) < 14 else 19, color=self.ink, bold=True)
                        _text(slide, M + 0.46, ry + 0.58, tw - 0.7, max(0.36, row_h - 0.68), desc, size=16 if len(desc) < 44 else 14.5, color=self.muted, spacing=1.22)
                    else:
                        _text(slide, M + 0.46, ry + 0.06, tw - 0.7, row_h - 0.18, row, size=19, color=self.ink, spacing=1.2)
            _text(slide, M, H - 0.46, 5.0, 0.26, f"{idx + 1:02d} / {len(self.pages):02d}", size=10, color=self.muted, bold=True)
            return

        flip = idx % 2 == 1
        img_w = 5.15
        ix = W - M - img_w if not flip else M
        _add_pic_cover(slide, imgs[0], ix, 0, img_w, H)
        _rect(slide, ix, 0, img_w, 0.09, self.accent)
        if len(imgs) > 1:
            inset_x = ix + (img_w - 2.15 if not flip else 0.22)
            inset_y = H - 1.72
            _rect(slide, inset_x - 0.07, inset_y - 0.07, 2.29, 1.52, (255, 255, 255))
            _add_pic_cover(slide, imgs[1], inset_x, inset_y, 2.15, 1.38)
        tx = M if not flip else W - M - 6.3
        tw = 6.3
        self.page_header(slide, _clean(page.get("title")), sub, w=tw)
        y = 1.82 if sub else 1.46
        rows = rows[:5]
        if rows:
            avail_h = H - 0.62 - y
            row_h = max(0.62, avail_h / len(rows))
            panel_h = avail_h + 0.15
            _rect(slide, tx - 0.2, y - 0.16, tw + 0.4, panel_h, _mix(self.tint, (255, 255, 255), 0.25), rounded=True, radius=0.04)
            cy = y
            for i, row in enumerate(rows):
                label, desc = _split_item(row)
                _rect(slide, tx, cy + 0.1, 0.15, 0.15, self.accent if i == 0 else self.primary, rounded=True, radius=0.5)
                if desc:
                    _text(slide, tx + 0.3, cy, tw - 0.46, 0.46, label, size=18 if len(label) < 13 else 16.5, color=self.ink, bold=True)
                    _text(slide, tx + 0.3, cy + 0.46, tw - 0.46, max(0.3, row_h - 0.5), desc, size=14 if len(desc) < 36 else 13, color=self.muted, spacing=1.18)
                else:
                    _text(slide, tx + 0.3, cy + 0.02, tw - 0.46, row_h - 0.08, row, size=17, color=self.ink, spacing=1.18)
                cy += row_h
        _text(slide, tx, H - 0.46, 5.0, 0.26, f"{idx + 1:02d} / {len(self.pages):02d}", size=10, color=self.muted, bold=True)

    # ---- timeline ------------------------------------------------------
    def draw_timeline(self, page, idx):
        slide = self.new_slide(self.bg)
        items = page.get("items") or []
        imgs = self.imgs(page)
        sub = _clean(page.get("subtitle"))
        has_imgs = bool(imgs)
        self.page_header(slide, _clean(page.get("title")), sub, w=(8.0 if has_imgs else W - 2 * M))
        top = 1.72 if sub else 1.38
        bottom = 7.04
        left_w = 7.5 if has_imgs else W - 2 * M
        _rect(slide, M - 0.18, top - 0.08, left_w + 0.36, bottom - top + 0.2, _mix(self.tint, (255, 255, 255), 0.25), rounded=True, radius=0.03)
        n = max(1, len(items))
        step = (bottom - top - 0.15) / n
        line_x = M + 0.42
        _rect(slide, line_x + 0.04, top + 0.12, 0.04, max(0.2, step * n - 0.2), _mix(self.primary, self.tint, 0.5))
        for i, item in enumerate(items):
            y = top + 0.12 + i * step
            dot_color = self.accent if i == 0 else self.primary
            dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(line_x - 0.07), Inches(y + 0.11), Inches(0.28), Inches(0.28))
            dot.fill.solid(); dot.fill.fore_color.rgb = _rgb(dot_color); dot.line.color.rgb = _rgb((255, 255, 255)); dot.line.width = Pt(1.5)
            try:
                dot.shadow.inherit = False
            except Exception:  # noqa: BLE001
                pass
            time_text = _clean(item.get("time"))
            title = _clean(item.get("title"))
            desc = _clean(item.get("desc"))
            tx = line_x + 0.46
            tw = M + left_w - tx - 0.24
            if time_text:
                _text(slide, tx, y, tw, 0.32, time_text, size=14 if has_imgs else 14.5, color=dot_color, bold=True)
                title_y = y + 0.3
            else:
                title_y = y - 0.02
            title_size = (17.5 if has_imgs else 20) if len(title) < 18 else (16 if has_imgs else 18)
            _text(slide, tx, title_y, tw, 0.44, title, size=title_size, color=self.ink, bold=True)
            if desc:
                desc_y = title_y + 0.46
                _text(slide, tx, desc_y, tw, max(0.34, step - (desc_y - y) - 0.06), desc,
                      size=(13 if has_imgs else 14.5) if len(desc) < 70 else (12.5 if has_imgs else 13.5),
                      color=self.muted, spacing=1.18)
        if has_imgs:
            ix = M + left_w + 0.3
            iw = W - M - ix
            main_h = (bottom - top) * (0.68 if len(imgs) > 1 else 1.0)
            _add_pic_cover(slide, imgs[0], ix, top - 0.08, iw, main_h)
            _rect(slide, ix, top - 0.08, iw, 0.08, self.accent)
            if len(imgs) > 1:
                _add_pic_cover(slide, imgs[1], ix, top - 0.08 + main_h + 0.18, iw, bottom - top - main_h - 0.18)

    # ---- table ---------------------------------------------------------
    def _table(self, slide, table_data, x, y, w, h):
        header = [str(c) for c in (table_data.get("header") or [])]
        rows = table_data.get("rows") or []
        if not header and rows:
            header = [""] * len(rows[0])
        ncols = max(1, len(header))
        nrows = len(rows) + 1
        if nrows <= 1:
            return 0.0
        # 列宽按内容长度分配
        weights = []
        for c in range(ncols):
            max_len = len(header[c]) if c < len(header) else 0
            for row in rows:
                if c < len(row):
                    max_len = max(max_len, len(str(row[c])))
            weights.append(max(2.0, min(18.0, max_len * 0.9)))
        total_w = sum(weights) or 1.0
        shape = slide.shapes.add_table(nrows, ncols, Inches(x), Inches(y), Inches(w), Inches(h))
        table = shape.table
        for c, weight in enumerate(weights):
            table.columns[c].width = Inches(w * weight / total_w)
        # 投影可读优先：表头 ≥14pt、正文 ≥12.5pt，小表进一步放大
        body_pt = 15.0 if nrows <= 3 else 14.0 if nrows <= 5 else 13.0 if nrows <= 7 else 12.5
        head_pt = body_pt + 1.0
        head_h = 0.66 if nrows <= 5 else 0.56
        body_h = min(1.05 if nrows <= 4 else 0.82, max(0.46, (h - head_h) / max(1, len(rows))))
        for r in range(nrows):
            row_h = head_h if r == 0 else body_h
            table.rows[r].height = Inches(row_h)
            values = header if r == 0 else [str(v) for v in rows[r - 1]]
            for c in range(ncols):
                cell = table.cell(r, c)
                cell.margin_left = Inches(0.12)
                cell.margin_right = Inches(0.08)
                cell.margin_top = Inches(0.04)
                cell.margin_bottom = Inches(0.04)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                cell.fill.solid()
                if r == 0:
                    cell.fill.fore_color.rgb = _rgb(self.dark)
                else:
                    cell.fill.fore_color.rgb = _rgb(_mix(self.tint, (255, 255, 255), 0.42 if r % 2 else 0.12))
                tf = cell.text_frame
                tf.word_wrap = True
                p = tf.paragraphs[0]
                p.alignment = PP_ALIGN.LEFT
                run = p.add_run()
                run.text = _clean(values[c]) if c < len(values) else ""
                run.font.name = FONT
                run.font.size = Pt(head_pt if r == 0 else body_pt)
                run.font.bold = r == 0 or c == 0
                run.font.color.rgb = _rgb((255, 255, 255) if r == 0 else self.ink)
        return head_h + body_h * len(rows)

    def draw_table(self, page, idx):
        slide = self.new_slide(self.bg)
        imgs = self.imgs(page)
        table_data = page.get("table") or {}
        sub = _clean(page.get("subtitle"))
        note = _clean(page.get("note"))
        self.page_header(slide, _clean(page.get("title")), sub, w=(9.0 if imgs else W - 2 * M))
        top = 1.72 if sub else 1.38
        bottom = 7.04
        left_w = 8.75 if imgs else W - 2 * M
        _rect(slide, M - 0.16, top - 0.08, left_w + 0.32, bottom - top + 0.14, _mix(self.tint, (255, 255, 255), 0.34), rounded=True, radius=0.03)
        note_h = 0.62 if note else 0.0
        avail = bottom - top - 0.08 - note_h
        used_h = self._table(slide, table_data, M, top, left_w, avail)
        if used_h and used_h < avail:
            # 行少的小表垂直居中，不把表拉成超高行距
            shape = slide.shapes[-1]
            try:
                shape.top = Inches(top + (avail - used_h) / 2)
            except Exception:  # noqa: BLE001
                pass
        if note:
            _text(
                slide,
                M + 0.04,
                bottom - note_h + 0.05,
                left_w - 0.08,
                note_h - 0.08,
                note,
                size=12.5,
                color=self.muted,
                spacing=1.16,
            )
        if imgs:
            ix = M + left_w + 0.34
            iw = W - M - ix
            if len(imgs) >= 2:
                main_h = (bottom - top) * 0.66
                _add_pic_cover(slide, imgs[0], ix, top - 0.08, iw, main_h)
                _rect(slide, ix, top - 0.08, iw, 0.08, self.accent)
                _add_pic_cover(slide, imgs[1], ix, top - 0.08 + main_h + 0.16, iw, bottom - top - main_h - 0.16)
            else:
                _add_pic_cover(slide, imgs[0], ix, top - 0.08, iw, bottom - top)
                _rect(slide, ix, top - 0.08, iw, 0.08, self.accent)

    # ---- chart ---------------------------------------------------------
    def draw_chart(self, page, idx):
        slide = self.new_slide(self.bg)
        imgs = self.imgs(page)
        table_data = page.get("table") or {}
        header = table_data.get("header") or []
        rows = table_data.get("rows") or []
        sub = _clean(page.get("subtitle"))
        self.page_header(slide, _clean(page.get("title")), sub, w=8.5)
        top = 1.72 if sub else 1.38
        bottom = 7.04
        left_w = 8.35 if imgs else W - 2 * M
        _rect(slide, M - 0.16, top - 0.08, left_w + 0.32, bottom - top + 0.14, _mix(self.tint, (255, 255, 255), 0.35), rounded=True, radius=0.03)
        try:
            cats = [str(r[0]) for r in rows]
            chart_data = CategoryChartData()
            chart_data.categories = cats
            for c in range(1, min(len(header), 3)):
                vals = []
                for r in rows:
                    try:
                        vals.append(float(str(r[c]).replace(",", "").replace("%", "")))
                    except Exception:  # noqa: BLE001
                        vals.append(0.0)
                chart_data.add_series(_clean(header[c]) or f"系列{c}", vals)
            ctype = XL_CHART_TYPE.COLUMN_CLUSTERED
            chart_name = str(page.get("chart_type") or "").lower()
            if chart_name == "line":
                ctype = XL_CHART_TYPE.LINE_MARKERS
            elif chart_name == "pie":
                ctype = XL_CHART_TYPE.PIE
            shape = slide.shapes.add_chart(ctype, Inches(M + 0.06), Inches(top + 0.08), Inches(left_w - 0.12), Inches(bottom - top - 0.28), chart_data)
            chart = shape.chart
            chart.has_legend = len(header) > 2
            if chart.has_legend:
                chart.legend.position = XL_LEGEND_POSITION.BOTTOM
                chart.legend.include_in_layout = False
                chart.legend.font.size = Pt(9)
            chart.font.name = FONT
            chart.font.size = Pt(9)
            try:
                plot = chart.plots[0]
                if plot.series:
                    plot.series[0].format.fill.solid()
                    plot.series[0].format.fill.fore_color.rgb = _rgb(self.primary)
                    if len(plot.series) > 1:
                        plot.series[1].format.fill.solid()
                        plot.series[1].format.fill.fore_color.rgb = _rgb(self.accent)
            except Exception:  # noqa: BLE001
                pass
        except Exception:  # noqa: BLE001
            self._table(slide, table_data, M, top, left_w, bottom - top)
        if imgs:
            ix = M + left_w + 0.36
            iw = W - M - ix
            _add_pic_cover(slide, imgs[0], ix, top - 0.08, iw, (bottom - top) * 0.66)
            _rect(slide, ix, top - 0.08, iw, 0.08, self.accent)
            bullets = [_clean(x) for x in (page.get("bullets") or []) if _clean(x)][:3]
            if bullets:
                by = top - 0.08 + (bottom - top) * 0.66 + 0.18
                _rect(slide, ix, by, iw, bottom - by, _mix(self.tint, (255, 255, 255), 0.25), rounded=True, radius=0.04)
                for i, b in enumerate(bullets):
                    _text(slide, ix + 0.16, by + 0.14 + i * 0.44, iw - 0.3, 0.4, "· " + b[:26], size=10.5, color=self.ink)

    # ---- matrix --------------------------------------------------------
    def draw_matrix(self, page, idx):
        slide = self.new_slide(self.bg)
        cells = page.get("cells") or page.get("bullets") or []
        imgs = self.imgs(page)
        sub = _clean(page.get("subtitle"))
        self.page_header(slide, _clean(page.get("title")), sub, w=10.6)
        top = 1.72 if sub else 1.38
        bottom = 7.02
        gap = 0.22
        cw = (W - 2 * M - gap) / 2
        ch = (bottom - top - gap) / 2
        for i, cell in enumerate(cells[:4]):
            r, c = divmod(i, 2)
            x = M + c * (cw + gap)
            y = top + r * (ch + gap)
            _rect(slide, x, y, cw, ch, _mix(self.tint, (255, 255, 255), 0.24), rounded=True, radius=0.05)
            if i < len(imgs):
                _add_pic_cover(slide, imgs[i % len(imgs)], x, y, 2.3, ch)
            _rect(slide, x, y, 0.08, ch, self.accent if i == 0 else self.primary)
            if isinstance(cell, dict):
                label = _clean(cell.get("title"))
                desc = _clean(cell.get("desc") or "；".join(str(x) for x in cell.get("items") or []))
            else:
                label, desc = _split_item(str(cell))
            tx = x + (2.52 if i < len(imgs) else 0.3)
            tw = cw - (tx - x) - 0.24
            _text(slide, tx, y + 0.22, tw, 0.56, label, size=21 if len(label) < 12 else 18.5, color=self.ink, bold=True)
            if desc:
                _text(slide, tx, y + 0.88, tw, ch - 1.04, desc, size=15.5 if len(desc) < 52 else 14, color=self.muted, spacing=1.22)

    # ---- quote / closing ----------------------------------------------
    def draw_quote(self, page, idx):
        slide = self.new_slide(self.dark)
        imgs = self.imgs(page)
        if imgs:
            bg_path = _darken_image(imgs[0], self.tmp / f"quote_{idx}.jpg", side="all", strength=210)
            _add_pic_cover(slide, bg_path, 0, 0, W, H)
        else:
            _rect(slide, 0, 0, W, H, self.dark)
        quote = _clean(page.get("quote") or page.get("title"))
        author = _clean(page.get("author") or page.get("subtitle"))
        support = [_clean(x) for x in (page.get("bullets") or []) if _clean(x)][:3]
        q_size = 36 if len(quote) < 34 else 30 if len(quote) < 64 else 25
        if support:
            _text(slide, 0.92, 1.06, 0.9, 0.9, "“", size=64, color=self.accent, bold=True)
            _text(slide, 1.65, 1.22, 10.9, 2.0, quote, size=q_size, color=(255, 255, 255), bold=True, spacing=1.22)
            if author:
                _text(slide, 1.7, 3.3, 9.5, 0.4, "— " + author, size=14.5, color=(220, 228, 238))
            cols = min(3, len(support))
            gap = 0.24
            cw = (W - 2 * 1.0 - gap * (cols - 1)) / cols
            top = 4.18
            for i, item in enumerate(support):
                x = 1.0 + i * (cw + gap)
                _rect(slide, x, top, cw, 2.35, _mix(self.dark, (255, 255, 255), 0.11), rounded=True, radius=0.05)
                _rect(slide, x, top, cw, 0.07, self.accent if i == 0 else _mix(self.accent, (255, 255, 255), 0.35))
                label, desc = _split_item(item)
                _text(slide, x + 0.24, top + 0.24, cw - 0.48, 0.5, label, size=18 if len(label) < 10 else 16.5, color=(255, 255, 255), bold=True)
                if desc:
                    _text(slide, x + 0.24, top + 0.82, cw - 0.48, 1.4, desc, size=14 if len(desc) < 55 else 13, color=(224, 232, 240), spacing=1.22)
        else:
            _text(slide, 1.1, 2.25, 0.9, 1.0, "“", size=64, color=self.accent, bold=True)
            _text(slide, 1.85, 2.35, 10.0, 2.2, quote, size=max(28, q_size), color=(255, 255, 255), bold=True, spacing=1.22)
            if author:
                _text(slide, 1.9, 5.25, 8.0, 0.44, "— " + author, size=14.5, color=(220, 228, 238))

    def draw_statement(self, page, idx):
        """大字号观点/结论页：观点 + 支撑要点（或大图），拒绝只放一句话的大片空白。"""
        slide = self.new_slide(self.bg)
        imgs = self.imgs(page)
        statement = _clean(page.get("statement") or page.get("title"))
        eyebrow = _clean(page.get("title")) if _clean(page.get("title")) != statement else ""
        sub = _clean(page.get("subtitle"))
        support = [_clean(x) for x in (page.get("bullets") or []) if _clean(x)][:4]
        has_img = bool(imgs)
        if has_img:
            img_w = 5.55
            ix = W - img_w
            _add_pic_cover(slide, imgs[0], ix, 0, img_w, H)
            _rect(slide, ix, 0, img_w, 0.11, self.accent)
            _rect(slide, ix - 0.03, 0, 0.06, H, self.accent)
            tw = W - img_w - 2 * M - 0.32
            top = 1.05
            _rect(slide, M, top, 0.9, 0.11, self.accent)
            if eyebrow:
                _text(slide, M, top + 0.3, tw, 0.46, eyebrow, size=15.5, color=self.primary, bold=True, spacing=1.08)
                text_top = top + 0.86
            else:
                text_top = top + 0.4
            size = 34 if len(statement) <= 24 else 29 if len(statement) <= 42 else 25
            _text(slide, M, text_top, tw, 2.3, statement, size=size, color=self.ink, bold=True, spacing=1.16)
            if support:
                sy = min(4.3, text_top + 2.45)
                for j, item in enumerate(support[:3]):
                    label, desc = _split_item(item)
                    _rect(slide, M + 0.02, sy + 0.1, 0.12, 0.12, self.accent if j == 0 else self.primary, rounded=True, radius=0.5)
                    body = (f"{label}：" if label else "") + (desc or "")
                    _text(slide, M + 0.3, sy, tw - 0.3, 0.66, body, size=14.5 if len(body) < 46 else 13.5, color=self.muted, spacing=1.18)
                    sy += 0.7
            elif sub:
                _text(slide, M, 4.55, tw - 0.1, 1.3, sub, size=17.5, color=self.muted, spacing=1.22)
            _text(slide, W - M - 1.2, H - 0.56, 1.2, 0.3, f"{idx + 1:02d}", size=10.5, color=self.muted, bold=True)
            return

        # 无图：上方大观点，下方支撑要点卡；没有要点时把观点与副题整体居中放大
        if support:
            _rect(slide, M, 0.82, 0.95, 0.11, self.accent)
            if eyebrow:
                _text(slide, M, 1.08, W - 2 * M, 0.5, eyebrow, size=16.5, color=self.primary, bold=True, spacing=1.08)
                text_top = 1.64
            else:
                text_top = 1.08
            size = 38 if len(statement) <= 22 else 33 if len(statement) <= 36 else 28
            _text(slide, M, text_top, W - 2 * M, 1.95, statement, size=size, color=self.ink, bold=True, spacing=1.14)
            rule_y = max(text_top + 1.32, 3.7)
            _rect(slide, M, rule_y, 1.5, 0.06, self.accent)
            top = rule_y + 0.3
            n = len(support)
            cols = 2 if n in (2, 4) else n
            rows = (n + cols - 1) // cols
            gap = 0.22
            cw = (W - 2 * M - gap * (cols - 1)) / cols
            ch = (H - 0.58 - top - gap * (rows - 1)) / rows
            for i, item in enumerate(support):
                r, c = divmod(i, cols)
                x = M + c * (cw + gap)
                y = top + r * (ch + gap)
                _rect(slide, x, y, cw, ch, _mix(self.tint, (255, 255, 255), 0.22), rounded=True, radius=0.05)
                _rect(slide, x, y, cw, 0.07, self.accent if i == 0 else self.primary)
                label, desc = _split_item(item)
                _text(slide, x + 0.24, y + 0.2, cw - 0.48, 0.46, label or desc[:18], size=18 if len(label or desc) < 12 else 16.5, color=self.ink, bold=True)
                if desc:
                    _text(slide, x + 0.24, y + 0.72, cw - 0.48, ch - 0.86, desc, size=14.5 if len(desc) < 46 else 13.5, color=self.muted, spacing=1.2)
            _text(slide, W - M - 1.2, H - 0.52, 1.2, 0.3, f"{idx + 1:02d}", size=10.5, color=self.muted, bold=True)
            return

        top = 1.55
        _rect(slide, M, top, 0.95, 0.12, self.accent)
        if eyebrow:
            _text(slide, M, top + 0.36, W - 2 * M, 0.52, eyebrow, size=16.5, color=self.primary, bold=True, spacing=1.08)
            text_top = top + 1.0
        else:
            text_top = top + 0.46
        size = 42 if len(statement) <= 18 else 35 if len(statement) <= 30 else 29
        _text(slide, M, text_top, W - 2 * M, 2.6, statement, size=size, color=self.ink, bold=True, spacing=1.18)
        bar_y = min(6.15, text_top + 2.15 + (0.35 if len(statement) > 30 else 0))
        _rect(slide, M, bar_y, 1.5, 0.07, self.accent)
        if sub:
            _text(slide, M, bar_y + 0.3, W - 2 * M - 0.6, 1.2, sub, size=18, color=self.muted, spacing=1.24)
        _rect(slide, M, H - 0.62, W - 2 * M, 0.02, _mix(self.line, self.bg, 0.2))
        _text(slide, W - M - 1.2, H - 0.56, 1.2, 0.3, f"{idx + 1:02d}", size=10.5, color=self.muted, bold=True)

    def draw_closing(self, page, idx):
        title = _clean(page.get("title")) or self.title
        sub = _clean(page.get("subtitle"))
        kind = self.variant_for("closing", int(self.dna.get("closing", self._seed % 5)))
        imgs = self.imgs(page)
        light_text = (255, 255, 255)
        soft = _mix(light_text, self.tint, 0.22)
        t_size = 40 if len(title) < 20 else 32

        if kind == 1:  # 左右分栏：文左图右
            slide = self.new_slide(self.dark)
            _rect(slide, 0, 0, 6.4, H, self.dark)
            if imgs:
                _add_pic_cover(slide, _darken_image(imgs[0], self.tmp / "closing1.jpg", side="left", strength=70), 6.4, 0, W - 6.4, H)
            else:
                _rect(slide, 6.4, 0, W - 6.4, H, _mix(self.dark, self.primary, 0.38))
            _rect(slide, 6.4, 0, 0.09, H, self.accent)
            _rect(slide, M, 2.3, 0.64, 0.09, self.accent)
            _text(slide, M, 2.56, 5.4, 1.6, title, size=t_size, color=light_text, bold=True, spacing=1.08)
            if sub:
                _text(slide, M, 4.24, 5.2, 0.9, sub, size=14, color=soft, spacing=1.16)
            _text(slide, M, H - 0.62, 5.0, 0.28, f"{len(self.pages):02d} 页", size=9, color=soft)
            return

        if kind == 2:  # 文带：上图下带
            slide = self.new_slide(self.dark)
            if imgs:
                _add_pic_cover(slide, imgs[0], 0, 0, W, 4.2)
            else:
                _rect(slide, 0, 0, W, 4.2, _mix(self.dark, self.primary, 0.35))
            _rect(slide, 0, 4.2, W, H - 4.2, _mix(self.dark, self.primary, 0.2))
            _rect(slide, 0, 4.2, W, 0.09, self.accent)
            _text(slide, M, 4.58, 9.8, 1.2, title, size=t_size - 4, color=light_text, bold=True, spacing=1.06)
            if sub:
                _text(slide, 9.9, 4.72, 2.8, 1.2, sub, size=12, color=soft, spacing=1.16)
            return

        if kind == 3:  # 金句式：全幅图 + 居中大字
            slide = self.new_slide(self.dark)
            if imgs:
                _add_pic_cover(slide, _darken_image(imgs[0], self.tmp / "closing3.jpg", side="all", strength=190), 0, 0, W, H)
            else:
                _rect(slide, 0, 0, W, H, _mix(self.dark, self.primary, 0.35))
            _rect(slide, W / 2 - 0.35, 1.7, 0.7, 0.09, self.accent)
            _text(slide, 1.2, 2.1, W - 2.4, 2.0, title, size=t_size + 2, color=light_text, bold=True, align=PP_ALIGN.CENTER, spacing=1.12)
            if sub:
                _text(slide, 1.8, 4.5, W - 3.6, 0.8, sub, size=14.5, color=soft, align=PP_ALIGN.CENTER, spacing=1.18)
            return

        if kind == 4:  # 竖幅缎带
            slide = self.new_slide(self.bg)
            _rect(slide, 0, 0, 0.2, H, self.primary)
            _rect(slide, 0.2, 0, 1.55, H, _mix(self.tint, self.primary, 0.14))
            if imgs:
                _add_pic_cover(slide, imgs[0], 8.2, 0.8, 4.5, 5.9)
                _rect(slide, 8.2, 0.8, 4.5, 0.09, self.accent)
            _rect(slide, 2.3, 2.42, 0.64, 0.09, self.accent)
            _text(slide, 2.3, 2.68, 5.6, 1.6, title, size=t_size - 4, color=self.ink, bold=True, spacing=1.08)
            if sub:
                _text(slide, 2.32, 4.34, 5.3, 0.9, sub, size=14, color=self.muted, spacing=1.16)
            _text(slide, 2.32, H - 0.62, 5.0, 0.28, f"{len(self.pages):02d} 页", size=9, color=self.muted)
            return

        if kind >= 5:
            return self._draw_closing_ext(kind % 15, title, sub, imgs, idx, t_size)

        # kind == 0 经典居中左对齐
        slide = self.new_slide(self.dark)
        if imgs:
            bg_path = _darken_image(imgs[0], self.tmp / "closing.jpg", side="left", strength=232)
            _add_pic_cover(slide, bg_path, 0, 0, W, H)
        else:
            _rect(slide, 0, 0, W, H, self.dark)
            _rect(slide, 8.4, 0, W - 8.4, H, _mix(self.dark, self.primary, 0.35))
        _rect(slide, M, 2.3, 0.64, 0.09, self.accent)
        _text(slide, M, 2.56, 10.5, 1.4, title, size=t_size, color=light_text, bold=True)
        if sub:
            _text(slide, M, 4.08, 8.6, 0.8, sub, size=14, color=soft, spacing=1.15)
        _rect(slide, 0, H - 0.16, W, 0.16, self.accent)

    def _draw_closing_ext(self, kind: int, title: str, sub: str, imgs: list[Path], idx: int, t_size: int) -> None:
        """结尾基因 5–14：左图右文/下图上带/浅卡/左条/撞色/细框/巨字/底图带/三栏/票根。"""
        white = (255, 255, 255)
        soft = _mix(white, self.tint, 0.22)
        img0 = imgs[0] if imgs else None

        if kind == 5:  # 左图右文
            slide = self.new_slide(self.dark)
            if img0:
                _add_pic_cover(slide, _darken_image(img0, self.tmp / "close5.jpg", side="right", strength=80), 0, 0, 6.0, H)
            else:
                _rect(slide, 0, 0, 6.0, H, _mix(self.dark, self.primary, 0.35))
            _rect(slide, 6.0, 0, 0.1, H, self.accent)
            _text(slide, 6.55, 1.35, 5.9, 0.36, "END / 结语", size=11.5, color=_mix(self.accent, white, 0.42), bold=True)
            _text(slide, 6.55, 1.86, 6.0, 1.8, title, size=t_size, color=white, bold=True, spacing=1.08)
            if sub:
                _text(slide, 6.57, 3.86, 5.8, 1.2, sub, size=15, color=soft, spacing=1.22)
            _text(slide, 6.57, H - 0.62, 4.0, 0.28, f"{len(self.pages):02d} 页 · 完", size=10, color=soft)
            return

        if kind == 6:  # 下图上带
            slide = self.new_slide(self.bg)
            _text(slide, M, 0.72, W - 2 * M, 0.36, "END / THANKS", size=11.5, color=self.primary, bold=True, align=self.title_align)
            _text(slide, M, 1.22, W - 2 * M, 1.35, title, size=t_size, color=self.ink, bold=True, align=self.title_align)
            if sub:
                _text(slide, M, 2.62, W - 2 * M, 0.55, sub, size=14.5, color=self.muted, align=self.title_align)
            if img0:
                _add_pic_cover(slide, img0, 0, 3.35, W, H - 3.35)
            else:
                _rect(slide, 0, 3.35, W, H - 3.35, _mix(self.primary, self.tint, 0.7))
            _rect(slide, 0, 3.35, W, 0.09, self.accent)
            return

        if kind == 7:  # 浅色居中卡片
            slide = self.new_slide(self.bg)
            card_x, card_y, card_w, card_h = 1.25, 1.28, W - 2.5, 4.95
            _rect(slide, card_x, card_y, card_w, card_h, _mix(self.tint, white, 0.55), rounded=True, radius=self.r(0.09), line=self.line)
            _rect(slide, card_x, card_y, card_w, 0.1, self.accent)
            _text(slide, card_x + 0.6, card_y + 0.62, card_w - 1.2, 0.36, "END", size=11.5, color=self.primary, bold=True, align=PP_ALIGN.CENTER)
            _text(slide, card_x + 0.6, card_y + 1.12, card_w - 1.2, 1.55, title, size=t_size, color=self.ink, bold=True, align=PP_ALIGN.CENTER, spacing=1.1)
            _rect(slide, W / 2 - 0.55, card_y + 2.95, 1.1, 0.07, self.accent)
            if sub:
                _text(slide, card_x + 1.1, card_y + 3.26, card_w - 2.2, 1.1, sub, size=15, color=self.muted, align=PP_ALIGN.CENTER, spacing=1.22)
            _text(slide, M, H - 0.55, 2.4, 0.3, f"{len(self.pages):02d} 页", size=10, color=self.muted)
            return

        if kind == 8:  # 左图条右文
            slide = self.new_slide(self.bg)
            strip_w = 3.15
            if img0:
                _add_pic_cover(slide, img0, 0, 0, strip_w, H)
            else:
                _rect(slide, 0, 0, strip_w, H, _mix(self.primary, self.dark, 0.2))
            _rect(slide, strip_w, 0, 0.09, H, self.accent)
            _text(slide, strip_w + 0.75, 1.35, 4.0, 0.36, "CONCLUSION", size=11.5, color=self.primary, bold=True)
            _text(slide, strip_w + 0.75, 1.86, 8.7, 2.1, title, size=t_size + 4, color=self.ink, bold=True, spacing=1.08)
            if sub:
                _text(slide, strip_w + 0.78, 4.18, 8.2, 1.1, sub, size=16, color=self.muted, spacing=1.24)
            _rect(slide, strip_w + 0.78, 5.52, 1.3, 0.07, self.accent)
            _text(slide, strip_w + 0.78, H - 0.6, 4.0, 0.28, f"{len(self.pages):02d} 页 · 完", size=10, color=self.muted)
            return

        if kind == 9:  # 对撞色块
            slide = self.new_slide(self.dark)
            _rect(slide, 0, 0, 9.1, H, _mix(self.primary, self.dark, 0.12))
            _rect(slide, 9.1, 0, W - 9.1, H, self.accent)
            if img0:
                _add_pic_cover(slide, _darken_image(img0, self.tmp / "close9.jpg", side="left", strength=200), 0, 0, 9.1, H)
            _text(slide, M, 1.28, 4.0, 0.36, "FIN / 结语", size=11.5, color=_mix(white, self.tint, 0.2), bold=True)
            _text(slide, M, 1.82, 7.7, 2.1, title, size=t_size + 2, color=white, bold=True, spacing=1.08)
            _rect(slide, M, 4.22, 0.85, 0.09, white)
            if sub:
                _text(slide, M, 4.55, 7.4, 1.1, sub, size=15.5, color=soft, spacing=1.22)
            _text(slide, 9.45, 2.2, 1.65, 0.9, f"{len(self.pages):02d}", size=44, color=white, bold=True, align=PP_ALIGN.CENTER)
            _text(slide, 9.45, 3.2, 1.65, 0.4, "PAGES", size=11, color=_mix(white, self.tint, 0.2), bold=True, align=PP_ALIGN.CENTER)
            return

        if kind == 10:  # 细框居中
            slide = self.new_slide(self.bg)
            _rect(slide, M, 0.62, W - 2 * M, H - 1.24, _mix(self.bg, self.tint, 0.35), line=self.ink, rounded=False)
            _rect(slide, M + 0.14, 0.76, W - 2 * M - 0.28, H - 1.52, self.bg, line=self.line, rounded=False)
            _text(slide, M + 0.6, 1.45, W - 2 * M - 1.2, 0.38, "END / 收束", size=11.5, color=self.primary, bold=True, align=PP_ALIGN.CENTER)
            _text(slide, 1.65, 2.1, W - 3.3, 1.75, title, size=t_size, color=self.ink, bold=True, align=PP_ALIGN.CENTER, spacing=1.12)
            _rect(slide, W / 2 - 0.45, 4.12, 0.9, 0.06, self.accent)
            if sub:
                _text(slide, 2.2, 4.48, W - 4.4, 0.95, sub, size=15, color=self.muted, align=PP_ALIGN.CENTER, spacing=1.22)
            if img0:
                _add_pic_cover(slide, img0, M + 0.5, 5.62, W - 2 * M - 1.0, 0.86)
            return

        if kind == 11:  # 巨号数字/字母海报
            slide = self.new_slide(self.dark)
            if img0:
                _add_pic_cover(slide, _darken_image(img0, self.tmp / "close11.jpg", side="left", strength=210), 0, 0, W, H)
            else:
                _rect(slide, 0, 0, W, H, _mix(self.dark, self.primary, 0.22))
            _text(slide, 6.1, 0.35, 6.7, 2.8, "FIN", size=132, color=_mix(white, self.dark, 0.82), bold=True, align=PP_ALIGN.RIGHT)
            _rect(slide, M, 1.52, 0.75, 0.09, self.accent)
            _text(slide, M, 1.92, 9.4, 1.9, title, size=t_size + 2, color=white, bold=True, spacing=1.08)
            if sub:
                _text(slide, M, 4.08, 8.4, 1.0, sub, size=15.5, color=soft, spacing=1.22)
            _text(slide, M, H - 0.62, 5.0, 0.3, f"{len(self.pages):02d} 页 · 完", size=10.5, color=soft)
            return

        if kind == 12:  # 顶文 + 底图带
            slide = self.new_slide(self.bg)
            _text(slide, M, 0.66, W - 2 * M, 0.36, "THANK YOU / 结语", size=11.5, color=self.primary, bold=True, align=PP_ALIGN.CENTER)
            _text(slide, 1.6, 1.1, W - 3.2, 1.5, title, size=t_size, color=self.ink, bold=True, align=PP_ALIGN.CENTER, spacing=1.1)
            if sub:
                _text(slide, 2.3, 2.68, W - 4.6, 0.55, sub, size=14.5, color=self.muted, align=PP_ALIGN.CENTER)
            if img0:
                _add_pic_cover(slide, img0, 1.6, 3.55, W - 3.2, 3.15)
            else:
                _rect(slide, 1.6, 3.55, W - 3.2, 3.15, _mix(self.primary, self.tint, 0.65), rounded=True, radius=self.r(0.06))
            _rect(slide, 1.6, 6.62, W - 3.2, 0.08, self.accent)
            return

        if kind == 13:  # 三栏收束
            slide = self.new_slide(self.bg)
            _rect(slide, M, 0, W - 2 * M, 0.05, self.ink)
            col_w = (W - 2 * M - 0.8) / 3
            _text(slide, M, 1.35, col_w, 0.36, "END", size=11.5, color=self.primary, bold=True)
            _text(slide, M, 1.88, col_w, 1.6, f"{len(self.pages):02d}", size=70, color=self.ink, bold=True)
            _text(slide, M, 3.62, col_w, 0.4, "页 · 完", size=13, color=self.muted)
            _rect(slide, M, 4.22, 0.9, 0.07, self.accent)
            cx = M + col_w + 0.4
            _text(slide, cx, 1.35, col_w, 1.8, title, size=t_size - 4, color=self.ink, bold=True, spacing=1.1)
            if sub:
                _text(slide, cx, 3.42, col_w, 1.5, sub, size=15, color=self.muted, spacing=1.24)
            rx = W - M - col_w
            if img0:
                _add_pic_cover(slide, img0, rx, 1.0, col_w, 5.35)
            else:
                _rect(slide, rx, 1.0, col_w, 5.35, _mix(self.dark, self.primary, 0.25), rounded=True, radius=self.r(0.07))
                _text(slide, rx, 2.9, col_w, 1.2, "FIN", size=64, color=_mix(white, self.primary, 0.35), bold=True, align=PP_ALIGN.CENTER)
            _rect(slide, cx - 0.2, 1.1, 0.02, 5.2, self.line)
            return

        # kind == 14 票根落幕
        slide = self.new_slide(_mix(self.tint, (248, 240, 226), 0.55))
        cx, cy, cw, ch = 1.72, 1.42, W - 3.44, 4.95
        _rect(slide, cx, cy, cw, ch, _mix(white, self.tint, 0.42), rounded=True, radius=self.r(0.06), line=self.ink)
        _rect(slide, cx, cy, 1.32, ch, _mix(self.primary, self.dark, 0.15), rounded=True, radius=self.r(0.06))
        _text(slide, cx, cy + ch / 2 - 0.7, 1.32, 0.7, "FIN", size=28, color=white, bold=True, align=PP_ALIGN.CENTER)
        _text(slide, cx, cy + ch / 2 + 0.08, 1.32, 0.36, f"{len(self.pages):02d}", size=13, color=_mix(white, self.tint, 0.25), bold=True, align=PP_ALIGN.CENTER)
        _rect(slide, cx + 1.32, cy + 0.2, 0.02, ch - 0.4, self.line)
        for ny in (cy - 0.1, cy + ch - 0.08):
            notch = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(cx + 1.24), Inches(ny), Inches(0.2), Inches(0.2))
            notch.fill.solid()
            notch.fill.fore_color.rgb = _rgb(self.bg)
            notch.line.fill.background()
        _text(slide, cx + 1.8, cy + 0.62, 3.4, 0.36, "THANK YOU", size=11.5, color=self.primary, bold=True)
        _text(slide, cx + 1.78, cy + 1.06, cw - 2.4, 1.85, title, size=t_size, color=self.ink, bold=True, spacing=1.1)
        _rect(slide, cx + 1.8, cy + 3.02, 5.2, 0.03, _mix(self.primary, self.bg, 0.4))
        if sub:
            _text(slide, cx + 1.8, cy + 3.26, cw - 2.5, 1.2, sub, size=15, color=self.muted, spacing=1.22)

    # ---- image / gallery ----------------------------------------------
    def _uploaded_image_path(self, item) -> Path | None:
        if not isinstance(item, dict):
            return None
        if item.get("data"):
            target = self.tmp / f"fig_{hashlib.sha1(item['data']).hexdigest()[:10]}.jpg"
            if not target.exists():
                try:
                    im = Image.open(io.BytesIO(item["data"])).convert("RGB")
                    im.save(target, format="JPEG", quality=88)
                except Exception:  # noqa: BLE001
                    return None
            return target
        p = item.get("path")
        if p and Path(p).is_file():
            return Path(p)
        return None

    def draw_image(self, page, idx):
        slide = self.new_slide(self.bg)
        img_path = self._uploaded_image_path(page.get("image"))
        bullets = [_clean(x) for x in (page.get("bullets") or []) if _clean(x)]
        sub = _clean(page.get("subtitle"))
        if not img_path:
            return self.draw_bullets(page, idx)
        self.page_header(slide, _clean(page.get("title")), sub, w=6.5)
        side = str(page.get("image_side") or ("left" if idx % 2 else "right"))
        img_w = 6.1
        ix = M if side == "left" else W - M - img_w
        _add_pic_cover(slide, img_path, ix, 1.4, img_w, 5.35)
        tx = ix + img_w + 0.36 if side == "left" else M
        tw = (W - img_w - 2 * M - 0.36) if side == "left" else (W - img_w - 2 * M - 0.36)
        panel_x = tx
        panel_y = 1.95 if sub else 1.55
        _rect(slide, panel_x - 0.16, panel_y - 0.16, tw + 0.32, 4.9, _mix(self.tint, (255, 255, 255), 0.25), rounded=True, radius=0.04)
        cy = panel_y + 0.04
        for b in bullets[:5]:
            label, desc = _split_item(b)
            _rect(slide, panel_x + 0.06, cy + 0.1, 0.14, 0.14, self.accent, rounded=True, radius=0.5)
            _text(slide, panel_x + 0.32, cy, tw - 0.42, 0.42, label, size=16.5 if len(label) < 14 else 15, color=self.ink, bold=True)
            if desc:
                _text(slide, panel_x + 0.32, cy + 0.42, tw - 0.42, 0.62, desc, size=13.5, color=self.muted, spacing=1.16)
                cy += 1.0
            else:
                cy += 0.6

    def draw_gallery(self, page, idx):
        slide = self.new_slide(self.bg)
        items = []
        for item in page.get("images") or []:
            p = self._uploaded_image_path(item)
            if p:
                items.append((p, _clean(item.get("caption") if isinstance(item, dict) else "")))
        self.page_header(slide, _clean(page.get("title")), _clean(page.get("subtitle")), w=10.6)
        if not items:
            return self.draw_bullets(page, idx)
        n = len(items)
        cols = 2 if n <= 4 else 3
        rows = (n + cols - 1) // cols
        gap = 0.18
        cw = (W - 2 * M - gap * (cols - 1)) / cols
        ch = (7.02 - 1.5 - gap * (rows - 1)) / rows
        for i, (p, cap) in enumerate(items[:6]):
            r, c = divmod(i, cols)
            x = M + c * (cw + gap)
            y = 1.5 + r * (ch + gap)
            _add_pic_cover(slide, p, x, y, cw, ch)
            if cap:
                _rect(slide, x, y + ch - 0.4, cw, 0.4, _mix(self.dark, self.primary, 0.2))
                _text(slide, x + 0.12, y + ch - 0.32, cw - 0.24, 0.26, cap[:28], size=9.5, color=(255, 255, 255))

    # ---- dispatch ------------------------------------------------------
    def draw_page(self, page, idx):
        layout = str(page.get("layout") or "bullets")
        if idx == 0 and layout == "cover":
            return self.draw_cover(page)
        if layout == "cover":
            return self.draw_cover(page)
        if layout == "section":
            return self.draw_section(page, idx + 1)
        if layout == "toc":
            return self.draw_toc(page)
        if layout == "cards":
            return self.draw_cards(page, idx)
        if layout == "kpi":
            return self.draw_kpi(page, idx)
        if layout == "timeline":
            return self.draw_timeline(page, idx)
        if layout == "table":
            return self.draw_table(page, idx)
        if layout == "chart":
            return self.draw_chart(page, idx)
        if layout == "matrix":
            return self.draw_matrix(page, idx)
        if layout == "quote":
            return self.draw_quote(page, idx)
        if layout == "statement":
            return self.draw_statement(page, idx)
        if layout == "closing":
            return self.draw_closing(page, idx)
        if layout == "image":
            return self.draw_image(page, idx)
        if layout == "gallery":
            return self.draw_gallery(page, idx)
        if layout == "two_col" and page.get("columns"):
            columns = page.get("columns") or []
            slide = self.new_slide(self.bg)
            imgs = self.imgs(page)
            use_imgs = imgs[:2] if len(imgs) >= 2 else []
            self.page_header(slide, _clean(page.get("title")), _clean(page.get("subtitle")), w=W - 2 * M)
            top = 1.78 if page.get("subtitle") else 1.42
            bottom = 7.02
            gap = 0.26
            cw = (W - 2 * M - gap) / 2
            for ci, col in enumerate(columns[:2]):
                x = M + ci * (cw + gap)
                _rect(slide, x, top, cw, bottom - top, _mix(self.tint, (255, 255, 255), 0.24), rounded=True, radius=0.045)
                ih = 1.78 if ci < len(use_imgs) else 0
                if ih:
                    _add_pic_cover(slide, use_imgs[ci], x, top, cw, ih)
                else:
                    _rect(slide, x, top, cw, 0.08, self.accent if ci == 0 else self.primary)
                ty = top + ih + 0.2
                _text(slide, x + 0.28, ty, cw - 0.56, 0.5, _clean(col.get("title")), size=21 if len(_clean(col.get("title"))) < 14 else 18.5, color=self.primary, bold=True)
                items = [_clean(it) for it in (col.get("items") or []) if _clean(it)][:6]
                if not items:
                    continue
                list_top = ty + 0.64
                step = (bottom - 0.18 - list_top) / len(items)
                item_pt = 16.5 if len(items) <= 3 else 15 if len(items) == 4 else 14
                for j, item in enumerate(items[:6]):
                    iy = list_top + j * step
                    _rect(slide, x + 0.28, iy + 0.09, 0.13, 0.13, self.accent if (ci == 0 and j == 0) else self.primary, rounded=True, radius=0.5)
                    _text(slide, x + 0.56, iy, cw - 0.84, max(0.34, step - 0.08), item, size=item_pt, color=self.ink, spacing=1.2)
            return
        return self.draw_bullets(page, idx)

    def save(self, path: Path) -> list[str]:
        layouts: list[str] = []
        for i, page in enumerate(self.pages):
            try:
                self.draw_page(page, i)
                layouts.append(str(page.get("layout") or "bullets"))
            except Exception:  # noqa: BLE001
                # 单页渲染失败时给一张干净的可读底板：绝不把内部异常字符串印到用户幻灯片上
                slide = self.new_slide(self.bg)
                self.page_header(slide, _clean(page.get("title")) or self.title)
                fallback_rows = [
                    _clean(x)
                    for x in (page.get("bullets") or page.get("cards") or page.get("kpis") or [])
                    if _clean(x)
                ]
                if not fallback_rows:
                    fallback_rows = [_clean(page.get("subtitle")) or _clean(page.get("statement")) or ""]
                fallback_rows = [x for x in fallback_rows if x][:4]
                for j, row in enumerate(fallback_rows):
                    _text(slide, M, 1.85 + j * 0.95, W - 2 * M, 0.85, row, size=18, color=self.ink, spacing=1.2)
                layouts.append("fallback")
        self.prs.save(str(path))
        return layouts


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def build_editorial_deck(
    pages: list[dict[str, Any]],
    path: str | Path,
    *,
    title: str,
    subtitle: str = "",
    template_query: str = "",
    theme: str = "",
    style: str = "",
    animate: bool = True,
) -> dict[str, Any] | None:
    """用在线图片为整份 PPT 现场排版；一张图都拿不到时返回 None 让旧引擎兜底。"""
    pages = [dict(p) for p in pages]
    if not pages:
        return None
    manifest = resolve_web_images(pages, title, template_query)
    if not manifest:
        return None
    # 封面若没拿到图但内容页有图，把第一张内容图借给封面，保证封面是图片主视觉
    cover_page = pages[0] if pages and pages[0].get("layout") == "cover" else None
    if cover_page is not None and not cover_page.get("_web_images"):
        borrowed = None
        for p in pages[1:]:
            if p.get("_web_images"):
                borrowed = p["_web_images"][0]
                break
        if borrowed:
            cover_page["_web_images"] = [borrowed]
    deck = _Deck(pages, title, subtitle, template_query, theme=theme, style=style)
    layouts = deck.save(Path(path))
    return {
        "template_source": "web_editorial",
        "builder": "web_editorial",
        "theme": theme if theme not in ("", "auto", "image_palette") else "image_palette",
        "style_family": deck.style,
        "style_label": str(deck.dna.get("label") or deck.style),
        "style_count": len(style_names()),
        "style_dna": dict(deck.dna),
        "genome": deck.genome,
        "axes": dict(deck.axes),
        "variants": deck.used_variants,
        "gene_count": 15,
        "style_space": genome_space(),
        "family": f"web-editorial/{deck.style}",
        "slides": len(pages),
        "layouts": layouts,
        "images": len(manifest),
        "image_sources": manifest,
        "animate": bool(animate),
    }