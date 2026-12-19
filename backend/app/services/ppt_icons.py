"""PPT 槽位图标：按当前槽位标题动态生成内容图标，不依赖题材/关键词映射表。

- 本地 `assets/icons/` 只作为可选的英文图标素材：仅当文字里直接出现素材英文名时才选用；
- 中文或任意未收录主题：按槽位标题首字与文本哈希现场生成彩色圆角字徽 PNG，
  任意新题材都能得到一致、不遮挡的图标，不会因为词表没收录而失效；
- 插入位置优先标题文字右侧，其次左侧/标题框右侧，并做占位碰撞检测；
  无法安全放置时宁可不放，绝不遮挡模板文字、图片或装饰。
"""

from __future__ import annotations

import colorsys
import hashlib
import logging
import re
import tempfile
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)

ICON_DIR = Path(__file__).resolve().parent / "assets" / "icons"


def _scan_icon_assets() -> dict[str, str]:
    """从本地目录自动发现可用图标素材（不维护静态关键词/文件名清单）。"""
    out: dict[str, str] = {}
    if ICON_DIR.is_dir():
        for p in sorted(ICON_DIR.glob("*.png")):
            out[p.stem] = f"local:{p.name}"
        for p in sorted(ICON_DIR.glob("*.jpg")):
            out[p.stem] = f"local:{p.name}"
        for p in sorted(ICON_DIR.glob("*.jpeg")):
            out[p.stem] = f"local:{p.name}"
    return out


ICON_ASSETS: dict[str, str] = _scan_icon_assets()


def icon_path(slug: str) -> Path | None:
    if not slug:
        return None
    for ext in (".png", ".jpg", ".jpeg"):
        p = ICON_DIR / f"{slug}{ext}"
        if p.is_file():
            return p
    return None


def _font(size: int) -> ImageFont.ImageFont:
    candidates = (
        "C:/Windows/Fonts/msyhbd.ttc",
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/System/Library/Fonts/PingFang.ttc",
    )
    for c in candidates:
        try:
            if Path(c).is_file():
                return ImageFont.truetype(c, size)
        except Exception:  # noqa: BLE001
            continue
    return ImageFont.load_default()


def _topic_glyph(text: str) -> str:
    s = re.sub(r"\s+", "", str(text or ""))
    if not s:
        return "题"
    if re.fullmatch(r"[A-Za-z0-9]+", s):
        return s[:2].upper()
    return s[0]


def _topic_color(seed: str) -> tuple[int, int, int]:
    digest = hashlib.sha256(str(seed or "icon").encode("utf-8")).digest()
    hue = digest[0] / 255.0
    sat = 0.48 + (digest[1] / 255.0) * 0.2
    r, g, b = colorsys.hls_to_rgb(hue, 0.42, sat)
    return int(r * 255), int(g * 255), int(b * 255)


def make_topic_icon(text: str, *, seed: str = "", out_dir: Path | None = None) -> tuple[Path, str]:
    """按槽位文字生成内容字徽 PNG，返回 (path, token)。对任意文本都可用。"""
    glyph = _topic_glyph(text)
    token_src = f"{seed}|{text}|{glyph}"
    token = "dyn_" + hashlib.sha1(token_src.encode("utf-8")).hexdigest()[:10]
    target_dir = out_dir or (Path(tempfile.gettempdir()) / "oa_ppt_icons")
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{token}.png"
    if target.is_file():
        return target, token
    size = 256
    im = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    d = ImageDraw.Draw(im)
    color = _topic_color(token_src)
    light = tuple(min(255, int(c * 1.16 + 24)) for c in color)
    radius = int(size * 0.24)
    d.rounded_rectangle([12, 12, size - 12, size - 12], radius=radius, fill=color + (255,))
    d.ellipse([int(size * 0.58), int(size * 0.10), int(size * 1.06), int(size * 0.58)], fill=light + (120,))
    font_size = 118 if len(glyph) == 1 else 82
    font = _font(font_size)
    bbox = d.textbbox((0, 0), glyph, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    d.text(((size - tw) / 2 - bbox[0], (size - th) / 2 - bbox[1] - 4), glyph, font=font, fill=(255, 255, 255, 255))
    im.save(target, format="PNG")
    return target, token


def pick_icon(*texts: str, used: set[str] | None = None) -> str | None:
    """仅做英文素材名直配（不维护汉语关键词表）；未命中返回 None，由调用方生成内容字徽。"""
    used = used or set()
    hay = " ".join(str(t or "").lower() for t in texts)
    for slug in sorted(ICON_ASSETS):
        if slug in used or icon_path(slug) is None:
            continue
        words = [w for w in slug.lower().split("_") if len(w) >= 3]
        if slug.lower() in hay or (words and all(w in hay for w in words)):
            return slug
    return None


def _rects_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = 0.0) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return not (
        ax + aw <= bx - pad
        or bx + bw <= ax - pad
        or ay + ah <= by - pad
        or by + bh <= ay - pad
    )


