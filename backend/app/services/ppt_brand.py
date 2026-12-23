"""PPT 动态主题增强：按本次输入现场抽取主体、检索实拍与标识，并做蒙版编排。

所有主题信息都来自当前输入（标题 / 正文 / 页面文字 / template_query），
不内置任何题材类别、学校、地域、菜品或固定关键词表。任何输入都会走同一条
「主体抽取 → 页面维度抽取 → 在线检索 → 首图取色 / 哈希配色 → 版式应用」链路；
检索不到图片时返回空结果，不硬塞静态占位图。
"""

from __future__ import annotations

import colorsys
import hashlib
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Iterable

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
from .web_images import get_logo_image, get_web_image, palette_from_image

_DARK_TEXT: RGB = (30, 41, 59)
_MUTED_TEXT: RGB = (100, 116, 139)
_WHITE: RGB = (255, 255, 255)

# 只描述「交付形态」的请求词，不包含任何题材类别；用于从长句里剥离出主体。
_REQUEST_PREFIX_RE = re.compile(
    r"^(?:请|麻烦|帮我|帮忙|给我|替我|我想|我要|需要)?\s*"
    r"(?:做|制作|生成|写|出|设计|搞|来|整理)?\s*(?:一个|一份|一张|一套|个|份|张|套)?\s*"
    r"(?:关于|有关)?\s*"
)
_FORMAT_SUFFIX_RE = re.compile(
    r"(?:的)?(?:招生宣传|招生简章|招生|招聘|宣传片|宣传稿|宣传PPT|宣传|推广PPT|推广|"
    r"推介|介绍PPT|介绍|展示PPT|展示|风采展示|风采|开放日|邀请函|发布会|发布|"
    r"汇报PPT|汇报|报告PPT|报告|方案PPT|方案|策划PPT|策划|演示文稿|幻灯片|"
    r"模板PPT|模板|设计稿|设计|课件|答辩PPT|答辩|申报PPT|申报|总结PPT|总结|"
    r"复盘PPT|复盘|规划PPT|规划|提案PPT|提案|案例分析|分析|"
    r"PPT|Ppt|ppt|POWERPOINT|PowerPoint|powerpoint|PDF|pdf)+$"
)
_PUNCT_RE = re.compile(r"[\s\u3000·—\-_/\\|，,。.；;：:!?！？\"'“”‘’（）()\[\]【】《》<>]+")

# 仅用于识别「是不是宣传/展示型交付」的功能意图，不涉及任何题材。
# 只保留明确的营销/招生意图；「介绍、展示、品牌」这类词在普通科普正文里太常见，
# 曾把「敦煌莫高窟」这类文化题材误送进宣传模板，因此不再作为触发词。
_PROMO_INTENT_WORDS = (
    "宣传", "推广", "推介", "宣讲", "路演", "招生", "招聘",
    "品牌形象", "形象片", "风采展示", "开放日", "邀请函", "巡礼", "展演", "发布会",
)

# 仅用于剔除页面结构词，帮助抽取「维度/卖点」；不包含任何题材名词。
_STRUCTURAL_WORDS = {
    "封面", "目录", "前言", "序言", "背景", "概述", "概览", "总览", "简介", "介绍",
    "核心内容", "主要内容", "内容", "要点", "重点", "亮点", "特色", "优势", "价值",
    "成果", "成效", "进展", "总结", "结论", "建议", "展望", "规划", "目标", "计划",
    "下一步", "风险", "挑战", "团队", "分工", "路线", "方案", "附录", "致谢", "谢谢",
}
_ASPECT_LABEL_REJECT = re.compile(r"^[\d\s%％+\-.,，、]+$")


