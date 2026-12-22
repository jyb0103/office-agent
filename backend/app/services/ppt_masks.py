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

import hashlib
import io
import re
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
    "round1Rect": {"prst": "round1Rect", "rounded": True},
    "round2SameRect": {"prst": "round2SameRect", "rounded": True},
    "snip1Rect": {"prst": "snip1Rect", "rounded": True},
    "snipRoundRect": {"prst": "snipRoundRect", "rounded": True},
    "ellipse": {"prst": "ellipse", "rounded": False},
    "triangle": {"prst": "triangle", "rounded": False},
    "parallelogram": {"prst": "parallelogram", "rounded": False},
    "hexagon": {"prst": "hexagon", "rounded": False},
    "pentagon": {"prst": "pentagon", "rounded": False},
    "chevron": {"prst": "chevron", "rounded": False},
    "homePlate": {"prst": "homePlate", "rounded": False},
    "diamond": {"prst": "diamond", "rounded": False},
    "plaque": {"prst": "plaque", "rounded": False},
    "foldedCorner": {"prst": "foldedCorner", "rounded": False},
    "wave": {"prst": "wave", "rounded": False},
    "star5": {"prst": "star5", "rounded": False},
}

_MASK_ALIASES = {
    "rounded": "roundRect",
    "roundedrect": "roundRect",
    "round": "roundRect",
    "circle": "ellipse",
    "oval": "ellipse",
    "diamond": "diamond",
    "lozenge": "diamond",
    "arrow": "chevron",
    "pennant": "homePlate",
    "arch": "homePlate",
    "shield": "homePlate",
    "snip": "snip1Rect",
    "ticket": "snipRoundRect",
    "label": "plaque",
    "ribbon": "foldedCorner",
    "wavy": "wave",
    "star": "star5",
}

#: 15 套起始风格 DNA。它们是“基因组的 15 个起点”，不是 15 个封闭模板：
#: 每套都会被展开成 15 个可独立覆盖的设计基因（见 DESIGN_GENES），
#: 也可以直接传 cover=1,toc=6,cards=9,... 自由组合，或由内容哈希逐基因即兴生成。
STYLE_DNA: tuple[dict[str, Any], ...] = (
    {"id": "swiss_editorial", "label": "瑞士编辑", "cover": 0, "toc": 0, "cards": 0, "closing": 0, "mask": "rect", "palette": "photo", "tone": "light"},
    {"id": "midnight_cinema", "label": "午夜影院", "cover": 1, "toc": 1, "cards": 1, "closing": 1, "mask": "rect", "palette": "dark", "tone": "dark"},
    {"id": "gallery_frame", "label": "画廊留白", "cover": 2, "toc": 2, "cards": 2, "closing": 2, "mask": "roundRect", "palette": "photo", "tone": "light"},
    {"id": "right_spine", "label": "右脊分栏", "cover": 3, "toc": 0, "cards": 0, "closing": 3, "mask": "round2SameRect", "palette": "photo", "tone": "dark"},
    {"id": "bottom_banner", "label": "底部横幅", "cover": 4, "toc": 2, "cards": 1, "closing": 4, "mask": "parallelogram", "palette": "photo", "tone": "light"},
    {"id": "top_band", "label": "顶栏画报", "cover": 5, "toc": 1, "cards": 2, "closing": 0, "mask": "snip1Rect", "palette": "photo", "tone": "light"},
    {"id": "circle_spotlight", "label": "圆形聚焦", "cover": 6, "toc": 0, "cards": 1, "closing": 1, "mask": "ellipse", "palette": "photo", "tone": "light"},
    {"id": "arch_catalog", "label": "拱形图录", "cover": 7, "toc": 2, "cards": 0, "closing": 2, "mask": "homePlate", "palette": "photo", "tone": "light"},
    {"id": "ribbon_modern", "label": "缎带现代", "cover": 8, "toc": 1, "cards": 1, "closing": 3, "mask": "chevron", "palette": "accent", "tone": "dark"},
    {"id": "magazine_duo", "label": "双图杂志", "cover": 9, "toc": 0, "cards": 2, "closing": 4, "mask": "roundRect", "palette": "photo", "tone": "light"},
    {"id": "typographic_quiet", "label": "静默字体", "cover": 10, "toc": 1, "cards": 0, "closing": 0, "mask": "plaque", "palette": "hash", "tone": "dark"},
    {"id": "corner_fold", "label": "折角纸感", "cover": 11, "toc": 2, "cards": 1, "closing": 1, "mask": "foldedCorner", "palette": "photo", "tone": "light"},
    {"id": "wave_panorama", "label": "波浪全景", "cover": 12, "toc": 1, "cards": 2, "closing": 2, "mask": "wave", "palette": "photo", "tone": "dark"},
    {"id": "hex_future", "label": "六边未来", "cover": 13, "toc": 0, "cards": 1, "closing": 3, "mask": "hexagon", "palette": "accent", "tone": "dark"},
    {"id": "ticket_retro", "label": "票根复古", "cover": 14, "toc": 2, "cards": 0, "closing": 4, "mask": "snipRoundRect", "palette": "photo", "tone": "light"},
)