def _overlap_area(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    x = max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]))
    y = max(0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))
    return x * y


def _inside(outer: tuple[float, float, float, float], inner: tuple[float, float, float, float], pad: float = 0.0) -> bool:
    ox, oy, ow, oh = outer
    ix, iy, iw, ih = inner
    return (
        ix >= ox - pad
        and iy >= oy - pad
        and ix + iw <= ox + ow + pad
        and iy + ih <= oy + oh + pad
    )


def _estimate_text_width(text: str, pt: float) -> float:
    total = 0.0
    for ch in str(text or ""):
        if ch in " \t":
            total += 0.35
        elif ord(ch) < 128:
            total += 0.62 if ch.isdigit() or ch.isupper() else 0.56
        else:
            total += 1.05
    return total * max(pt, 10.0) / 72.0 * 1.05


def _text_start_x(shape: Any, box_left: float, box_w: float, text_w: float) -> float:
    align = None
    try:
        for p in shape.text_frame.paragraphs:
            if p.alignment is not None:
                align = str(p.alignment).upper()
                break
    except Exception:  # noqa: BLE001
        align = None
    if align and "CENTER" in align:
        return box_left + max(0.0, (box_w - text_w) / 2.0)
    if align and "RIGHT" in align:
        return box_left + max(0.0, box_w - text_w)
    return box_left


def _candidate_ok(
    cand: tuple[float, float, float, float],
    *,
    slide_w: float,
    slide_h: float,
    heading: dict[str, Any],
    body: dict[str, Any],
    leaf_shapes: list[tuple[Any, float, float, float, float]],
    placed: list[tuple[float, float, float, float]],
) -> bool:
    x, y, w, h = cand
    if x < 0.22 or y < 0.15 or x + w > slide_w - 0.22 or y + h > slide_h - 0.15:
        return False
    for p in placed:
        if _rects_overlap(cand, p, pad=0.04):
            return False
    h_shape = heading.get("shape")
    b_shape = body.get("shape")
    h_box = (float(heading["left"]), float(heading["top"]), float(heading["width"]), float(heading["height"]))
    b_box = (float(body["left"]), float(body["top"]), float(body["width"]), float(body["height"]))
    h_center = (h_box[0] + h_box[2] / 2.0, h_box[1] + h_box[3] / 2.0)
    area = max(w * h, 1e-6)
    for sh, al, at, aw, ah in leaf_shapes:
        if sh is h_shape or sh is b_shape:
            continue
        try:
            el = sh._element  # noqa: SLF001
        except Exception:  # noqa: BLE001
            el = None
        if el is not None and (el is getattr(h_shape, "_element", None) or el is getattr(b_shape, "_element", None)):
            continue
        bbox = (al, at, aw, ah)
        if not _rects_overlap(cand, bbox):
            continue
        try:
            has_text = bool(getattr(sh, "has_text_frame", False) and sh.text_frame.text.strip())
        except Exception:  # noqa: BLE001
            has_text = False
        if has_text:
            return False
        try:
            st_name = str(sh.shape_type).upper()
        except Exception:  # noqa: BLE001
            st_name = ""
        try:
            has_pic = bool(getattr(sh, "has_chart", False) or getattr(sh, "has_table", False))
        except Exception:  # noqa: BLE001
            has_pic = False
        if has_pic or any(tag in st_name for tag in ("PICTURE", "CHART", "TABLE", "LINE", "FREEFORM", "GROUP")):
            return False
        container = _inside(bbox, cand, pad=0.03) and (
            bbox[0] - 0.02 <= h_center[0] <= bbox[0] + bbox[2] + 0.02
            and bbox[1] - 0.02 <= h_center[1] <= bbox[1] + bbox[3] + 0.02
        )
        if container:
            continue
        if _overlap_area(cand, bbox) / area > 0.12:
            return False
    return True