def _normalize_text(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def extract_subject(text: str, fallback: str = "") -> str:
    """从任意标题/请求句里抽取当前主体（动态、无题材词表）。

    只剥离「帮我做/生成一份」这类请求前缀与「PPT/宣传/报告/方案」等交付形态后缀，
    保留中间全部实义内容；不认识的题材原样保留。
    """
    raw = _normalize_text(text)
    if not raw:
        return _normalize_text(fallback)[:24]
    cleaned = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", raw)
    cleaned = _PUNCT_RE.sub(" ", cleaned).strip()
    cleaned = _REQUEST_PREFIX_RE.sub("", cleaned, count=1).strip()
    prev = None
    while cleaned and cleaned != prev:
        prev = cleaned
        cleaned = _FORMAT_SUFFIX_RE.sub("", cleaned).strip(" 的")
    cleaned = _PUNCT_RE.sub(" ", cleaned).strip()
    if len(cleaned) < 2 and fallback:
        cleaned = _normalize_text(fallback)
    return cleaned[:24] or raw[:24]


def _subject_tokens(subject: str) -> list[str]:
    """把主体拆成检索过滤词：完整主体 + 按连接词切分 + 中文 2 字滑窗。"""
    s = _normalize_text(subject)
    if not s:
        return []
    terms: list[str] = [s]
    for part in re.split(r"[的和与及·、\s]+", s):
        part = part.strip()
        if len(part) >= 2:
            terms.append(part)
        if re.fullmatch(r"[\u4e00-\u9fff]{4,}", part):
            for i in range(len(part) - 1):
                terms.append(part[i:i + 2])
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._-]{2,}", part):
            for word in re.findall(r"[A-Za-z0-9]{2,}", part):
                terms.append(word)
    out: list[str] = []
    for t in terms:
        tl = t.lower()
        if len(tl) >= 2 and tl not in [x.lower() for x in out]:
            out.append(t)
    return out[:24]


def _label_from_item(item: Any) -> str:
    if isinstance(item, dict):
        for k in ("title", "label", "name", "time", "desc"):
            v = _normalize_text(item.get(k))
            if v:
                return v
        return ""
    s = _normalize_text(item)
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", s).strip()
    for sep in ("：", ":", "｜", "|", "——", "—", " - "):
        if sep in s:
            head = s.split(sep, 1)[0].strip()
            if 1 < len(head) <= 14:
                return head
    return s[:14]


def extract_aspects(
    pages: Iterable[dict[str, Any]] | None = None,
    *,
    subtitle: str = "",
    body: str = "",
    limit: int = 8,
) -> list[str]:
    """从页面结构与正文中动态抽取维度词（用于后续检索词与标签，不依赖题材）。"""
    aspects: list[str] = []

    def _add(raw: Any) -> None:
        s = _normalize_text(raw)
        s = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", s).strip(" ·：:，,。；;")
        if not (2 <= len(s) <= 12):
            return
        if _ASPECT_LABEL_REJECT.match(s):
            return
        if s in _STRUCTURAL_WORDS:
            return
        if re.match(r"^(?:[一二三四五六七八九十\d]+\s*[、.．)）])", s):
            s = re.sub(r"^(?:[一二三四五六七八九十\d]+\s*[、.．)）])\s*", "", s)
        if len(s) < 2 or s in _STRUCTURAL_WORDS:
            return
        if s not in aspects:
            aspects.append(s)

    for page in pages or []:
        if not isinstance(page, dict):
            continue
        layout = str(page.get("layout") or "").lower()
        if layout in ("cover", "toc", "closing"):
            continue
        title = _normalize_text(page.get("title"))
        if title:
            head = re.split(r"[：:，,。；;！？!?]", title)[0].strip()
            if head and head not in _STRUCTURAL_WORDS:
                _add(head[:12] if len(head) > 12 else head)
        for key in ("cards", "bullets", "kpis"):
            for item in page.get(key) or []:
                _add(_label_from_item(item))
        for item in page.get("items") or []:
            _add(_label_from_item(item))
        for col in page.get("columns") or []:
            if isinstance(col, dict):
                _add(col.get("title"))
        for cell in page.get("cells") or []:
            if isinstance(cell, dict):
                _add(cell.get("title"))
        for item in page.get("web_figures") or []:
            if isinstance(item, dict):
                q = _normalize_text(item.get("query"))
                if q:
                    for part in q.split()[:2]:
                        _add(part)
    if len(aspects) < 2:
        for line in re.split(r"[\n；;。]+", str(body or "")):
            m = re.match(r"^\s*(?:[-*•]|\d+[.、])?\s*([^：:]{2,10})[：:]", line)
            if m:
                _add(m.group(1))
    if len(aspects) < 2 and subtitle:
        for part in re.split(r"[，,、；;|｜/]+", _normalize_text(subtitle)):
            if 2 <= len(part) <= 10:
                _add(part)
    return aspects[:limit]