#: 15 个可独立混搭的设计基因。组合空间 = 各基因选项数乘积（见 genome_space）。
#: 其中封面/目录/卡片/结尾各有 15 个结构变体，蒙版 18 种，其余为色彩、版式与装饰参数。
DESIGN_GENES: dict[str, dict[str, Any]] = {
    "cover": {
        "label": "封面构图",
        "options": ["瑞士分栏", "沉浸大图", "画廊留白", "右脊分栏", "底部横幅", "顶栏画报", "圆形聚焦", "拱形图录", "缎带现代", "双图杂志", "静默字体", "折角纸感", "波浪全景", "六边未来", "票根复古"],
    },
    "toc": {
        "label": "目录构图",
        "options": ["暗色左栏", "通栏双列", "顶栏网格", "右帘导览", "阶梯图录", "纵轴书签", "四宫格图录", "时间轴索引", "巨号数字", "底部横幅", "整图叠卡", "左小右大", "拱门索引", "三栏社论", "票根票夹"],
    },
    "cards": {
        "label": "卡片编排",
        "options": ["左图右文", "上图下文", "交替图文", "大序号纯字", "右图左文", "整图压字", "主卡加三副卡", "三小加一横主卡", "横条左右交替", "棋盘格徽章", "左大图右列表", "四竖栏", "错位马赛克", "暗底海报卡", "票根横条"],
    },
    "closing": {
        "label": "结尾构图",
        "options": ["满幅暗图左文", "左文右图", "上图下文带", "满幅金字幕", "竖幅缎带", "左图右文", "下图上带", "浅色居中卡片", "左图条右文", "对撞色块", "细框居中", "巨号数字海报", "顶文底图带", "三栏收束", "票根落幕"],
    },
    "mask": {
        "label": "图片蒙版",
        # 只允许矩形/圆角矩形（含单/双圆角、切角圆角）与椭圆，禁止五角星/三角/多边形。
        "options": ["rect", "roundRect", "round1Rect", "round2SameRect", "snipRoundRect", "ellipse"],
    },
    "palette": {"label": "配色来源", "options": ["photo", "hash", "accent", "warm", "cool", "mono", "earth", "vivid"]},
    "surface": {"label": "纸面色", "options": ["paper", "ivory", "mist", "blush", "sage", "sand"]},
    "title_align": {"label": "标题对齐", "options": ["left", "center", "right"]},
    "header": {"label": "页眉样式", "options": ["rule", "bar", "band", "number", "plain"]},
    "accent": {"label": "强调图形", "options": ["bar", "rule", "block", "dot", "none"]},
    "density": {"label": "图文密度", "options": ["compact", "balanced", "airy"]},
    "radius": {"label": "圆角风格", "options": ["sharp", "soft", "round"]},
    "texture": {"label": "底纹", "options": ["none", "grid", "dots", "diagonal"]},
    "border": {"label": "卡片描边", "options": ["none", "hairline", "top", "left"]},
    "badge": {"label": "标签样式", "options": ["pill", "box", "dot"]},
}

