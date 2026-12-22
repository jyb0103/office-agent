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

import numpy as np
from lxml import etree
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_MARKER_STYLE
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from .ppt_brand import extract_subject, hash_palette
from .ppt_masks import add_masked_picture, genome_space, style_dna, style_names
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
    "sky": ((247, 250, 253), (222, 235, 245)),
}

#: R107：图片/卡片只允许矩形、圆角矩形与椭圆系，禁止星形/三角/多边形蒙版。
_ALLOWED_MASKS = ("rect", "roundRect", "round1Rect", "round2SameRect", "snipRoundRect", "ellipse")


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
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"<\s*br\s*/?\s*>", " ", s, flags=re.I)
    s = re.sub(r"</?[a-zA-Z][^>]{0,24}>", " ", s)
    s = s.replace("**", "").replace("__", "").replace("`", "").replace("#", "")
    # 通用编辑式正文用微软雅黑：把雅黑缺字形的下标/上标/数学撇号换成 ASCII，避免幻灯片上出现方框
    s = s.translate(_GLYPH_SAFE)
    return re.sub(r"\s+", " ", s).strip()


def _clean_math(text: Any) -> str:
    """公式专用清洗：保留上下标/希腊字母/运算符，只去掉 Markdown 包裹。"""
    s = str(text or "").strip()
    s = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", s)
    s = s.replace("**", "").replace("__", "").replace("`", "")
    s = re.sub(r"^\s*(?:主公式|核心公式|公式|方程)\s*[:：]\s*", "", s)
    s = s.replace("$$", "").replace("$", "")
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def _split_formula_head(head: str) -> tuple[str, str]:
    """把「振荡环节 G(s)=ω_n^2/(...)」拆成短标题 + 公式；没有公式时返回标题本身。"""
    h = head.strip()
    if " " in h and re.search(r"[=^/()]", h):
        first, rest = h.split(None, 1)
        if 1 < len(first) <= 10 and len(rest) >= 3 and re.search(r"[=^/()]", rest):
            return first.strip(), rest.strip()
    return h, ""


def _split_item(text: str) -> tuple[str, str]:
    """把 `短标题：说明` / `短标题，说明` 拆成标题与说明。"""
    s = _clean(text)
    for sep in ("：", ":"):
        if sep in s:
            head, tail = s.split(sep, 1)
            head, tail = head.strip(), tail.strip()
            if len(head) > 18 and tail:
                # 标题里带公式时常超过 18 字：保留「振荡环节」这类短名，把公式连同说明放到正文，
                # 不能再按 24 字硬切，否则会把 G(s) 腰斩成两半。
                label, formula = _split_formula_head(head)
                if formula:
                    return label, (formula + sep + tail).rstrip("。")
                if 2 <= len(head) <= 32:
                    return head, tail.rstrip("。")
            if 1 < len(head) <= 18 and tail:
                label, formula = _split_formula_head(head)
                if formula:
                    return label, (formula + sep + tail).rstrip("。")
                return head, tail.rstrip("。")
    if len(s) > 16:
        for sep in ("，", ",", "。", "；", ";", "——"):
            if sep in s:
                head, tail = s.split(sep, 1)
                if 2 <= len(head.strip()) <= 16:
                    return head.strip(), tail.strip().rstrip("。")
    # 兜底：优先在括号闭合/空白/标点处断开，绝不在 G(s) 这类公式中间硬切。
    head = s[:24]
    tail = s[24:]
    cut = max(head.rfind(ch) for ch in "）) ，,；;。")
    if cut >= 10:
        return s[: cut + 1].strip(), s[cut + 1 :].strip().rstrip("。")
    sp = head.rfind(" ")
    if sp >= 10:
        return s[:sp].strip(), s[sp + 1 :].strip().rstrip("。")
    return head.strip(), tail.strip().rstrip("。")


def _split_kpi(text: str) -> tuple[str, str]:
    s = _clean(text)
    # 先按「指标值：说明」切分，保留「4 小时 30 分」「近 1000 万人次」这类完整值，
    # 避免旧正则把「4 小时」「30 分」拆成两段后互相挤压。
    m = re.match(r"^([^：:｜|。；;\n]{1,22})[：:｜|]\s*(.+)$", s)
    if m and m.group(1).strip() and m.group(2).strip():
        return m.group(1).strip(), m.group(2).strip()
    m = re.match(
        r"^([+\-¥￥$]?\s*(?:近|约|超|逾|达|超过|不到)?\s*\d[\d,.\s]*\s*"
        r"(?:%|‰|pt|ms|h|[A-Za-z]{1,4})?"
        r"(?:多|余)?(?:亿|万|千)?"
        r"(?:亿美元|万美元|亿元|万元|港元|欧元|美元|元|千瓦时|千瓦|平方米|立方米|"
        r"平方公里|公里|千米|公斤|千克|厘米|毫米|米|摄氏度|吨|亩|公顷|人|人次|辆|台|套|个|项|家|所|"
        r"座|尊|道|条|只|头|名|位|件|册|卷|幅|处|块|片|架|艘|次|单|倍|天|年|月|日|"
        r"小时|分钟|分|秒|岁|页)?"
        r"(?:\s*(?:以上|以下|左右))?)(?=\s|$|[，,。；;：:（(]|\d|[\u4e00-\u9fff])",
        s,
    )
    if m:
        val = m.group(1).strip()
        desc = s[m.end() :].strip(" ，,：:·—-")
        # 「735 个现存洞窟」「近 50 亿元 产值」这类量词/币种紧跟数字、仍被空格切开的条目：
        # 把开头的单位挪回数值，避免主数字孤零零没单位。
        val_core = re.sub(r"(?:近|约|超|逾|达|超过|不到)|\s", "", val)
        if val and not re.search(r"[\u4e00-\u9fff%‰]", val_core):
            um = re.match(
                r"^((?:亿美元|万美元|亿元|万元|港元|欧元|美元|元|多|余)*(?:万|亿)?(?:人次|万人|万平方米|立方米|平方米|平方公里|公里|千米|公斤|千克|"
                r"厘米|毫米|米|摄氏度|吨|个|座|尊|条|项|种|名|位|只|年|页|次|倍|人|天|小时|分钟|分|秒|岁|道|件|家|所|台|辆|架|艘|册|卷|幅|处|块|片|亩|公顷))",
                desc,
            )
            if um:
                val = f"{val} {um.group(1)}"
                desc = desc[um.end() :].lstrip(" ，,：:·—-")
        return val, desc
    # 兜底：带数字的「值 + 年份/说明，补充」直接按第一个逗号分段，避免切进词中间
    m = re.match(r"^(.{1,28}?\d.*?)[，,]\s*(.+)$", s)
    if m and len(m.group(2).strip()) >= 2:
        return m.group(1).strip(), m.group(2).strip()
    return _split_item(s)


def _split_kpi_desc(desc: str) -> tuple[str, str]:
    """KPI 说明拆成短标题 + 补充句；没有明显的「短标题，说明」结构时整段当说明。"""
    s = _clean(desc)
    if not s:
        return "", ""
    for sep in ("：", ":"):
        if sep in s:
            head, tail = s.split(sep, 1)
            if 1 < len(head.strip()) <= 16 and tail.strip():
                return head.strip(), tail.strip()
    for sep in ("，", ",", "；", ";"):
        if sep in s:
            head, tail = s.split(sep, 1)
            if 2 <= len(head.strip()) <= 16 and tail.strip():
                return head.strip(), tail.strip()
    return "", s


class _PanelColor(tuple):
    """带透明度的底板色：_rect 自动读取 alpha，用于宣传内容页的半透明玻璃卡片。"""

    alpha: float = 1.0

    def __new__(cls, rgb: tuple[int, int, int], alpha: float = 1.0):
        obj = super().__new__(cls, rgb)
        obj.alpha = float(alpha)
        return obj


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
    alpha: float = 1.0,
):
    """纯色/半透明底板：默认无描边；宣传内容页用半透明玻璃板叠在蒙版底图上，避免硬色块。"""
    # 用户明确反感在矩形/图片上额外叠纯色细线：小于等于 0.12in 的装饰条直接不画。
    if (h <= 0.12 and w >= 0.55) or (w <= 0.12 and h >= 0.55):
        return None
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
    if rounded:
        try:
            shp.adjustments[0] = min(0.5, max(0.01, radius))
        except Exception:  # noqa: BLE001
            pass
    shp.fill.solid()
    shp.fill.fore_color.rgb = _rgb(fill)
    eff_alpha = min(float(alpha), float(getattr(fill, "alpha", 1.0)))
    if eff_alpha < 0.999:
        try:
            fill_el = shp.fill._xPr.find(qn("a:solidFill"))
            clr = fill_el.find(qn("a:srgbClr")) if fill_el is not None else None
            if clr is not None:
                alpha_el = etree.SubElement(clr, qn("a:alpha"))
                alpha_el.set("val", str(int(max(0.0, min(1.0, eff_alpha)) * 100000)))
        except Exception:  # noqa: BLE001
            pass
    shp.line.fill.background()
    try:
        shp.shadow.inherit = False
    except Exception:  # noqa: BLE001
        pass
    return shp


def _clear_cell_border(cell) -> None:
    """清掉原生表格单元格四边线（改用交替底色分层，符合无描边要求）。"""
    tcPr = cell._tc.get_or_add_tcPr()
    tags = ("a:lnL", "a:lnR", "a:lnT", "a:lnB")
    for tag in tags:
        for old in tcPr.findall(qn(tag)):
            tcPr.remove(old)
    for idx, tag in enumerate(tags):
        ln = etree.Element(qn(tag))
        ln.set("w", "0")
        ln.set("cap", "flat")
        ln.set("cmpd", "sng")
        ln.set("algn", "ctr")
        etree.SubElement(ln, qn("a:noFill"))
        tcPr.insert(idx, ln)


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
        # R107：正文/卡片/标题里出现 s^2、b_m、e^(-t/T) 时也按可编辑上下标拆 run，
        # 不只限公式页，避免教学课件在卡片和表格里露出 ^ 与 _ 的源码符号。
        for seg, baseline in _math_segments(line):
            if not seg:
                continue
            run = p.add_run()
            run.text = seg
            run.font.name = font
            run.font.size = Pt(max(10.0, size * (0.72 if baseline else 1.0)))
            run.font.bold = bold
            run.font.italic = italic
            run.font.color.rgb = _rgb(color)
            rPr = run._r.get_or_add_rPr()
            if baseline:
                rPr.set("baseline", str(baseline))
            # 中文用 ea 字体：Cambria Math / Times New Roman 不含汉字时自动回退到微软雅黑
            ea = rPr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}ea")
            if ea is None:
                ea = etree.SubElement(rPr, "{http://schemas.openxmlformats.org/drawingml/2006/main}ea")
            ea.set("typeface", ea_font)
    return tb


_MATH_TOKEN_RE = re.compile(r"([_^])(?:\{([^{}]+)\}|\(([^()]*)\)|([^\s{}_^()]))")


def _math_segments(text: str) -> list[tuple[str, int]]:
    """把 `s^m` / `b_m` / `e^{-t/τ}` 拆成普通、上标、下标片段，保证公式在 PPT 内仍可编辑。"""
    raw = str(text or "")
    out: list[tuple[str, int]] = []
    pos = 0
    for m in _MATH_TOKEN_RE.finditer(raw):
        if m.start() > pos:
            out.append((raw[pos : m.start()], 0))
        body = m.group(2) if m.group(2) is not None else (m.group(3) if m.group(3) is not None else m.group(4))
        out.append((body or "", 30000 if m.group(1) == "^" else -25000))
        pos = m.end()
    if pos < len(raw):
        out.append((raw[pos:], 0))
    return out or [(raw, 0)]


def _math_text(
    slide,
    x: float,
    y: float,
    w: float,
    h: float,
    text: str,
    *,
    size: float = 30,
    color: tuple[int, int, int] = (17, 36, 56),
    bold: bool = False,
    align=PP_ALIGN.CENTER,
    anchor=MSO_ANCHOR.MIDDLE,
    spacing: float = 1.08,
    font: str = "Cambria Math",
):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    for li, line in enumerate(str(text or "").split("\n") or [""]):
        p = tf.paragraphs[0] if li == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = spacing
        for seg, baseline in _math_segments(line):
            if not seg:
                continue
            run = p.add_run()
            run.text = seg
            run.font.name = font
            run.font.size = Pt(max(10.0, float(size) * (0.72 if baseline else 1.0)))
            run.font.bold = bold
            run.font.color.rgb = _rgb(color)
            rPr = run._r.get_or_add_rPr()
            if baseline:
                rPr.set("baseline", str(baseline))
            ea = etree.SubElement(rPr, "{http://schemas.openxmlformats.org/drawingml/2006/main}ea")
            ea.set("typeface", "Microsoft YaHei")
    return tb


def _fit_cover(im: Image.Image, w: int, h: int, *, sharpen: bool = True) -> Image.Image:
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
    # 大图放大：小图逐级翻倍再落到目标尺寸，减少一步大倍数双线性拉伸的糊边
    scale = max(w / max(im.width, 1), h / max(im.height, 1))
    if sharpen and scale >= 2.4:
        # 低清网页图被大幅放大前，先在原尺寸轻降噪，压掉 JPEG 8×8 方块纹，再锐化边缘
        im = im.filter(ImageFilter.GaussianBlur(0.35))
    if scale >= 1.75:
        cur = im
        while cur.width * 2 < w and cur.height * 2 < h:
            cur = cur.resize((cur.width * 2, cur.height * 2), Image.Resampling.LANCZOS)
        out = cur.resize((w, h), Image.Resampling.LANCZOS)
    else:
        out = im.resize((w, h), Image.Resampling.LANCZOS)
    # 被放大的低清图做一档轻锐化，找回被双线性抹平的边缘细节；高分辨率原图不动
    if sharpen and scale > 1.15:
        radius = 1.1 + min(1.0, (scale - 1.0) * 0.45)
        percent = 74 if scale < 2.2 else 88
        out = out.filter(ImageFilter.UnsharpMask(radius=radius, percent=percent, threshold=2))
    return out


def _veil_mask(im: Image.Image, w: int, h: int, amount: float) -> Image.Image:
    """局部细节驱动的渐隐蒙版：平坦/低细节/易显糊的区域多压暗，主体清晰区保留。
    纯 Pillow 实现，先缩到 240px 算梯度能量，再平滑放大，避免噪声抖动。"""
    sw = 240
    sh = max(60, int(round(sw * h / max(w, 1))))
    gray = im.convert("L").resize((sw, sh), Image.Resampling.LANCZOS)
    gray = gray.filter(ImageFilter.GaussianBlur(1.1))
    edges = gray.filter(ImageFilter.FIND_EDGES)
    # FIND_EDGES 把画布外当黑色，直接在四周留出一圈亮边，反相后会让整张图的边框不被蒙版覆盖，
    # 成品会出现“白框 + 内嵌圆角矩形”的脏边；先裁掉外圈 2px 再放回原尺寸。
    edges = edges.crop((2, 2, sw - 2, sh - 2)).resize((sw, sh), Image.Resampling.BICUBIC)
    edges = edges.filter(ImageFilter.GaussianBlur(2.0))
    e = edges.point(lambda v: min(255, int(v * 10)))
    inv = ImageOps.invert(e)
    if amount < 0.999:
        inv = inv.point(lambda v: int(v * max(0.0, min(1.0, amount))))
    return inv.resize((w, h), Image.Resampling.BICUBIC)


def _vignette_mask(w: int, h: int, amount: float) -> Image.Image:
    """径向暗角蒙版：把四周和四角的低清瑕疵压进深色里，中心保持通透。"""
    sw, sh = 160, 90
    small = Image.new("L", (sw, sh), 0)
    px = small.load()
    for yy in range(sh):
        v = (yy / max(sh - 1, 1) - 0.5) * 2.0
        for xx in range(sw):
            u = (xx / max(sw - 1, 1) - 0.5) * 2.0
            d = (u * u + v * v * 0.82) ** 0.5
            t = max(0.0, min(1.0, (d - 0.52) / 0.62))
            px[xx, yy] = int(255 * amount * (t ** 1.7))
    return small.resize((w, h), Image.Resampling.BICUBIC)