def inject_slot_icons(
    slide: Any,
    slot_texts: list[tuple[dict[str, Any], str, str]],
    leaf_shapes: list[tuple[Any, float, float, float, float]],
    *,
    slide_w: float,
    slide_h: float,
    page_title: str = "",
    max_icons: int = 6,
) -> list[str]:
    """给已填充的「小标题 + 正文」槽位标题旁插入图标（本地素材直配或动态字徽）。"""
    placed: list[tuple[float, float, float, float]] = []
    used: set[str] = set()
    added: list[str] = []
    try:
        from pptx.util import Inches
    except Exception:  # noqa: BLE001
        return added

    for slot, head_text, body_text in slot_texts:
        if len(added) >= max_icons:
            break
        h = slot.get("h")
        b = slot.get("b")
        if not h or not b:
            continue
        head = str(head_text or "").strip()
        if not head:
            continue
        icon_file: Path | None = None
        token = ""
        local_slug = pick_icon(head, body_text, used=used)
        if local_slug:
            icon_file = icon_path(local_slug)
            token = local_slug
        if icon_file is None:
            try:
                icon_file, token = make_topic_icon(head, seed=f"{page_title}|{body_text[:24]}")
            except Exception as exc:  # noqa: BLE001
                logger.info("ppt dynamic icon failed slide=%s head=%s err=%s", page_title, head, exc)
                continue
        if token in used:
            continue
        h_top = float(h["top"])
        h_left = float(h["left"])
        h_w = float(h["width"])
        h_h = max(float(h["height"]), 0.28)
        b_top = float(b["top"])
        gap = (b_top - h_top) if b_top > h_top else h_h
        size = min(0.44, max(0.26, min(h_h * 0.95, gap - 0.03)))
        pt = float(h.get("size") or 0.0)
        if pt <= 0 or pt < 12:
            pt = 20.0 if len(head) <= 8 else 18.0
        text_w = min(max(_estimate_text_width(head, pt), 0.25), max(h_w, 0.4) + 0.6)
        start_x = _text_start_x(h["shape"], h_left, h_w, text_w)
        y = h_top + max(0.0, (min(h_h, gap) - size) / 2.0)
        candidates = [
            (start_x + text_w + 0.10, y),
            (start_x - size - 0.10, y),
            (h_left + h_w + 0.08, h_top + max(0.0, (h_h - size) / 2.0)),
        ]
        chosen = None
        for cx, cy in candidates:
            cand = (round(cx, 3), round(cy, 3), round(size, 3), round(size, 3))
            if _candidate_ok(
                cand,
                slide_w=slide_w,
                slide_h=slide_h,
                heading=h,
                body=b,
                leaf_shapes=leaf_shapes,
                placed=placed,
            ):
                chosen = cand
                break
        if chosen is None:
            continue
        try:
            pic = slide.shapes.add_picture(
                str(icon_file), Inches(chosen[0]), Inches(chosen[1]), Inches(chosen[2]), Inches(chosen[3])
            )
            try:
                pic.name = f"oa_icon_{token}"
            except Exception:  # noqa: BLE001
                pass
        except Exception as exc:  # noqa: BLE001
            logger.info("ppt icon insert failed slide=%s token=%s err=%s", page_title, token, exc)
            continue
        placed.append(chosen)
        used.add(token)
        added.append(token)
    return added