_GENE_KEYS = tuple(DESIGN_GENES.keys())


def gene_catalog() -> dict[str, dict[str, Any]]:
    """返回 15 个设计基因及可选项，供模型/前端/测试读取。"""
    return {k: {"label": v["label"], "options": list(v["options"])} for k, v in DESIGN_GENES.items()}


def genome_space() -> int:
    """15 个基因自由组合的总空间（15×15×15×15×18×6×6×…，约 1.59e13）。"""
    total = 1
    for spec in DESIGN_GENES.values():
        total *= max(1, len(spec["options"]))
    return total


def _coerce_option(key: str, raw: Any, fallback_index: int = 0) -> Any:
    options = DESIGN_GENES[key]["options"]
    if isinstance(raw, int) or (isinstance(raw, str) and raw.strip().lstrip("-").isdigit()):
        try:
            return options[int(raw) % len(options)]
        except Exception:  # noqa: BLE001
            return options[fallback_index % len(options)]
    text = str(raw or "").strip()
    if not text:
        return options[fallback_index % len(options)]
    low = text.lower().replace(" ", "_")
    for opt in options:
        if str(opt).lower() == low or str(opt) == text:
            return opt
    return options[fallback_index % len(options)]


def _gene_number(dna: dict[str, Any], key: str) -> int:
    opts = DESIGN_GENES[key]["options"]
    val = dna.get(key, 0)
    if isinstance(val, int):
        return val % len(opts)
    if isinstance(val, str) and val.strip().lstrip("-").isdigit():
        return int(val) % len(opts)
    text = str(val or "").strip()
    for i, opt in enumerate(opts):
        if str(opt) == text or str(opt).lower() == text.lower():
            return i
    return 0


def _axes_from_mapping(raw: dict[str, Any]) -> dict[str, Any]:
    axes: dict[str, Any] = {}
    for key in ("cover", "toc", "cards", "closing"):
        axes[key] = _gene_number(raw, key)
    for key in ("mask", "palette", "surface", "title_align", "header", "accent", "density", "radius", "texture", "border", "badge"):
        axes[key] = _coerce_option(key, raw.get(key), 0)
    return axes


def _genome_label(axes: dict[str, Any]) -> str:
    cover_name = DESIGN_GENES["cover"]["options"][int(axes.get("cover", 0)) % 15]
    toc_name = DESIGN_GENES["toc"]["options"][int(axes.get("toc", 0)) % 15]
    return f"基因组·{cover_name}+{toc_name}"


def _genome_string(axes: dict[str, Any]) -> str:
    return ",".join(f"{k}={axes[k]}" for k in _GENE_KEYS)