def hash_palette(seed: str) -> dict[str, tuple[int, int, int]]:
    """按输入文本哈希生成一套稳定、对比度合格的配色（不同主题配色不同）。"""
    digest = hashlib.sha256(str(seed or "topic").encode("utf-8")).digest()
    hue = digest[0] / 255.0
    sat = 0.42 + (digest[1] / 255.0) * 0.24

    def hsl(h: float, s: float, l: float) -> tuple[int, int, int]:
        r, g, b = colorsys.hls_to_rgb(h % 1.0, l, s)
        return int(r * 255), int(g * 255), int(b * 255)

    primary = hsl(hue, sat, 0.34)
    dark = hsl(hue, min(0.55, sat + 0.05), 0.15)
    accent_h = hue + (0.38 if digest[2] % 2 else -0.38)
    accent = hsl(accent_h, min(0.72, sat + 0.16), 0.47)
    bg = hsl(hue, 0.24, 0.965)
    tint = hsl(hue, 0.32, 0.90)
    ink = hsl(hue, 0.18, 0.13)
    muted = hsl(hue, 0.10, 0.40)
    return {"primary": primary, "dark": dark, "accent": accent, "bg": bg, "tint": tint, "ink": ink, "muted": muted}


def profile_palette(profile: dict[str, Any]) -> dict[str, tuple[int, int, int]]:
    """读取 profile 里的调色板；缺失时按主体哈希现场生成，不写死题材色。"""
    raw = profile.get("palette") if isinstance(profile, dict) else None
    keys = ("primary", "dark", "accent", "bg", "tint", "ink", "muted")
    if isinstance(raw, dict) and all(isinstance(raw.get(k), (tuple, list)) and len(raw.get(k)) >= 3 for k in keys):
        return {k: tuple(int(v) for v in raw[k][:3]) for k in keys}  # type: ignore[misc]
    seed = " ".join(str(profile.get(k) or "") for k in ("name", "title")) if isinstance(profile, dict) else str(profile or "")
    return hash_palette(seed)


def _search_photos(
    queries: list[str],
    *,
    subject: str,
    max_photos: int,
) -> list[dict[str, Any]]:
    if not queries:
        return []
    filters = _subject_tokens(subject)
    used: set[str] = set()
    photos: list[dict[str, Any]] = []

    def _one(job: tuple[str, str]) -> dict[str, Any] | None:
        query, aspect = job
        for attempt in range(3):
            got = get_web_image(
                query,
                index=attempt,
                exclude=set(used),
                prefer_landscape=False,
                title_filter=filters or None,
            )
            if not got:
                continue
            digest = str(got.get("sha1") or "")
            if digest and digest in used:
                continue
            if digest:
                used.add(digest)
            return {
                "path": str(got.get("path") or ""),
                "sha1": digest,
                "width": int(got.get("width") or 0),
                "height": int(got.get("height") or 0),
                "caption": aspect or subject,
                "title": str(got.get("caption") or "").strip(),
                "keywords": [subject] + ([aspect] if aspect and aspect != subject else []),
                "group": aspect or subject,
                "source": str(got.get("source") or ""),
                "query": query,
            }
        return None

    jobs: list[tuple[str, str]] = []
    for q in queries[: max(3, max_photos)]:
        # 查询词形如 "主体 维度"：取维度作为图注/分组；单主体查询用主体本身。
        aspect = q[len(subject):].strip() if q.startswith(subject) and len(q) > len(subject) else ""
        jobs.append((q, aspect))
    try:
        with ThreadPoolExecutor(max_workers=min(4, len(jobs))) as pool:
            for got in pool.map(_one, jobs):
                if got and len(photos) < max_photos:
                    photos.append(got)
    except Exception:  # noqa: BLE001
        for job in jobs:
            got = _one(job)
            if got and len(photos) < max_photos:
                photos.append(got)
    # 并发下按查询顺序稳定排序，保证主图/配色稳定
    order = {q: i for i, (q, _a) in enumerate(jobs)}
    photos.sort(key=lambda p: order.get(str(p.get("query") or ""), 99))
    return photos[:max_photos]