def _darken_image(
    src: Path,
    dst: Path,
    *,
    side: str = "left",
    strength: int = 225,
    w: int = 2560,
    h: int = 1440,
    blur: int = 0,
    color: tuple[int, int, int] | None = None,
    color2: tuple[int, int, int] | None = None,
    span: float = 0.72,
    floor: float = 0.0,
    round_px: int = 0,
    bg: tuple[int, int, int] | None = None,
    crop_top: float = 0.0,
    veil: float = 0.0,
    vignette: float = 0.0,
    sharpen: bool = True,
    quality: int = 94,
) -> Path:
    """把图片按方向蒙版渐隐到指定底色：left/right/top/bottom/diag/all 六种遮罩。
    round_px > 0 时把圆角直接烘焙进图片（四角填 bg 色），供卡片内嵌照片使用，避免直角图片压住圆角卡片。
    crop_top > 0 时先裁掉画面上沿（用于封面去掉图源自带的新闻角标/台标）。
    veil > 0 时叠加“局部细节驱动”的渐变遮罩：低细节/易显糊的区域多压暗，主体清晰区保留；
    vignette > 0 时叠径向暗角；两者与方向蒙版用 screen 叠加，只做加法不削弱原有的托字渐变。"""
    try:
        im = _fit_cover(Image.open(src).convert("RGB"), w, h, sharpen=sharpen and not blur)
        if crop_top and crop_top > 0:
            cut = int(round(h * min(0.2, crop_top)))
            if cut > 0:
                im = im.crop((0, cut, w, h)).resize((w, h), Image.Resampling.LANCZOS)
        if blur:
            # 原 1600 宽下的模糊半径，放大到当前分辨率时按比例换算，保持虚化观感一致
            blur_px = max(1.0, float(blur) * w / 1600.0)
            im = im.filter(ImageFilter.GaussianBlur(radius=blur_px))

        def _amt(t: float) -> int:
            t = max(0.0, min(1.0, t))
            return int(max(0.0, min(1.0, floor + (1.0 - floor) * t)) * strength)

        if side in ("bottom", "top"):
            col = Image.new("L", (1, h), 0)
            sp = max(1.0, h * span)
            for y in range(h):
                if side == "bottom":
                    t = max(0.0, 1.0 - (h - y) / sp)
                else:
                    t = max(0.0, 1.0 - y / sp)
                col.putpixel((0, y), _amt(t))
            mask = col.resize((w, h))
        elif side == "diag":
            small = Image.new("L", (160, 90), 0)
            for yy in range(90):
                for xx in range(160):
                    d = (xx / 159.0) * 0.62 + (yy / 89.0) * 0.38
                    t = max(0.0, 1.0 - d / max(0.2, span + 0.06))
                    small.putpixel((xx, yy), _amt(t))
            mask = small.resize((w, h), Image.Resampling.BICUBIC)
        elif side == "left" or side == "right":
            row = Image.new("L", (w, 1), 0)
            sp = max(1.0, w * span)
            for x in range(w):
                if side == "left":
                    t = max(0.0, 1.0 - x / sp)
                else:
                    t = max(0.0, 1.0 - (w - x) / sp)
                row.putpixel((x, 0), _amt(t))
            mask = row.resize((w, h))
        else:
            mask = Image.new("L", (w, h), _amt(0.8))
        if veil > 0:
            mask = ImageChops.screen(mask, _veil_mask(im, w, h, max(0.0, min(1.0, veil))))
        if vignette > 0:
            mask = ImageChops.screen(mask, _vignette_mask(w, h, max(0.0, min(1.0, vignette))))
        c1 = color or (8, 12, 18)
        if color2 is None or side == "all":
            shade = Image.new("RGB", (w, h), c1)
        elif side in ("bottom", "top"):
            grad = Image.new("RGB", (1, h))
            for yy in range(h):
                t = yy / max(1, h - 1)
                if side == "top":
                    t = 1.0 - t
                grad.putpixel((0, yy), _mix(c1, color2, t))
            shade = grad.resize((w, h))
        elif side == "diag":
            small_g = Image.new("RGB", (160, 90))
            for yy in range(90):
                for xx in range(160):
                    t = (xx / 159.0) * 0.55 + (yy / 89.0) * 0.45
                    small_g.putpixel((xx, yy), _mix(c1, color2, max(0.0, min(1.0, t))))
            shade = small_g.resize((w, h), Image.Resampling.BICUBIC)
        else:
            grad = Image.new("RGB", (w, 1))
            for xx in range(w):
                t = xx / max(1, w - 1)
                if side == "right":
                    t = 1.0 - t
                grad.putpixel((xx, 0), _mix(c1, color2, t))
            shade = grad.resize((w, h))
        out = Image.composite(shade, im, mask)
        if round_px and round_px > 0:
            r = max(1, min(round_px, min(w, h) // 2))
            ss = 2
            m = Image.new("L", (w * ss, h * ss), 0)
            ImageDraw.Draw(m).rounded_rectangle([0, 0, w * ss - 1, h * ss - 1], radius=r * ss, fill=255)
            m = m.resize((w, h), Image.Resampling.LANCZOS)
            canvas = Image.new("RGB", (w, h), bg if bg is not None else (color or (8, 12, 18)))
            canvas.paste(out, (0, 0), m)
            out = canvas
        dst.parent.mkdir(parents=True, exist_ok=True)
        out.save(dst, format="JPEG", quality=max(80, min(97, int(quality))), subsampling=0, optimize=True)
        return dst
    except Exception:  # noqa: BLE001
        return src


def _gradient_plate(
    dst: Path,
    *,
    dark: tuple[int, int, int],
    primary: tuple[int, int, int],
    accent: tuple[int, int, int],
    variant: int = 0,
    w: int = 1600,
    h: int = 900,
) -> Path:
    """无照片时的影院感渐变底板：深色渐变 + 斜向柔光带，供内容页即兴轮换。"""
    try:
        sw, sh = 160, 90
        im = Image.new("RGB", (sw, sh))
        deep = _mix(dark, (0, 0, 0), 0.18)
        mid = _mix(dark, primary, 0.46)
        glow_color = _mix(primary, accent, 0.45)
        for y in range(sh):
            for x in range(0, sw):
                u = x / (sw - 1)
                v = y / (sh - 1)
                mode = variant % 3
                if mode == 0:
                    t = 0.12 + 0.72 * (u * 0.72 + v * 0.28)
                    band = 1.0 - abs((u * 0.75 + v * 0.25) - 0.78) / 0.34
                elif mode == 1:
                    t = 0.1 + 0.78 * v
                    band = 1.0 - abs((u * 0.35 + v * 0.65) - 0.82) / 0.36
                else:
                    t = 0.15 + 0.7 * ((1.0 - u) * 0.55 + v * 0.45)
                    band = 1.0 - abs((u * 0.55 + v * 0.45) - 0.2) / 0.34
                base = _mix(deep, mid, max(0.0, min(1.0, t)))
                g = max(0.0, band) ** 2
                px = _mix(base, glow_color, 0.22 * g)
                im.putpixel((x, y), px)
        im.resize((w, h), Image.Resampling.BICUBIC).save(dst, format="JPEG", quality=90)
        return dst
    except Exception:  # noqa: BLE001
        return dst


def _texture_background(
    dst: Path,
    *,
    top: tuple[int, int, int],
    bottom: tuple[int, int, int],
    glow: tuple[int, int, int],
    glow_alpha: float = 0.45,
    seed: int = 7,
    grain: float = 1.5,
    mottle: float = 2.2,
    glow_pos: tuple[float, float] = (0.24, 0.14),
    glow_size: float = 0.95,
    w: int = 1920,
    h: int = 1080,
) -> Path:
    """整套统一的轻肌理/渐变背景：细颗粒 + 低频纸感斑驳 + 柔光，不是纯色平涂。"""
    try:
        rng = np.random.default_rng(abs(int(seed)) % (2**32))
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        t = (yy / max(1, h - 1)) * 0.72 + (xx / max(1, w - 1)) * 0.28
        base = np.zeros((h, w, 3), dtype=np.float32)
        for c in range(3):
            base[..., c] = top[c] * (1 - t) + bottom[c] * t
        gx, gy = glow_pos
        dist = np.sqrt(((xx - w * gx) / w) ** 2 + ((yy - h * gy) / h) ** 2)
        g = np.clip(1 - dist / glow_size, 0, 1) ** 2 * glow_alpha
        for c in range(3):
            base[..., c] = base[..., c] * (1 - g) + glow[c] * g
        low = rng.normal(0, 1, (20, 32)).astype(np.float32)
        low_im = Image.fromarray(np.uint8(np.clip(low * 42 + 128, 0, 255))).resize((w, h), Image.Resampling.BICUBIC)
        low_arr = (np.asarray(low_im).astype(np.float32) - 128) / 42.0 * mottle
        fine = rng.normal(0, grain, (h, w)).astype(np.float32)
        base += (low_arr + fine)[..., None]
        vig = np.clip(((xx / w - 0.5) ** 2 + (yy / h - 0.5) ** 2), 0, 1)
        base -= vig[..., None] * 3.5
        out = Image.fromarray(np.uint8(np.clip(base, 0, 255)), "RGB")
        dst.parent.mkdir(parents=True, exist_ok=True)
        out.save(dst, format="JPEG", quality=93, optimize=True)
        return dst
    except Exception:  # noqa: BLE001
        return dst


def _promo_photo_background(
    dst: Path,
    src: Path,
    c1: tuple[int, int, int],
    c2: tuple[int, int, int],
    *,
    seed: int = 7,
    w: int = 1920,
    h: int = 1080,
) -> Path:
    """宣传类内容页统一底图：实景大图高斯虚化 + 双色渐变蒙版 + 细颗粒，整册同图同色系。"""
    try:
        rng = np.random.default_rng(abs(int(seed)) % (2**32))
        im = Image.open(src).convert("RGB")
        im = _fit_cover(im, w, h)
        im = im.filter(ImageFilter.GaussianBlur(18))
        photo = np.asarray(im).astype(np.float32)
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        u = xx / max(1, w - 1)
        v = yy / max(1, h - 1)
        t = np.clip(0.56 * u + 0.44 * v, 0, 1)[..., None]
        grad = np.array(c1, dtype=np.float32) * (1.0 - t) + np.array(c2, dtype=np.float32) * t
        # 保留约四分之一虚化实景的明暗层次，其余用主题渐变蒙版统一色调，白字始终可读。
        base = photo * 0.24 + grad * 0.80
        glow = np.clip(1.0 - np.sqrt(((u - 0.78) / 0.85) ** 2 + ((v - 0.16) / 0.72) ** 2), 0, 1) ** 2
        base += glow[..., None] * 15.0
        fine = rng.normal(0, 1.8, (h, w)).astype(np.float32)
        base += fine[..., None]
        vig = np.clip((u - 0.5) ** 2 + (v - 0.5) ** 2, 0, 1)
        base -= vig[..., None] * 10.0
        dst.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(np.uint8(np.clip(base, 0, 255)), "RGB").save(dst, format="JPEG", quality=92, optimize=True)
        return dst
    except Exception:  # noqa: BLE001
        return dst


def _chart_transparent(chart) -> None:
    """图表区透明无边框，让卡片底与统一肌理背景透出来，避免默认白底方框。"""
    try:
        cs = chart._chartSpace
        for old in cs.findall(qn("c:spPr")):
            cs.remove(old)
        spPr = etree.Element(qn("c:spPr"))
        etree.SubElement(spPr, qn("a:noFill"))
        ln = etree.SubElement(spPr, qn("a:ln"))
        etree.SubElement(ln, qn("a:noFill"))
        # c:spPr 必须排在 c:chart 之后、c:txPr 之前（若存在 txPr）
        idx = 0
        for i, child in enumerate(list(cs)):
            if child.tag in (qn("c:chart"),):
                idx = i + 1
        cs.insert(idx, spPr)
    except Exception:  # noqa: BLE001
        pass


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
    subject = extract_subject(template_query) or extract_subject(title)
    if subject:
        # 优先使用调用方从原始请求整理的 template_query（句式简单、不带模型自拟的
        # 「年度观察 / 产业全景」大题名），避免标题越长越容易搜到新闻信息图。
        head = re.split(r"[：:]", subject, 1)[0].strip()
        if len(head) >= 2:
            subject = head
        first_seg = re.split(r"\s+", subject, 1)[0].strip(" ：:·—-")
        if len(first_seg) >= 4 and not re.fullmatch(r"(?:19|20)\d{2}年?", first_seg):
            subject = first_seg
        # 去掉「产业全景 / 市场全景 / 年度图景 / 全览 / 解读」这类报告式后缀，检索时只保留主体，
        # 避免「新能源汽车市场全景」搜出产业链结构图、新闻信息图当封面。
        core = re.sub(
            r"(?:(?:产业|年度|发展|行业|市场)?(?:全景图?|全览|图景|概览|综述|盘点|解读|洞察|观察|大观|简介|报告|白皮书|指南|手册|图谱|结构图|梳理|一览)|旅游|旅行|参观|游览|游玩|出行|打卡)+$",
            "",
            subject,
        ).strip(" ：:·—-")
        if len(core) >= 2:
            subject = core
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


def resolve_web_images(
    pages: list[dict[str, Any]], title: str, template_query: str = "",
    *, subtitle: str = "", theme: str = "",
) -> list[dict[str, Any]]:
    """给每页计划并下载配图：写回 `page["_web_images"]`，返回下载清单。

    有显式 `![图注](img:检索词)` 时优先使用（卡片/KPI 每张卡可各有一个检索词；
    只有一个时同词多候选按 slot 偏移取不同图）；没有显式检索词时才用
    `_core_topic + 短页名/条目标题` 自动拼一个短查询，绝不拼整句长标题。

    R107：教学课堂讲解不自动配网图（留给公式/曲线/数据表）；教学与汇报类首尾页
    走简洁信息型，不再下载蒙版照片。宣传展示类的尾页单独取与封面不同的候选图。
    """
    teaching = _is_teaching_intent(title, subtitle, template_query, theme)
    simple_intent = _purpose_mode(title, subtitle, template_query, theme) == "simple"
    if teaching:
        for page in pages:
            page["_image_slots"] = 0
            page["_web_images"] = []
        return []
    topic = _core_topic(title, template_query)
    plan: list[tuple[int, int, str, bool, int]] = []
    for i, page in enumerate(pages):
        layout = str(page.get("layout") or "bullets")
        explicit = [str(f.get("query") or "").strip() for f in (page.get("web_figures") or []) if isinstance(f, dict) and str(f.get("query") or "").strip()]
        page_title = _clean(page.get("title"))
        short_title = re.split(r"[：:，,。；;]", page_title)[0].strip()[:12]
        # 简洁信息型：首尾/目录/公式/图表/表格页不需要网图；宣传型保留配图。
        if simple_intent and layout in ("cover", "toc", "closing", "section", "formula", "chart", "table"):
            page["_image_slots"] = 0
            page["_web_images"] = []
            continue
        if layout == "formula":
            page["_image_slots"] = 0
            page["_web_images"] = []
            continue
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
            # 左大图 + 右侧逐条数字条需要 1 张主图 + 每条 1 张配图；少一张都会出现
            # 前三条有图、最后一条只剩「04」色块的割裂，所以多备一张主图。
            counts = (len(items) + 1) if len(items) >= 3 else max(1, min(4, len(items)))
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
        elif layout == "kpi":
            hero_layout = len(items) >= 3 and counts == len(items) + 1
            if hero_layout:
                if len(explicit) >= counts:
                    page_plan.append((0, explicit[0], True, 0))
                    row_explicit = explicit[1:counts]
                else:
                    hero_q = f"{topic} {short_title}".strip() if short_title else topic
                    page_plan.append((0, hero_q, True, 0))
                    row_explicit = explicit
                shared = row_explicit[0] if len(row_explicit) == 1 else ""
                for idx, item in enumerate(items):
                    if idx < len(row_explicit):
                        q = row_explicit[idx]
                        cand_index = idx if len(row_explicit) == 1 else 0
                    elif shared:
                        q = shared
                        cand_index = idx
                    else:
                        q = _auto_query(topic, page_title, item, idx)
                        cand_index = idx
                    page_plan.append((idx + 1, q, prefer_land, cand_index))
            else:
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
        elif layout == "cards":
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
                if layout == "closing" and not explicit:
                    # 尾页用主题第二候选实拍图，避免与封面复用同一张；worker 里仍会按 digest 排除。
                    q = topic or title
                    cand_index = 1 + idx
                elif idx < len(explicit):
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
        # 整份 PPT 都优先挑实拍图：跳过标题带销量/报告/排名/洞察等统计图信息图的候选；
        # 只有完全找不到实拍候选时才允许回退，避免信息图里的小字破坏版面。
        avoid_info = True
        for attempt in range(4):
            with lock:
                exclude = set(used)
            got = get_web_image(
                query, index=base_index + attempt, exclude=exclude, prefer_landscape=land,
                avoid_infographic=avoid_info, photo_only=True,
            )
            if not got and topic and query != topic:
                # 显式检索词被搜索引擎误拆或没有相关标题时，退回核心主题再取一次，
                # 宁可换成主题相关的通用照片，也不塞进同字不同义的无关素材。
                got = get_web_image(
                    topic, index=base_index + attempt, exclude=exclude, prefer_landscape=land,
                    avoid_infographic=avoid_info, photo_only=True,
                )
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
    # 封面自动检索偶尔被搜索源限流/过滤，若首图页为空但内页已取到可用主题图，
    # 借用第一张给封面，避免整页封面退化成只有文字的纯色块。
    # 简洁信息型首尾页本来就不用照片，不做借用，避免无端给封面塞图。
    if (not simple_intent) and pages and str(pages[0].get("layout") or "") == "cover" and not pages[0].get("_web_images"):
        for _p in pages[1:]:
            _ims = _p.get("_web_images") or []
            if _ims:
                pages[0]["_web_images"] = [_ims[0]]
                break
    return manifest


# ---------------------------------------------------------------------------
# 各版式绘制
# ---------------------------------------------------------------------------


#: R106 自动风格家族：用户不点名风格时，不再全册固定深色影院。
#: R107：family 增加 `template`（film=影像蒙版型首尾页 / simple=简洁信息型首尾页）；
#: 教学课堂讲解固定落 `classroom_blue`（蓝色基调、简洁信息型，可用公式/图表/数据页）。
_AUTO_STYLES: dict[str, dict[str, Any]] = {
    "classroom_blue": {
        "label": "学院蓝·教学讲解",
        "axes": {
            "toc": 4, "cards": 3, "mask": "roundRect", "palette": "cool", "surface": "sky",
            "density": "balanced", "radius": "soft", "texture": "grain", "border": "none", "badge": "box",
        },
        "cinematic": False,
        "template": "simple",
        "card_pool": (3, 6, 4, 0),
        "toc_pool": (4, 6, 8),
        "palette_lock": {
            "primary": (39, 103, 151),
            "dark": (17, 36, 56),
            "accent": (39, 103, 151),
            "bg": (247, 250, 253),
            "tint": (222, 235, 245),
            "ink": (17, 36, 56),
            "muted": (74, 100, 124),
        },
        "ink": (17, 36, 56),
        "muted": (74, 100, 124),
    },
    "ivory_ink": {
        "label": "宣纸国风",
        "axes": {
            "toc": 4, "cards": 3, "mask": "round1Rect", "palette": "earth", "surface": "ivory",
            "density": "balanced", "radius": "soft", "texture": "grain", "border": "none", "badge": "box",
        },
        "cinematic": False,
        "template": "film",
        "card_pool": (3, 6, 4, 0),
        "toc_pool": (4, 6, 8),
        "ink": (38, 32, 26),
        "muted": (100, 90, 78),
    },
    "cool_midnight": {
        "label": "深蓝影像",
        "axes": {
            "toc": 4, "cards": 4, "mask": "roundRect", "palette": "cool", "surface": "paper",
            "density": "compact", "radius": "soft", "texture": "grain", "border": "none", "badge": "box",
        },
        "cinematic": True,
        "template": "film",
        "card_pool": (4, 6, 3, 10),
        "toc_pool": (4, 6, 8),
    },
    "sage_mist": {
        "label": "青绿留白",
        "axes": {
            "toc": 6, "cards": 4, "mask": "ellipse", "palette": "earth", "surface": "sage",
            "density": "airy", "radius": "round", "texture": "grain", "border": "none", "badge": "dot",
        },
        "cinematic": False,
        "template": "film",
        "card_pool": (4, 2, 6),
        "toc_pool": (6, 8, 4),
        "ink": (24, 40, 34),
        "muted": (88, 106, 96),
    },
    "warm_sand": {
        "label": "暖砂杂志",
        "axes": {
            "toc": 8, "cards": 2, "mask": "round2SameRect", "palette": "warm", "surface": "sand",
            "density": "balanced", "radius": "round", "texture": "grain", "border": "none", "badge": "box",
        },
        "cinematic": False,
        "template": "film",
        "card_pool": (2, 6, 4, 0),
        "toc_pool": (8, 6, 4),
        "ink": (44, 34, 26),
        "muted": (112, 94, 78),
    },
    "paper_swiss": {
        "label": "纸白网格",
        "axes": {
            "toc": 8, "cards": 3, "mask": "rect", "palette": "mono", "surface": "paper",
            "density": "compact", "radius": "sharp", "texture": "grain", "border": "none", "badge": "box",
        },
        "cinematic": False,
        "template": "simple",
        "card_pool": (3, 0, 4, 6),
        "toc_pool": (8, 4, 6),
        "ink": (24, 28, 34),
        "muted": (96, 100, 106),
    },
    "blush_editorial": {
        "label": "柔粉画报",
        "axes": {
            "toc": 6, "cards": 6, "mask": "roundRect", "palette": "warm", "surface": "blush",
            "density": "airy", "radius": "soft", "texture": "grain", "border": "none", "badge": "dot",
        },
        "cinematic": False,
        "template": "film",
        "card_pool": (6, 4, 2),
        "toc_pool": (6, 8, 4),
        "ink": (48, 32, 30),
        "muted": (118, 92, 88),
    },
}

#: 教学课堂讲解：按用途优先命中蓝色简洁模板，不靠题材词表。
_TEACHING_INTENT_KEYS = (
    "教学", "课堂", "讲课", "课件", "讲义", "教案", "备课", "微课", "说课", "习题", "例题",
    "定理", "公式", "推导", "考研", "复习课", "期末复习", "知识点", "课程", "教材", "实验课", "题解", "培训",
)
#: 明确的“授课/讲义”信号优先于“汇报/总结”等工作用途词。
_TEACHING_STRONG_KEYS = (
    "课堂", "讲课", "课件", "讲义", "教案", "备课", "微课", "说课", "习题", "例题",
    "定理", "公式", "推导", "复习课", "期末复习", "知识点", "教材", "实验课", "题解",
)
_REPORT_INTENT_KEYS = (
    "汇报", "总结", "方案", "计划", "述职", "复盘", "经营", "财务", "营销", "运营",
    "工作", "管理", "企业", "商业", "答辩", "开题", "中期", "调研", "研究报告", "分析报告", "学术",
)
_FILM_INTENT_KEYS = (
    "宣传", "推广", "推介", "文旅", "旅游", "导览", "校园讲解", "讲解员", "展馆", "展览",
    "活动", "招新", "招生", "形象", "城市名片", "发布会", "路演",
)


def _intent_haystack(title: str, subtitle: str, template_query: str, theme: str = "") -> str:
    return " ".join(str(x) for x in (title, subtitle, template_query, theme) if x).lower()


def _is_teaching_intent(title: str, subtitle: str = "", template_query: str = "", theme: str = "") -> bool:
    hay = _intent_haystack(title, subtitle, template_query, theme)
    if any(k.lower() in hay for k in _FILM_INTENT_KEYS):
        return False
    strong = any(k.lower() in hay for k in _TEACHING_STRONG_KEYS)
    report = any(k.lower() in hay for k in _REPORT_INTENT_KEYS)
    if report:
        # 「教学工作总结/课堂质量汇报」是工作汇报，不是讲课；只有 template_query 明确点出
        # 课件/讲义/教案等授课产物时，才把同时带汇报词的稿子按教学课件处理。
        tq = str(template_query or "").lower()
        explicit_courseware = any(k in tq for k in ("课件", "讲义", "教案", "课堂讲解", "教学课件", "微课", "说课", "习题课"))
        return bool(explicit_courseware and strong)
    return strong or any(k.lower() in hay for k in _TEACHING_INTENT_KEYS)


def _purpose_mode(title: str, subtitle: str = "", template_query: str = "", theme: str = "") -> str:
    """按用途/听众区分首尾页：宣传导览用蒙版影像，教学/汇报用简洁信息型。"""
    hay = _intent_haystack(title, subtitle, template_query, theme)
    if any(k.lower() in hay for k in _FILM_INTENT_KEYS):
        return "film"
    if any(k.lower() in hay for k in _TEACHING_INTENT_KEYS):
        return "simple"
    if any(k.lower() in hay for k in _REPORT_INTENT_KEYS):
        return "simple"
    return ""


_AUTO_STYLE_ROUTES: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    (("天安门", "故宫", "长城", "颐和园", "古建筑", "古建", "非遗", "陶瓷", "三星堆", "敦煌", "莫高窟", "书法", "国画", "皇家", "明清", "中轴线"), ("ivory_ink", "warm_sand", "sage_mist")),
    (("新能源", "电动汽车", "芯片", "航天", "探月", "火箭", "卫星", "量子", "人工智能", "机器人", "高铁", "复兴号", "港珠澳", "大桥", "潜艇", "光伏", "风电", "储能", "5G", "通信"), ("cool_midnight", "sage_mist")),
    (("咖啡", "茶", "美食", "菜", "烘焙", "酿酒", "小吃", "水果", "农业", "乡村", "普洱"), ("warm_sand", "sage_mist", "blush_editorial", "ivory_ink")),
    (("熊猫", "江豚", "动物", "生态", "国家公园", "森林", "湿地", "海洋", "植物", "鸟", "自然", "保护区"), ("sage_mist", "cool_midnight", "ivory_ink")),
    (("历史", "文化", "博物馆", "遗址", "古镇", "寺", "塔", "民俗", "传统", "文明", "考古", "园林", "旅行", "旅游", "城市", "建筑"), ("ivory_ink", "warm_sand", "blush_editorial", "sage_mist")),
    (("科技", "数据", "金融", "软件", "互联网", "工程", "制造", "电力", "汽车", "手机", "电脑", "算法"), ("cool_midnight", "sage_mist", "ivory_ink")),
)

#: 宣传影像型蒙版渐变：借鉴 color5 CSS 渐变（#2d3f7a→#4a63c8→#8ec5c8）与
#: uigradients / grabient 的落日橙、莓果紫、松石绿、深海蓝等组合，压深以保证白字可读。
_FILM_MASK_GRADIENTS: tuple[tuple[str, tuple[int, int, int], tuple[int, int, int]], ...] = (
    ("群青湖蓝", (24, 38, 84), (30, 96, 122)),
    ("松石绿", (12, 62, 60), (24, 112, 100)),
    ("落日渐橙", (86, 40, 26), (146, 74, 32)),
    ("莓果紫", (68, 24, 66), (126, 42, 96)),
    ("酒红", (78, 22, 36), (138, 44, 52)),
    ("深海蓝", (16, 38, 56), (32, 82, 112)),
    ("橄榄", (42, 50, 28), (88, 100, 52)),
    ("玫瑰豆沙", (92, 32, 56), (150, 68, 90)),
    ("铜棕", (62, 42, 34), (118, 82, 56)),
    ("森林绿", (20, 50, 34), (46, 104, 66)),
    ("午夜蓝", (20, 30, 46), (42, 68, 92)),
    ("暖琥珀", (84, 48, 20), (140, 86, 30)),
)


def _film_mask_pairs(seed: int) -> tuple[tuple[tuple[int, int, int], tuple[int, int, int]], tuple[tuple[int, int, int], tuple[int, int, int]]]:
    """按主题哈希为封面/尾页取两组不同的渐变色对；同一册内不重复，也不再用灰黑蒙版。"""
    n = len(_FILM_MASK_GRADIENTS)
    a = seed % n
    b = (seed // 7 + 5) % n
    if b == a:
        b = (b + 1) % n
    p1 = (_FILM_MASK_GRADIENTS[a][1], _FILM_MASK_GRADIENTS[a][2])
    p2 = (_FILM_MASK_GRADIENTS[b][1], _FILM_MASK_GRADIENTS[b][2])
    return p1, p2


def _film_geom(variant: int) -> dict[str, Any]:
    """宣传影像型首尾页的四种全幅蒙版构图：左渐变/底渐变/斜向渐变/右渐变。
    仍然保持全幅图 + 方向蒙版 + 白字，但文字位置、对齐与蒙版方向随主题轮换，不再一稿一样。"""
    v = int(variant) % 4
    if v == 1:  # 底部升起渐变：上方保留完整画面，标题压在下方
        return {
            "side": "bottom", "span": 0.86, "strength": 232, "align": PP_ALIGN.LEFT,
            "x": M, "w": W - 2 * M, "kicker_y": 3.78, "title_y": 4.18, "title_h": 1.62,
            "sub_y": 5.94, "sub_w": 9.4,
        }
    if v == 2:  # 左下到右上的斜向渐变：标题放在左下，留出右上画面
        return {
            "side": "diag", "span": 0.76, "strength": 230, "align": PP_ALIGN.LEFT,
            "x": M, "w": W - 2 * M - 0.6, "kicker_y": 2.68, "title_y": 3.10, "title_h": 1.82,
            "sub_y": 5.18, "sub_w": 8.8,
        }
    if v == 3:  # 右侧渐变：文字右对齐放在右侧，画面主体留在左侧
        right_w = 9.2
        return {
            "side": "right", "span": 0.72, "strength": 228, "align": PP_ALIGN.RIGHT,
            "x": W - M - right_w, "w": right_w, "kicker_y": 1.74, "title_y": 2.18, "title_h": 1.9,
            "sub_y": 4.26, "sub_w": 8.3,
        }
    return {  # v == 0 左侧渐变：经典左对齐
        "side": "left", "span": 0.72, "strength": 228, "align": PP_ALIGN.LEFT,
        "x": M, "w": 10.4, "kicker_y": 1.74, "title_y": 2.18, "title_h": 1.9,
        "sub_y": 4.26, "sub_w": 8.6,
    }


def _pick_auto_style(title: str, subtitle: str, template_query: str, theme: str = "") -> str:
    """按用途与题材语义选风格候选池，再用标题哈希在池内轮换；教学固定蓝色简洁模板。"""
    if _is_teaching_intent(title, subtitle, template_query, theme):
        return "classroom_blue"
    hay = _intent_haystack(title, subtitle, template_query, theme)
    if any(k.lower() in hay for k in _REPORT_INTENT_KEYS):
        return "paper_swiss"
    pool: tuple[str, ...] = ("ivory_ink", "cool_midnight", "sage_mist", "warm_sand", "blush_editorial")
    for keywords, candidates in _AUTO_STYLE_ROUTES:
        if any(k.lower() in hay for k in keywords):
            pool = candidates
            break
    seed = int(hashlib.sha1(f"{title}|{subtitle}|{template_query}".encode("utf-8")).hexdigest()[:8], 16)
    return pool[seed % len(pool)]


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
        # 自动模式（用户没点名风格）不能把 15 个基因完全随机拼：部分旧变体是整屏色块/半屏暗板，
        # 恰好撞上就非常难看。这里把封面/目录/卡片限定在已经验证干净的变体池里轮换，
        # 仍然按主题哈希各不相同，但彻底避开“大板块、大空洞、满屏色块”的坑。
        self._variant_pools: dict[str, tuple[int, ...]] = {}
        self.purpose_mode = _purpose_mode(self.title, self.subtitle, self.template_query, theme)
        self._auto_family: dict[str, Any] | None = None
        self._auto_family_key = ""
        explicit_known_family = bool(style and style in _AUTO_STYLES)
        # R107：教学/汇报类即使模型自作主张塞了自动基因组串，也回落到用途对应的简洁家族
        # （教学=学院蓝、汇报=纸白网格），不锁死在模型临时拼的配色里。
        _is_simple_route = self.purpose_mode == "simple" and "=" in str(style or "") and not explicit_known_family
        if not style or explicit_known_family or _is_simple_route:
            # R106：自动模式按题材选择风格家族，不再全册固定同一种影院深色。
            # R107：显式点名 classroom_blue / paper_swiss 时也按家族模板走。
            family_key = style if explicit_known_family and not _is_simple_route else _pick_auto_style(self.title, self.subtitle, self.template_query, theme)
            family = _AUTO_STYLES[family_key]
            _auto_axes = dict(self.dna.get("axes") or {})
            _auto_axes.update(family["axes"])
            _auto_axes["cover"] = 1
            _auto_axes["closing"] = 1
            # 标题统一左对齐，去掉页眉小色条（用户明确反感乱加小短条）。
            _auto_axes["title_align"] = "left"
            _auto_axes["accent"] = "none"
            _auto_axes["header"] = "plain"
            _auto_axes["border"] = "none"
            # 除用户明确点名形状基因外，图片/卡片只用矩形、圆角矩形、椭圆系。
            if _auto_axes.get("mask") not in _ALLOWED_MASKS:
                _auto_axes["mask"] = "roundRect"
            self.axes = _auto_axes
            self.dna = {**self.dna, **_auto_axes, "axes": dict(_auto_axes)}
            self.dna["genome"] = ",".join(f"{k}={_auto_axes[k]}" for k in _auto_axes)
            self.dna["id"] = family_key
            self.dna["label"] = f"自动风格·{family['label']}"
            self.dna["preset"] = str(family["label"])
            self._variant_pools = {
                "cards": tuple(family.get("card_pool") or ()),
                "toc": tuple(family.get("toc_pool") or ()),
            }
            self._auto_family = family
            self._auto_family_key = family_key
        else:
            self.axes = dict(self.dna.get("axes") or {})
            if self.axes.get("mask") not in _ALLOWED_MASKS:
                self.axes["mask"] = "roundRect"
        self.style = str(self.dna.get("id") or "dynamic")
        self.preset = str(self.dna.get("preset") or "")
        self.genome = str(self.dna.get("genome") or "")
        # 首尾页按用途分型：宣传/文旅/校园导览走影像蒙版；教学/汇报走简洁信息型。
        # 自动风格家族可覆盖用途默认；两者冲突时教学/汇报/宣传的明确用途优先。
        family_tpl = str((self._auto_family or {}).get("template") or "")
        if self.purpose_mode == "simple":
            self.template_mode = "simple"
        elif self.purpose_mode == "film":
            self.template_mode = "film"
        else:
            self.template_mode = family_tpl or "film"
        # 宣传/文旅/导览类：首尾页与中间页统一走蒙版影像语汇（教学/汇报仍为简洁信息型）。
        self._is_promo = bool(self.purpose_mode == "film" and self.template_mode == "film")

        pal = palette_from_image(self.cover_img["path"]) if self.cover_img else None
        if not pal:
            pal = hash_palette(f"{self.title}|{self.subtitle}|{self.template_query}|{theme}")
        pal = _palette_axis(pal, str(self.axes.get("palette") or "photo"), f"{self.title}|{self.template_query}|{self._seed}")
        surface = str(self.axes.get("surface") or "")
        if surface in _SURFACES:
            s_bg, s_tint = _SURFACES[surface]
            # 取图暗色底仍保留取图 palette 的层次；surface 只重设浅底与浅色板。
            pal = {**pal, "bg": s_bg, "tint": s_tint}
        if self._auto_family and self._auto_family.get("palette_lock"):
            pal = {**pal, **self._auto_family["palette_lock"]}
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
        # 影院模式：cover=1/3/4/8/12/13 这类深色全幅视觉封面，中间页与结尾也必须沿用深色影像语汇，
        # 否则浅色卡片会与封面割裂。浅色封面预设仍保持原来的编辑式浅底。
        self.cover_kind = int(self.dna.get("cover", 0))
        # R107：简洁信息型（教学/汇报）不做影院深底与蒙版首尾页；中间页统一轻肌理浅底。
        if self.template_mode == "simple":
            self.cinematic = False
        elif self.purpose_mode == "film":
            # R109：宣传类即使自动落到浅色家族，中间页也改为统一虚化实景+彩色渐变蒙版+半透明玻璃卡片。
            self.cinematic = True
        else:
            self.cinematic = bool(self._auto_family.get("cinematic")) if self._auto_family else True
        if self._is_promo:
            self.text_scale = max(1.06, self.text_scale * 1.06)
        self._content_seq = 0
        self._texture_bg_cache: Path | None = None
        self._promo_bg_cache: Path | None = None
        self._pool_imgs: list[Path] = []
        for p in pages:
            for im in self.imgs(p):
                if im not in self._pool_imgs:
                    self._pool_imgs.append(im)
        if self.cinematic:
            self.tint = _mix(self.dark, self.primary, 0.28)
            self.ink = (244, 249, 252)
            self.muted = (188, 205, 218)
            self.line = _mix(self.primary, self.dark, 0.22)
        else:
            if self._auto_family:
                self.ink = tuple(self._auto_family.get("ink") or self.ink)
                self.muted = tuple(self._auto_family.get("muted") or self.muted)
            self.line = _mix(self.primary, self.bg, 0.78)
        # R108：宣传影像型不再固定左侧灰黑蒙版。四个全幅构图按主题哈希轮换，
        # 封面/尾页各取一组不同的彩色渐变蒙版（来源见 _FILM_MASK_GRADIENTS）。
        self._film_cover_variant = self._seed % 4
        self._film_closing_variant = (self._film_cover_variant + 2) % 4
        self.mask_pair_cover, self.mask_pair_closing = _film_mask_pairs(self._seed)
        if self._is_promo:
            # 中间页蒙版、卡片、强调色使用同一组双色，避免青绿底图上残留棕红旧主题色。
            _m1, _m2 = self.mask_pair_cover
            self.dark = _m1
            self.primary = _mix(_m1, _m2, 0.55)
            self.accent = _mix(_m2, (255, 255, 255), 0.26)
            self.tint = _m2
            self.line = _mix(self.primary, self.dark, 0.2)
        self._header_seq = 0
        self._layout_seq: dict[str, int] = {"toc": 0, "cards": 0, "closing": 0}
        self.used_variants: list[dict[str, Any]] = []

    def variant_for(self, key: str, base: int) -> int:
        """同一份演示文稿内，同类型页面按互质步长轮换构图，避免多页长得一模一样。"""
        ordinal = self._layout_seq.get(key, 0)
        self._layout_seq[key] = ordinal + 1
        pool = self._variant_pools.get(key) or ()
        if pool:
            eff = int(pool[ordinal % len(pool)])
            self.used_variants.append({"kind": key, "base": int(base), "ordinal": ordinal, "effective": eff})
            return eff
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
        """R107：卡片底板一律无描边、无顶部/侧边色条；影院模式统一换成深色玻璃板。"""
        if self.cinematic:
            _rect(slide, x, y, w, h, self._panel_fill(0.25), rounded=rounded, radius=self.r(0.06))
            return None
        _rect(slide, x, y, w, h, fill, rounded=rounded, radius=self.r(0.065))
        return None

    def _panel_fill(self, t: float = 0.25):
        """内容卡底板：教学蓝色用轻蓝白卡片；宣传影像型返回带透明度的深色玻璃板，透出底图蒙版。"""
        if self.cinematic:
            k = max(0.0, min(0.6, (float(t) - 0.20) * 2.3))
            if self._is_promo:
                # 卡片颜色直接取内容页统一蒙版的双色，避免与主题渐变底图撞色成突兀的异色方块。
                c1, c2 = self.mask_pair_cover
                col = _mix(c1, c2, 0.28 + k * 0.24)
                return _PanelColor(col, 0.74 if float(t) < 0.32 else 0.80)
            return _mix(self.dark, self.primary, 0.20 + k * 0.28)
        if self._auto_family_key == "classroom_blue":
            return _mix(self.tint, (255, 255, 255), 0.72 if float(t) < 0.32 else 0.58)
        return _mix(self.tint, (255, 255, 255), t)

    def _panel_line(self) -> tuple[int, int, int]:
        return _mix(self.primary, (255, 255, 255), 0.22) if self.cinematic else self.line

    def _nest_pic(self, slide, src: Path, dst: Path, x: float, y: float, w: float, h: float, *,
                  side: str = "bottom", strength: int = 205, color: tuple[int, int, int],
                  round_in: float = 0.10) -> None:
        """卡片内嵌照片：按目标矩形真实比例烘焙圆角（四角填卡片底色）+ 方向渐隐，图片不再压住卡片圆角与描边。"""
        pw = 2000
        ph = max(280, int(round(pw * h / max(w, 0.01))))
        rp = max(6, int(round(round_in / max(w, 0.01) * pw)))
        img = _darken_image(
            src, dst, side=side, strength=strength, color=color, w=pw, h=ph, round_px=rp, bg=color,
            veil=0.28, vignette=0.24, quality=93,
        )
        _add_pic_cover(slide, img, x, y, w, h)

    def _textured_bg_path(self) -> Path:
        """R107：整套统一的渐变+细颗粒纸感背景，深浅模式各一张，不再逐页轮换照片或平涂纯色。"""
        if self._texture_bg_cache is not None and self._texture_bg_cache.is_file():
            return self._texture_bg_cache
        if self._is_promo:
            if self._promo_bg_cache is not None and self._promo_bg_cache.is_file():
                return self._promo_bg_cache
            cover_path = Path(self.cover_img["path"]) if self.cover_img else None
            src = next((p for p in self._pool_imgs if p != cover_path), None) or cover_path
            if src and Path(src).is_file():
                c1, c2 = self.mask_pair_cover
                promo = _promo_photo_background(
                    self.tmp / "deck_promo_bg.jpg", Path(src), c1, c2,
                    seed=self._seed % 997 + 13,
                )
                if promo and Path(promo).is_file():
                    self._promo_bg_cache = promo
                    self._texture_bg_cache = promo
                    return promo
        dst = self.tmp / "deck_texture_bg.jpg"
        if self.cinematic:
            path = _texture_background(
                dst,
                top=_mix(self.dark, (5, 10, 14), 0.32),
                bottom=_mix(self.dark, self.primary, 0.24),
                glow=_mix(self.primary, self.accent, 0.36),
                glow_alpha=0.34,
                seed=self._seed % 997 + 11,
                grain=1.5,
                mottle=2.3,
                glow_pos=(0.76, 0.18),
                glow_size=0.95,
            )
        else:
            top = self.bg
            bottom = _mix(self.bg, self.tint, 0.86)
            glow = (255, 255, 255) if self._auto_family_key != "classroom_blue" else _mix((255, 255, 255), self.tint, 0.18)
            path = _texture_background(
                dst,
                top=top,
                bottom=bottom,
                glow=glow,
                glow_alpha=0.58,
                seed=self._seed % 997 + 7,
                grain=1.35,
                mottle=1.9,
                glow_pos=(0.22, 0.10),
                glow_size=1.15,
            )
        if path and path.is_file():
            self._texture_bg_cache = path
        return path

    def _content_bg_path(self, seq: int) -> Path:
        """兼容旧调用：内容页统一走同一张肌理底，不再按奇偶页轮换。"""
        return self._textured_bg_path()

    def _card_pic(self, slide, src: Path, x: float, y: float, w: float, h: float) -> None:
        """卡片缩略图：只允许矩形/圆角矩形/椭圆系蒙版，绝不加描边。"""
        mask = str(self.axes.get("mask") or "rect")
        if mask not in _ALLOWED_MASKS:
            mask = "rect"
        if mask and mask != "rect":
            got = add_masked_picture(slide, str(src), x, y, w, h, mask=mask, radius=self.r(0.08), border=None)
            if got is not None:
                return
        _add_pic_cover(slide, src, x, y, w, h)

    def _draw_texture(self, slide) -> None:
        """旧版网格/点阵/斜线会凭空加一堆形状细线，R107 起由整页肌理底图统一负责。"""
        return None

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
        default_bg = (bg is None or bg == self.bg)
        color = (self.dark if self.cinematic else self.bg) if default_bg else (bg or self.bg)
        _set_bg(slide, color)
        # R107：内容页统一铺一张属于整套幻灯片的肌理/渐变底图，不再逐页换底、也不平涂纯色。
        if default_bg:
            plate = self._textured_bg_path()
            if plate and Path(plate).is_file():
                _add_pic_cover(slide, plate, 0, 0, W, H)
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
        dark_page = bool(light or self.cinematic)
        color = (255, 255, 255) if dark_page else self.ink
        sub_color = (210, 224, 234) if dark_page else self.muted
        x = M
        align = self.title_align
        mark_x = M
        if align == PP_ALIGN.RIGHT:
            mark_x = W - M - 1.35
        elif align == PP_ALIGN.CENTER:
            mark_x = W / 2 - 0.675
        if self.header_mode == "number" and dark_page and self.title_align_mode == "left":
            _text(slide, M - 0.04, y - 0.06, 0.9, 0.9, f"{self._header_seq:02d}", size=38, color=_mix(self.accent, (255, 255, 255), 0.2), bold=True)
            x = M + 0.88
            w = max(3.0, w - 0.88)
            self._header_mark(slide, M, y + 0.8)
        else:
            self._header_mark(slide, mark_x, y)
        if self.header_mode == "band" and not dark_page:
            band_x = M - 0.18 if align == PP_ALIGN.LEFT else M - 0.18
            _rect(slide, band_x, y + 0.2, min(w + 0.36, W - 2 * M + 0.36), 0.98 if subtitle else 0.72, _mix(self.tint, self.bg, 0.25), rounded=True, radius=self.r(0.08))
        elif self.header_mode == "rule" and not dark_page:
            _rect(slide, M, y + 1.36, W - 2 * M, 0.016, self.line)
        title_y = y + 0.18
        title_w = w if align != PP_ALIGN.LEFT else w
        tx = x
        if align == PP_ALIGN.CENTER:
            tx = M
            title_w = W - 2 * M
        elif align == PP_ALIGN.RIGHT:
            tx = W - M - title_w
        if self._is_promo:
            _t_base = 30 if len(title) <= 14 else (25 if len(title) <= 17 else 22)
        else:
            _t_base = 27 if len(title) < 22 else 23
        _text(slide, tx, title_y, title_w, 0.76, title, size=_t_base * self.text_scale, color=color, bold=True, align=align)
        if subtitle:
            # 副标题必须保持单行：按可用英寸宽度自适应字号，仍放不下时用省略号收尾，
            # 不再让文字在文本框边界被硬切掉半句。
            def _vlen(s: str) -> float:
                return sum(1.0 if ord(ch) > 127 else 0.56 for ch in s)

            sub_text = subtitle.strip().rstrip("…").rstrip("，,。；;：:、 ")
            sub_size = 15.0 if self._is_promo else 13.5
            capacity = title_w * 72.0 / sub_size * 0.90
            if _vlen(sub_text) > capacity:
                sub_size = max(10.5, sub_size * capacity / max(_vlen(sub_text), 1.0))
                capacity = title_w * 72.0 / sub_size * 0.90
            if _vlen(sub_text) > capacity:
                sub_text = sub_text.rstrip("，,。；;：:、 ")
                while len(sub_text) > 4 and _vlen(sub_text) > max(6.0, capacity - 1.2):
                    sub_text = sub_text[:-1]
                sub_text = sub_text.rstrip("，,。；;：:、 ") + "…"
            _text(slide, tx, y + 0.9, title_w, 0.54, sub_text, size=sub_size, color=sub_color, align=align, spacing=1.12)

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
            _text(slide, 7.22, 1.5, 5.2, 0.32, kicker.upper()[:26], size=10.5, color=_mix(acc, light_text, 0.35), bold=True)
            _text(slide, 7.2, 2.02, 5.4, 2.1, wrap_title(), size=size, color=light_text, bold=True, spacing=1.08)
            if self.subtitle:
                _text(slide, 7.22, 4.3, 5.2, 0.86, self.subtitle, size=14, color=soft, spacing=1.15)
            return

        if variant == 4:  # 上图 + 底部文带
            slide = self.new_slide(dark)
            if img0:
                _add_pic_cover(slide, img0, 0, 0, W, 4.55)
            else:
                _rect(slide, 0, 0, W, 4.55, _mix(dark, self.primary, 0.35))
            _rect(slide, 0, 4.55, W, H - 4.55, _mix(dark, self.primary, 0.2))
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
            if img0:
                _rect(slide, 7.9, 1.12, 4.92, 4.92, _mix(self.primary, self.bg, 0.82), rounded=True, radius=0.5)
                _add_pic_cover(slide, img0, 7.65, 0.95, 4.9, 5.5)
            _text(slide, M, 1.72, 6.0, 0.34, kicker.upper()[:26], size=10.5, color=self.primary, bold=True)
            _text(slide, M, 2.16, 6.45, 2.1, wrap_title(), size=size, color=self.ink, bold=True, spacing=1.08)
            if self.subtitle:
                _text(slide, M, 4.42, 6.2, 0.84, self.subtitle, size=14, color=self.muted, spacing=1.18)
            return

        if variant == 7:  # 拱形图录
            slide = self.new_slide(self.bg)
            _rect(slide, 0.62, 0.94, 6.85, 5.98, self.tint)
            if img0:
                _add_pic_cover(slide, img0, 7.72, 0.86, 4.98, 5.96)
                _rect(slide, 7.72, 0.86, 0.1, 5.96, self.primary)
            _text(slide, 0.98, 1.26, 5.8, 0.32, kicker.upper()[:26], size=10.5, color=self.primary, bold=True)
            _text(slide, 0.96, 1.7, 5.95, 2.4, wrap_title(), size=size + 2, color=self.ink, bold=True, spacing=1.08)
            if self.subtitle:
                _text(slide, 0.98, 4.56, 5.7, 0.9, self.subtitle, size=14, color=self.muted, spacing=1.18)
            return

        if variant == 8:  # 缎带现代
            slide = self.new_slide(dark)
            _rect(slide, 0, 0, 1.28, H, _mix(self.primary, dark, 0.3))
            _text(slide, 0.42, 1.18, 1.0, 0.9, "01", size=44, color=_mix(acc, light_text, 0.2), bold=True)
            if img0:
                _add_pic_cover(slide, img0, 7.15, 0.7, 5.55, 6.1)
            _text(slide, 1.86, 1.5, 5.1, 0.34, kicker.upper()[:26], size=10.5, color=_mix(acc, light_text, 0.3), bold=True)
            _text(slide, 1.84, 2.02, 5.15, 2.1, wrap_title(), size=size, color=light_text, bold=True, spacing=1.08)
            if self.subtitle:
                _text(slide, 1.86, 4.3, 5.0, 0.86, self.subtitle, size=14, color=soft, spacing=1.18)
            return

        if variant == 9:  # 双图杂志
            slide = self.new_slide(self._panel_fill(0.35))
            _rect(slide, 0, 0, 0.16, H, self.primary)
            if len(imgs) >= 2:
                _add_pic_cover(slide, imgs[0], 8.12, 0.82, 4.62, 3.22)
                _add_pic_cover(slide, imgs[1], 7.6, 3.72, 5.05, 3.04)
            elif img0:
                _add_pic_cover(slide, img0, 7.85, 0.86, 4.86, 5.82)
            _text(slide, 0.66, 0.5, 6.4, 0.34, kicker.upper()[:26], size=10.5, color=self.primary, bold=True)
            _text(slide, 0.64, 1.18, 6.75, 2.5, wrap_title(), size=size + 2, color=self.ink, bold=True, spacing=1.08)
            if self.subtitle:
                _text(slide, 0.66, 3.86, 6.55, 0.9, self.subtitle, size=14, color=self.muted, spacing=1.18)
            return

        if variant == 10:  # 静默满版：不用单字巨标，右侧用主题实拍压住画面
            slide = self.new_slide(dark)
            _rect(slide, 0, 0, W, H, dark)
            if img0:
                _add_pic_cover(slide, _darken_image(img0, self.tmp / "cover_v10.jpg", side="left", strength=120), 7.6, 0, W - 7.6, H)
            _text(slide, M, 2.02, 6.6, 0.34, kicker.upper()[:26], size=10.5, color=soft, bold=True)
            _text(slide, M, 2.5, 7.0, 2.2, wrap_title(), size=size + 4, color=light_text, bold=True, spacing=1.1)
            if self.subtitle:
                _text(slide, M, 5.0, 6.6, 0.8, self.subtitle, size=15, color=soft, spacing=1.18)
            return

        if variant == 11:  # 折角纸感
            slide = self.new_slide(self.bg)
            if img0:
                _add_pic_cover(slide, img0, 0.62, 1.3, 5.85, 5.4)
            _rect(slide, 6.85, 1.02, 5.83, 5.84, self.tint)
            _text(slide, 7.12, 1.68, 5.1, 2.2, wrap_title(), size=size - 2, color=self.ink, bold=True, spacing=1.08)
            if self.subtitle:
                _text(slide, 7.14, 4.08, 5.05, 0.92, self.subtitle, size=14, color=self.muted, spacing=1.18)
            return

        if variant == 12:  # 波浪全景
            slide = self.new_slide(dark)
            if img0:
                _add_pic_cover(slide, _darken_image(img0, self.tmp / "cover_v12.jpg", side="bottom", strength=190), 0, 0, W, H)
            else:
                _rect(slide, 0, 0, W, H, dark)
            _rect(slide, 0, 5.86, W, 1.64, _mix(dark, self.primary, 0.35))
            _text(slide, M, 1.1, 10.8, 0.34, kicker.upper()[:26], size=10.5, color=soft, bold=True)
            _text(slide, M, 1.56, 11.4, 2.2, wrap_title(), size=size + 4, color=light_text, bold=True, spacing=1.08)
            if self.subtitle:
                _text(slide, M, 3.82, 9.6, 0.86, self.subtitle, size=15, color=soft, spacing=1.18)
            _text(slide, M + 0.06, 6.18, 9.4, 0.36, " · ".join(chips[:3]) if chips else kicker.upper()[:34], size=11, color=_mix(light_text, self.tint, 0.2), bold=True)
            return

        if variant == 13:  # 六边未来
            slide = self.new_slide(dark)
            if img0:
                _rect(slide, 7.22, 0.86, 5.66, 5.78, _mix(self.primary, dark, 0.2))
                _add_pic_cover(slide, img0, 7.48, 1.02, 5.14, 5.46)
            _text(slide, M, 1.28, 5.7, 0.34, kicker.upper()[:26], size=10.5, color=acc, bold=True)
            _text(slide, M, 1.74, 6.05, 2.2, wrap_title(), size=size, color=light_text, bold=True, spacing=1.08)
            if self.subtitle:
                _text(slide, M, 4.18, 5.85, 0.88, self.subtitle, size=14, color=soft, spacing=1.18)
            return

        # variant == 14 票根复古
        slide = self.new_slide(_mix(self.tint, (250, 244, 232), 0.55))
        if img0:
            _add_pic_cover(slide, img0, 7.4, 0.95, 5.32, 5.6)
        _text(slide, M + 0.08, 1.16, 6.0, 0.34, kicker.upper()[:26], size=10.5, color=self.primary, bold=True)
        _text(slide, M + 0.06, 1.58, 6.3, 2.3, wrap_title(), size=size + 2, color=self.ink, bold=True, spacing=1.08)
        if self.subtitle:
            _text(slide, M + 0.08, 3.92, 6.0, 0.92, self.subtitle, size=14, color=self.muted, spacing=1.18)

    def _draw_simple_cover(self, page, kicker: str, wrap_title) -> None:
        """R107 简洁信息型封面：统一肌理浅底 + 清晰大字，不用全幅蒙版与装饰线。"""
        slide = self.new_slide(self.bg)
        x = M + 0.12
        k_text = _clean(kicker) or ("教学课件" if self._auto_family_key == "classroom_blue" else "汇报演示")
        _text(slide, x, 1.92, 10.8, 0.36, k_text[:36], size=13, color=self.primary, bold=True)
        size = 46 if len(self.title) <= 12 else 40 if len(self.title) <= 20 else 34
        _text(slide, x - 0.02, 2.58, 11.4, 1.72, wrap_title(), size=size, color=self.ink, bold=True, spacing=1.12)
        if self.subtitle:
            _text(slide, x, 4.36, 10.4, 0.78, self.subtitle, size=17, color=self.muted, spacing=1.2)
        meta = _clean(page.get("meta"))
        if meta:
            _text(slide, x, 6.12, 9.6, 0.3, meta[:64], size=11, color=self.muted)

    def _draw_simple_closing(self, page) -> None:
        """R107 简洁信息型尾页：与封面同一肌理底，朴素收束，不使用全幅蒙版。"""
        slide = self.new_slide(self.bg)
        x = M + 0.12
        title = _clean(page.get("title"))
        if not title or title in ("谢谢", "感谢观看", "谢谢观看"):
            title = "讨论与答疑" if self._auto_family_key == "classroom_blue" else "感谢聆听"
        sub = _clean(page.get("subtitle"))
        kicker = self.template_query or self.title
        _text(slide, x, 1.92, 10.8, 0.36, _clean(kicker)[:36], size=13, color=self.primary, bold=True)
        _text(slide, x - 0.02, 2.58, 11.4, 1.5, title, size=48 if len(title) <= 12 else 38, color=self.ink, bold=True, spacing=1.1)
        if sub:
            _text(slide, x, 4.3, 10.2, 0.78, sub, size=17, color=self.muted, spacing=1.2)
        _text(slide, x, 6.12, 9.6, 0.3, "本节结束" if self._auto_family_key == "classroom_blue" else "汇报结束", size=11, color=self.muted)

    def _draw_film_caption(self, slide, geom: dict[str, Any], kicker: str, title: str, sub: str, size: int, *, sub_size: int = 14) -> None:
        """R108 全幅影像首尾页统一题注：按构图基因决定左/右对齐与纵向位置，白色可读文字。"""
        x = float(geom["x"])
        w = float(geom["w"])
        align = geom["align"]
        soft = (234, 240, 246)
        _text(slide, x, geom["kicker_y"], w, 0.34, kicker[:34], size=10.5, color=soft, bold=True, align=align)
        _text(slide, x, geom["title_y"], w, geom["title_h"], title, size=size, color=(255, 255, 255), bold=True, spacing=1.08, align=align)
        if sub:
            sx = x if align == PP_ALIGN.LEFT else x + max(0.0, w - float(geom["sub_w"]))
            _text(slide, sx, geom["sub_y"], float(geom["sub_w"]), 0.76, sub, size=sub_size, color=soft, spacing=1.16, align=align)

    def _draw_film_cover(self, page, kicker: str, wrap_title, size: int) -> None:
        """R108 宣传/文旅/导览封面：全幅实拍 + 四选一方向渐变色蒙版，不再固定左侧灰黑蒙版。"""
        slide = self.new_slide(self.dark)
        geom = _film_geom(self._film_cover_variant)
        c1, c2 = self.mask_pair_cover
        imgs = self.imgs(page)
        if imgs:
            bg_path = _darken_image(
                imgs[0], self.tmp / f"cover_film_{self._film_cover_variant}.jpg",
                side=geom["side"], strength=geom["strength"], color=c1, color2=c2,
                span=geom["span"], crop_top=0.085, veil=0.18, vignette=0.0, quality=95,
            )
            _add_pic_cover(slide, bg_path, 0, 0, W, H)
        else:
            plate = _gradient_plate(self.tmp / f"cover_film_plate_{self._film_cover_variant}.jpg", dark=self.dark, primary=self.primary, accent=self.accent, variant=max(1, self._film_cover_variant))
            _add_pic_cover(slide, plate, 0, 0, W, H)
        self._draw_film_caption(slide, geom, _clean(kicker).upper(), wrap_title(), self.subtitle, size)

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
        variant = 1  # 影像蒙版型首尾页固定：全幅实拍 + 左侧渐变蒙版 + 艺术文字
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

        if self.template_mode == "simple":
            self._draw_simple_cover(page, kicker, lambda: _wrap_title(self.title))
            return

        if self.template_mode == "film":
            self._draw_film_cover(page, kicker, lambda: _wrap_title(self.title), size)
            return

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
            _text(slide, M, 1.74, 5.8, 0.34, kicker.upper()[:26], size=10.5, color=(236, 240, 245), bold=True)
            _text(slide, M, 2.18, 5.75, 1.9, _wrap_title(self.title), size=size, color=(255, 255, 255), bold=True, spacing=1.08)
            if self.subtitle:
                _text(slide, M, 4.26, 5.7, 0.7, self.subtitle, size=14, color=_mix((255, 255, 255), self.tint, 0.2), spacing=1.15)
            # 封面不带关键词胶囊与强调色块，保持画面干净
            return

        if variant == 1:
            slide = self.new_slide(self.dark)
            if imgs:
                bg_path = _darken_image(
                    imgs[0], self.tmp / "cover_full.jpg", side="left", strength=224,
                    color=_mix(self.dark, (0, 0, 0), 0.35), crop_top=0.085,
                    veil=0.34, vignette=0.0, quality=95,
                )
                _add_pic_cover(slide, bg_path, 0, 0, W, H)
            else:
                plate = _gradient_plate(self.tmp / "cover_full_plate.jpg", dark=self.dark, primary=self.primary, accent=self.accent, variant=1)
                _add_pic_cover(slide, plate, 0, 0, W, H)
            # 不再画强调色块与底部整条色带：整幅图片铺满，靠左侧渐变蒙版托起文字
            _text(slide, M, 1.74, 8.2, 0.34, kicker.upper()[:26], size=10.5, color=(236, 240, 245), bold=True)
            _text(slide, M, 2.18, 10.4, 1.9, _wrap_title(self.title), size=size, color=(255, 255, 255), bold=True, spacing=1.08)
            if self.subtitle:
                _text(slide, M, 4.26, 8.6, 0.7, self.subtitle, size=14, color=(225, 232, 240), spacing=1.15)
            # 封面不再带关键词胶囊与“现场检索配图”类内部提示，保持全幅画面干净
            return

        # variant 2：浅色编辑式，右侧色框图片区
        slide = self.new_slide(self.bg)
        _rect(slide, 0, 0, 0.18, H, self.primary)
        if imgs:
            _rect(slide, 7.95, 0.95, 4.85, 5.6, _mix(self.primary, self.bg, 0.1))
            _add_pic_cover(slide, imgs[0], 8.08, 1.08, 4.59, 5.34)
        else:
            _rect(slide, 7.95, 0.95, 4.85, 5.6, self.tint, line=self.primary)
            _rect(slide, 10.0, 3.2, 0.75, 0.75, self.accent, rounded=True, radius=0.2)
        _text(slide, M + 0.1, 1.74, 6.7, 0.34, kicker.upper()[:26], size=10.5, color=self.primary, bold=True)
        _text(slide, M + 0.1, 2.18, 6.85, 1.95, _wrap_title(self.title), size=size - 2, color=self.ink, bold=True, spacing=1.1)
        if self.subtitle:
            _text(slide, M + 0.1, 4.3, 6.7, 0.8, self.subtitle, size=14, color=self.muted, spacing=1.18)

    # ---- section -------------------------------------------------------
    def draw_section(self, page, idx):
        """章节过渡：R107 统一不印页码；简洁信息型走浅色肌理底，宣传型走全幅实拍+蒙版。"""
        title = _clean(page.get("title"))
        sub = _clean(page.get("subtitle"))
        if self.template_mode == "simple":
            slide = self.new_slide(self.bg)
            _text(slide, M, 1.78, 3.4, 1.2, f"{idx:02d}", size=66, color=_mix(self.primary, self.bg, 0.46), bold=True)
            _text(slide, M, 3.08, 10.8, 1.05, title, size=38 if len(title) <= 20 else 32, color=self.ink, bold=True, spacing=1.08)
            if sub:
                _text(slide, M, 4.32, 8.8, 0.86, sub, size=15, color=self.muted, spacing=1.18)
            return
        geom = _film_geom(self._film_cover_variant)
        c1, c2 = self.mask_pair_cover
        side = geom["side"]
        align = geom["align"]
        gx, gw = float(geom["x"]), float(geom["w"])
        slide = self.new_slide(self.dark)
        imgs = self.imgs(page)
        if imgs:
            bg = _darken_image(
                imgs[0], self.tmp / f"section_{idx}.jpg", side=side, strength=218,
                color=c1, color2=c2, span=geom["span"], crop_top=0.085, veil=0.34,
                vignette=0.0, quality=93,
            )
            _add_pic_cover(slide, bg, 0, 0, W, H)
        else:
            plate = _gradient_plate(self.tmp / f"section_plate_{idx}.jpg", dark=self.dark, primary=self.primary, accent=self.accent, variant=idx)
            _add_pic_cover(slide, plate, 0, 0, W, H)
        if side == "bottom":
            num_y, title_y, sub_y = 2.96, 3.88, 4.84
        elif side == "diag":
            num_y, title_y, sub_y = 1.88, 2.86, 3.86
        else:
            num_y, title_y, sub_y = 1.25, 2.48, 3.9
        _text(slide, gx, num_y, 3.2, 1.0, f"{idx:02d}", size=64, color=_mix(self.accent, (255, 255, 255), 0.34), bold=True, align=align)
        _text(slide, gx, title_y, gw, 0.84, title, size=36 if len(title) <= 20 else 30, color=(255, 255, 255), bold=True, spacing=1.08, align=align)
        if sub:
            _text(slide, gx, sub_y, min(gw, 8.8), 0.76, sub, size=14, color=(226, 235, 243), spacing=1.18, align=align)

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
                _rect(slide, x, y, col_w, 0.94, self._panel_fill(0.35), rounded=True, radius=0.08)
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
            cols = 2 if (len(items[:8]) % 2 == 0 and len(items[:8]) >= 4) else 1
            gap = 0.22
            cw = (W - 2 * M - gap * (cols - 1)) / cols
            row_h = min(0.98, (7.0 - 2.28 - gap * (max(1, (len(items[:8]) + cols - 1) // cols) - 1)) / max(1, (len(items[:8]) + cols - 1) // cols))
            for i, item in enumerate(items[:8]):
                c, r = divmod(i, max(1, (len(items[:8]) + cols - 1) // cols))
                x = M + c * (cw + gap)
                y = 2.28 + r * (row_h + gap)
                _rect(slide, x, y, cw, row_h, self._panel_fill(0.35), rounded=True, radius=0.08)
                _text(slide, x + 0.24, y + 0.2, 0.7, 0.5, f"{i + 1:02d}", size=22, color=self.primary, bold=True)
                _text(slide, x + 1.06, y + 0.2, cw - 1.24, 0.56, item[:32], size=16.5, color=self.ink, bold=True)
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
            _rect(slide, 5.1, y, 7.6, row_h, self._panel_fill(0.35), rounded=True, radius=0.08)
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

        if kind == 6:  # 纵向递进目录：单列编号索引，条目多少都不留空位
            slide = self.new_slide(self.bg)
            _text(slide, M, 0.52, 8.0, 0.7, heading, size=34, color=self.ink, bold=True, align=self.title_align)
            _text(slide, W - M - 1.7, 0.66, 1.7, 0.4, f"{n:02d} 章", size=12.5, color=self.primary, bold=True, align=PP_ALIGN.RIGHT)
            top, bottom = 1.72, 6.94
            row_h = min(1.12, (bottom - top) / max(n, 1))
            for i, item in enumerate(items):
                y = top + i * row_h
                _text(slide, M + 0.04, y + row_h * 0.18, 1.0, 0.62, f"{i + 1:02d}", size=25, color=self.accent if i == 0 else self.primary, bold=True)
                _text(slide, M + 1.55, y + row_h * 0.2, W - 2 * M - 1.75, 0.64, item[:42], size=19 if len(item) < 20 else 16.5, color=self.ink, bold=True, spacing=1.14)
                if i < n - 1:
                    _rect(slide, M, y + row_h - 0.08, W - 2 * M, 0.015, self.line)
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
            cols = 3 if (n > 4 and n % 3 == 0) else (2 if n % 2 == 0 else 1)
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
            cols = 3 if (n > 4 and n % 3 == 0) else (2 if n % 2 == 0 else 1)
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
        if n == 5:
            # 5 条走 3 列网格时第二排必然空一格，右下角大洞很丑；改用满宽大序号清单，5 条排列完整。
            self._draw_cards_ext(slide, items, use_imgs, top, bottom, 3)
            return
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
                _rect(slide, x, y, cw, ch, self._panel_fill(0.22), rounded=True, radius=0.045)
                _rect(slide, x, y, cw, 0.09, self.accent if i == 0 else self.primary)
                label, desc = _split_item(item)
                if has_imgs:
                    image_h = ch * 0.47
                    self._card_pic(slide, use_imgs[i], x, y, cw, image_h)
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
                _rect(slide, x, y, cw, ch, self._panel_fill(0.25), rounded=True, radius=0.05)
                label, desc = _split_item(item)
                if has_imgs and horiz:
                    iw = cw * 0.40
                    self._card_pic(slide, use_imgs[i], x, y, iw, ch)
                    _rect(slide, x, y, 0.07, ch, self.accent if i == 0 else self.primary)
                    tx = x + iw + 0.24
                    tw = cw - iw - 0.46
                    _text(slide, tx, y + 0.24, tw, 0.7, label, size=20 if len(label) < 13 else 17.5, color=self.ink, bold=True, spacing=1.08)
                    if desc:
                        _text(slide, tx, y + 0.98, tw, ch - 1.16, desc, size=14.5 if len(desc) < 44 else 13, color=self.muted, spacing=1.2)
                elif has_imgs:
                    ih = ch * 0.43
                    self._card_pic(slide, use_imgs[i], x, y, cw, ih)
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
                _rect(slide, x, y, cw, ch, self._panel_fill(0.25), rounded=True, radius=0.05)
                _rect(slide, x, y, cw, 0.07, self.accent if i == 0 else self.primary)
                label, desc = _split_item(item)
                if has_imgs:
                    ih = ch * 0.38
                    self._card_pic(slide, use_imgs[i], x, y, cw, ih)
                    _text(slide, x + 0.2, y + ih + 0.14, cw - 0.4, 0.46, label, size=16.5 if len(label) < 13 else 15, color=self.ink, bold=True)
                    if desc:
                        _text(slide, x + 0.2, y + ih + 0.64, cw - 0.4, ch - ih - 0.78, desc, size=13 if len(desc) < 38 else 12.5, color=self.muted, spacing=1.16)
                else:
                    _text(slide, x + 0.22, y + 0.2, 0.9, 0.42, f"{i + 1:02d}", size=19, color=_mix(self.primary, self.tint, 0.2), bold=True)
                    _text(slide, x + 0.22, y + 0.66, cw - 0.44, 0.5, label, size=18 if len(label) < 13 else 16.5, color=self.ink, bold=True, spacing=1.04)
                    if desc:
                        _text(slide, x + 0.22, y + 1.2, cw - 0.44, ch - 1.34, desc, size=14 if len(desc) < 42 else 13, color=self.muted, spacing=1.2)

    def _film_index_badge(self, slide, x: float, y: float, num: int) -> None:
        """影院卡片上的圆形编号：深底细边，压在渐变图片上也不糊。"""
        d = 0.66
        dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d))
        dot.fill.solid()
        dot.fill.fore_color.rgb = _rgb(_mix(self.dark, (0, 0, 0), 0.3))
        dot.line.fill.background()
        try:
            dot.shadow.inherit = False
        except Exception:  # noqa: BLE001
            pass
        _text(slide, x, y + 0.12, d, 0.4, f"{num:02d}", size=14.5, color=(255, 255, 255), bold=True, align=PP_ALIGN.CENTER)

    def _draw_cards_film9(self, slide, items: list[str], use_imgs: list[Path], top: float, bottom: float) -> None:
        """影院·棋盘照片卡：照片内嵌成圆角小图（留边、不压卡片圆角），压缩图高，下方留给标题与说明。"""
        n = len(items)
        has_imgs = bool(use_imgs)
        cols = 2 if n <= 4 else 3
        rows = (n + cols - 1) // cols
        gap = 0.24
        cw = (W - 2 * M - gap * (cols - 1)) / cols
        ch = (bottom - top - gap * (rows - 1)) / max(rows, 1)
        pad = 0.14
        for i, item in enumerate(items):
            r, c = divmod(i, cols)
            x, y = M + c * (cw + gap), top + r * (ch + gap)
            fill = self._panel_fill(0.24 + (0.05 if (r + c) % 2 else 0.0))
            _rect(slide, x, y, cw, ch, fill, rounded=True, radius=self.r(0.06), line=self._panel_line())
            label, desc = _split_item(item)
            if has_imgs:
                ih = ch * 0.40
                tag = hashlib.sha1(f"film9|{use_imgs[i]}|{i}".encode("utf-8")).hexdigest()[:8]
                self._nest_pic(
                    slide, use_imgs[i], self.tmp / f"film9_{tag}.jpg",
                    x + pad, y + pad, cw - 2 * pad, ih,
                    side="bottom", strength=198, color=fill, round_in=0.10,
                )
                self._film_index_badge(slide, x + pad + 0.14, y + pad + 0.14, i + 1)
                ty = y + pad + ih + 0.15
                _text(slide, x + 0.28, ty, cw - 0.56, 0.54, label, size=19.5 if len(label) < 14 else 17, color=(248, 251, 253), bold=True, spacing=1.06)
                if desc:
                    _text(slide, x + 0.28, ty + 0.55, cw - 0.56, max(0.42, ch - pad - ih - 0.87), desc, size=13 if len(desc) > 26 else 14, color=(196, 212, 224), spacing=1.12)
            else:
                _text(slide, x + 0.28, y + 0.24, 1.4, 0.8, f"{i + 1:02d}", size=36, color=_mix(self.accent, (255, 255, 255), 0.25), bold=True)
                _text(slide, x + 0.28, y + 1.16, cw - 0.56, 0.8, label, size=22 if len(label) < 14 else 19, color=(248, 251, 253), bold=True, spacing=1.08)
                if desc:
                    _text(slide, x + 0.28, y + 2.04, cw - 0.56, ch - 2.24, desc, size=15.5, color=(196, 212, 224), spacing=1.24)

    def _draw_cards_film7(self, slide, items: list[str], use_imgs: list[Path], top: float, bottom: float) -> None:
        """影院·通栏主视觉 + 三张暗玻璃卡：主图与副卡图片都内嵌成圆角照片，压缩图高并留出呼吸边。"""
        n = len(items)
        has_imgs = bool(use_imgs)
        if n == 1:
            return self._draw_cards_film9(slide, items, use_imgs, top, bottom)
        fh = min(2.70, (bottom - top) * 0.44)
        label0, desc0 = _split_item(items[0])
        hero_fill = self._panel_fill(0.30)
        _rect(slide, M, top, W - 2 * M, fh, hero_fill, rounded=True, radius=self.r(0.06), line=self._panel_line())
        hpad = 0.14
        if has_imgs:
            self._nest_pic(
                slide, use_imgs[0], self.tmp / "film7_hero.jpg",
                M + hpad, top + hpad, W - 2 * M - 2 * hpad, fh - 2 * hpad,
                side="left", strength=226, color=_mix(self.dark, (0, 0, 0), 0.25), round_in=0.10,
            )
        _text(slide, M + hpad + 0.22, top + hpad + 0.14, 1.0, 0.32, "01", size=12, color=_mix(self.accent, (255, 255, 255), 0.3), bold=True)
        _text(slide, M + hpad + 0.22, top + hpad + 0.50, 7.9, 0.82, label0, size=24 if len(label0) < 15 else 20.5, color=(255, 255, 255), bold=True, spacing=1.06)
        if desc0:
            d0 = desc0 if len(desc0) <= 78 else desc0[:78].rstrip("，,。；;") + "…"
            _text(slide, M + hpad + 0.24, top + hpad + 1.40, 7.4, fh - 2 * hpad - 1.46, d0, size=14.5 if len(d0) < 46 else 13.5, color=(210, 224, 234), spacing=1.14)
        rest = items[1:5]
        m = len(rest)
        if not m:
            return
        sg = 0.20
        top2 = top + fh + 0.20
        cw = (W - 2 * M - sg * (m - 1)) / max(m, 1)
        ch2 = bottom - top2
        for j, item in enumerate(rest):
            x = M + j * (cw + sg)
            fill = self._panel_fill(0.24 + (0.05 if j % 2 else 0.0))
            _rect(slide, x, top2, cw, ch2, fill, rounded=True, radius=self.r(0.06), line=self._panel_line())
            label, desc = _split_item(item)
            if has_imgs and j + 1 < len(use_imgs):
                ih = ch2 * 0.40
                tag = hashlib.sha1(f"film7|{use_imgs[j + 1]}|{j}".encode("utf-8")).hexdigest()[:8]
                self._nest_pic(
                    slide, use_imgs[j + 1], self.tmp / f"film7_sub_{tag}.jpg",
                    x + 0.12, top2 + 0.12, cw - 0.24, ih,
                    side="bottom", strength=194, color=fill, round_in=0.09,
                )
                _text(slide, x + 0.14 + 0.14, top2 + 0.12 + 0.12, 0.8, 0.30, f"{j + 2:02d}", size=12, color=(255, 255, 255), bold=True)
                ty = top2 + 0.12 + ih + 0.12
            else:
                _text(slide, x + 0.24, top2 + 0.18, 0.8, 0.4, f"{j + 2:02d}", size=18, color=_mix(self.accent, (255, 255, 255), 0.3), bold=True)
                ty = top2 + 0.68
            _text(slide, x + 0.24, ty, cw - 0.48, 0.54, label, size=17 if len(label) < 12 else 15.5, color=(248, 251, 253), bold=True)
            if desc:
                _text(slide, x + 0.24, ty + 0.57, cw - 0.48, max(0.40, bottom - ty - 0.68), desc[:54], size=13.5 if len(desc) < 54 else 12.5, color=(194, 211, 223), spacing=1.14)

    def _draw_cards_ext(self, slide, items: list[str], use_imgs: list[Path], top: float, bottom: float, kind: int) -> None:
        """卡片基因 3–14：大序号/右图/压字/主副/主横卡/交替横条/棋盘/主图列表/竖栏/马赛克/暗海报/票根。"""
        if self.cinematic and kind == 9:
            return self._draw_cards_film9(slide, items, use_imgs, top, bottom)
        if self.cinematic and kind == 7:
            return self._draw_cards_film7(slide, items, use_imgs, top, bottom)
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
                    iw = cw * 0.36
                    self._card_pic(slide, use_imgs[i], x + cw - iw, y, iw, ch)
                    tw = cw - iw - 0.44
                    _rect(slide, x, y, 0.065, ch, self.accent if i == 0 else self.primary)
                _text(slide, x + 0.24, y + 0.22, tw, min(0.9, ch * 0.46), label, size=18 if len(label) < 12 else 15.5, color=self.ink, bold=True, spacing=1.08)
                if desc:
                    _text(slide, x + 0.24, y + min(1.02, ch * 0.46), tw, ch - min(1.14, ch * 0.50), desc, size=14 if len(desc) < 42 else 12.8, color=self.muted, spacing=1.14)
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
                    self._card_pic(slide, use_imgs[0], M, top, (W - 2 * M) * 0.52, bottom - top)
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
                self._card_pic(slide, use_imgs[0], M, top, lw, ih)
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
                    self._card_pic(slide, use_imgs[j + 1], rx + rw - iw, y, iw, sh)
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
                self._card_pic(slide, use_imgs[0], M, top, iw, fh)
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
                    self._card_pic(slide, use_imgs[i], M if img_left else W - M - iw, y, iw, row_h)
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
                self._card_pic(slide, use_imgs[0], M, top, lw, bottom - top)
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
                    self._card_pic(slide, use_imgs[i], x, top, cw, ih)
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
                    self._card_pic(slide, use_imgs[i], x, y, cw, ih)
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
        top = 1.78 if sub else 1.38
        bottom = 7.02
        n = len(items)
        # 只有主图 + 每条配图都齐（n+1 张）才用左大图 + 右侧逐条图；少一张就统一走纯排版卡片，
        # 绝不出现前三条有图、最后一条变成「04」色块的割裂。
        use_imgs = imgs if (n >= 3 and len(imgs) >= n + 1) else []
        if n >= 3 and use_imgs:
            self._card_pic(slide, use_imgs[0], M, top, 4.35, bottom - top)
            x0 = M + 4.62
            w = W - M - x0
            gap = 0.18
            rh = (bottom - top - gap * (n - 1)) / n
            for i, item in enumerate(items):
                y = top + i * (rh + gap)
                _rect(slide, x0, y, w, rh, self._panel_fill(0.25), rounded=True, radius=0.06)
                self._card_pic(slide, use_imgs[i + 1], x0, y, 1.55, rh)
                num, desc = _split_kpi(item)
                label, subdesc = _split_kpi_desc(desc)
                num_len = sum(1 if ord(ch) > 127 else 0.55 for ch in num)
                num_size = 27 if num_len <= 5 else (22 if num_len <= 7 else (18 if num_len <= 9 else 15.5))
                _text(slide, x0 + 1.72, y + rh / 2 - 0.36, 2.38, 0.7, num, size=num_size, color=self.primary, bold=True)
                body_x = x0 + 4.22
                body_w = w - 4.4
                if label:
                    _text(slide, body_x, y + 0.17, body_w, 0.46, label, size=16 if len(label) <= 12 else 14.5, color=self.ink, bold=True)
                    if subdesc:
                        _text(slide, body_x, y + 0.64, body_w, rh - 0.76, subdesc, size=13, color=self.muted, spacing=1.14)
                else:
                    _text(slide, body_x, y + 0.16, body_w, rh - 0.28, desc or num, size=14.5 if len(desc) <= 38 else 13, color=self.ink, bold=True, spacing=1.16)
        elif n >= 3:
            # 无图时不再摆 4 个等宽高卡片（大短语会被挤成三行、页面显空）；
            # 改成通栏纵向指标清单：左侧大数字、右侧短标题+说明、行间细分隔线。
            top = 1.86 if sub else 1.48
            bottom = 7.0
            row_h = (bottom - top) / n
            num_w = 3.25
            body_x = M + num_w
            body_w = W - M - body_x
            for i, item in enumerate(items):
                y = top + i * row_h
                num, desc = _split_kpi(item)
                label, subdesc = _split_kpi_desc(desc)
                num_len = sum(1.0 if ord(ch) > 127 else 0.56 for ch in num)
                num_size = 31 if num_len <= 6 else (26 if num_len <= 8.5 else 21)
                _text(slide, M, y + row_h / 2 - 0.38, num_w - 0.25, 0.76, num, size=num_size, color=self.primary, bold=True)
                if label:
                    _text(slide, body_x, y + 0.17, body_w, 0.46, label, size=19 if len(label) <= 14 else 17, color=self.ink, bold=True)
                    if subdesc:
                        _text(slide, body_x, y + 0.65, body_w, max(0.32, row_h - 0.76), subdesc, size=14.5 if len(subdesc) <= 40 else 13.2, color=self.muted, spacing=1.16)
                else:
                    _text(slide, body_x, y + 0.2, body_w, max(0.4, row_h - 0.32), desc or num, size=17 if len(desc) <= 28 else 15.2, color=self.ink, bold=True, spacing=1.18)
                if i < n - 1:
                    _rect(slide, M, y + row_h - 0.015, W - 2 * M, 0.014, self.line)
        else:
            # 1–2 条短指标：两张卡片排开
            cols = max(1, n)
            gap = 0.24
            cw = (W - 2 * M - gap * (cols - 1)) / cols
            for i, item in enumerate(items):
                x = M + i * (cw + gap)
                _rect(slide, x, top, cw, bottom - top, self._panel_fill(0.22), rounded=True, radius=0.05)
                num, desc = _split_kpi(item)
                label, subdesc = _split_kpi_desc(desc)
                num_len = sum(1.0 if ord(ch) > 127 else 0.56 for ch in num)
                num_size = 42 if num_len <= 4 else (32 if num_len <= 6.5 else 24)
                _text(slide, x + 0.3, top + 0.4, cw - 0.6, 1.0, num, size=num_size, color=self.primary, bold=True)
                if label:
                    _text(slide, x + 0.3, top + 1.62, cw - 0.6, 0.82, label, size=20 if len(label) < 18 else 17, color=self.ink, bold=True, spacing=1.16)
                    if subdesc:
                        _text(slide, x + 0.3, top + 2.52, cw - 0.6, bottom - top - 2.76, subdesc, size=15, color=self.muted, spacing=1.22)
                else:
                    _text(slide, x + 0.3, top + 1.58, cw - 0.6, bottom - top - 1.86, desc, size=18 if len(desc) <= 22 else 16, color=self.ink, bold=True, spacing=1.18)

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
                        _rect(slide, x, ry, col_w, rh, self._panel_fill(0.24), rounded=True, radius=0.05)
                        _rect(slide, x, ry, 0.085, rh, self.accent if (c == 0 and r == 0) else self.primary)
                        label, desc = _split_item(row)
                        if desc:
                            _text(slide, x + 0.3, ry + 0.18, col_w - 0.52, 0.52, label, size=19 if len(label) < 15 else 17, color=self.ink, bold=True)
                            _text(slide, x + 0.3, ry + 0.78, col_w - 0.52, rh - 0.92, desc, size=14.5 if len(desc) < 38 else 13.5, color=self.muted, spacing=1.2)
                        else:
                            _text(slide, x + 0.3, ry + 0.16, col_w - 0.52, rh - 0.3, row, size=17, color=self.ink, spacing=1.18)
            else:
                _rect(slide, M - 0.14, y - 0.14, tw + 0.28, avail_h + 0.24, self._panel_fill(0.25), rounded=True, radius=0.04)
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
            return

        flip = False  # 标题固定左侧时照片永远放右侧，避免文字压在亮图上
        img_w = 5.15
        ix = W - M - img_w if not flip else M
        _add_pic_cover(slide, imgs[0], ix, 0, img_w, H)
        if len(imgs) > 1:
            inset_x = ix + (img_w - 2.15 if not flip else 0.22)
            inset_y = H - 1.72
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
            _rect(slide, tx - 0.2, y - 0.16, tw + 0.4, panel_h, self._panel_fill(0.25), rounded=True, radius=0.04)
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
        _rect(slide, M - 0.18, top - 0.08, left_w + 0.36, bottom - top + 0.2, self._panel_fill(0.25), rounded=True, radius=0.03)
        n = max(1, len(items))
        step = (bottom - top - 0.15) / n
        line_x = M + 0.42
        _rect(slide, line_x + 0.04, top + 0.12, 0.04, max(0.2, step * n - 0.2), _mix(self.primary, self.tint, 0.5))
        for i, item in enumerate(items):
            y = top + 0.12 + i * step
            dot_color = self.accent if i == 0 else self.primary
            dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(line_x - 0.07), Inches(y + 0.11), Inches(0.28), Inches(0.28))
            dot.fill.solid(); dot.fill.fore_color.rgb = _rgb(dot_color); dot.line.fill.background()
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
            if len(imgs) > 1:
                # 两张配图等高二分，避免第二张被压成一条窄横带
                gap = 0.16
                each_h = (bottom - top + 0.08 - gap) / 2
                _add_pic_cover(slide, imgs[0], ix, top - 0.08, iw, each_h)
                _add_pic_cover(slide, imgs[1], ix, top - 0.08 + each_h + gap, iw, each_h)
            else:
                _add_pic_cover(slide, imgs[0], ix, top - 0.08, iw, bottom - top + 0.08)
            _rect(slide, ix, top - 0.08, iw, 0.08, self.accent)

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
            # 首列多为环节/指标名，单独加权，避免「一阶惯性环节」被折成两行
            factor = 1.22 if c == 0 else 0.92
            weights.append(max(3.0 if c == 0 else 2.0, min(18.0, max_len * factor)))
        total_w = sum(weights) or 1.0
        shape = slide.shapes.add_table(nrows, ncols, Inches(x), Inches(y), Inches(w), Inches(h))
        table = shape.table
        for c, weight in enumerate(weights):
            table.columns[c].width = Inches(w * weight / total_w)
        # 投影可读优先：表头与正文在小表上放大，并让行高把面板填满，避免下半页大片留白
        body_pt = 16.0 if nrows <= 3 else 14.5 if nrows <= 5 else 13.5 if nrows <= 7 else 12.5
        head_pt = body_pt + 1.0
        head_h = 0.68 if nrows <= 5 else 0.56
        body_h = min(1.18 if nrows <= 4 else 0.82, max(0.46, (h - head_h) / max(1, len(rows))))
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
                _clear_cell_border(cell)
                cell.fill.solid()
                if self.cinematic:
                    cell.fill.fore_color.rgb = _rgb(_mix(self.dark, self.primary, 0.52 if r == 0 else (0.36 if r % 2 else 0.27)))
                else:
                    # 简洁浅色表：表头浅蓝/浅 tint，正文交替浅底，全部无边框无线条
                    if r == 0:
                        cell.fill.fore_color.rgb = _rgb(_mix(self.tint, self.primary, 0.14))
                    else:
                        cell.fill.fore_color.rgb = _rgb(_mix(self.tint, (255, 255, 255), 0.68 if r % 2 else 0.36))
                tf = cell.text_frame
                tf.word_wrap = True
                p = tf.paragraphs[0]
                p.alignment = PP_ALIGN.LEFT
                cell_text = _clean(values[c]) if c < len(values) else ""
                cell_pt = head_pt if r == 0 else body_pt
                cell_bold = r == 0 or c == 0
                cell_color = (
                    ((248, 251, 253) if (r == 0 or c == 0) else (214, 227, 236))
                    if self.cinematic
                    else (self.ink if r == 0 else (self.ink if c == 0 else self.muted))
                )
                # 表格里的 ω_n^2、e^(-τs)、t_s 同样拆成可编辑上下标，避免教学表格露出 ^ 和 _。
                for seg, baseline in _math_segments(cell_text):
                    if not seg:
                        continue
                    run = p.add_run()
                    run.text = seg
                    run.font.name = FONT
                    run.font.size = Pt(max(9.0, cell_pt * (0.72 if baseline else 1.0)))
                    run.font.bold = cell_bold
                    run.font.color.rgb = _rgb(cell_color)
                    rPr = run._r.get_or_add_rPr()
                    if baseline:
                        rPr.set("baseline", str(baseline))
                    ea = etree.SubElement(rPr, "{http://schemas.openxmlformats.org/drawingml/2006/main}ea")
                    ea.set("typeface", "Microsoft YaHei")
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
        panel_fill = self._panel_fill(0.22 if self.cinematic else 0.34)
        _rect(slide, M - 0.16, top - 0.08, left_w + 0.32, bottom - top + 0.14, panel_fill, rounded=True, radius=self.r(0.05), line=self._panel_line() if self.cinematic else None)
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
            draw_pic = self._card_pic if self.cinematic else (lambda s, p, x, y, w, h: _add_pic_cover(s, p, x, y, w, h))
            if len(imgs) >= 2:
                main_h = (bottom - top) * 0.66
                draw_pic(slide, imgs[0], ix, top - 0.08, iw, main_h)
                draw_pic(slide, imgs[1], ix, top - 0.08 + main_h + 0.16, iw, bottom - top - main_h - 0.16)
            else:
                draw_pic(slide, imgs[0], ix, top - 0.08, iw, bottom - top)

    # ---- chart ---------------------------------------------------------
    def _chart_side_formula(self, slide, x: float, y: float, w: float, h: float, formula: str, note: str = "") -> None:
        _rect(slide, x, y, w, h, self._panel_fill(0.26), rounded=True, radius=self.r(0.06))
        _text(slide, x + 0.24, y + 0.2, w - 0.48, 0.3, "关键公式", size=11.5, color=self.primary, bold=True)
        fs = 27 if len(formula) <= 18 else 23 if len(formula) <= 28 else 19 if len(formula) <= 42 else 15.5
        note_h = 0.62 if note else 0.0
        _math_text(
            slide, x + 0.2, y + 0.62, w - 0.4, max(0.5, h - 0.78 - note_h),
            formula, size=fs, color=self.ink, bold=True,
        )
        if note:
            _text(slide, x + 0.26, y + h - note_h - 0.04, w - 0.52, note_h, note, size=11.5, color=self.muted, spacing=1.18)

    def _chart_side_bullets(self, slide, x: float, y: float, w: float, h: float, bullets: list[str]) -> None:
        _rect(slide, x, y, w, h, self._panel_fill(0.26), rounded=True, radius=self.r(0.06))
        n = max(1, len(bullets))
        row_h = (h - 0.34) / n
        parsed = [_split_item(item) for item in bullets]
        labels = [p[0] for p in parsed if p[1]]
        dup = len(labels) != len(set(labels))
        cn = "一二三四五六"
        for i, (label, desc) in enumerate(parsed):
            ry = y + 0.17 + i * row_h
            if desc:
                if dup:
                    label = f"{label}{cn[i] if i < len(cn) else i + 1}"
                _text(slide, x + 0.26, ry + 0.02, w - 0.52, 0.38, label, size=18 if len(label) <= 6 else 16, color=self.ink, bold=True)
                _text(slide, x + 0.26, ry + 0.43, w - 0.52, max(0.34, row_h - 0.49), desc, size=11.5 if len(desc) < 32 else 10.8, color=self.muted, spacing=1.14)
            else:
                _text(slide, x + 0.26, ry + 0.06, w - 0.52, row_h - 0.12, bullets[i], size=12.5, color=self.ink, spacing=1.16)

    def draw_chart(self, page, idx):
        slide = self.new_slide(self.bg)
        imgs = self.imgs(page)
        table_data = page.get("table") or {}
        header = table_data.get("header") or []
        rows = table_data.get("rows") or []
        sub = _clean(page.get("subtitle"))
        formula = _clean_math(page.get("formula") or "")
        note = _clean(page.get("formula_note") or page.get("note") or "")
        _fm = re.match(r"^(.{3,}?)[，,]\s*([\u4e00-\u9fff].*)$", formula)
        if _fm:
            formula = _fm.group(1).strip()
            if not note:
                note = _clean(_fm.group(2))
        bullets = [_clean(x) for x in (page.get("bullets") or []) if _clean(x)][:4]
        has_side = bool(imgs or formula or (bullets and self.template_mode == "simple"))
        self.page_header(slide, _clean(page.get("title")), sub, w=(8.5 if has_side else W - 2 * M))
        top = 1.72 if sub else 1.38
        bottom = 7.04
        left_w = 8.35 if has_side else W - 2 * M
        _rect(slide, M - 0.16, top - 0.08, left_w + 0.32, bottom - top + 0.14, self._panel_fill(0.35), rounded=True, radius=self.r(0.05))
        try:
            cats = [str(r[0]) for r in rows]
            chart_data = CategoryChartData()
            chart_data.categories = cats
            all_vals: list[float] = []
            for c in range(1, min(len(header), 4)):
                vals = []
                for r in rows:
                    try:
                        v = float(str(r[c]).replace(",", "").replace("%", ""))
                        vals.append(v)
                        all_vals.append(v)
                    except Exception:  # noqa: BLE001
                        vals.append(0.0)
                chart_data.add_series(_clean(header[c]) or f"系列{c}", vals)
            ctype = XL_CHART_TYPE.COLUMN_CLUSTERED
            chart_name = str(page.get("chart_type") or "").lower()
            if chart_name == "line":
                ctype = XL_CHART_TYPE.LINE_MARKERS
            elif chart_name == "pie":
                ctype = XL_CHART_TYPE.PIE
            shape = slide.shapes.add_chart(ctype, Inches(M + 0.06), Inches(top + 0.12), Inches(left_w - 0.12), Inches(bottom - top - 0.36), chart_data)
            chart = shape.chart
            _chart_transparent(chart)
            chart.has_legend = len(header) > 2
            if chart.has_legend:
                chart.legend.position = XL_LEGEND_POSITION.BOTTOM
                chart.legend.include_in_layout = False
                chart.legend.font.size = Pt(9.5)
            chart.font.name = FONT
            chart.font.size = Pt(10)
            try:
                chart.font.color.rgb = _rgb((236, 243, 249) if self.cinematic else self.muted)
            except Exception:  # noqa: BLE001
                pass
            palette_series = [self.primary, self.accent, _mix(self.primary, self.tint, 0.45), _mix(self.accent, self.tint, 0.45)]
            try:
                plot = chart.plots[0]
                if ctype == XL_CHART_TYPE.COLUMN_CLUSTERED:
                    plot.gap_width = 55
                for si, series in enumerate(plot.series):
                    col = palette_series[si % len(palette_series)]
                    if ctype in (XL_CHART_TYPE.LINE_MARKERS, XL_CHART_TYPE.LINE):
                        series.format.line.color.rgb = _rgb(col)
                        series.format.line.width = Pt(2.5)
                        try:
                            series.smooth = True
                            series.marker.style = XL_MARKER_STYLE.CIRCLE
                            series.marker.size = 6
                            series.marker.format.fill.solid()
                            series.marker.format.fill.fore_color.rgb = _rgb(col)
                            series.marker.format.line.fill.background()
                        except Exception:  # noqa: BLE001
                            pass
                    else:
                        series.format.fill.solid()
                        series.format.fill.fore_color.rgb = _rgb(col)
                        series.format.line.fill.background()
                if len(plot.series) == 1 and len(cats) <= 9 and chart_name != "pie":
                    plot.has_data_labels = True
                    plot.data_labels.font.size = Pt(9.5)
                    plot.data_labels.font.name = FONT
                    plot.data_labels.font.color.rgb = _rgb(self.muted)
                    plot.data_labels.number_format = "0.0#"
                    plot.data_labels.number_format_is_linked = False
            except Exception:  # noqa: BLE001
                pass
            try:
                va = chart.value_axis
                va.has_major_gridlines = True
                if va.major_gridlines and va.major_gridlines.format:
                    va.major_gridlines.format.line.color.rgb = _rgb(_mix(self.tint, self.primary, 0.18))
                    va.major_gridlines.format.line.width = Pt(0.75)
                va.format.line.fill.background()
                va.tick_labels.font.size = Pt(10)
                va.tick_labels.font.name = FONT
                va.tick_labels.font.color.rgb = _rgb(self.muted)
                chart.category_axis.tick_labels.font.size = Pt(10)
                chart.category_axis.tick_labels.font.name = FONT
                chart.category_axis.tick_labels.font.color.rgb = _rgb(self.muted)
                chart.category_axis.format.line.color.rgb = _rgb(_mix(self.primary, self.tint, 0.45))
                if all_vals and min(all_vals) >= 0 and max(all_vals) <= 1.001 and max(all_vals) >= 0.85:
                    va.minimum_scale = 0.0
                    va.maximum_scale = 1.05
                    va.major_unit = 0.2
            except Exception:  # noqa: BLE001
                pass
        except Exception:  # noqa: BLE001
            self._table(slide, table_data, M + 0.12, top + 0.1, left_w - 0.24, bottom - top - 0.25)

        if imgs:
            ix = M + left_w + 0.36
            iw = W - M - ix
            _add_pic_cover(slide, imgs[0], ix, top - 0.08, iw, (bottom - top) * 0.62)
            if bullets:
                by = top - 0.08 + (bottom - top) * 0.62 + 0.18
                self._chart_side_bullets(slide, ix, by, iw, bottom - by, bullets[:3])
        elif has_side:
            ix = M + left_w + 0.36
            iw = W - M - ix
            if formula:
                fh = 2.05 if note else 1.72
                self._chart_side_formula(slide, ix, top - 0.08, iw, fh, formula, note)
                by = top - 0.08 + fh + 0.18
                if bullets:
                    self._chart_side_bullets(slide, ix, by, iw, bottom - by, bullets[:3])
                elif note:
                    pass
            elif bullets:
                self._chart_side_bullets(slide, ix, top - 0.08, iw, bottom - top + 0.06, bullets[:4])

    # ---- formula -------------------------------------------------------
    def draw_formula(self, page, idx):
        """R107 教学/技术公式页：主公式大字可编辑 + 2–4 张说明卡，内容全部来自页面数据。"""
        slide = self.new_slide(self.bg)
        formula = _clean_math(page.get("formula") or "")
        note = _clean(page.get("formula_note") or "")
        sub = _clean(page.get("subtitle"))
        bullets = [_clean(x) for x in (page.get("bullets") or page.get("cards") or []) if _clean(x)]
        takeaway = _clean(page.get("takeaway") or "")
        if not formula:
            # 没给公式就退回普通要点页，绝不写死固定公式
            return self.draw_bullets(page, idx)
        self.page_header(slide, _clean(page.get("title")), sub, w=W - 2 * M)
        top = 1.84 if sub else 1.48
        bottom = 7.04
        panel_h = 2.42 if bullets else 3.4
        _rect(slide, M - 0.14, top - 0.1, W - 2 * M + 0.28, panel_h, self._panel_fill(0.28), rounded=True, radius=self.r(0.075))
        note_h = 0.42 if note else 0.0
        fs = 39 if len(formula) <= 24 else 34 if len(formula) <= 38 else 29 if len(formula) <= 54 else 25 if len(formula) <= 76 else 23 if len(formula) <= 112 else 19
        _math_text(
            slide, M + 0.32, top + 0.12, W - 2 * M - 0.64, panel_h - 0.28 - note_h,
            formula, size=fs, color=self.ink, bold=True, spacing=1.08,
        )
        if note:
            _text(slide, M + 0.34, top + panel_h - note_h - 0.14, W - 2 * M - 0.68, note_h, note, size=12.5, color=self.muted, spacing=1.16, align=PP_ALIGN.CENTER)
        cards = bullets[:4]
        if cards:
            cards_top = top - 0.1 + panel_h + 0.24
            cards_bottom = bottom - (0.78 if takeaway else 0.0)
            gap = 0.22
            n = len(cards)
            cols = 2 if n == 4 else n
            rows_n = (n + cols - 1) // cols
            cw = (W - 2 * M - gap * (cols - 1)) / cols
            ch = (cards_bottom - cards_top - gap * (rows_n - 1)) / max(1, rows_n)
            for i, item in enumerate(cards):
                r, c = divmod(i, cols)
                x = M + c * (cw + gap)
                y = cards_top + r * (ch + gap)
                _rect(slide, x, y, cw, ch, self._panel_fill(0.26), rounded=True, radius=self.r(0.06))
                label, desc = _split_item(item)
                _text(slide, x + 0.26, y + 0.2, cw - 0.52, 0.46, label or desc[:16], size=18 if len(label) < 12 else 16, color=self.primary, bold=True)
                if desc:
                    _text(slide, x + 0.26, y + 0.72, cw - 0.52, ch - 0.86, desc, size=14.5 if len(desc) < 46 else 13, color=self.muted, spacing=1.22)
        if takeaway:
            bar_y = bottom - 0.64
            _rect(slide, M - 0.14, bar_y, W - 2 * M + 0.28, 0.68, self._panel_fill(0.26), rounded=True, radius=self.r(0.06))
            _text(slide, M + 0.14, bar_y + 0.16, 1.5, 0.36, "一句话记住", size=13, color=self.primary, bold=True)
            _text(slide, M + 1.62, bar_y + 0.14, W - 2 * M - 1.88, 0.4, takeaway, size=14.5, color=self.ink, spacing=1.16)

    # ---- matrix --------------------------------------------------------
    def draw_matrix(self, page, idx):
        slide = self.new_slide(self.bg)
        cells = page.get("cells") or page.get("bullets") or []
        imgs = self.imgs(page)
        sub = _clean(page.get("subtitle"))
        self.page_header(slide, _clean(page.get("title")), sub, w=10.6)
        top = 1.72 if sub else 1.38
        bottom = 7.02
        gap = 0.24 if self.cinematic else 0.22
        cw = (W - 2 * M - gap) / 2
        ch = (bottom - top - gap) / 2
        for i, cell in enumerate(cells[:4]):
            r, c = divmod(i, 2)
            x = M + c * (cw + gap)
            y = top + r * (ch + gap)
            if isinstance(cell, dict):
                label = _clean(cell.get("title"))
                desc = _clean(cell.get("desc") or "；".join(str(x) for x in cell.get("items") or []))
            else:
                label, desc = _split_item(str(cell))
            if self.cinematic:
                panel = self._panel_fill(0.24 + (0.05 if i % 2 else 0.0))
                _rect(slide, x, y, cw, ch, panel, rounded=True, radius=self.r(0.06), line=self._panel_line())
                pad = 0.16
                if i < len(imgs):
                    iw = cw * 0.36
                    ih = ch - 2 * pad
                    img_left = i % 2 == 0
                    imgx = x + pad if img_left else x + cw - pad - iw
                    tag = hashlib.sha1(f"matrix|{imgs[i % len(imgs)]}|{i}".encode("utf-8")).hexdigest()[:8]
                    self._nest_pic(
                        slide, imgs[i % len(imgs)], self.tmp / f"matrix_{tag}.jpg",
                        imgx, y + pad, iw, ih,
                        side=("right" if img_left else "left"), strength=204, color=panel, round_in=0.10,
                    )
                    tx = x + pad + iw + 0.24 if img_left else x + 0.34
                    tw = cw - iw - pad - 0.50
                else:
                    tx = x + 0.34
                    tw = cw - 0.68
                    _text(slide, x + cw - 1.02, y + 0.26, 0.68, 0.5, f"{i + 1:02d}", size=24, color=_mix(panel, (255, 255, 255), 0.24), bold=True, align=PP_ALIGN.RIGHT)
                _rect(slide, tx, y + 0.3, 0.48, 0.055, self.accent if i == 0 else self._panel_line())
                _text(slide, tx, y + 0.5, tw, 0.72, label, size=21 if len(label) < 12 else 18.5, color=(248, 251, 253), bold=True, spacing=1.06)
                if desc:
                    _text(slide, tx, y + 1.26, tw, ch - 1.42, desc, size=15.5 if len(desc) < 52 else 14, color=(196, 212, 224), spacing=1.22)
            else:
                _rect(slide, x, y, cw, ch, self._panel_fill(0.24), rounded=True, radius=0.05)
                if i < len(imgs):
                    _add_pic_cover(slide, imgs[i % len(imgs)], x, y, 2.3, ch)
                _rect(slide, x, y, 0.08, ch, self.accent if i == 0 else self.primary)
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
                _rect(slide, x, y, cw, ch, self._panel_fill(0.22), rounded=True, radius=0.05)
                _rect(slide, x, y, cw, 0.07, self.accent if i == 0 else self.primary)
                label, desc = _split_item(item)
                _text(slide, x + 0.24, y + 0.2, cw - 0.48, 0.46, label or desc[:18], size=18 if len(label or desc) < 12 else 16.5, color=self.ink, bold=True)
                if desc:
                    _text(slide, x + 0.24, y + 0.72, cw - 0.48, ch - 0.86, desc, size=14.5 if len(desc) < 46 else 13.5, color=self.muted, spacing=1.2)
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

    def _closing_distinct_imgs(self, page) -> list[Path]:
        """R107：尾页优先用本页实拍图，并确保与封面不是同一张；实在没有独图才退回渐变底板。"""
        cover_paths = set(self.imgs(self.pages[0])) if self.pages else set()
        own = self.imgs(page)
        picked: list[Path] = []
        for p in own:
            if p not in cover_paths and p not in picked:
                picked.append(p)
        if not picked:
            for p in self._pool_imgs:
                if p not in cover_paths and p not in picked:
                    picked.append(p)
                    break
        return picked

    def draw_closing(self, page, idx):
        title = _clean(page.get("title")) or self.title
        sub = _clean(page.get("subtitle"))
        if self.template_mode == "simple":
            return self._draw_simple_closing(page)
        kind = 1  # 影像蒙版型尾页：与本册封面同构图语言，但换用不同的实拍图
        imgs = self._closing_distinct_imgs(page)
        t_size = 40 if len(title) < 20 else 32

        return self._draw_closing_film(title, sub, imgs, kind, t_size)

        if self.cinematic:
            return self._draw_closing_film(title, sub, imgs, kind, t_size)

        if kind == 1:  # 左右分栏：文左图右
            slide = self.new_slide(self.dark)
            _rect(slide, 0, 0, 6.4, H, self.dark)
            if imgs:
                _add_pic_cover(slide, _darken_image(imgs[0], self.tmp / "closing1.jpg", side="left", strength=70), 6.4, 0, W - 6.4, H)
            else:
                _rect(slide, 6.4, 0, W - 6.4, H, _mix(self.dark, self.primary, 0.38))
            _rect(slide, 6.4, 0, 0.09, H, self.accent)
            _text(slide, M, 2.56, 5.4, 1.6, title, size=t_size, color=light_text, bold=True, spacing=1.08)
            if sub:
                _text(slide, M, 4.24, 5.2, 0.9, sub, size=14, color=soft, spacing=1.16)
            return

        if kind == 2:  # 文带：上图下带
            slide = self.new_slide(self.dark)
            if imgs:
                _add_pic_cover(slide, imgs[0], 0, 0, W, 4.2)
            else:
                _rect(slide, 0, 0, W, 4.2, _mix(self.dark, self.primary, 0.35))
            _rect(slide, 0, 4.2, W, H - 4.2, _mix(self.dark, self.primary, 0.2))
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
            _text(slide, 1.2, 2.18, W - 2.4, 2.0, title, size=t_size + 2, color=light_text, bold=True, align=PP_ALIGN.CENTER, spacing=1.12)
            if sub:
                _text(slide, 1.8, 4.5, W - 3.6, 0.8, sub, size=14.5, color=soft, align=PP_ALIGN.CENTER, spacing=1.18)
            return

        if kind == 4:  # 竖幅缎带
            slide = self.new_slide(self.bg)
            _rect(slide, 0, 0, 0.2, H, self.primary)
            _rect(slide, 0.2, 0, 1.55, H, _mix(self.tint, self.primary, 0.14))
            if imgs:
                _add_pic_cover(slide, imgs[0], 8.2, 0.8, 4.5, 5.9)
            _text(slide, 2.3, 2.68, 5.6, 1.6, title, size=t_size - 4, color=self.ink, bold=True, spacing=1.08)
            if sub:
                _text(slide, 2.32, 4.34, 5.3, 0.9, sub, size=14, color=self.muted, spacing=1.16)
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
        _text(slide, M, 2.56, 10.5, 1.4, title, size=t_size, color=light_text, bold=True)
        if sub:
            _text(slide, M, 4.08, 8.6, 0.8, sub, size=14, color=soft, spacing=1.15)

    def _draw_closing_film(self, title: str, sub: str, imgs: list[Path], kind: int, t_size: int) -> None:
        """R108 影院结尾：全幅实拍 + 彩色渐变蒙版，构图与封面相反（左↔右、底↔斜向），蒙版取另一组渐变色。"""
        slide = self.new_slide(self.dark)
        geom = _film_geom(self._film_closing_variant)
        c1, c2 = self.mask_pair_closing
        if imgs:
            bg = _darken_image(
                imgs[0], self.tmp / f"closing_film_{self._film_closing_variant}.jpg",
                side=geom["side"], strength=geom["strength"], color=c1, color2=c2,
                span=geom["span"], crop_top=0.085, veil=0.18, vignette=0.0, quality=95,
            )
            _add_pic_cover(slide, bg, 0, 0, W, H)
        else:
            plate = _gradient_plate(self.tmp / "closing_film_plate.jpg", dark=self.dark, primary=self.primary, accent=self.accent, variant=3)
            _add_pic_cover(slide, plate, 0, 0, W, H)
        title_size = 40 if len(title) <= 16 else 32 if len(title) <= 19 else 28 if len(title) <= 23 else 24 if len(title) <= 27 else 21
        self._draw_film_caption(slide, geom, "END / 结语", title, sub, title_size, sub_size=15)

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
            _text(slide, M, 1.88, col_w, 1.6, "FIN", size=64, color=self.ink, bold=True)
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
        _rect(slide, panel_x - 0.16, panel_y - 0.16, tw + 0.32, 4.9, self._panel_fill(0.25), rounded=True, radius=0.04)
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
        if layout == "formula":
            return self.draw_formula(page, idx)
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
                _rect(slide, x, top, cw, bottom - top, self._panel_fill(0.24), rounded=True, radius=0.045)
                ih = 1.78 if ci < len(use_imgs) else 0
                if ih:
                    self._card_pic(slide, use_imgs[ci], x, top, cw, ih)
                else:
                    _rect(slide, x, top, cw, 0.08, self.accent if ci == 0 else self.primary)
                ty = top + ih + 0.2
                col_title_color = self.ink if self.cinematic else self.primary
                _text(slide, x + 0.28, ty, cw - 0.56, 0.5, _clean(col.get("title")), size=21 if len(_clean(col.get("title"))) < 14 else 18.5, color=col_title_color, bold=True)
                items = [_clean(it) for it in (col.get("items") or []) if _clean(it)][:6]
                if not items:
                    continue
                list_top = ty + 0.64
                step = (bottom - 0.18 - list_top) / len(items)
                item_pt = 16.5 if len(items) <= 3 else 15 if len(items) == 4 else 14
                dot_idle = _mix(self.ink, self.bg, 0.25) if self.cinematic else self.primary
                for j, item in enumerate(items[:6]):
                    iy = list_top + j * step
                    _rect(slide, x + 0.28, iy + 0.09, 0.13, 0.13, self.accent if (ci == 0 and j == 0) else dot_idle, rounded=True, radius=0.5)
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
    """(R107) 用在线图片/肌理版式为整份 PPT 现场排版。

    宣传展示型必须拿到可用图；教学与简洁汇报型无需网图，页面全部由
    公式、曲线、数据表、卡片等动态内容构成，不依赖 manifest。
    """
    pages = [dict(p) for p in pages]
    if not pages:
        return None
    simple_intent = (_purpose_mode(title, subtitle, template_query, theme) == "simple") or _is_teaching_intent(
        title, subtitle, template_query, theme
    )
    manifest = resolve_web_images(pages, title, template_query, subtitle=subtitle, theme=theme)
    if not manifest and not simple_intent:
        return None
    # 影像蒙版型封面若没拿到图但内容页有图，把第一张内容图借给封面，保证封面是图片主视觉；
    # 简洁信息型封面不加图。
    cover_page = pages[0] if pages and pages[0].get("layout") == "cover" else None
    if (not simple_intent) and cover_page is not None and not cover_page.get("_web_images"):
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
        "template_mode": deck.template_mode,
        "background": "unified_texture" if deck._texture_bg_cache is not None else "solid",
        "slides": len(pages),
        "layouts": layouts,
        "images": len(manifest),
        "image_sources": manifest,
        "animate": bool(animate),
    }