def _build_preset_dna(row: dict[str, Any], idx: int) -> dict[str, Any]:
    base = dict(row)
    defaults = {
        "surface": DESIGN_GENES["surface"]["options"][idx % 6],
        "title_align": DESIGN_GENES["title_align"]["options"][idx % 3],
        "header": DESIGN_GENES["header"]["options"][idx % 5],
        "accent": DESIGN_GENES["accent"]["options"][idx % 5],
        "density": DESIGN_GENES["density"]["options"][(idx // 3) % 3],
        "radius": DESIGN_GENES["radius"]["options"][idx % 3],
        "texture": DESIGN_GENES["texture"]["options"][(idx // 2) % 4],
        "border": DESIGN_GENES["border"]["options"][idx % 4],
        "badge": DESIGN_GENES["badge"]["options"][idx % 3],
    }
    merged = {**base, **defaults}
    if merged.get("palette") not in DESIGN_GENES["palette"]["options"]:
        merged["palette"] = "photo"
    axes = _axes_from_mapping(merged)
    out = dict(base)
    out.update(axes)
    out.update({
        "id": base["id"],
        "label": base["label"],
        "genome": _genome_string(axes),
        "axes": axes,
        "preset": base["id"],
    })
    # 旧字段 tone 保留供旧调用方读取；实际明暗气质由 surface/palette 决定。
    out["tone"] = base.get("tone", "light")
    return out


def _parse_genome_spec(spec: str) -> dict[str, Any]:
    """解析 `cover=1,toc=6,cards=9,...`；也接受中文冒号/分号和省略键名。"""
    raw = str(spec or "").strip()
    if not raw or "=" not in raw and "：" not in raw and ":" not in raw:
        return {}
    normalized = raw.replace("：", "=").replace(":", "=")
    parts = [p.strip() for p in re.split(r"[,，;；|/\s]+", normalized) if p.strip()]
    parsed: dict[str, Any] = {}
    aliases = {
        "cover": "cover", "封面": "cover",
        "toc": "toc", "目录": "toc",
        "cards": "cards", "card": "cards", "卡片": "cards",
        "closing": "closing", "end": "closing", "结尾": "closing",
        "mask": "mask", "蒙版": "mask",
        "palette": "palette", "color": "palette", "配色": "palette",
        "surface": "surface", "纸面": "surface",
        "title_align": "title_align", "align": "title_align", "标题对齐": "title_align",
        "header": "header", "页眉": "header",
        "accent": "accent", "强调": "accent",
        "density": "density", "密度": "density",
        "radius": "radius", "圆角": "radius",
        "texture": "texture", "底纹": "texture",
        "border": "border", "描边": "border",
        "badge": "badge", "标签": "badge",
    }
    for part in parts:
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        key = aliases.get(k.strip().lower(), aliases.get(k.strip(), k.strip().lower()))
        if key in DESIGN_GENES and v.strip():
            parsed[key] = v.strip()
    return parsed


def _build_improvised_dna(seed: int) -> dict[str, Any]:
    """没有点名预设时：15 个基因各自按哈希独立取样，不再从 15 行里整行挑选。"""
    digest = hashlib.sha256(f"genome-v2|{seed}".encode("utf-8")).digest()
    axes: dict[str, Any] = {}
    for i, key in enumerate(_GENE_KEYS):
        opts = DESIGN_GENES[key]["options"]
        if key in ("cover", "toc", "cards", "closing"):
            axes[key] = digest[i] % len(opts)
        else:
            # 用两字节扩展取样，避免字节值范围与选项数不整除造成偏差
            val = int.from_bytes(digest[15 + i * 2 : 17 + i * 2], "big")
            axes[key] = opts[val % len(opts)]
    dna = dict(axes)
    dna.update({
        "id": "genome",
        "label": _genome_label(axes),
        "genome": _genome_string(axes),
        "axes": axes,
        "preset": "",
        "tone": "dark" if axes.get("palette") in ("dark", "accent") else "light",
    })
    return dna

_STYLE_ALIASES = {d["id"]: d["id"] for d in STYLE_DNA}
_STYLE_ALIASES.update({
    d["label"]: d["id"] for d in STYLE_DNA
})
_STYLE_ALIASES.update({
    "split": "swiss_editorial", "immersive": "midnight_cinema", "collage": "gallery_frame",
    "极简": "typographic_quiet", "商务": "swiss_editorial", "商务蓝": "swiss_editorial",
    "国风": "ticket_retro", "杂志": "magazine_duo", "电影": "midnight_cinema",
    "杂志风": "magazine_duo", "画册": "arch_catalog", "手账": "ticket_retro",
    "科技": "hex_future", "未来": "hex_future", "复古": "ticket_retro",
})


def style_names() -> list[str]:
    """15 套起始风格 id（同时支持中文标签）；完整设计空间用 DESIGN_GENES 自由组合。"""
    return [str(d["id"]) for d in STYLE_DNA]


def style_dna(seed_or_name: int | str | None = None) -> dict[str, Any]:
    """解析出完整的 15 基因 DNA。

    - 先解析 `cover=1,toc=6,cards=9,...` 这类基因组串，再与预设/哈希底稿合并；
    - 显式点名 15 套起始风格时以该预设为底稿，再应用显式覆盖项；
    - 未点名时由 seed 逐基因独立取样，得到不重复的即兴基因组（不再是 15 选 1）。
    """
    raw = str(seed_or_name or "").strip()
    overrides: dict[str, Any] = {}
    if isinstance(seed_or_name, str):
        overrides = _parse_genome_spec(raw)
    base_dna: dict[str, Any] | None = None
    if raw and not overrides:
        if raw in _STYLE_ALIASES:
            wanted = _STYLE_ALIASES[raw]
            idx = next(i for i, d in enumerate(STYLE_DNA) if d["id"] == wanted)
            base_dna = _build_preset_dna(STYLE_DNA[idx], idx)
        else:
            low = raw.lower().replace(" ", "_")
            if low in _STYLE_ALIASES:
                wanted = _STYLE_ALIASES[low]
                idx = next(i for i, d in enumerate(STYLE_DNA) if d["id"] == wanted)
                base_dna = _build_preset_dna(STYLE_DNA[idx], idx)
            elif raw.isdigit():
                idx = (max(1, int(raw)) - 1) % len(STYLE_DNA)
                base_dna = _build_preset_dna(STYLE_DNA[idx], idx)
        if base_dna is None:
            seed = int(hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12], 16)
            base_dna = _build_improvised_dna(seed)
    elif isinstance(seed_or_name, int):
        base_dna = _build_improvised_dna(int(seed_or_name))
    else:
        base_seed = int(hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12], 16) if raw else 0
        base_dna = _build_improvised_dna(base_seed)

    if overrides:
        axes = dict(base_dna.get("axes") or _axes_from_mapping(base_dna))
        for k, v in overrides.items():
            if k in ("cover", "toc", "cards", "closing"):
                axes[k] = _gene_number({**axes, k: v}, k)
            else:
                axes[k] = _coerce_option(k, v, 0)
        out = dict(base_dna)
        out.update(axes)
        out["axes"] = axes
        out["genome"] = _genome_string(axes)
        if base_dna.get("preset"):
            out["id"] = f"{base_dna['preset']}+mix"
            out["label"] = f"{base_dna['label']}·混搭"
        else:
            out["id"] = "genome"
            out["label"] = _genome_label(axes)
        out["overrides"] = dict(overrides)
        return out

    out = dict(base_dna)
    out.update(out.get("axes") or _axes_from_mapping(out))
    return out


def style_index(dna: dict[str, Any]) -> int:
    for i, item in enumerate(STYLE_DNA):
        if item["id"] == dna.get("id"):
            return i
    return 0

_FILL_TAGS = ("a:noFill", "a:solidFill", "a:gradFill", "a:blipFill", "a:pattFill", "a:grpFill")

#: 用户硬约束：只允许矩形/圆角矩形（单/双圆角、切角圆角）与椭圆，禁止五角星、三角、多边形等花哨裁剪。
_SAFE_PICTURE_MASKS = frozenset({"rect", "roundRect", "round1Rect", "round2SameRect", "snipRoundRect", "ellipse"})


def normalize_mask(mask: str | None, radius: float = 0.10) -> tuple[str, float]:
    """返回 (合法预设名, 圆角系数 0..0.5)；只允许矩形/圆角矩形/椭圆，五角星等花哨几何一律回退圆角矩形。"""
    raw = str(mask or "").strip()
    key = _MASK_ALIASES.get(raw.lower(), raw)
    if key not in MASK_PRESETS:
        key = _MASK_ALIASES.get(raw.lower().replace(" ", ""), "roundRect")
    if key not in MASK_PRESETS:
        key = "roundRect"
    if key not in _SAFE_PICTURE_MASKS:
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