def build_topic_profile(
    *,
    title: str = "",
    subtitle: str = "",
    body: str = "",
    template_query: str = "",
    pages: Iterable[dict[str, Any]] | None = None,
    max_photos: int = 8,
    fetch_photos: Callable[..., list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """根据本次输入动态构建主题 profile（无题材分类、无本地主题缓存）。

    返回字段：subject/name、title、aspects/tags、photos、logo_path、palette、
    queries、source、english（按主体动态生成的首字母/缩写，不写死题材英文）。
    """
    raw_title = _normalize_text(title)
    subject = extract_subject(raw_title) or extract_subject(template_query) or extract_subject(body[:80])
    if not subject:
        subject = raw_title[:24] or "演示主题"
    page_list = [p for p in (pages or []) if isinstance(p, dict)]
    aspects = extract_aspects(page_list, subtitle=subtitle, body=body)

    queries: list[str] = [subject]
    for a in aspects:
        q = f"{subject} {a}".strip()
        if q not in queries:
            queries.append(q)
    # 维度不足时用通用视觉角度补齐，保证任意冷门主题也都能检索
    for angle in ("场景", "细节", "全景", "展示", "特写"):
        if len(queries) >= max(4, max_photos):
            break
        q = f"{subject} {angle}"
        if q not in queries:
            queries.append(q)
    queries = queries[: max(4, max_photos)]

    photos = (
        fetch_photos(queries, subject=subject, max_photos=max_photos)
        if fetch_photos is not None
        else _search_photos(queries, subject=subject, max_photos=max_photos)
    )
    photos = [p for p in photos if p.get("path") and Path(str(p["path"])).is_file()][:max_photos]

    # 机构/品牌标识：仅当主体是机构类名称或输入显式提到 logo/标志/校徽时检索，不写死具体名称。
    logo_path = ""
    logo_hint = bool(re.search(r"校徽|校标|院徽|logo|LOG|标志", f"{raw_title} {template_query}", re.I))
    org_like = bool(re.search(
        r"(?:大学|学院|学校|中学|小学|幼儿园|公司|集团|医院|研究院|研究所|协会|学会|博物馆|纪念馆|"
        r"委员会|中心|酒店|餐厅|品牌|门店|工作室|实验室)$",
        subject,
    ))
    if photos and (logo_hint or org_like):
        try:
            logo_q = f"{subject} 校徽 logo" if re.search(r"大学|学院|学校|中学|小学|幼儿园", subject) else f"{subject} logo"
            got_logo = get_logo_image(logo_q, title_filter=_subject_tokens(subject) or None)
            if got_logo and got_logo.get("path") and Path(str(got_logo["path"])).is_file():
                logo_path = str(got_logo["path"])
        except Exception:  # noqa: BLE001
            logo_path = ""

    palette = None
    if photos:
        try:
            palette = palette_from_image(photos[0]["path"])
        except Exception:  # noqa: BLE001
            palette = None
    if not palette:
        palette = hash_palette(subject or raw_title)

    # 动态英文副标：从主体中的拉丁词提取，没有则不伪造英文。
    latin = " ".join(re.findall(r"[A-Za-z][A-Za-z0-9.+-]{1,}", subject)).upper()
    english = latin[:28]

    return {
        "subject": subject,
        "name": subject,
        "title": raw_title or subject,
        "region": "",
        "aspects": aspects,
        "tags": aspects[:3],
        "photos": photos,
        "logo_path": logo_path,
        "palette": palette,
        "queries": queries[:12],
        "english": english,
        "source": "web_dynamic" if photos else "web_empty",
    }


def is_promotional_request(title: str, body: str = "", template_query: str = "") -> bool:
    """是否属于宣传/展示型交付（只判断交付功能，不判断题材类别）。"""
    head = f"{title} {template_query}"
    if any(w in head for w in _PROMO_INTENT_WORDS):
        return True
    # 正文只在开头明确出现「做/生成…宣传/推广…」这类交付动作时才算，避免正文内容词误判。
    opening = str(body or "")[:180]
    return bool(re.search(r"(?:做|制作|生成|写|出|设计|整理)[^。\n]{0,14}(?:宣传|推广|推介|招生|招聘|路演|开放日|邀请函)", opening))


# ---------------------------------------------------------------------------
# 文本 / 绘制 / 蒙版工具
# ---------------------------------------------------------------------------


def _photo_caption(ph: dict[str, Any], fallback: str = "") -> str:
    return str(ph.get("caption") or fallback or "").strip()


def _short_caption(text: str, fallback: str = "", limit: int = 10) -> str:
    s = str(text or "").strip()
    if not s:
        return fallback
    if len(s) <= limit:
        return s
    return fallback or s[:limit]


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
    """无标识图片时用主体首字生成中性单字徽章（不冒充官方标识）。"""
    char = re.sub(r"\s+", "", str(name or ""))[:1] or "题"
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
    """在幻灯片左上角加「主体标识/单字徽章 + 主体名称」锁合；返回是否成功。"""
    name = str(pack.get("name") or "").strip()
    if not name:
        return False
    accent = tuple(pack.get("accent_rgb") or hash_palette(name)["accent"])[:3]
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
        w = min(3.35, max(2.08, (text_x - x) + text_w + 0.30))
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
        w = min(1.10, (text_x - x) + text_w + 0.055)
        radius = 0.5
        text_w = max(0.36, x + w - text_x - 0.03)
        paras = [{"text": name, "size": font_pt, "bold": True, "color": (15, 23, 42)}]
        text_y, text_h = y + 0.015, h - 0.03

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
    names = {re.sub(r"\s+", "", a) for a in aliases if a}
    removed = _prune_footer_in_tree(slide.shapes, names, slide_h)
    try:
        removed += _prune_footer_in_tree(slide.slide_layout.shapes, names, slide_h)
    except Exception:  # noqa: BLE001
        pass
    return removed


def _clear_content_corner_ornament(slide: Any) -> int:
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
    tree = slide.shapes._spTree
    n_before = len(tree)
    ok = _add_caption_card(
        slide, photo_path, left, top, width, height, caption,
        mask=mask, radius=radius, border=border, border_pt=border_pt,
        font_pt=font_pt, scrim=scrim,
    )
    if not ok:
        return None
    new_els = list(tree)[n_before:]
    if caption and caption_at == "top":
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


def _slide_heading(slide: Any) -> str:
    parts = [
        _normalize_text(_recursive_shape_text(sh))
        for sh in slide.shapes
        if getattr(sh, "has_text_frame", False)
    ]
    for p in parts:
        if 2 <= len(p) <= 36:
            return p
    return parts[0][:36] if parts else ""


def _slide_all_text(slide: Any) -> str:
    vals = []
    for sh in slide.shapes:
        try:
            if getattr(sh, "has_text_frame", False) and str(sh.text or "").strip():
                vals.append(str(sh.text).strip())
            elif getattr(sh, "has_table", False) and sh.has_table:
                for row in sh.table.rows:
                    for cell in row.cells:
                        if str(cell.text or "").strip():
                            vals.append(str(cell.text).strip())
        except Exception:  # noqa: BLE001
            continue
    return " ".join(vals)


def enhance_promo_deck(
    prs: Any,
    slide_layouts: list[str],
    *,
    title: str,
    body: str = "",
    template_query: str = "",
    slide_w: float | None = None,
    slide_h: float | None = None,
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """对宣传/展示型模板按本次输入动态增强。

    不判断题材类别，只判断是否为宣传展示交付；主体、检索词、图片、标识与配色
    全部来自本次输入。普通汇报/分析类保持原模板不动。
    """
    try:
        sw = float(slide_w) if slide_w else float(prs.slide_width) / 914400.0
        sh = float(slide_h) if slide_h else float(prs.slide_height) / 914400.0
    except Exception:  # noqa: BLE001
        sw, sh = 13.333, 7.5
    if profile is None and not is_promotional_request(title, body, template_query):
        return {"promo_applied": False, "promo_subject": ""}

    slides = list(prs.slides)
    pseudo_pages = [
        {
            "layout": slide_layouts[i] if i < len(slide_layouts) else "",
            "title": _slide_heading(slide),
            "subtitle": "",
            "bullets": [_slide_all_text(slide)[:260]],
        }
        for i, slide in enumerate(slides)
    ]
    if profile is None:
        profile = build_topic_profile(
            title=title, body=body, template_query=template_query, pages=pseudo_pages,
        )
    name = str(profile.get("name") or "").strip()
    photos = list(profile.get("photos") or [])
    pal = profile_palette(profile)
    stats: dict[str, Any] = {
        "promo_applied": bool(name and (photos or profile.get("logo_path"))),
        "promo_subject": name,
        "promo_source": str(profile.get("source") or ""),
        "promo_photo_count": len(photos),
        "promo_queries": list(profile.get("queries") or [])[:8],
        "lockups": 0,
        "footer_removed": 0,
        "photos_replaced": 0,
        "photo_cards": 0,
        "masks": [],
    }
    if not stats["promo_applied"]:
        return stats

    pack: dict[str, Any] = {
        "name": name,
        "logo_path": str(profile.get("logo_path") or ""),
        "accent_rgb": pal["primary"],
        "photos": photos,
        "english": str(profile.get("english") or ""),
    }
    aliases = [name]
    accent = pal["primary"]
    total = len(slides)
    card_no = 0
    content_no = 0
    fallback_no = 0
    section_no = 0

    def _photo_at(index: int) -> dict[str, Any] | None:
        return photos[index % len(photos)] if photos else None

    for i, slide in enumerate(slides):
        layout = slide_layouts[i] if i < len(slide_layouts) else ""
        if i == 0 and not layout:
            layout = "cover"
        if i == total - 1 and not layout and i > 0:
            layout = "closing"

        stats["footer_removed"] += _remove_footer_brand(slide, aliases, sh)
        variant = "hero" if layout in ("cover", "section", "closing") else "compact"
        if variant == "compact":
            _clear_content_corner_ornament(slide)
        if add_brand_lockup(slide, pack, variant=variant):
            stats["lockups"] += 1

        if layout == "cover" and i == 0 and photos:
            picks = [_photo_at(k) for k in range(min(3, len(photos)))]
            picks = [p for p in picks if p]
            if picks:
                cw, ch, gap, x0, y0 = 2.0, 1.24, 0.14, 5.55, 5.36
                if x0 + 3 * cw + 2 * gap > sw - 0.45:
                    cw = max(1.35, (sw - 0.45 - x0 - 2 * gap) / 3.0)
                for j, ph in enumerate(picks):
                    ok = _add_caption_card(
                        slide, str(ph["path"]), x0 + j * (cw + gap), y0, cw, ch,
                        _short_caption(_photo_caption(ph), name, 9),
                        mask="roundRect", radius=0.10, border=_WHITE, border_pt=1.6, font_pt=8.3,
                    )
                    if ok:
                        stats["photo_cards"] += 1
                        stats["masks"].append({"slide": i + 1, "mask": "roundRect", "role": "cover_ribbon"})
        elif layout == "section" and photos:
            ph = _photo_at(section_no)
            section_no += 1
            if ph:
                ok = _add_caption_card(
                    slide, str(ph["path"]), 7.70, 4.92, 4.42, 1.52,
                    _short_caption(_photo_caption(ph), name, 10),
                    mask="roundRect", radius=0.09, border=_WHITE, border_pt=1.8, font_pt=9.0,
                )
                if ok:
                    stats["photo_cards"] += 1
                    stats["masks"].append({"slide": i + 1, "mask": "roundRect", "role": "section_card"})
        elif layout == "closing" and photos:
            ph = _photo_at(0)
            if ph:
                ok = _add_caption_card(
                    slide, str(ph["path"]), 1.76, 4.62, 3.05, 1.68,
                    _short_caption(_photo_caption(ph), name, 10),
                    mask="roundRect", radius=0.10, border=_WHITE, border_pt=1.8, font_pt=9.0,
                )
                if ok:
                    stats["photo_cards"] += 1
                    stats["masks"].append({"slide": i + 1, "mask": "roundRect", "role": "closing_card"})
        elif layout not in ("cover", "toc", "section", "closing") and photos:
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
                cx = (l + w / 2.0) / max(1e-6, sw)
                if l > sw * 0.52 and h >= 2.2 and w >= 2.0:
                    ph = _photo_at(content_no + 1)
                    content_no += 1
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
                        slide, pic, str(ph["path"]), mask="roundRect", radius=0.065,
                        focus=(0.5, 0.5), border=_WHITE, border_pt=2.0,
                        tint=accent, tint_alpha=0.04, scrim=grad,
                    )
                    if pic2 is not None:
                        stats["photos_replaced"] += 1
                        stats["masks"].append({"slide": i + 1, "mask": "roundRect", "role": "content_feature"})
                        cap = _short_caption(_photo_caption(ph), name, 9)
                        add_caption_pill(
                            slide, box[0] + 0.16, box[1] + box[3] - 0.50,
                            min(box[2] - 0.32, 1.55), 0.30, cap,
                            font_pt=9.3, fill=(15, 23, 42), fill_alpha=0.68,
                            name="oa_brand_feature_caption",
                        )
                elif 0.34 <= cx <= 0.66 and 0.9 <= w <= 2.35 and 0.9 <= h <= 2.35:
                    ph = _photo_at(fallback_no + 1)
                    fallback_no += 1
                    if not ph:
                        continue
                    pic2, box = replace_picture_with_masked(
                        slide, pic, str(ph["path"]), mask="ellipse", radius=0.5,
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
                        cap = _short_caption(_photo_caption(ph), name, 9)
                        cap_w = min(1.75, box[2] + 0.35)
                        add_caption_pill(
                            slide, box[0] + (box[2] - cap_w) / 2.0, box[1] + box[3] + 0.13,
                            cap_w, 0.30, cap,
                            font_pt=9.2, color=accent, fill=_WHITE, fill_alpha=0.94,
                            line=accent, name="oa_brand_medallion_caption",
                        )
                elif area >= 1.4 and w >= 1.6 and h >= 1.0:
                    ph = _photo_at(fallback_no + 1)
                    fallback_no += 1
                    card_no += 1
                    if not ph:
                        continue
                    pic2, box = replace_picture_with_masked(
                        slide, pic, str(ph["path"]), mask="roundRect", radius=0.07,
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
                        cap = _short_caption(_photo_caption(ph), name, 9)
                        add_caption_pill(
                            slide, box[0] + 0.14, box[1] + box[3] - 0.40,
                            min(box[2] - 0.28, max(0.95, 0.18 * len(cap) + 0.40)), 0.28,
                            cap, font_pt=8.8, fill=(15, 23, 42), fill_alpha=0.68,
                            name="oa_brand_feature_caption",
                        )
    return stats