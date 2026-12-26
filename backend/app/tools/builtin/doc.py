"""文档工具：doc.generate_report（唯一的「真实产出」工具，**高风险**：必须已授权才执行）。

默认生成 DOCX：标题 / 摘要 / 本周进展 / 关键数据 / 风险与问题 / 下周计划，
同时落一份同名 .preview.html；模板 weekly 完整，meeting / summary 简化可用。
素材带小节标题时按标题切段，各节只取本节内容。

**文末不挂「来源引用」**：那是给写稿人自己核对用的清单，读文档的人用不到
（用户 2026-11-09 明确要求去掉，别再补回来）。素材来源仍记在产物 `extra.sources`
里供右栏展示，只是不写进正文。

format 参数支持多格式输出（清单见 `domain/formats.py` 的 `OUTPUT_FORMATS`，
当前是 docx / pdf / xlsx / pptx / txt）：前端「产物格式」选择器会把用户选的格式传进来
（默认与上传素材同格式），模型也可在 tool call 里显式指定 format。
"""

from __future__ import annotations

import io
import json
import os
import re
from pathlib import Path
from typing import Any, NotRequired, TypedDict

from ...core.security import safe_filename
from ...core.utils import (
    count_chars,
    new_id,
    now_iso,
    sha256_file,
    week_label,
)
from ...domain.entities import Artifact
from ...domain.formats import DEFAULT_OUTPUT_FORMAT, OUTPUT_FORMATS, describe_output_formats
from ...domain.rag import unsupported_facts
from ..spec import EFFECT_OUTPUT, ToolContext, tool

TEMPLATES = ("weekly", "meeting", "summary")

# 支持的产物格式统一由 `domain/formats.py` 定义——这里不再自己维护一份。
# 以前这里写着 docx/pdf/xlsx/txt，工具描述却承诺「还支持 md」，
# 而 `output_format not in OUTPUT_FORMATS` 会把 md 静默降级成 docx。

_SOURCE_TO_HEADING = {
    "summary": "摘要",
    "progress": "本周进展",
    "data": "关键数据",
    "risk": "风险与问题",
    "plan": "下周计划",
}


def _load_custom_templates(path: Path) -> dict[str, dict[str, Any]]:
    """读取 data/templates.json（TemplateService 维护的自定义模板镜像）。"""
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


class DocSection(TypedDict):
    heading: str
    paragraphs: list[str]
    """配图（只有「图文对照」这类章节才有）：data 是图片字节，caption 是图注。
    图片直接嵌进 docx，纯文本类渲染器退化成一行「（图1 …）」占位。"""
    images: NotRequired[list[dict[str, Any]]]


_DEFAULTS: dict[str, list[str]] = {
    # 以前这里放的是「完成了本周既定任务的梳理与交付」这类凑数句：
    # 素材里没写，文档却写得很满，用户一看就知道是假的（还容易当成事实引用）。
    # 现在一律如实说没写，宁缺毋滥。
    "progress": ["素材里没有「本周进展」这类内容，建议补充工作记录后再生成周报。"],
    "data": ["素材里没有可提取的量化数据。"],
    "risk": ["素材里没有提到风险与问题。"],
    "plan": ["素材里没有提到下一步计划。"],
}

# 图注 / 文件名标签不是数据，别当成「关键数据」列进报告
_FIGURE_LINE = re.compile(r"^(?:图|表)\s*\d+|^照片《|^【[^】]*】$")

# 「下周计划完成压测」这种句子同时含「完成」——会被「进展」的语义词抓走。
# 计划句有很稳的开头（下周 / 后续 / 待办 / 下一步），先认开头再让给它该去的那一节。
_PLAN_LEAD = re.compile(r"^\s*(?:下周|下月|下季度|后续|待办|下一步|接下来|计划|拟)")

# ---------- 小节识别 ----------
_HEADING_PREFIX = re.compile(
    r"^\s*(?:"
    r"#{1,4}\s*"
    r"|(?:[一二三四五六七八九十]+|\d{1,2})\s*[、.．)）]\s*"
    r"|[（(]\s*(?:[一二三四五六七八九十]+|\d{1,2})\s*[)）]\s*"
    r"|【\s*"
    r")"
)

# 小节名词表。这里只做「这一节属于哪一类」的归类，不猜内容——
# 归不进去的行会照原样进正文，不会因为词表没有它就丢内容。
#
# 为什么要铺这么宽：真实素材的写法比模板野得多。同一件事有人写「本周进展」，
# 有人写「本周完成」「主要工作」「交付情况」，还有人直接写「一、做了什么」。
# 词表窄一位，那一节就被当成正文塞进别的小节，用户看到的是「风险与问题」里
# 混进了三条进展——比漏掉更难收拾。
_HEADING_KEYS: tuple[tuple[str, str], ...] = (
    # ---- 进展：本周做了什么 ----
    ("风险与问题", "risk"),
    ("风险与挑战", "risk"),
    ("风险与应对", "risk"),
    ("风险与措施", "risk"),
    ("风险与依赖", "risk"),
    ("问题与风险", "risk"),
    ("本周进展", "progress"),
    ("工作进展", "progress"),
    ("项目进展", "progress"),
    ("研发进展", "progress"),
    ("本周工作", "progress"),
    ("本周完成", "progress"),
    ("本周重点", "progress"),
    ("本周产出", "progress"),
    ("工作内容", "progress"),
    ("主要工作", "progress"),
    ("主要进展", "progress"),
    ("完成情况", "progress"),
    ("完成事项", "progress"),
    ("交付情况", "progress"),
    ("交付内容", "progress"),
    ("阶段成果", "progress"),
    ("里程碑", "progress"),
    ("进展情况", "progress"),
    ("工作回顾", "progress"),
    ("进展", "progress"),
    # ---- 数据：能量化的东西 ----
    ("关键数据", "data"),
    ("关键指标", "data"),
    ("核心数据", "data"),
    ("量化数据", "data"),
    ("数据看板", "data"),
    ("效果数据", "data"),
    ("数据", "data"),
    ("指标", "data"),
    ("数字", "data"),
    # ---- 计划：接下来做什么 ----
    ("下周计划", "plan"),
    ("下周工作", "plan"),
    ("下周安排", "plan"),
    ("下周重点", "plan"),
    ("后续计划", "plan"),
    ("后续安排", "plan"),
    ("下步计划", "plan"),
    ("工作计划", "plan"),
    ("下周承诺", "plan"),
    ("承诺事项", "plan"),
    ("待办事项", "plan"),
    ("待办清单", "plan"),
    ("行动项", "plan"),
    ("行动计划", "plan"),
    ("下一步", "plan"),
    ("待办", "plan"),
    ("计划", "plan"),
    ("安排", "plan"),
    # ---- 会议 ----
    ("议题与讨论", "topics"),
    ("会议议题", "topics"),
    ("会议内容", "topics"),
    ("讨论纪要", "topics"),
    ("讨论", "topics"),
    ("议题", "topics"),
    ("结论与待办", "conclusion"),
    ("讨论与结论", "conclusion"),
    ("会议结论", "conclusion"),
    ("结论", "conclusion"),
    ("决议", "conclusion"),
    ("共识", "conclusion"),
    # ---- 摘要 / 来源 ----
    # 「来源」这一族留着只为**认出来并丢掉**：素材自己带了一节「参考资料」时，
    # 别把它当正文塞进摘要或要点；成稿里也不再输出这一节（见 _sections_from_material）。
    ("来源引用", "sources"),
    ("参考来源", "sources"),
    ("资料来源", "sources"),
    # 「关键文件索引」这类节本质也是出处清单：列一串源码路径给写稿人核对用，
    # 读者用不到。认成 sources 才不会照抄进成稿（用户 2026-11-10 又点了一次）。
    ("关键文件索引", "sources"),
    ("文件索引", "sources"),
    ("代码索引", "sources"),
    ("源码索引", "sources"),
    ("来源", "sources"),
    ("出处", "sources"),
    ("一句话结论", "summary"),
    ("核心结论", "summary"),
    ("总体结论", "summary"),
    ("执行摘要", "summary"),
    ("摘要", "summary"),
    ("概述", "summary"),
    ("概况", "summary"),
    ("总览", "summary"),
    ("背景", "summary"),
    ("总结", "summary"),
)
_HEADING_KEYS_SORTED = tuple(sorted(_HEADING_KEYS, key=lambda item: -len(item[0])))

_HEADER_LINE = re.compile(
    r"^\s*(?:时间|地点|参会(?:人员)?|与会(?:人员)?|主持人?|记录人?|日期|"
    r"会议主题|会议名称|列席(?:人员)?)\s*[:：]"
)

#: 词表里没有、但一看就是小节标题的行：中文序号打头（一、／（一））、短、不带句读。
#:
#: 词表铺到 90+ 条也总会有漏的（「六、杂项」「七、附：联系人」）。漏了就整段塞进
#: 上一节，用户在自己的文档里看不到自己写的那一节。所以这里补一条兜底：
#: 中文序号 + 短标题，就当小节。**只认中文序号**——「1. 完成联调」这种多半是
#: 列表项，认成小节会把一份清单拆成十节。
_LOOSE_HEADING = re.compile(
    r"^\s*(?:[一二三四五六七八九十]{1,3}\s*[、.．]|[（(]\s*[一二三四五六七八九十]{1,3}\s*[)）])\s*\S"
)


def _loose_heading(line: str) -> str:
    """词表外的小节标题 → 标题文本；不像标题就返回空串。"""
    if not _LOOSE_HEADING.match(line):
        return ""
    clean = _strip_heading_prefix(line)
    if not clean or len(clean) > 16:
        return ""
    if re.search(r"[。；，,;！？!?]", clean):
        return ""
    return clean


def _strip_heading_prefix(line: str) -> str:
    candidate = line
    for _ in range(2):
        if _HEADING_PREFIX.match(candidate):
            candidate = _HEADING_PREFIX.sub("", candidate, count=1).strip()
        else:
            break
    return candidate


# 素材名结尾常见的日期尾巴：`报告_2026-10-26`、`周记2026年10月` 这类信息已经在文件名后半段
# 出现过（产物的日期），留着只会把真正能区分的部分挤掉。
_DATE_TAIL = re.compile(r"[\s_\-—]*\d{4}\s*[-年./]?\s*\d{1,2}\s*[-月./]?\s*\d{1,2}\s*日?$")
_BRACKETS: tuple[tuple[str, str], ...] = (
    ("（", "）"),
    ("(", ")"),
    ("【", "】"),
    ("《", "》"),
    ("[", "]"),
)


def _trim_bracket(name: str, limit: int) -> str:
    """按字数截断，但不把括号切成一半。

    「24级软件工程（智慧能源」这种半截括号看起来像文件名坏了；
    截断点落在未闭合的左括号里时，退回到括号前再截一次。
    """
    if len(name) <= limit:
        return name
    cut = limit
    for left, right in _BRACKETS:
        if name.rfind(left, 0, cut) > name.rfind(right, 0, cut):
            cut = name.rfind(left, 0, cut)
    return name[:cut].rstrip(" _-—·（(【《[、,，")


def _source_name(source: dict[str, Any], limit: int = 16) -> str:
    """一份素材的可读名：去扩展名、去日期尾巴、截断时不破括号。"""
    name = Path(str(source.get("filename") or "")).stem.strip()
    name = _DATE_TAIL.sub("", name).strip(" _-—·")
    return _trim_bracket(name, limit)


def sources_label(sources: list[dict[str, Any]] | None, limit: int = 16) -> str:
    """素材名标签：一份直接用原名，多份取第一份 + 「等 N 份」。

    放在文件名的**最前面**：右栏窄、从尾部截断，能区分的部分必须落在前半段。
    以前是「摘要_日期」开头，产物列表里每份都以「摘要」打头，看着全一样。
    """
    names = [name for name in (_source_name(source, limit) for source in sources or []) if name]
    if not names:
        return ""
    return names[0] if len(names) == 1 else f"{names[0]}等{len(names)}份"


# 跟模板目录里的内置名保持一致（文件摘要 / 工作周报 / 会议纪要）
TYPE_LABEL = {"weekly": "工作周报", "meeting": "会议纪要", "summary": "文件摘要"}


def doc_title_for(template: str, sources: list[dict[str, Any]] | None) -> str:
    """文档标题（也进文件名）：素材名 · 产物类型，没素材时才退回「类型（日期）」。

    标题里原来只有「文件摘要（2026-10-26）」，一天里出几份就长得一模一样。
    """
    label = TYPE_LABEL.get(template, "素材报告")
    when = f"（{week_label()}）" if template == "weekly" else ""
    name = sources_label(sources)
    if name:
        return f"{name} · {label}{when}"
    return f"{label}（{week_label() if template == 'weekly' else now_iso()[:10]}）"


def _material_title(text: str) -> str:
    """素材首行如果是标题，就把它当标题用。

    「退款率复盘」比「数据分析报告」更像人话——标题该从内容里长出来，不是从
    模板里套出来。判断只认「短、不带句读、不是栏目行、不是图注」这四条：
    首行是「时间：2026-10-20」这种栏目行、或者干脆是小节标题时，都当没有标题。
    """
    for raw in (text or "").splitlines()[:5]:
        line = raw.strip().lstrip("#").strip()
        if not line:
            continue
        if len(line) > 24:
            continue
        if _HEADER_LINE.match(line) or _FIGURE_LINE.match(line):
            continue
        if _HEADING_PREFIX.match(line):
            return ""  # 首行就是「一、本周进展」：这份素材没有标题行
        if re.search(r"[。；，,;！？!?]", line):
            continue
        return line
    return ""


#: 标题里出现这些词、且只有它们时，说明首行是「周报」这种通用名，不是真标题。
_GENERIC_TITLE_WORDS = (
    "周报",
    "月报",
    "日报",
    "纪要",
    "记录",
    "摘要",
    "报告",
    "汇报",
    "总结",
    "方案",
    "通知",
)


def _is_generic_title(name: str, template: str = "") -> bool:
    """通用词标题（「工作周报」「文件摘要」）没有区分度，不能直接拿来当产物名。"""
    if template and name == TYPE_LABEL.get(template):
        return True
    return any(word in name for word in _GENERIC_TITLE_WORDS) and len(name) <= 6


_TITLE_EXT = re.compile(r"\.(?:docx?|pdf|xlsx?|pptx?|txt|md|csv|html?)$", re.IGNORECASE)


def _clean_title_stem(value: str) -> str:
    """把模型/素材给的标题清洗成可直接落盘的文件名主干（不含扩展名）。"""
    raw = _TITLE_EXT.sub("", (value or "").strip()).strip()
    if not raw or not raw.strip(" ._-—·"):
        return ""
    clean = safe_filename(raw)
    clean = _trim_bracket(clean, 60).strip(" ._-—·")
    return "" if clean in {"", ".", ".."} else clean


def artifact_stem(
    title: str,
    template: str,
    sources: list[dict[str, Any]] | None,
    text: str,
    *,
    today: str,
) -> str:
    """产物文件名主干：优先按用户需求/素材语义命名，不再机械拼接类型与日期。

    规则（与前端设计稿一致）：
    1. 显式 title（Agent 按「用户要什么 + 素材讲什么」起的名字）直接作为文件名；
    2. 没有 title 时取素材首行标题；
    3. 首行是通用词/没有标题行时退回素材名；
    4. 无素材也无标题才退回「类型（日期/周次）」。
    重名由 LocalFileStorage.new_artifact_path 追加 `(2)` 处理。
    """
    explicit = _clean_title_stem(title)
    if explicit:
        return explicit

    material = _material_title(text)
    if (
        material
        and material != sources_label(sources)
        and not _is_generic_title(material, template)
    ):
        cleaned = _clean_title_stem(material)
        if cleaned:
            return cleaned

    source_label = sources_label(sources, limit=40)
    if source_label:
        cleaned = _clean_title_stem(source_label)
        if cleaned:
            return cleaned

    label = TYPE_LABEL.get(template, "素材报告")
    when = week_label() if template == "weekly" else today[:10]
    return _clean_title_stem(f"{label}（{when}）") or "artifact"


def title_from_material(
    template: str,
    sources: list[dict[str, Any]] | None,
    text: str,
) -> str:
    """按素材内容起标题；素材没有标题行时退回「素材名 · 类型」。"""
    fallback = doc_title_for(template, sources)
    name = _material_title(text)
    if not name or name == TYPE_LABEL.get(template):
        return fallback
    if name == sources_label(sources):
        return fallback
    # 「工作周报」这类通用词当标题没有信息量，还不如带素材名
    if _is_generic_title(name):
        return fallback
    when = f"（{week_label()}）" if template == "weekly" else ""
    return f"{name} · {TYPE_LABEL.get(template, '报告')}{when}"


def _canonical_section(title: str) -> str | None:
    clean = re.sub(r"^[\s\-—–·#【\[]+", "", title.strip())
    clean = re.sub(r"[（(][^）)]*[）)]\s*$", "", clean).strip()
    clean = re.sub(r"^[\s\-—–·#【\[]+", "", clean)
    clean = re.sub(r"[\s：:、.．)）】\]]+$", "", clean)
    if not clean or len(clean) > 16:
        return None
    for key, canonical in _HEADING_KEYS_SORTED:
        if clean == key:
            return canonical
    return None


def _display_heading(text: str, fallback: str) -> str:
    """素材里的原标题 → 能直接当小节名的那一行。

    去掉首尾标点、去掉「（补充）」这类尾巴，太长就截断。标题是读者找东西的锚，
    素材写「退款率复盘」就还叫「退款率复盘」——换成「关键数据」，他反而找不到了。
    """
    clean = text.strip()
    clean = re.sub(r"^[\s\-—–·#【\[]+", "", clean)
    clean = re.sub(r"[\s：:、.．)）】\]]+$", "", clean)
    clean = clean.strip()
    if not clean:
        return fallback
    return clean[:24]


def _split_named(text: str) -> tuple[list[tuple[str, str, list[str]]], str]:
    """按素材自己的小节切，**保留原标题与顺序**：`[(归类键, 原标题, 行), …]`。

    以前只返回 `{归类键: 内容}`：素材写「二、退款率复盘」，归一下类就变成
    「关键数据」——标题被换成了模板词，用户在自己的文档里找不到自己写的那一节。
    结构也不该是模板给的：素材按什么顺序讲，文档就按什么顺序排。
    """
    blocks: list[tuple[str, str, list[str]]] = []
    preamble: list[str] = []
    current: int | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        stripped = _strip_heading_prefix(line)
        canonical = _canonical_section(stripped)
        if canonical:
            blocks.append((canonical, _display_heading(stripped, canonical), []))
            current = len(blocks) - 1
            continue
        loose = _loose_heading(line)
        if loose:
            blocks.append(("other", _display_heading(loose, "小节"), []))
            current = len(blocks) - 1
            continue
        if current is None:
            preamble.append(line)
        else:
            blocks[current][2].append(line)
    return blocks, "\n".join(preamble)


def _split_sections(text: str) -> tuple[dict[str, str], str]:
    """`{归类键: 内容}` + 前言。归类键会合并同名小节（老调用方按字典取内容）。"""
    blocks, preamble = _split_named(text)
    if not blocks:
        return {}, text
    merged: dict[str, list[str]] = {}
    for canonical, _heading, lines in blocks:
        merged.setdefault(canonical, []).extend(lines)
    return {key: "\n".join(value) for key, value in merged.items()}, preamble


def _sentences(text: str) -> list[str]:
    parts: list[str] = []
    for line in re.split(r"\n+", text):
        line = line.strip().strip("•-*# ")
        if not line or _FIGURE_LINE.match(line):
            continue
        for segment in re.split(r"(?<=[。；;！!？?])|\s{2,}", line):
            segment = segment.strip()
            if len(segment) >= 8:
                parts.append(segment[:160])
    seen: set[str] = set()
    result: list[str] = []
    for sentence in parts:
        if sentence not in seen:
            seen.add(sentence)
            result.append(sentence)
    return result


def _pick(sentences: list[str], keywords: tuple[str, ...], limit: int) -> list[str]:
    return [sentence for sentence in sentences if any(key in sentence for key in keywords)][:limit]


def _data_points(text: str, limit: int = 6) -> list[str]:
    points: list[str] = []
    for line in re.split(r"\n+", text):
        line = line.strip().strip("•-* ")
        if not line or _HEADER_LINE.match(line) or _FIGURE_LINE.match(line):
            continue
        for segment in re.split(r"(?<=[。；;])", line):
            segment = segment.strip()
            if not segment or not re.search(r"\d", segment) or len(segment) < 4:
                continue
            if segment in points:
                continue
            points.append(segment[:120])
            if len(points) >= limit:
                return points
    return points


def _section(parts: dict[str, str], key: str) -> str | None:
    content = (parts.get(key) or "").strip()
    return content or None


def _join_sents(sentences: list[str], limit: int = 2) -> str:
    cleaned = [re.sub(r"[。；;，,、\s]+$", "", sentence) for sentence in sentences[:limit]]
    return "；".join(item for item in cleaned if item)


def _stats_lines(facts: dict[str, Any] | None) -> list[str]:
    """脚本体检出来的真实结构，写成「关键数据」能直接读的一行句话。"""
    totals = (facts or {}).get("totals") or {}
    if not totals.get("files"):
        return []
    files = int(totals.get("files") or 0)
    paras = int(totals.get("paragraphs") or 0)
    chars = int(totals.get("chars") or 0)
    lines = [f"素材 {files} 份，正文 {paras} 段，合计 {chars:,} 字。"]
    extras: list[str] = []
    if totals.get("images"):
        extras.append(f"内嵌图片 {int(totals['images'])} 张")
    if totals.get("tables"):
        extras.append(f"表格 {int(totals['tables'])} 张")
    if totals.get("headings"):
        extras.append(f"标题 {int(totals['headings'])} 处")
    if extras:
        lines.append("结构：" + "、".join(extras) + "。")
    captions = _figure_captions(facts)
    if captions:
        lines.append("图注：" + "、".join(captions[:6]) + "。")
    return lines


def _figure_captions(facts: dict[str, Any] | None) -> list[str]:
    captions: list[str] = []
    for item in (facts or {}).get("files") or []:
        for caption in item.get("figures") or []:
            text = str(caption).strip()
            if text and text not in captions:
                captions.append(text)
    # 有「图1 / 表2」这种编号图注时就用它，别把「照片《…》感悟」这类标签也列一遍
    numbered = [text for text in captions if re.match(r"^[图表]\s*\d+", text)]
    return numbered or captions


def _key_points(text: str, limit: int = 6) -> list[str]:
    """要点：原文档里有内容的段落，各取一句，不加工、不改写。"""
    points: list[str] = []
    for raw in re.split(r"\n+", text or ""):
        line = raw.strip().strip("•-* ")
        if len(line) < 12 or _FIGURE_LINE.match(line):
            continue
        if _canonical_section(_strip_heading_prefix(line)):
            continue
        first = re.split(r"(?<=[。；;！!？?])", line)[0].strip()
        first = first[:80] + ("…" if len(first) > 80 else "")
        if first and first not in points:
            points.append(first)
        if len(points) >= limit:
            break
    return points


# ---------------- 结构识别（摘要用） ----------------
# 摘要不是「取前两句」，而是先看清文档结构：标题、图注、每组图下的正文，再按结构成文。
# 这些判定都只用可验证的文本特征，不猜语义——猜出来的「总结」比不写更糟。

_CAPTION_LINE = re.compile(r"^(?:图|表)\s*[0-9一二三四五六七八九十]+")
_PHOTO_LABEL = re.compile(r"^照片《[^》]{1,24}》")
_SENTENCE_TAIL = re.compile(r"[。！？!?…]$")


def _norm_text(text: str) -> str:
    """判重用的归一化：去掉空白与标点，只留字词。"""
    return re.sub(r"[\s，。；、！？：,.!?:;\"'“”‘’（）()《》【】\[\]\-—–_/\\|]+", "", text or "")


def _split_sentences(paragraph: str) -> list[str]:
    text = (paragraph or "").strip()
    if not text:
        return []
    parts = [seg.strip() for seg in re.split(r"(?<=[。！？!?])", text) if seg.strip()]
    return parts or [text]


def _clip_phrase(sentence: str, limit: int = 60) -> str:
    text = re.sub(r"[。；;，,、\s]+$", "", (sentence or "").strip())
    return text[:limit] + ("…" if len(text) > limit else "")


#: 文末「来源：素材.docx」「依据《x.md》整理」「代码位置沿用…」这类落款行。
#: 都是写稿人自己核对用的出处说明，读者用不到（用户 2026-11-09 / 11-10 两次要求去掉）。
_SOURCE_NOTE = re.compile(
    r"^\s*(?:来源|资料来源|参考来源|参考资料|参考文献|出处|引用)\s*[:：]"
    r"|^\s*(?:依据|根据|整理自|摘录自|改编自|基于)\s*《[^》]+》\s*"
    r"(?:整理|编写|改写|摘录|汇总|而成)"
    r"|^\s*代码位置沿用"
)
#: 「来源引用 / 关键文件索引」这一类小节标题。
#: 可带 markdown 井号，也可带「六、」这种中文编号——素材和模型两种写法都得认出来。
_SOURCE_HEADING = re.compile(
    r"^\s*(?:#{0,6}\s*)?(?:[一二三四五六七八九十]{1,3}\s*[、.．]\s*)?"
    r"(?:来源引用|引用来源|参考来源|资料来源|参考资料|参考文献|"
    r"关键文件索引|文件索引|代码索引|源码索引)\s*#*\s*$"
)
#: 行内引用：`[S3]`、`[Kca98ea95ba35]`、`[W1]`，以及「（来源：…）」「【出处：…】」这类括注。
#: 用户 2026-12-05 明确要求：引用只留在智能体的思考/检索里，交付文档正文不要出现。
_INLINE_CITATION = re.compile(
    r"(?<![A-Za-z0-9])\[\s*(?:S\d{1,3}|K[0-9A-Za-z]{8,}|W\d{1,2})\s*\](?![A-Za-z0-9])"
    r"|【\s*(?:来源|出处|参考来源|资料来源)\s*[:：][^】]{0,160}】"
    r"|（\s*(?:来源|出处)\s*[:：][^）]{0,100}）"
    r"|\(\s*(?:来源|出处|source)\s*[:：][^)]{0,100}\)",
    re.IGNORECASE,
)
#: 下一节的标题：只有真的是标题才结束「整节丢弃」，免得把正文里一句短句当成新节
_NEXT_HEADING = re.compile(
    r"^\s*#{1,6}\s+\S"
    r"|^\s*(?:[一二三四五六七八九十]{1,3}\s*[、.．]|[（(]\s*[一二三四五六七八九十]{1,3}\s*[)）])\s*\S"
)


def _strip_inline_citations(text: str) -> str:
    """删掉正文句末的引用编号与行内出处括注（只动引用，不动正文事实）。

    模型在 RAG 轮次里会把 `[S3]` 当成「有依据」写进正文；用户要的是干净的稿子，
    引用只留在思考/检索过程。`《文件名》§章节` 这种整行落款由 `_SOURCE_NOTE` 处理，
    这里只兜行内标记，避免把正文里正常提到的书名一起删掉。
    """
    cleaned = _INLINE_CITATION.sub("", text or "")
    # `事实 [S3] 。` 被删后会在标点前留一个空格；中文正文里这个空格很显眼
    cleaned = re.sub(r"[ \t]+(?=[，。；、！？：,.;!?])", "", cleaned)
    return re.sub(r"(?m)^[ \t]+", "", cleaned)


def _strip_source_notes(text: str) -> str:
    """删掉「来源引用 / 关键文件索引」整节与「来源：…」「依据《…》整理」落款行。

    这些出处清单是写稿人自己核对用的（哪份素材的第几段、代码在哪个文件），
    读文档的人不会看，也不该占正文一节——用户 2026-11-09 明确要求去掉，
    11-10 又指出带编号的「六、关键文件索引」和「依据《x.md》整理」没被拦住。
    骨架里那节已经不再生成，但正文是模型写的，不同模型时有时无地补一节出处，
    所以按行兜一层。只删「整节标题 + 该节内容」和「整行就是落款」，
    正文里顺带提到「来源」的句子不动；行内 `[S3]` 由 `_strip_inline_citations` 处理。
    """
    kept: list[str] = []
    skipping = False
    for raw in (text or "").splitlines():
        line = raw.strip()
        if _SOURCE_HEADING.match(line):
            skipping = True
            continue
        if skipping:
            if _NEXT_HEADING.match(line):
                skipping = False
            else:
                continue
        if _SOURCE_NOTE.match(line):
            continue
        kept.append(raw)
    return _strip_inline_citations("\n".join(kept)).strip()


def _is_heading_line(line: str) -> bool:
    """短、不带句末标点、不像图注 —— 按标题处理。"""
    if _CAPTION_LINE.match(line):
        return False
    # 「照片《杉道晴光》感悟」是一组图文的标签，不是图注本身
    if _PHOTO_LABEL.match(line):
        return True
    if _HEADING_PREFIX.match(line):
        return True
    return (
        len(line) <= 24 and not _SENTENCE_TAIL.search(line) and not re.search(r"[，,；;、]", line)
    )


def _strip_source_headers(text: str, sources: list[dict[str, Any]]) -> str:
    """去掉 file.read 拼进去的「【文件名】」分隔行。

    它是多份素材之间的分隔标记，不是文档标题；留着会被当成第一个小标题，
    摘要开头就变成「《【24级…docx】》是一篇图文稿」——读起来像文件名坏了。
    """
    headers = {f"【{str(source.get('filename') or '').strip()}】" for source in sources}
    headers.discard("【】")
    if not headers:
        return text
    return "\n".join(line for line in text.splitlines() if line.strip() not in headers)


def _doc_blocks(text: str) -> list[tuple[str, str]]:
    """把素材正文切成 (标题 / 图注 / 正文) 三类块，并去掉重复段。

    解析器给的是纯文本，没有样式信息，只能按可判定的特征分类。
    判重按「去标点后相同」：同一份材料重复上传时，摘要与要点会整段重复。
    """
    blocks: list[tuple[str, str]] = []
    seen: set[str] = set()
    for raw in (text or "").splitlines():
        line = raw.strip().lstrip("#").strip()
        if not line:
            continue
        key = _norm_text(line)
        if not key or key in seen:
            continue
        seen.add(key)
        if _CAPTION_LINE.match(line):
            kind = "caption"
        elif _is_heading_line(line):
            kind = "heading"
        else:
            kind = "body"
        blocks.append((kind, line))
    return blocks


def _doc_groups(blocks: list[tuple[str, str]]) -> list[dict[str, str]]:
    """图注 → 该组图下的正文（感悟）。

    既认「照片《杉道晴光》感悟」这种小标题，也认紧随图注的正文；
    小标题就是文档标题时不算（那只是文章名，不是这一组的标签）。
    """
    title = next((line for kind, line in blocks if kind == "heading"), "")
    groups: list[dict[str, str]] = []
    for index, (kind, line) in enumerate(blocks):
        if kind != "caption":
            continue
        label = ""
        for prev_kind, prev in reversed(blocks[:index]):
            if prev_kind == "heading":
                label = "" if prev == title else prev
                break
            if prev_kind == "caption":
                break
        body = ""
        for next_kind, nxt in blocks[index + 1 :]:
            if next_kind == "body":
                body = nxt
                break
            if next_kind == "caption":
                break
        groups.append({"caption": line, "label": label, "body": body})
    return groups


def _summary_overview(
    title: str,
    groups: list[dict[str, str]],
    bodies: list[str],
) -> str:
    """摘要：一句「这是什么 + 有多大」，一到两句「分别写了什么」。

    以前是「取正文前两句」，于是散文摘要永远停在开头的场景描写上——
    后续内容（第二组照片、作者的感受）全部丢失，读者看完不知道文章写了什么。
    """
    chars = sum(len(body) for body in bodies)
    captions = [group["caption"] for group in groups[:4]]

    if groups:
        first = (
            f"《{title}》是一篇图文稿，收录 {len(groups)} 组「照片 + 感悟」"
            f"（{'、'.join(captions)}），{len(bodies)} 段正文"
        )
        first += f"、{chars:,} 字。" if chars else "。"
    elif len(bodies) > 1:
        first = f"《{title}》共 {len(bodies)} 段正文" + (f"、{chars:,} 字。" if chars else "。")
    else:
        first = f"《{title}》" + (f"共 {chars:,} 字。" if chars else "。")
    sentences = [first]

    leads: list[str] = []
    if groups:
        for group in groups[:4]:
            first = _split_sentences(group["body"])[0] if group["body"] else ""
            if first:
                leads.append(f"{group['caption']}：{_clip_phrase(first, 52)}")
    else:
        for paragraph in bodies[:2]:
            first = _split_sentences(paragraph)[0]
            if first:
                leads.append(_clip_phrase(first, 60))
    if leads:
        sentences.append("；".join(leads) + "。")
    return "".join(sentences)


def _summary_stats(
    sources: list[dict[str, Any]],
    groups: list[dict[str, str]],
    bodies: list[str],
    figures: list[dict[str, Any]],
    facts: dict[str, Any] | None,
) -> list[str]:
    """素材构成：按「去重之后」的真实结构计数。

    以前直接用脚本体检的数字，而脚本数的是上传份数——
    同一份材料传了三次就写成「正文 7 段」，可实际只有 2 段，看着像漏读了内容。
    """
    if not bodies and not groups:
        return []
    chars = sum(len(body) for body in bodies)
    unique = (
        len({_norm_text(str(source.get("text") or "")) for source in sources}) if sources else 0
    )
    head = f"素材 {len(sources)} 份"
    if unique and unique < len(sources):
        # 同一份稿子重复上传时，段数按去重后算，但要说明「份数少在哪」，否则用户以为漏读
        head += f"（{len(sources) - unique} 份内容重复，已按正文去重）"
    lines = [f"{head}，正文 {len(bodies)} 段，合计 {chars:,} 字。"]
    extras: list[str] = []
    if figures:
        extras.append(f"内嵌图片 {len(figures)} 张")
    tables = int(((facts or {}).get("totals") or {}).get("tables") or 0)
    if tables:
        extras.append(f"表格 {tables} 张")
    if extras:
        lines.append("结构：" + "、".join(extras) + "。")
    captions = [group["caption"] for group in groups[:6]]
    if captions:
        lines.append("图注：" + "、".join(captions) + "。")
    return lines


def _summary_points(groups: list[dict[str, str]], bodies: list[str], limit: int = 6) -> list[str]:
    """要点：每组图/每段取「除摘要已引用之外」的那句，按组标注，不按句子序号乱切。

    摘要引了每组的第一句（场景），要点就给这一组的落点句（作者的感受/结论），
    两处不重复，读起来才是「摘要 + 要点」而不是同一段话被切两半。
    """
    points: list[str] = []
    if groups:
        for group in groups:
            sentences = _split_sentences(group["body"])
            if not sentences:
                continue
            pick = sentences[-1] if len(sentences) > 1 else sentences[0]
            points.append(f"{group['caption']}：{_clip_phrase(pick, 80)}")
        return points[:limit]

    seen: set[str] = set()
    for paragraph in bodies:
        first = _split_sentences(paragraph)[0]
        key = _norm_text(first)
        if not first or key in seen:
            continue
        seen.add(key)
        points.append(_clip_phrase(first, 80))
        if len(points) >= limit:
            break
    return points


def _apply_outline(sections: list[DocSection], outline: dict[str, Any] | None) -> list[DocSection]:
    """模型自己写的摘要/要点优先（它读过全文，比规则抽取更准）。

    只允许替换「摘要 / 要点」两节的正文，章节骨架仍由模板决定：
    模型少给、给错类型都不至于把文档结构搞乱。
    """
    if not isinstance(outline, dict) or not outline:
        return sections
    summary = outline.get("摘要") or outline.get("summary")
    points = outline.get("要点") or outline.get("points")
    for section in sections:
        if section["heading"] == "摘要" and isinstance(summary, str) and summary.strip():
            section["paragraphs"] = [summary.strip()[:600]]
        elif section["heading"] == "要点" and isinstance(points, list):
            cleaned = [str(item).strip()[:200] for item in points if str(item).strip()]
            if cleaned:
                section["paragraphs"] = cleaned[:8]
    return sections


# 只留骨架、不留占位句：没素材时每节写一句「素材里没有…」，用户拿到的是一份
# 处处在提醒他「你什么都没给我」的稿子，既不能交付也没法改。留一个干净的空架子，
# 他能直接往里填，我们也不会把「没读到」写成「没有」。
TEMPLATE_HEADINGS: dict[str, tuple[str, ...]] = {
    "weekly": ("摘要", "本周进展", "关键数据", "风险与问题", "下周计划"),
    "meeting": ("摘要", "议题与讨论", "结论与待办"),
    "summary": ("摘要", "要点"),
}


def _join_named(named: list[tuple[str, str, list[str]]]) -> dict[str, str]:
    """`[(归类键, 原标题, 行)]` → `{归类键: 内容}`（同名小节合并）。"""
    merged: dict[str, list[str]] = {}
    for canonical, _heading, lines in named:
        merged.setdefault(canonical, []).extend(lines)
    return {key: "\n".join(value) for key, value in merged.items()}


def _sections_from_material(
    named: list[tuple[str, str, list[str]]],
    summary: str,
    stats: list[str],
) -> list[DocSection]:
    """按素材自己的小节成文：顺序照抄、标题照抄、没写的节不编。

    这是「结构由素材决定」那一条的实现。素材写「一、退款率复盘」，文档里就是
    「一、退款率复盘」；素材没写风险，就不出现「风险与问题」——不编内容，
    也不留一句「素材里没有」占位。

    文末不再挂「来源引用」：那份出处清单是给写稿人自己核对用的，读者不会去看，
    也不该占正文的一节（用户 2026-11-09 明确要求去掉）。
    """
    lead = next((item for item in named if item[0] == "summary"), None)
    lead_text = _sentences("\n".join(lead[2]))[:2] if lead else []
    sections: list[DocSection] = [
        {"heading": lead[1] if lead else "摘要", "paragraphs": lead_text or [summary]}
    ]
    for canonical, heading, lines in named:
        if canonical in ("summary", "sources"):
            continue
        text = "\n".join(lines)
        if canonical == "data":
            # 脚本体检出来的真实结构排在前面：份数、段数、字数、图片、表格、图注
            paragraphs = stats + _data_points(text)
        elif canonical in ("progress", "risk", "topics", "other"):
            paragraphs = _sentences(text)[:4]
        else:  # plan / conclusion
            paragraphs = _sentences(text)[:3]
        if paragraphs:
            sections.append({"heading": heading, "paragraphs": paragraphs})
    return sections


def _build_sections(
    template: str,
    text: str,
    sources: list[dict[str, Any]],
    llm_text: str,
    facts: dict[str, Any] | None = None,
    figures: list[dict[str, Any]] | None = None,
) -> list[DocSection]:
    if not (text or "").strip() and not sources:
        return [
            {"heading": heading, "paragraphs": []}
            for heading in TEMPLATE_HEADINGS.get(template, TEMPLATE_HEADINGS["weekly"])
        ]
    named, preamble = _split_named(text)
    has_parts = bool(named)
    parts = _join_named(named)
    all_sents = _sentences(text)
    stats = _stats_lines(facts)

    progress_sec = _section(parts, "progress")
    progress_sents = _sentences(progress_sec) if progress_sec else []
    if has_parts:
        progress = progress_sents[:4] or _DEFAULTS["progress"]
    else:
        # 没有小节标题时先按周报语义词挑，挑不到就用原文段落首句——
        # 宁可给「素材原文」，也不拿一句放之四海皆准的假话凑数
        progress = (
            _pick(all_sents, ("完成", "推进", "上线", "交付", "修复", "支持", "整理", "本周"), 4)
            or _key_points(text, 4)
            or _DEFAULTS["progress"]
        )
        # 「下周计划完成压测」也含「完成」，会被上面的语义词抓进「本周进展」。
        # 计划句开头很稳（下周 / 后续 / 待办 / 下一步），按开头让给「下周计划」。
        progress = [line for line in progress if not _PLAN_LEAD.match(line)] or progress

    if llm_text:
        summary = llm_text.strip()[:600]
    elif progress_sents:
        summary = f"本报告基于 {len(sources)} 份素材整理：{_join_sents(progress_sents, 2)[:180]}"
    elif has_parts:
        # 摘要优先用「第一行 / 前言」，没有就退到第一小节的正文——
        # 素材里第一行往往就是标题（「退款率复盘」），短到一句摘要都拼不出来。
        first_body = "\n".join(named[0][2]) if named else ""
        lead_sents = _sentences(preamble) or _sentences(first_body) or _sentences(text)
        if lead_sents:
            summary = f"本报告基于 {len(sources)} 份素材整理：{_join_sents(lead_sents, 2)[:180]}"
        else:
            summary = f"素材共 {len(sources)} 份，未识别到小节标题与正文要点。"
    elif all_sents:
        summary = f"本报告基于 {len(sources)} 份素材整理：{_join_sents(progress, 2)[:180]}"
    else:
        summary = "本次任务未上传素材，以下内容需要补充材料后再生成。"

    data_sec = _section(parts, "data")
    data = _data_points(data_sec) if data_sec else _data_points(text)
    if not data:
        data = _data_points(preamble) if has_parts and preamble else []
    # 脚本体检出来的真实结构排在前面：份数、段数、字数、图片、表格、图注
    data = stats + data
    if not data:
        data = _DEFAULTS["data"]

    risk_sec = _section(parts, "risk")
    if has_parts:
        risk = _sentences(risk_sec)[:4] if risk_sec else _DEFAULTS["risk"]
    else:
        risk = (
            _pick(all_sents, ("风险", "问题", "阻塞", "延期", "不足", "待定", "困难", "依赖"), 4)
            or _DEFAULTS["risk"]
        )

    plan_sec = _section(parts, "plan")
    if has_parts:
        plan = _sentences(plan_sec)[:3] if plan_sec else _DEFAULTS["plan"]
    else:
        plan = (
            _pick(all_sents, ("下周", "计划", "后续", "待办", "下一步", "将", "准备"), 3)
            or _DEFAULTS["plan"]
        )

    if template == "meeting":
        # 素材里有自己的小节：按它的顺序与标题成文（「一、议题」就叫「议题」）
        if has_parts:
            return _sections_from_material(named, summary, stats)
        topics_sec = _section(parts, "topics")
        if has_parts:
            topics = _sentences(topics_sec)[:4] if topics_sec else progress_sents[:4]
        else:
            topics = progress
        topics = topics or _key_points(text, 4) or _DEFAULTS["progress"]
        conclusion_sec = _section(parts, "conclusion")
        if has_parts:
            conclusion = _sentences(conclusion_sec)[:3] if conclusion_sec else plan
        else:
            conclusion = plan
        return [
            {"heading": "摘要", "paragraphs": [summary]},
            {"heading": "议题与讨论", "paragraphs": topics},
            {"heading": "结论与待办", "paragraphs": conclusion},
        ]
    if template == "summary":
        # 摘要模板不套周报骨架：先认清「这是什么文档、由哪几组图文构成」，再按结构成文。
        body_text = _strip_source_headers(text, sources)
        blocks = _doc_blocks(body_text)
        groups = _doc_groups(blocks)
        bodies = [line for kind, line in blocks if kind == "body"]
        headings = [line for kind, line in blocks if kind == "heading"]
        doc_title = headings[0] if headings else (_source_name(sources[0]) if sources else "素材")
        overview = _summary_overview(doc_title or "素材", groups, bodies)
        points = _summary_points(groups, bodies)
        sections: list[DocSection] = [
            {"heading": "摘要", "paragraphs": [overview]},
            # 要点里放的是各组/各段的落点句；一条都没有才退回周报语义词挑出来的句子
            {"heading": "要点", "paragraphs": points or progress or _DEFAULTS["progress"]},
        ]
        structure = _summary_stats(sources, groups, bodies, figures, facts)
        if structure:
            sections.append({"heading": "素材构成", "paragraphs": structure})
        if figures:
            # 图文对照：把源文档里的照片按原顺序搬过来，图注照抄，预览才与原件一致
            sections.append({"heading": "图文对照", "paragraphs": [], "images": figures})
        return sections
    # 素材自己分了小节：结构、顺序、标题都照它的来。
    # 这一条是「文档骨架不能定死」的地方——模板只在素材没有结构时兜底。
    if has_parts:
        return _sections_from_material(named, summary, stats)
    # 素材没分小节（只有大段文字）：按周报语义词归一次类，归不进去的节不输出。
    # 以前这里会写「素材里没有提到风险与问题」，一份稿子五句「没有」——
    # 用户既不能交付也改不动。现在没有这块内容就不出现这一节。
    # 没有小节标题时，同一句原文可能同时被两类规则挑中（带数字的进展句同时命中
    # 「关键数据」）。所以先按语义分段（进展 → 风险 → 计划），最后才分「关键数据」：
    # 反过来的话，数据会把风险句抢走，结果「风险与问题」整节消失。
    pools: dict[str, tuple[str, list[str]]] = {
        "progress": ("本周进展", progress),
        "risk": ("风险与问题", risk),
        "plan": ("下周计划", plan),
        "data": ("关键数据", data),
    }
    used: set[str] = set()
    kept: dict[str, list[str]] = {}
    for key in ("progress", "risk", "plan", "data"):
        paragraphs = pools[key][1]
        if paragraphs == _DEFAULTS[key]:
            continue
        fresh = [line for line in paragraphs if line not in used]
        if fresh:
            used.update(fresh)
            kept[key] = fresh
    sections = [{"heading": "摘要", "paragraphs": [summary]}]
    for key in ("progress", "data", "risk", "plan"):
        if key in kept:
            sections.append({"heading": pools[key][0], "paragraphs": kept[key]})
    return sections


# ---------------- 配图搬运 ----------------
_MAX_FIGURES = 4
_MAX_FIGURE_SIDE = 1400
_MAX_FIGURE_BYTES = 900_000


def _shrink_image(blob: bytes) -> bytes:
    """大图先压到「正文里放得下」的尺寸：6MB 的随手拍原图塞进摘要，
    产物会从几十 KB 涨到十几 MB，预览也要多等好几秒。"""
    if len(blob) <= _MAX_FIGURE_BYTES:
        return blob
    try:
        from PIL import Image

        image = Image.open(io.BytesIO(blob))
        image.load()
        if max(image.size) > _MAX_FIGURE_SIDE:
            image.thumbnail((_MAX_FIGURE_SIDE, _MAX_FIGURE_SIDE))
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        out = io.BytesIO()
        image.save(out, format="JPEG", quality=82, optimize=True)
        shrunk = out.getvalue()
        return shrunk if len(shrunk) < len(blob) else blob
    except Exception:  # 图片破损 / 不支持的编码：按原样嵌入，别让整个产物失败
        return blob


def _docx_figures(path: str, limit: int = _MAX_FIGURES) -> list[dict[str, Any]]:
    """把源 docx 里的图片连同图注一起取出来（图注优先取紧随其后的 Caption 段）。

    这是「文件摘要预览里没有图」的根因：正文抽文本时图片被丢掉了，
    摘要只能拿到文字，预览自然只剩字。这里按正文顺序回读原始图片。
    """
    try:
        from docx import Document
        from docx.oxml.ns import qn
    except Exception:  # pragma: no cover - python-docx 是硬依赖
        return []
    try:
        document = Document(path)
    except Exception:
        return []

    paragraphs = document.paragraphs
    figures: list[dict[str, Any]] = []
    for index, paragraph in enumerate(paragraphs):
        blips = paragraph._p.findall(".//" + qn("a:blip"))
        if not blips:
            continue
        caption = ""
        for neighbour in (index + 1, index - 1):
            if not 0 <= neighbour < len(paragraphs):
                continue
            text = paragraphs[neighbour].text.strip()
            if not text:
                continue
            style = getattr(paragraphs[neighbour].style, "name", "") or ""
            if _CAPTION_LINE.match(text) or _PHOTO_LABEL.match(text) or style == "Caption":
                caption = text
                break
        for blip in blips:
            rel_id = blip.get(qn("r:embed"))
            part = document.part.related_parts.get(rel_id) if rel_id else None
            blob = getattr(part, "blob", b"") or b""
            if not blob:
                continue
            figures.append({"caption": caption, "data": _shrink_image(blob)})
            if len(figures) >= limit:
                return figures
    return figures


_IMAGE_SOURCE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")


def _image_figures_from_uploads(uploads: list[Any], seen: set[bytes] | None = None) -> list[dict[str, Any]]:
    """用户直接上传的图片素材 → PPT/文档配图池（如「用上传的 tea_hero.png」）。"""
    figures: list[dict[str, Any]] = []
    seen = seen if seen is not None else set()
    for upload in uploads or []:
        ext = str(getattr(upload, "ext", "") or Path(str(getattr(upload, "filename", ""))).suffix.lstrip(".")).lower()
        if not ext.startswith("."):
            ext = "." + ext
        if ext not in _IMAGE_SOURCE_EXTS:
            continue
        path = Path(str(getattr(upload, "path", "") or ""))
        if not path.is_file():
            continue
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if not data or data in seen:
            continue
        seen.add(data)
        stem = Path(str(getattr(upload, "filename", "") or path.name)).stem
        figures.append({"caption": stem, "data": data})
        if len(figures) >= _MAX_FIGURES:
            break
    return figures


def _figures_from_sources(
    sources: list[dict[str, Any]], uploads: list[Any] | None = None
) -> list[dict[str, Any]]:
    """按素材顺序收集配图（docx 内嵌图 + 用户直接上传的图片）；同一张图只放一次。"""
    figures: list[dict[str, Any]] = []
    seen: set[bytes] = set()
    for source in sources:
        path = str(source.get("path") or "")
        if not path.lower().endswith(".docx"):
            continue
        for figure in _docx_figures(path):
            data = figure.get("data") or b""
            if not data or data in seen:
                continue
            seen.add(data)
            figures.append(figure)
            if len(figures) >= _MAX_FIGURES:
                return figures
    if uploads:
        for figure in _image_figures_from_uploads(uploads, seen):
            figures.append(figure)
            if len(figures) >= _MAX_FIGURES:
                break
    return figures


# ---------- 渲染 ----------
def _body_blocks(body: str) -> list[Any]:
    """模型写的整篇正文 → blocks。

    首块如果是 `# 标题` 就丢掉：标题由 `title` 参数决定（也进文件名），
    正文里再出现一遍会变成「一、工作周报 2026-W45」这种把自己当小节的开头。
    """
    from ...services.doc_render import parse_markdown

    blocks = parse_markdown(body)
    if blocks and blocks[0].kind == "heading" and blocks[0].level == 1:
        blocks = blocks[1:]
    return blocks


def _body_headings(body: str) -> list[str]:
    """正文里的小节名，进 `extra.sections`（产物详情/审计按它显示这一篇分了哪几节）。"""
    if not (body or "").strip():
        return []
    from ...services.doc_render import parse_markdown

    return [
        block.text for block in parse_markdown(body) if block.kind == "heading" and block.level > 1
    ]


def render_docx(
    title: str,
    sections: list[DocSection],
    path: Path,
    meta: dict[str, Any],
    *,
    body: str = "",
    subtitle: str = "",
    preset: str = "report",
    line: str = "",
    numbering: str = "",
    style: dict[str, Any] | None = None,
) -> None:
    """写 docx。

    `body` 是模型自己写的整篇 Markdown：给了就按它的标题层级/列表/表格还原，
    没给才用周报最常见的那几节兜底。两条路都经过 `services/doc_render` 那套版式——以前
    这里直接用默认模板的 `add_heading`，出来是宋体 + 蓝色标题，和界面预览对不上。

    `numbering` 是标题编号方案（cn / decimal / article / none）：周报用「一、」，
    论文与方案用「1.1.1」，合同用「第一条」，纪要与手册不编号。空着按 cn。

    `style` 是用户这一轮在「文档格式」里点的那几项（字体/字号/字型/行距/缩进/对齐）：
    他亲手点过的优先，没点的继续跟版式预设走。

    `meta` 仍然收着，但只用于文件属性：以前它会往正文第一段塞一行
    「生成时间 ｜ 模式 ｜ 来源」，那是给我们自己看的，用户拿到手是一句噪声。
    """
    from ...services.doc_render import blocks_from_sections, render_docx_blocks

    blocks = _body_blocks(body) if (body or "").strip() else blocks_from_sections(sections)
    render_docx_blocks(
        path,
        title=title,
        blocks=blocks,
        subtitle=subtitle,
        preset=preset,
        line=line or None,
        numbering=numbering,
        style=style,
    )


def _figure_note(figure: dict[str, Any]) -> str:
    """纯文本 / 表格 / PDF 里的图：给一行占位，图注保留，别让「图文对照」变成空章节。"""
    caption = str(figure.get("caption") or "").strip()
    return f"（图：{caption}）" if caption else "（图：原素材内嵌图片）"


def render_preview_html(
    title: str,
    sections: list[DocSection],
    meta: dict[str, Any],
    *,
    body: str = "",
    subtitle: str = "",
    preset: str = "report",
    numbering: str = "",
    style: dict[str, Any] | None = None,
) -> str:
    """预览 HTML：和 docx 走同一份 blocks，预览里能看到的表格，下载的文件里也有。

    preset 一起传进来：首行缩进这类只在某一档版式里出现的细节，预览也要跟着变，
    否则「预览里顶格、下载下来空两格」，用户会以为是排版出错。

    numbering 同理：预览是「一、摘要」、下载是「1. 摘要」，等于两份文件对不上。
    style（用户点的字体/字号/行距/缩进/对齐）同样要带进来，两条路只认一份设置。
    """
    from ...services.doc_render import blocks_from_sections, blocks_to_html

    blocks = _body_blocks(body) if (body or "").strip() else blocks_from_sections(sections)
    html = blocks_to_html(title, blocks, subtitle, preset=preset, numbering=numbering, style=style)
    return f'<div class="doc-preview">\n{html}\n</div>'


# ---------- 多格式渲染 ----------
def render_markdown(title: str, sections: list[DocSection], meta: dict[str, Any]) -> str:
    """Markdown 正文。

    仍然保留，但 `doc.generate_report` 已不产出 md：md 不是产物格式
    （见 `domain/formats.py` 里 can_output=False 的说明）。留着是因为
    「把结构化内容拼成 markdown」这件事在别处还有用（skill 模板、调试输出），
    删掉就得再写一遍。
    """
    lines = [f"# {title}", ""]
    for section in sections:
        lines.append(f"## {section['heading']}")
        lines.append("")
        for text in section.get("paragraphs") or [""]:
            lines.append(text)
        for figure in section.get("images") or []:
            lines.append(_figure_note(figure))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _markdown_sections(body: str) -> list[dict[str, Any]]:
    """Markdown body → 纯文本用的 sections；表格按行拍平成「a | b」。

    非 docx 的几种产物以前只看素材抽出来的 sections，模型写好的 body（包括
    小节和表格）根本没进文件。这里先统一把 body 变成可渲染的段落结构，
    txt 直接用它，xlsx / pptx 再各自按块处理。
    """
    from ...services.doc_render import parse_markdown

    sections: list[dict[str, Any]] = []
    current: dict[str, Any] = {"heading": "", "paragraphs": []}

    def flush() -> None:
        nonlocal current
        if current["heading"] or current["paragraphs"]:
            sections.append(current)
        current = {"heading": "", "paragraphs": []}

    for block in parse_markdown(body):
        if block.kind == "heading":
            flush()
            current = {"heading": block.text.strip(), "paragraphs": []}
            continue
        if block.kind == "paragraph":
            if block.text.strip():
                current["paragraphs"].append(block.text.strip())
        elif block.kind == "bullet":
            current["paragraphs"].extend(
                item.strip() for item in block.items if item.strip()
            )
        elif block.kind == "number":
            current["paragraphs"].extend(
                f"{index}. {item.strip()}"
                for index, item in enumerate(block.items, start=1)
                if item.strip()
            )
        elif block.kind == "table":
            rows = ([block.header] if block.header else []) + block.rows
            current["paragraphs"].extend(
                " | ".join(str(cell or "").strip() for cell in row) for row in rows
            )
        elif block.kind == "quote":
            if block.text.strip():
                current["paragraphs"].append(block.text.strip())
        elif block.kind == "figure":
            if block.caption.strip():
                current["paragraphs"].append(block.caption.strip())
        elif block.kind == "code" and block.text.strip():
            current["paragraphs"].append(block.text.strip())
    flush()
    return sections


def _render_text_sections(title: str, sections: list[dict[str, Any]]) -> str:
    """sections → txt。标题用词表里的【】标记，正文一行一段。"""
    from ...services.text_lexicon import section_mark

    left, right = section_mark("bold")
    lines = [title, ""]
    for section in sections:
        heading = str(section.get("heading") or "").strip()
        if heading:
            lines.append(f"{left}{heading}{right}")
        for text in section.get("paragraphs") or [""]:
            # 纯文本没有「首行缩进」可用，正文就是一行一段；前面挂「- 」会被预览
            # 当成项目符号（用户明确说过默认不要小圆点）。
            lines.append(str(text))
        for figure in section.get("images") or []:
            lines.append(_figure_note(figure))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_text(
    title: str,
    sections: list[DocSection],
    meta: dict[str, Any],
    body: str = "",
) -> str:
    """纯文本产物：靠标记与缩进分层（没有字号可用）。

    章节标记从 `text_lexicon` 取：txt / md / 日志三处用同一套【】，用户拿同一份稿子
    导出两次不会觉得工具不稳。

    **正文默认左对齐**：.txt 本身没有对齐属性，纯文本在任何编辑器里都从左边起行，
    这是它唯一说得通的形态。所以这里不收 `doc_style` 里的对齐/字号——用户在「文档格式」
    里点了居中，只对 docx 生效；把 txt 也当排版稿处理，只会在文件里塞进看不见的空格。
    """
    rendered = (
        _render_text_sections(title, _markdown_sections(body))
        if body.strip()
        else _render_text_sections(title, sections)
    )
    # 纯文本也是「交到用户手上的稿子」：素材里自带的出处节、模型顺手补的落款行
    # 一并兜掉，别让用户以为索引清单是正文的一部分。
    return _strip_source_notes(rendered.rstrip()) + "\n"


def _unique_sheet_name(name: str, used: set[str]) -> str:
    """Excel 工作表名：去掉非法字符、压到 31 字，重名时加序号。"""
    base = re.sub(r"[\[\]:*?/\\]", " ", str(name or "")).strip()
    base = re.sub(r"\s+", " ", base)[:31] or "表格"
    candidate = base
    index = 2
    while candidate in used:
        suffix = f"（{index}）"
        candidate = f"{base[: 31 - len(suffix)]}{suffix}"
        index += 1
    used.add(candidate)
    return candidate


def _fit_xlsx_page(worksheet: Any) -> None:
    """让工作表按页宽打印：横版、A4、只压宽度不压高度。

    不设这一层时，Excel 会把 B 列 80 字宽的表按默认纸张硬塞，导出 PDF
    缩成指甲盖大小——用户看到的是「这份表坏了」，不是「没调打印」。
    """
    from openpyxl.worksheet.properties import PageSetupProperties

    worksheet.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    worksheet.page_setup.orientation = "landscape"
    worksheet.page_setup.paperSize = worksheet.PAPERSIZE_A4
    worksheet.page_setup.fitToWidth = 1
    worksheet.page_setup.fitToHeight = 0
    worksheet.print_options.horizontalCentered = True


def render_xlsx(
    title: str,
    sections: list[DocSection],
    path: Path,
    meta: dict[str, Any],
    body: str = "",
    subtitle: str = "",
    theme: str = "",
) -> None:
    """xlsx 产物：按内容意图排成一册常规、简洁的工作簿。

    每个 `##` 小节是一份内容：带表格的小节 → 一张独立数据表（小节标题做页头、
    表前说明留在同页）；纯文字小节 → 概览页的叙述区。样式固定为白底黑字：
    单元格不填底色、表头只加粗、表格内外统一正常黑色细线，不随 `theme` 变化、不做状态色或彩色链接；数字默认居中；解析日期/百分比/金额真值，
    自动补差异/完成率/金额/工期公式与合计、平均、记录数行（指标型表格不做跨行合计），
    金额统一换算为元并以 ¥ 保留两位小数，状态列加下拉验证，
    冻结表头并筛选；多表自动生成带超链接与跨表公式的「概览」页。
    """
    from ...services.xlsx_design import render_workbook

    if not body.strip():
        lines: list[str] = []
        for section in sections:
            if section["heading"]:
                lines.extend([f"## {section['heading']}", ""])
            for text in section.get("paragraphs") or []:
                if text:
                    lines.extend([text, ""])
            for figure in section.get("images") or []:
                lines.extend([_figure_note(figure), ""])
        body = "\n".join(lines).strip() or title
    meta_line = " · ".join(
        part for part in (str(meta.get("generated_at") or "")[:10], str(meta.get("source_names") or "")) if part
    )
    render_workbook(path, title, subtitle=subtitle, body=body, theme=theme, meta=meta_line)
    if not path.exists() or path.stat().st_size == 0:
        raise RuntimeError("XLSX 保存失败")


def _table_as_bullets(headers: Any, rows: Any) -> list[str]:
    """表格兜底：一张表塞不进一页时，按「表头：值」压成逐行要点。"""
    lines: list[str] = []
    for row in rows:
        if headers and len(headers) == len(row):
            lines.append(
                "；".join(
                    f"{str(head).strip()}：{str(cell).strip()}"
                    for head, cell in zip(headers, row, strict=False)
                )
            )
        elif row:
            lines.append("｜".join(str(cell).strip() for cell in row))
    return lines


_PPT_LAYOUT_ALIASES = {
    "cover": "cover",
    "封面": "cover",
    "section": "section",
    "divider": "section",
    "part": "section",
    "chapter": "section",
    "transition": "section",
    "分节": "section",
    "章节": "section",
    "过渡": "section",
    "过渡页": "section",
    "转场": "section",
    "toc": "toc",
    "agenda": "toc",
    "目录": "toc",
    "bullets": "bullets",
    "bullet": "bullets",
    "list": "bullets",
    "要点": "bullets",
    "cards": "cards",
    "card": "cards",
    "grid": "cards",
    "卡片": "cards",
    "kpi": "kpi",
    "stats": "kpi",
    "metric": "kpi",
    "数据": "kpi",
    "two_col": "two_col",
    "two-col": "two_col",
    "twocol": "two_col",
    "columns": "two_col",
    "comparison": "two_col",
    "比较": "two_col",
    "对比": "two_col",
    "两栏": "two_col",
    "table": "table",
    "表格": "table",
    "chart": "chart",
    "graph": "chart",
    "图表": "chart",
    "图表页": "chart",
    "统计图": "chart",
    "走势图": "chart",
    "柱状图": "chart",
    "折线图": "chart",
    "饼图": "chart",
    "formula": "formula",
    "equation": "formula",
    "math": "formula",
    "公式": "formula",
    "公式页": "formula",
    "方程": "formula",
    "推导": "formula",
    "image": "image",
    "picture": "image",
    "photo": "image",
    "figure": "image",
    "图片": "image",
    "图片页": "image",
    "图文": "image",
    "图文页": "image",
    "quote": "quote",
    "引用": "quote",
    "statement": "statement",
    "金句": "statement",
    "closing": "closing",
    "end": "closing",
    "结尾": "closing",
    "timeline": "timeline",
    "process": "timeline",
    "roadmap": "timeline",
    "steps": "timeline",
    "时间线": "timeline",
    "时间轴": "timeline",
    "发展历程": "timeline",
    "里程碑": "timeline",
    "路线图": "timeline",
    "实施计划": "timeline",
    "流程": "timeline",
    "matrix": "matrix",
    "quadrant": "matrix",
    "quadrants": "matrix",
    "swot": "matrix",
    "四象限": "matrix",
    "矩阵": "matrix",
    "象限": "matrix",
    "gallery": "gallery",
    "多图": "gallery",
    "图集": "gallery",
    "图片墙": "gallery",
    "画廊": "gallery",
    "案例集": "gallery",
}

_IMAGE_OPTIONS = {
    "left": "left",
    "左": "left",
    "左图": "left",
    "图左": "left",
    "right": "right",
    "右": "right",
    "右图": "right",
    "图右": "right",
    "alternate": "alternate",
    "auto": "alternate",
    "交替": "alternate",
}

_CHART_OPTIONS = {
    "line": "line",
    "折线": "line",
    "折线图": "line",
    "曲线": "line",
    "曲线图": "line",
    "函数图": "line",
    "趋势": "line",
    "bar": "bar",
    "column": "bar",
    "柱状": "bar",
    "柱状图": "bar",
    "条形": "bar",
    "pie": "pie",
    "饼": "pie",
    "饼图": "pie",
    "占比": "pie",
}


def _split_layout_hint(title: str) -> tuple[str, str, str]:
    """`## 进度 {cards}` → ("进度", "cards", "")；`{chart=line}` 同时带回图表类型。"""
    text = str(title or "").strip()
    match = re.search(r"[{｛]\s*([^{}｛｝]{1,24}?)\s*[}｝]\s*$", text)
    if not match:
        return text, "", ""
    inner = match.group(1).strip()
    head_key, head_sep, head_val = inner.partition("=")
    if head_sep and head_key.strip().lower() in _PPT_LAYOUT_ALIASES:
        head_layout = _PPT_LAYOUT_ALIASES[head_key.strip().lower()]
        if head_layout == "section":
            # `{section=WHY IT MATTERS}` 允许英文眉标里带空格，不能按空格拆 token。
            return text[: match.start()].strip() or "正文", head_layout, head_val.strip(" 　")
    for token in re.split(r"[,，;；|\s]+", inner):
        token = token.strip()
        if not token:
            continue
        key, _, raw_val = token.partition("=")
        key = key.strip().lower()
        val = raw_val.strip().lower()
        if key in _PPT_LAYOUT_ALIASES:
            layout = _PPT_LAYOUT_ALIASES[key]
            if layout == "chart":
                option = _CHART_OPTIONS.get(val, "")
            elif layout == "image":
                option = _IMAGE_OPTIONS.get(val, "")
            elif layout == "section":
                # `{section=WHY IT MATTERS}` 把英文眉标作为可选参数，原样保留大小写；
                # 不写就留空，由后续 `英文：` 段或素材内容决定，不硬造英文。
                option = raw_val.strip().strip(" 　")
            else:
                option = ""
            return text[: match.start()].strip() or "正文", layout, option
        if key in _CHART_OPTIONS and not val:
            return text[: match.start()].strip() or "正文", "chart", _CHART_OPTIONS[key]
    return text, "", ""


_LATEX_SYMBOLS = {
    r"\cdots": "···", r"\ldots": "…", r"\dots": "…", r"\cdot": "·", r"\times": "×", r"\div": "÷",
    r"\approx": "≈", r"\neq": "≠", r"\ne": "≠", r"\le": "≤", r"\leq": "≤", r"\ge": "≥", r"\geq": "≥",
    r"\rightarrow": "→", r"\to": "→", r"\Rightarrow": "⇒", r"\leftarrow": "←", r"\infty": "∞",
    r"\partial": "∂", r"\sum": "Σ", r"\prod": "Π", r"\int": "∫", r"\Delta": "Δ", r"\delta": "δ",
    r"\Omega": "Ω", r"\omega": "ω", r"\alpha": "α", r"\beta": "β", r"\gamma": "γ", r"\theta": "θ",
    r"\lambda": "λ", r"\mu": "μ", r"\sigma": "σ", r"\phi": "φ", r"\varphi": "φ", r"\pi": "π",
    r"\tau": "τ", r"\varepsilon": "ε", r"\epsilon": "ε", r"\xi": "ξ", r"\zeta": "ζ", r"\eta": "η",
    r"\rho": "ρ", r"\nu": "ν", r"\kappa": "κ", r"\chi": "χ", r"\psi": "ψ",
    r"\prime": "′", r"\pm": "±", r"\mp": "∓",
    r"\left": "", r"\right": "", r"\big": "", r"\Big": "", r"\bigg": "", r"\Bigg": "",
    r"\quad": "  ", r"\qquad": "   ", r"\,": " ", r"\;": " ", r"\:": " ", r"\!": "", r"\ ": " ",
    r"\begin{cases}": "", r"\end{cases}": "", r"\begin{aligned}": "", r"\end{aligned}": "",
}


def _read_tex_group(src: str, pos: int) -> tuple[str, int]:
    """从 pos 起读取一个 LaTeX 参数：`{...}` 支持任意层嵌套，或单个字符。"""
    n = len(src)
    while pos < n and src[pos].isspace():
        pos += 1
    if pos >= n:
        return "", pos
    if src[pos] != "{":
        return src[pos], pos + 1
    depth = 0
    i = pos
    while i < n:
        ch = src[i]
        if ch == "{" and (i == 0 or src[i - 1] != "\\"):
            depth += 1
        elif ch == "}" and (i == 0 or src[i - 1] != "\\"):
            depth -= 1
            if depth == 0:
                return src[pos + 1 : i], i + 1
        i += 1
    return src[pos + 1 :], n


def _convert_tex_fracs(src: str) -> str:
    """递归解析 \\frac / \\dfrac / \\tfrac，支持分子分母里继续嵌套 `{}` 与 `\\frac`。"""
    out: list[str] = []
    i = 0
    n = len(src)
    while i < n:
        matched_cmd = ""
        for cmd in ("\\dfrac", "\\tfrac", "\\cfrac", "\\frac"):
            if src.startswith(cmd, i):
                matched_cmd = cmd
                break
        if matched_cmd:
            num, j = _read_tex_group(src, i + len(matched_cmd))
            den, j = _read_tex_group(src, j)
            num_txt = _convert_tex_fracs(num).strip()
            den_txt = _convert_tex_fracs(den).strip()
            out.append(f"({num_txt})/({den_txt})")
            i = j
            continue
        out.append(src[i])
        i += 1
    return "".join(out)


def _latex_to_plain(raw: str) -> str:
    """把模型可能写出的 LaTeX 公式转成可编辑的线性可读文本（保留 ^ / _ 供 PPT 上下标渲染）。"""
    s = str(raw or "").strip()
    s = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", s)
    s = s.replace("$$", "").replace("$", "").replace("\\[", "").replace("\\]", "").replace("\\(", "").replace("\\)", "")
    s = s.replace("&", " ").replace("\\\\", " ; ")
    s = _convert_tex_fracs(s)
    # \sqrt{...} / \sqrt[n]{...}
    for _ in range(4):
        m = re.search(r"\\sqrt\s*(?:\[([^\]]*)\])?\s*\{", s)
        if not m:
            break
        body, end = _read_tex_group(s, m.end() - 1)
        root = f"{m.group(1)}√" if m.group(1) else "√"
        s = s[: m.start()] + f"{root}({body})" + s[end:]
    s = re.sub(r"\\(?:text|mathrm|mathbf|mathit|mathsf|operatorname|mathbb|mathcal)\s*\{([^{}]*)\}", r"\1", s)
    s = re.sub(r"\\bar\s*\{([^{}]+)\}", r"\1̄", s)
    s = re.sub(r"\\overline\s*\{([^{}]+)\}", r"\1̄", s)
    # 先保护上下标花括号，再按完整命令名整体替换，最后才去掉分组括号，避免把 \fracb 这类残片吃掉。
    protected: list[str] = []

    def _protect(match: re.Match[str]) -> str:
        protected.append(match.group(0))
        return f"@@P{len(protected) - 1}@@"

    s = re.sub(r"[_^]\{[^{}]*\}", _protect, s)
    for key in sorted(_LATEX_SYMBOLS, key=len, reverse=True):
        if key.startswith("\\") and key[1:].isalpha():
            continue  # 交给下面的正则整词替换
        s = s.replace(key, _LATEX_SYMBOLS[key])
    s = re.sub(r"\\[a-zA-Z]+", lambda m: _LATEX_SYMBOLS.get(m.group(0), ""), s)
    s = s.replace("{", "").replace("}", "")
    for i, item in enumerate(protected):
        s = s.replace(f"@@P{i}@@", item)
    s = re.sub(r"\s+", " ", s)
    # 简单的单因子分式去掉括号：C(s)/R(s) 比 (C(s))/(R(s)) 更适合投影阅读。
    def _read_paren(text: str, start: int) -> tuple[str, int]:
        depth = 0
        for idx in range(start, len(text)):
            if text[idx] == "(":
                depth += 1
            elif text[idx] == ")":
                depth -= 1
                if depth == 0:
                    return text[start + 1 : idx], idx + 1
        return "", start + 1

    out_chars: list[str] = []
    i = 0
    while i < len(s):
        if s[i] == "(":
            a, j = _read_paren(s, i)
            if j < len(s) and s[j] == "/" and j + 1 < len(s) and s[j + 1] == "(":
                b, k = _read_paren(s, j + 1)
                if (
                    a.strip() and b.strip()
                    and re.fullmatch(r"[A-Za-z0-9_^.()′]+", a.strip())
                    and re.fullmatch(r"[A-Za-z0-9_^.()′]+", b.strip())
                ):
                    out_chars.append(f"{a.strip()}/{b.strip()}")
                    i = k
                    continue
        out_chars.append(s[i])
        i += 1
    s = "".join(out_chars)
    s = re.sub(r"\s*=\s*", " = ", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip(" ；;")


def _looks_like_formula(text: str) -> bool:
    t = str(text or "").strip().strip("*_` ")
    if len(t) < 3 or len(t) > 240:
        return False
    if "$" in t or "\\frac" in t or re.search(r"\\[a-zA-Z]+", t):
        return True
    if any(tok in t for tok in ("≈", "→", "≤", "≥", "∞")) and len(re.findall(r"[\u4e00-\u9fff]", t)) <= 3:
        return True
    if "=" in t:
        cjk = len(re.findall(r"[\u4e00-\u9fff]", t))
        return cjk <= 4 and len(t) <= 200
    return False


_NOTE_PREFIX_RE = re.compile(r"^(?:公式说明|公式注释|注释|注解|说明|注|提示)\s*[:：]\s*(.*)$")
_TAKEAWAY_PREFIX_RE = re.compile(r"^(?:一句话记住|记住|口诀|读表顺序|要点提示|结论提示)\s*[:：]\s*(.*)$")
_FORMULA_PREFIX_RE = re.compile(r"^(?:主公式|核心公式|关系式|方程|公式)\s*[:：]\s*(.*)$")


def _extract_formula_fields(
    paras: list[str], bullets: list[str], quotes: list[str] | None = None,
) -> dict[str, Any]:
    """从一小节里分离主公式、注释、底部口诀和其余要点，不写死任何公式文本。"""
    formula = ""
    note = ""
    takeaway = ""
    rest_paras: list[str] = []
    rest_bullets: list[str] = []
    for raw in paras:
        s = str(raw or "").strip()
        if not s:
            continue
        m_note = _NOTE_PREFIX_RE.match(s)
        m_take = _TAKEAWAY_PREFIX_RE.match(s)
        m_form = _FORMULA_PREFIX_RE.match(s)
        if m_note and not note:
            note = m_note.group(1).strip()
            continue
        if m_take and not takeaway:
            takeaway = m_take.group(1).strip()
            continue
        if not formula and m_form:
            formula = m_form.group(1).strip()
            continue
        if not formula and _looks_like_formula(s):
            formula = s
            continue
        rest_paras.append(s)
    for raw in bullets or []:
        s = str(raw or "").strip()
        if not s:
            continue
        m_take = _TAKEAWAY_PREFIX_RE.match(s.strip("-* "))
        m_form = _FORMULA_PREFIX_RE.match(s.strip("-* "))
        if m_take and not takeaway:
            takeaway = m_take.group(1).strip()
            continue
        if not formula and m_form:
            formula = m_form.group(1).strip()
            continue
        if not formula and _looks_like_formula(s.strip("-* ")):
            formula = s.strip("-* ")
            continue
        rest_bullets.append(s)
    for raw in quotes or []:
        s = str(raw or "").strip()
        if not s:
            continue
        m_take = _TAKEAWAY_PREFIX_RE.match(s)
        if m_take and not takeaway:
            takeaway = m_take.group(1).strip()
        elif not takeaway:
            takeaway = s
        elif not note:
            note = s
        else:
            rest_paras.append(s)
    return {
        "formula": _latex_to_plain(formula),
        "note": note,
        "takeaway": takeaway,
        "paras": rest_paras,
        "bullets": rest_bullets,
    }


def _card_like(text: str) -> bool:
    value = str(text or "").strip()
    for sep in ("：", ":"):
        if sep in value:
            head, tail = value.split(sep, 1)
            head = head.replace("**", "").strip()
            if 1 < len(head) <= 16 and tail.strip():
                return True
    return False


_KPI_RE = re.compile(
    r"^\**\s*[+\-¥￥$]?\d[\d,.]*\s*(?:%|‰|万|亿|元|万元|单|人|天|小时|分|项|次|倍|x|X|pt|ms)?\s*[\s，,：:\-—·]+\S+"
)

#: 时间线条目前缀：2024 / 2024年 / 1661年 / 唐代 / 乾隆 / Q1 / 第一阶段 / 1月 / 1. / 一、
_TIMELINE_PREFIX_RE = re.compile(
    r"^\s*(?:[*_`]*)\s*((?:19|20)\d{2}(?:Q[1-4]|年|[-/.](?:0?[1-9]|1[0-2]))?|1\d{3}年?|"
    r"(?:唐代|唐朝|宋代|宋朝|北宋|南宋|元代|元朝|明代|明朝|清代|清朝|汉代|民国|乾隆|康熙|雍正|嘉庆|顺治|清顺治|今天|当前|至今|现在|如今)|"
    r"Q[1-4]|第[一二三四五六七八九十\d]+[阶段步期季]|\d{1,2}\s*月|\d{1,2}[.、)]|[一二三四五六七八九十]+[、.])\s*[｜|:：\-—]\s*(.+)$"
)


def _split_short_label(text: str) -> tuple[str, str]:
    """`短标题：说明` → (短标题, 说明)；不是两层结构返回 ("", "")。"""
    value = str(text or "").strip().strip("*_` ")
    for sep in ("：", ":"):
        if sep in value:
            head, tail = value.split(sep, 1)
            head = head.strip().strip("*_` ")
            tail = tail.strip()
            if 1 < len(head) <= 18 and tail:
                return head, tail
    return "", ""


def _timeline_parts(text: str) -> dict[str, str]:
    """`2024：完成立项` → `{time:"2024", title:"完成立项", desc:""}`；无前缀时 title 为整句。"""
    value = str(text or "").strip().strip("*_` ")
    match = _TIMELINE_PREFIX_RE.match(value)
    if not match:
        label, desc = _split_short_label(value)
        if label:
            return {"time": "", "title": label, "desc": desc}
        return {"time": "", "title": value, "desc": ""}
    time_text, rest = match.group(1).strip(), match.group(2).strip()
    label, desc = _split_short_label(rest)
    if label:
        return {"time": time_text, "title": label, "desc": desc}
    return {"time": time_text, "title": rest, "desc": ""}


def _is_timeline_like(items: list[str]) -> bool:
    if len(items) < 3:
        return False
    matched = sum(1 for item in items if _TIMELINE_PREFIX_RE.match(str(item or "").strip().strip("*_` ")))
    return matched >= max(2, len(items) - 1)


def _kpi_like(text: str) -> bool:
    return bool(_KPI_RE.match(str(text or "").strip()))


_PPT_NUM_RE = re.compile(
    r"^[+\-¥￥$]?\s*\d[\d,]*(?:\.\d+)?\s*(?:%|‰|万|亿|元|万元|人|项|天|小时|h|次|单|倍)?$"
)


def _numeric_table(table: dict[str, Any]) -> bool:
    rows = table.get("rows") or []
    header = table.get("header") or []
    if len(header) < 2 or len(rows) < 2:
        return False
    for col in range(1, min(len(header), 4)):
        if all(_PPT_NUM_RE.match(str(row[col]).strip()) for row in rows if col < len(row) and str(row[col]).strip()):
            return True
    return False


def _auto_chart_type(title: str, table: dict[str, Any]) -> str:
    """标题带趋势/占比语义且数值完整时，把纯表格直接升级成原生图表。"""
    text = str(title or "")
    if not _numeric_table(table):
        return ""
    if any(key in text for key in ("趋势", "走势", "变化", "增长", "月度", "每周", "每日")):
        return "line"
    if any(key in text for key in ("占比", "构成", "分布", "结构", "比例", "份额")):
        return "pie"
    return ""


_INLINE_WEB_FIG_RE = re.compile(r"!\[([^\]\n]*)\]\((img:[^)\n]+)\)")
_INLINE_CARD_RE = re.compile(r"\*\*([^*\n]{1,28})\*\*\s*[:：]")


def _extract_inline_web_figs(text: str) -> tuple[str, list[dict[str, Any]]]:
    """从段落中剥离 `![图注](img:检索词)`，返回干净正文与配图请求。

    模型经常把在线配图写在段落末尾而不是独立一行（如「正文。![图注](img:xxx)」）；
    这里统一剥离，避免 Markdown 图片语法漏进副题/卡片文字。
    """
    figs: list[dict[str, Any]] = []

    def repl(match: re.Match[str]) -> str:
        figs.append(
            {
                "query": match.group(2)[4:].strip(),
                "path": match.group(2),
                "caption": match.group(1).strip(),
            }
        )
        return ""

    cleaned = _INLINE_WEB_FIG_RE.sub(repl, text)
    if figs:
        cleaned = re.sub(r"[ \t]+([。；，、])", r"\1", cleaned)
        cleaned = re.sub(r"[ \t]{2,}", " ", cleaned).strip()
    return cleaned, figs


def _split_inline_cards(text: str) -> list[str]:
    """把连成一行的多个 `**短标题**：说明` 卡片拆成独立条目。

    模型写 `{cards}` 时可能忽略换行，把 3–4 张卡挤在同一段；不拆的话只会
    渲染出第一张卡，其余卡片内容全部丢失。
    """
    matches = list(_INLINE_CARD_RE.finditer(text))
    if len(matches) < 2:
        return [text]
    parts: list[str] = []
    prefix = text[: matches[0].start()].strip()
    if prefix:
        parts.append(prefix)
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        chunk = text[match.start() : end].strip()
        if chunk:
            parts.append(chunk)
    return parts


_KPI_UNIT = r"(?:%|％|只|头|个|座|台|平方公里|平方千米|万平方米|亿元|万元|万人|公里|千米|项|种|处|家|条|张|次|倍|米|吨|件|所|位|名|余尊|余处|余个|余项)"


def _split_inline_kpis(text: str) -> list[str]:
    """把挤成一行的多条 KPI 拆开：`21978.44 平方公里 公园总面积1227 只 ...92% ...`。

    Markdown 解析会把连续几行软换行合并成一段且不留分隔符，若不拆，整页会被当成
    一条“金句”塞进一个大色块里，四条指标瞬移到同一段文字中。
    """
    raw = str(text or "").strip()
    if len(raw) < 30:
        return [raw] if raw else []
    # 含逗号/句号的是正常描述句（如「2024 年产值首破 900 亿元，出口增 3.2 倍」），
    # 句中的后续数字是叙述内容，不能当第二条 KPI 拆开；只有无标点粘连的
    # 「21978.44 平方公里 公园总面积 1227 只 ...」才需要拆。
    if any(ch in raw for ch in "，,。；;"):
        return [raw]
    pat = re.compile(
        r"(?<=[\u4e00-\u9fff])(?=\d[\d,.]*\s*" + _KPI_UNIT + r"(?:\s|$))"
        r"|(?<=\s)(?=\d[\d,.]*\s*" + _KPI_UNIT + r"(?:\s|$))"
    )
    parts = [p.strip() for p in pat.split(raw) if p and p.strip()]
    if len(parts) <= 1:
        return [raw]
    # 首段必须像一条指标一样自带数字；若前半句只是「…分别增长」这类叙述，
    # 后面的 29%、28.2% 属于同一句话，不能拆成两条 KPI 挤掉正文里的其他指标。
    if not re.search(r"\d", parts[0]):
        return [raw]
    # 除第一段外，每段都应自己带一个数字/量词，避免把描述里的普通数字误拆成孤段
    merged: list[str] = []
    for part in parts:
        if merged and not re.match(r"^(?:\d|[一二三四五六七八九十百千万亿两]+)", part):
            merged[-1] = (merged[-1] + " " + part).strip()
        else:
            merged.append(part)
    return merged


def _normalize_hint_block_lines(body: str) -> str:
    """把 `{timeline}` / `{kpi}` / `{cards}` / `{matrix}` 小节里连续书写的裸文本行
    拆成独立段落：模型常把多个节点/多条指标一行一条连着写而没有空行，Markdown
    会把它们并成一个段落，后续只能挤成一张卡或一个时间节点。这里在相邻裸文本行
    之间补空行，并把行内独立的配图指令隔开，从源头保证一条内容就是一条。
    """
    out: list[str] = []
    active = ""
    section_re = re.compile(r"^##\s+.*\{\s*(timeline|kpi|cards|matrix)(?:\s*=[^}]*)?\s*\}\s*$")
    special = ("#", "!", "|", "-", "*", ">", "```")
    for raw_line in str(body or "").splitlines():
        s = raw_line.strip()
        if s.startswith("## "):
            m = section_re.match(s)
            active = m.group(1) if m else ""
            out.append(raw_line)
            continue
        if active and s:
            if s.startswith("!["):
                if out and out[-1].strip():
                    out.append("")
                out.append(raw_line)
                out.append("")
                continue
            if not s.startswith(special) and not re.match(r"^\d+[.、)]\s", s):
                prev = out[-1].strip() if out else ""
                if prev and not prev.startswith(special):
                    out.append("")
        out.append(raw_line)
    return "\n".join(out)


_FORMULA_LINE_PREFIX_RE = re.compile(
    r"^(?:公式|主公式|核心公式|关系式|方程|说明|公式说明|注释|注|一句话记住|记住|口诀|读表顺序)\s*[:：]"
)


def _normalize_formula_block_lines(body: str) -> str:
    """公式/图表小节里把独立公式行、`说明：`、`公式：`、`一句话记住：` 拆成独立段落。

    Markdown 解析器会把相邻裸文本行并成一个段落（`$$…$$` 后面紧跟 `说明：…` 会被并成
    一行），导致说明文字被吞进主公式；这里只在这些行两侧补空行，不动其它小节。
    """
    out: list[str] = []
    in_formula_mode = False
    in_display_math = False
    head_re = re.compile(r"^##\s+.*\{\s*(?:formula|equation|公式|chart)(?:\s*=[^}]*)?\s*\}\s*$")
    for raw_line in str(body or "").splitlines():
        s = raw_line.strip()
        if s.startswith("## "):
            in_formula_mode = bool(head_re.match(s))
            in_display_math = False
            out.append(raw_line)
            continue
        if not in_formula_mode or not s:
            out.append(raw_line)
            continue
        if s.startswith("$$"):
            if out and out[-1].strip():
                out.append("")
            out.append(raw_line)
            if not (len(s) > 2 and s.endswith("$$")) and s != "$$":
                in_display_math = True
            elif s == "$$":
                in_display_math = not in_display_math
            if not in_display_math:
                out.append("")
            continue
        if in_display_math:
            out.append(raw_line)
            if s.endswith("$$"):
                in_display_math = False
                out.append("")
            continue
        if _FORMULA_LINE_PREFIX_RE.match(s):
            if out and out[-1].strip():
                out.append("")
            out.append(raw_line)
            out.append("")
            continue
        out.append(raw_line)
    return "\n".join(out)


_PPT_SECTION_LABEL_RE = re.compile(r"(英文眉标|英文|English|EN|导语|副标题|副题)\s*[:：]\s*", re.I)


def _ppt_labeled_paragraph(text: str) -> list[tuple[str, str]] | None:
    """解析过渡页可选的 `英文：…` / `导语：…` 行。

    Markdown 会把相邻软换行并成一段（「英文：WHY导语：…」），这里按标签切段，
    保证模型无论分不分开写都能落到 section 元数据里；标签文字本身不进入正文。
    """
    raw = str(text or "").strip()
    matches = list(_PPT_SECTION_LABEL_RE.finditer(raw))
    if not matches or matches[0].start() != 0:
        return None
    out: list[tuple[str, str]] = []
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(raw)
        label = match.group(1).lower()
        value = raw[match.end() : end].strip()
        out.append((label, value))
    return out


def _fill_ppt_section_pages(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """给所有过渡页补齐动态编号/进度总数，并从紧随其后的内容页借用导语。

    `part_no`、`part_total` 全部由最终页面结构计算，不在任何地方写死 PART 数量；
    模型只提供篇章标题与可选导语/英文眉标，缺失的导语优先取正文首句。
    """
    indexes = [i for i, page in enumerate(pages) if str(page.get("layout") or "") == "section"]
    total = len(indexes)
    for order, idx in enumerate(indexes, 1):
        page = pages[idx]
        page["part_no"] = order
        page["part_total"] = total
        if str(page.get("subtitle") or "").strip():
            continue
        for nxt in pages[idx + 1 :]:
            if str(nxt.get("layout") or "") == "section":
                break
            if str(nxt.get("layout") or "") in ("cover", "toc", "closing"):
                continue
            candidate = str(nxt.get("subtitle") or "").strip()
            if not candidate:
                for key in ("bullets", "cards", "kpis", "items"):
                    rows = nxt.get(key) or []
                    if isinstance(rows, list) and rows:
                        first = rows[0]
                        if isinstance(first, dict):
                            candidate = str(first.get("title") or first.get("text") or "").strip()
                        else:
                            candidate = str(first).strip()
                        if candidate:
                            break
            if not candidate:
                candidate = str(nxt.get("statement") or nxt.get("quote") or "").strip()
            candidate = re.sub(r"\*\*|__", "", candidate).strip()
            if candidate and not candidate.startswith("（配图占位"):
                page["subtitle"] = _clip_phrase(candidate, 56)
                break
    return pages


def _pptx_pages_from_markdown(
    title: str,
    subtitle: str,
    body: str,
    *,
    meta_line: str = "",
) -> list[dict[str, Any]]:
    """Markdown body → 幻灯片页。

    版式由模型写在标题尾部的 `{cards}` / `{kpi}` / `{chart=line}` / `{image}`…
    决定；没写时按这一节的内容形态自动挑。每节首段短结论自动成为标题下的
    「结论副题」，图片块 `![图注](figure:1)` 变成真正的图文页，表格数据在
    趋势/占比语义下自动升级成原生图表。
    """
    from ...services.doc_render import parse_markdown

    body = _normalize_formula_block_lines(_normalize_hint_block_lines(body))

    sections: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    sub: dict[str, Any] | None = None

    def ensure() -> dict[str, Any]:
        nonlocal current
        if current is None:
            current = {
                "title": "",
                "hint": "",
                "option": "",
                "subtitle": "",
                "en": "",
                "level": 2,
                "paras": [],
                "bullets": [],
                "tables": [],
                "quotes": [],
                "subs": [],
                "figures": [],
            }
            sections.append(current)
        return current

    for block in parse_markdown(body, keep_bullets=True):
        if block.kind == "heading":
            text = block.text.strip()
            if block.level <= 2:
                if block.level == 1 and text == title.strip():
                    continue
                heading, hint, option = _split_layout_hint(text)
                current = {
                    "title": heading or "正文",
                    "hint": hint,
                    "option": option,
                    "subtitle": "",
                    "en": "",
                    "level": block.level,
                    "paras": [],
                    "bullets": [],
                    "tables": [],
                    "quotes": [],
                    "subs": [],
                    "figures": [],
                }
                sections.append(current)
                sub = None
            else:
                section = ensure()
                sub = {"title": _split_layout_hint(text)[0], "items": []}
                section["subs"].append(sub)
            continue
        if current is None and block.kind == "paragraph":
            # 标题与第一节之间的导语是封面副题，不是独立页面。此前这里会 ensure()
            # 出一个标题为空的 section，最终渲染成只有副题的空白 statement 页。
            raw_intro = block.text.strip()
            if raw_intro and "![" not in raw_intro and len(raw_intro) <= 90:
                if not subtitle:
                    subtitle = _clip_phrase(raw_intro, 88)
                continue
        section = ensure()
        target = sub["items"] if sub is not None else None
        if block.kind == "paragraph":
            if block.text.strip():
                raw_para = block.text.strip()
                # 模型常写「副题：…」「副标题：…」「导语：…」；过渡页还可写「英文：…」。
                # 连续软换行会被 Markdown 合并成一段，因此按标签统一切分，标签本身不进正文。
                labeled = _ppt_labeled_paragraph(raw_para)
                if labeled is not None and target is None:
                    for label, value in labeled:
                        if not value:
                            continue
                        if label in ("英文眉标", "英文", "english", "en"):
                            section["en"] = _clip_phrase(value, 36).upper()
                        else:
                            section["subtitle"] = _clip_phrase(value, 88)
                    continue
                # 写作大纲里的配图备注（如「（需要一张坐标图：…）」）只给绘图提示，不进成稿正文
                if target is None and re.match(
                    r"^[（(]?\s*(?:需要|本页|配|建议配|可配|插图|示意)[^。\n]{0,55}(?:图|示意)[^。\n]*[）)]?$",
                    raw_para,
                ):
                    continue
                bucket_para = target if target is not None else section["paras"]
                inline_matches = list(_INLINE_WEB_FIG_RE.finditer(raw_para))
                # `{kpi}` / `{cards}` 常见写法：多条内容挤在一行，用配图指令当分隔符
                # （「4 个版本…![图](img:…)38 项变更…![图](img:…)…」），按图拆成独立条目。
                if len(inline_matches) >= 2 and section.get("hint") in ("kpi", "cards"):
                    pos = 0
                    for match in inline_matches:
                        seg = raw_para[pos : match.start()].strip()
                        section["figures"].append(
                            {
                                "query": match.group(2)[4:].strip(),
                                "path": match.group(2),
                                "caption": match.group(1).strip(),
                            }
                        )
                        pos = match.end()
                        if seg:
                            cleaned_seg, _ = _extract_inline_web_figs(seg)
                            for chunk in _split_inline_cards(cleaned_seg):
                                if not chunk.strip():
                                    continue
                                if section.get("hint") == "kpi":
                                    for kpart in _split_inline_kpis(chunk):
                                        if kpart.strip():
                                            bucket_para.append(kpart.strip())
                                else:
                                    bucket_para.append(chunk.strip())
                    tail_seg = raw_para[pos:].strip()
                    if tail_seg:
                        cleaned_tail, _ = _extract_inline_web_figs(tail_seg)
                        for chunk in _split_inline_cards(cleaned_tail):
                            if not chunk.strip():
                                continue
                            if section.get("hint") == "kpi":
                                for kpart in _split_inline_kpis(chunk):
                                    if kpart.strip():
                                        bucket_para.append(kpart.strip())
                            else:
                                bucket_para.append(chunk.strip())
                else:
                    cleaned_text, inline_figs = _extract_inline_web_figs(raw_para)
                    for fig in inline_figs:
                        section["figures"].append(fig)
                    for chunk in _split_inline_cards(cleaned_text):
                        if not chunk.strip():
                            continue
                        if section.get("hint") == "kpi":
                            for kpart in _split_inline_kpis(chunk):
                                if kpart.strip():
                                    bucket_para.append(kpart.strip())
                        else:
                            bucket_para.append(chunk.strip())
        elif block.kind in ("bullet", "number"):
            bucket = target if target is not None else section["bullets"]
            bucket.extend(item.strip() for item in block.items if item.strip())
        elif block.kind == "table":
            header = [str(head).strip() for head in (block.header or [])]
            rows = [[str(cell).strip() for cell in row] for row in block.rows]
            if header and rows:
                section["tables"].append({"header": header, "rows": rows})
            elif rows and target is None:
                section["bullets"].extend(_table_as_bullets(header, rows))
        elif block.kind == "quote":
            if block.text.strip():
                section["quotes"].append(block.text.strip())
        elif block.kind == "figure":
            raw_fig = block.text.strip()
            if raw_fig.lower().startswith("img:"):
                section["figures"].append(
                    {"query": raw_fig[4:].strip(), "path": raw_fig, "caption": block.caption.strip()}
                )
            else:
                section["figures"].append(
                    {"path": raw_fig, "caption": block.caption.strip()}
                )
        elif block.kind == "code" and block.text.strip():
            section["paras"].append(block.text.strip())

    pages: list[dict[str, Any]] = [
        {"layout": "cover", "title": title, "subtitle": subtitle or "", "meta": meta_line}
    ]
    # 模型常把「## 封面」或「## 文档同名标题」写进 body，被当成普通章节后多出一页空白封面/导语页。
    # 首节若是封面语义且没有表格/列表，就把首段并入自动封面的副题，不再单独出页。
    if sections:
        first_sec = sections[0]
        first_title = str(first_sec.get("title") or "").strip()
        cover_like = first_title.lower() in ("封面", "cover") or first_title == title.strip()
        if (
            cover_like
            and not first_sec.get("tables")
            and not first_sec.get("bullets")
            and len(first_sec.get("paras") or []) <= 2
        ):
            if first_sec.get("paras") and not pages[0].get("subtitle"):
                pages[0]["subtitle"] = _clip_phrase(first_sec["paras"][0], 60)
            first_figs = [f for f in first_sec.get("figures") or [] if isinstance(f, dict) and f.get("query")]
            if first_figs:
                pages[0]["web_figures"] = list(first_figs)
            sections = sections[1:]
    toc_items: list[str] = []
    part_titles: list[str] = []
    active_part = ""
    pending_web_figs: list[dict[str, Any]] = []

    # `# 篇章名` 只有在整份稿子确实分了两个以上篇章、且其下还有 `##` 内容页时才当过渡页；
    # 通篇只用 `#` 当页标题的旧稿仍按原来的普通页面处理，不凭空多出空过渡页。
    _part_headings = [
        sec for sec in sections
        if int(sec.get("level") or 2) == 1
        and str(sec.get("title") or "").strip()
        and str(sec.get("title") or "").strip() != title.strip()
    ]
    _has_h2 = any(int(sec.get("level") or 2) >= 2 for sec in sections)
    _part_level = 1 if len(_part_headings) >= 2 and _has_h2 else 0

    def emit(page: dict[str, Any]) -> None:
        """写入页面，并把本节里 `img:` 在线配图请求挂到本节第一张内容页。"""
        if pending_web_figs and page.get("layout") not in ("cover", "section", "toc", "closing"):
            page["web_figures"] = list(pending_web_figs)
            pending_web_figs.clear()
        if active_part and str(page.get("layout") or "") not in ("cover", "section", "toc", "closing"):
            page.setdefault("_part", active_part)
        pages.append(page)

    def add_toc(sec_title: str) -> None:
        if sec_title and sec_title not in ("正文",):
            toc_items.append(sec_title)

    def table_pages(sec_title: str, tables: list[dict[str, Any]], takeaway: str = "", note: str = "") -> None:
        for index, table in enumerate(tables):
            page_title = sec_title if index == 0 else f"{sec_title}（{index + 1}）"
            page = {
                "layout": "table",
                "title": page_title,
                "subtitle": takeaway if index == 0 else "",
                "table": table,
            }
            if index == 0 and note:
                page["note"] = note
            emit(page)

    content_titles: list[str] = []
    _skip_first_overview = False
    if sections and not pages[1:]:
        _s0 = sections[0]
        _t0 = re.sub(r"\*\*|__", "", str(_s0.get("title") or "")).strip()
        _p0 = list(_s0.get("paras") or [])
        _b0 = list(_s0.get("bullets") or [])
        if (
            not _s0.get("hint")
            and not (_part_level and int(_s0.get("level") or 2) == _part_level)
            and not _s0.get("tables")
            and not _s0.get("subs")
            and _t0.lower() not in ("目录", "内容目录", "contents", "agenda")
        ):
            _w0 = any(k in _t0 for k in ("四件事", "四个入口", "四看", "看点", "导览", "概览", "速览", "读懂", "看懂", "读完", "一览"))
            _l0 = bool(_b0) and len(_b0) >= 3 and len(_p0) <= 1 and all(len(str(b)) <= 46 for b in _b0)
            _skip_first_overview = bool(_w0 or _l0)
    for _idx, _sec in enumerate(sections):
        _h = _sec.get("hint")
        _t = re.sub(r"\*\*|__", "", str(_sec.get("title") or "")).strip()
        if _idx == 0 and _skip_first_overview:
            continue
        if _h in ("cover", "closing", "toc", "section"):
            continue
        if _part_level and int(_sec.get("level") or 2) == _part_level:
            continue
        if not _h and _t.lower() in ("目录", "内容目录", "contents", "agenda"):
            continue
        if not _t or _t in content_titles:
            continue
        content_titles.append(_t)

    for section in sections:
        sec_title = section["title"]
        hint = section["hint"]
        sec_level = int(section.get("level") or 2)
        if _part_level and sec_level == _part_level:
            hint = "section"
        if not hint and sec_title.strip().lower() in ("目录", "内容目录", "contents", "agenda"):
            # 模型只写了 `## 目录` 而没有 `{toc}` 标签时，也按目录页处理，
            # 否则它会被当成普通卡片页，再叠加自动补的一页目录，出现两页“目录”。
            hint = "toc"
        option = section["option"]
        paras: list[str] = list(section["paras"])
        bullets: list[str] = list(section["bullets"])
        tables: list[dict[str, Any]] = section["tables"]
        quotes: list[str] = section["quotes"]
        subs: list[dict[str, Any]] = section["subs"]
        all_figs: list[dict[str, Any]] = section["figures"]
        explicit_sub = str(section.get("subtitle") or "").strip()
        web_figs = [f for f in all_figs if isinstance(f, dict) and f.get("query")]
        figs = [f for f in all_figs if not (isinstance(f, dict) and f.get("query"))]
        # 过渡页：`# 篇章名`（多篇章稿）或 `## 标题 {section}`。编号、进度、导语、英文眉标
        # 都来自本次结构/文案；这里先收齐，末尾统一按实际篇章总数编号。
        if hint == "section":
            part_title = _clip_phrase(re.sub(r"\*\*|__", "", sec_title).strip() or "正文", 26)
            if part_title not in part_titles:
                part_titles.append(part_title)
            active_part = part_title
            lead = explicit_sub
            if not lead and paras:
                lead = _clip_phrase(paras[0], 56)
            if not lead and bullets:
                lead = _clip_phrase(bullets[0], 56)
            eyebrow = str(section.get("en") or "").strip()
            if not eyebrow and option:
                eyebrow = str(option).strip().upper()
            emit(
                {
                    "layout": "section",
                    "title": part_title,
                    "subtitle": lead,
                    "en": eyebrow,
                }
            )
            continue
        if hint == "cover":
            # `## 标题{cover}` 是封面段：副题与配图都并入首页，不能再多出一页标题页。
            cover_page = pages[0]
            if paras and not cover_page.get("subtitle"):
                cover_page["subtitle"] = _clip_phrase(paras[0], 88)
            elif bullets and not cover_page.get("subtitle"):
                cover_page["subtitle"] = _clip_phrase(bullets[0], 88)
            if web_figs:
                cover_page["web_figures"] = list(web_figs)
            continue
        # 模型常把「四件事看懂… / 四个入口，读完…」这类导览节写在正文第一节（无 {toc} 标签），
        # 若把它当普通内容页，会和末尾自动补的目录叠成两页导览。首节是导览语义时直接转成目录，
        # 目录条目取后续真实章节标题，并把它自带的配图请求顺手交给封面。
        if len(pages) == 1 and not hint and not tables and not subs and len(content_titles) >= 3:
            _overview_word = any(
                k in sec_title for k in ("四件事", "四个入口", "四看", "看点", "导览", "概览", "速览", "读懂", "看懂", "读完", "一览")
            )
            _short_list = bool(bullets) and len(bullets) >= 3 and len(paras) <= 1 and all(len(b) <= 46 for b in bullets)
            if _overview_word or _short_list:
                if web_figs and not pages[0].get("web_figures"):
                    pages[0]["web_figures"] = list(web_figs)
                emit({"layout": "toc", "title": "目录", "items": [_clip_phrase(t, 28) for t in content_titles[:6]]})
                continue
        if web_figs:
            pending_web_figs[:] = web_figs

        # 公式页：{formula}，主公式 + 说明卡 + 可选口诀，全部来自本节内容
        if hint == "formula":
            fields = _extract_formula_fields(paras, bullets, quotes)
            formula_text = fields["formula"]
            formula_sub = explicit_sub
            rest_paras = list(fields["paras"])
            if not formula_sub and rest_paras and len(rest_paras[0]) <= 70 and "：" not in rest_paras[0] and ":" not in rest_paras[0]:
                formula_sub = _clip_phrase(rest_paras.pop(0), 60)
            cards = fields["bullets"] + rest_paras
            if not formula_text:
                # 没写公式但标了 {formula}：若给了表格按表格渲染，否则退普通要点页
                if tables:
                    table_pages(sec_title, tables, explicit_sub)
                    add_toc(sec_title)
                    continue
            else:
                page = {
                    "layout": "formula",
                    "title": sec_title,
                    "subtitle": formula_sub,
                    "formula": formula_text,
                    "bullets": cards[:4],
                }
                if fields["note"]:
                    page["formula_note"] = _clip_phrase(fields["note"], 90)
                if fields["takeaway"]:
                    page["takeaway"] = _clip_phrase(fields["takeaway"], 70)
                emit(page)
                add_toc(sec_title)
                continue

        if hint == "closing":
            emit(
                {
                    "layout": "closing",
                    "title": sec_title if sec_title not in ("正文", "结尾", "结束") else "谢谢",
                    "subtitle": paras[0] if paras else (bullets[0] if bullets else ""),
                }
            )
            continue
        if hint == "toc":
            emit({"layout": "toc", "title": sec_title or "目录", "items": bullets or paras})
            continue

        # 图集页：{gallery} 或同一节里放了 3–6 张图且没有要点
        if hint == "gallery" or (not hint and 3 <= len(figs) <= 6 and not bullets):
            page_sub = ""
            para_pool = list(paras)
            if para_pool and len(para_pool[0]) <= 90:
                page_sub = _clip_phrase(para_pool.pop(0), 68)
            emit(
                {
                    "layout": "gallery",
                    "title": sec_title,
                    "subtitle": page_sub,
                    "images": figs,
                }
            )
            add_toc(sec_title)
            continue

        # 图文页：![图注](figure:1) 或 {image} + 要点
        if hint == "image" or figs:
            if figs:
                para_pool = list(paras)
                page_sub = explicit_sub
                if not page_sub and para_pool and len(para_pool[0]) <= 90 and (bullets or len(para_pool) > 1 or len(figs) > 1):
                    page_sub = _clip_phrase(para_pool.pop(0), 64)
                page_bullets = bullets or para_pool
                for index, fig in enumerate(figs):
                    fig_caption = fig.get("caption") or ""
                    page_title = sec_title if index == 0 else (_clip_phrase(fig_caption, 22) or f"{sec_title}（{index + 1}）")
                    side = option
                    if side == "alternate" or (not side and len(figs) > 1):
                        side = "left" if index % 2 == 0 else "right"
                    emit(
                        {
                            "layout": "image",
                            "title": page_title,
                            "subtitle": page_sub if index == 0 else "",
                            "bullets": page_bullets if index == 0 else [],
                            "image": fig,
                            "image_side": side,
                        }
                    )
                add_toc(sec_title)
                continue
            # 只有 {image} 提示但没有图片块：保底排成要点页，等 render_pptx 补素材图
            lead = paras[0] if paras else (bullets[0] if bullets else "")
            emit(
                {
                    "layout": "bullets",
                    "title": sec_title,
                    "subtitle": _clip_phrase(lead, 64) if lead else "",
                    "bullets": bullets or paras[1:] or ["（配图占位：可在正文插入 ![图注](figure:1) 指定素材图）"],
                }
            )
            add_toc(sec_title)
            continue

        # 图表页：{chart=line|bar|pie} 或标题带趋势/占比语义的纯表格
        chart_type = option if hint == "chart" else ""
        if not chart_type and hint in ("", "chart") and tables and not bullets and not subs:
            chart_type = _auto_chart_type(sec_title, tables[0])
        if chart_type and tables:
            fields = _extract_formula_fields(paras, bullets, quotes)
            para_pool = list(fields["paras"])
            chart_sub = explicit_sub
            if not chart_sub and para_pool and len(para_pool[0]) <= 90 and not _looks_like_formula(para_pool[0]):
                chart_sub = _clip_phrase(para_pool.pop(0), 68)
            chart_bullets = fields["bullets"] or para_pool
            page = {
                "layout": "chart",
                "title": sec_title,
                "subtitle": chart_sub,
                "bullets": chart_bullets,
                "chart_type": chart_type,
                "table": tables[0],
            }
            if fields["formula"]:
                page["formula"] = fields["formula"]
            if fields["note"]:
                page["formula_note"] = _clip_phrase(fields["note"], 80)
            if fields["takeaway"]:
                page["takeaway"] = _clip_phrase(fields["takeaway"], 70)
            emit(page)
            if len(tables) > 1:
                table_pages(f"{sec_title}（数据表）", tables[1:])
            add_toc(sec_title)
            continue

        # 时间线页：{timeline} / 自动识别「年份｜里程碑」要点
        timeline_like = hint == "timeline" or (not hint and not subs and _is_timeline_like(bullets))
        if timeline_like:
            timeline_items: list[dict[str, str]] = []
            timeline_intro = ""
            if subs:
                for sub_item in subs[:5]:
                    title_text = str(sub_item.get("title") or "").strip()
                    desc_text = "；".join(str(x).strip() for x in (sub_item.get("items") or [])[:2] if str(x).strip())
                    if title_text:
                        timeline_items.append({"time": "", "title": title_text, "desc": desc_text})
            elif bullets:
                timeline_items = [_timeline_parts(item) for item in bullets[:5]]
            elif paras:
                para_nodes = list(paras)
                # 首个段落若不带年份/阶段前缀（只是总起句），提成副题，不再硬塞成第一个节点。
                if len(para_nodes) >= 2 and not _timeline_parts(para_nodes[0]).get("time"):
                    if any(_timeline_parts(x).get("time") for x in para_nodes[1:]):
                        timeline_intro = _clip_phrase(para_nodes.pop(0), 68)
                timeline_items = [_timeline_parts(item) for item in para_nodes[:5]]
            if len(timeline_items) >= 2:
                timeline_sub = explicit_sub or timeline_intro or (
                    _clip_phrase(paras[0], 68)
                    if paras and bullets and len(paras[0]) <= 90 and not _card_like(paras[0])
                    else ""
                )
                emit(
                    {
                        "layout": "timeline",
                        "title": sec_title,
                        "subtitle": timeline_sub,
                        "items": timeline_items,
                    }
                )
                add_toc(sec_title)
                continue

        # 四象限矩阵页：{matrix}，取前 4 个 `###` 子块做格子
        if hint == "matrix":
            cells: list[dict[str, Any]] = []
            if subs:
                for cell in subs[:4]:
                    cell_title = str(cell.get("title") or "").strip()
                    cell_items = [str(x).strip() for x in (cell.get("items") or []) if str(x).strip()]
                    if cell_title or cell_items:
                        cells.append({"title": cell_title or f"象限 {len(cells) + 1}", "items": cell_items[:4]})
            else:
                raw_cells = list(bullets) or list(paras)
                for cell_text in raw_cells[:4]:
                    c_label, c_desc = _split_short_label(cell_text)
                    if c_label:
                        cells.append({"title": c_label, "items": [c_desc] if c_desc else []})
                    else:
                        cells.append({"title": f"要点 {len(cells) + 1}", "items": [cell_text]})
            if len(cells) >= 2:
                matrix_sub = explicit_sub or (_clip_phrase(paras[0], 64) if paras and len(paras[0]) <= 90 and not subs else "")
                emit(
                    {
                        "layout": "matrix",
                        "title": sec_title,
                        "subtitle": matrix_sub,
                        "cells": cells,
                    }
                )
                add_toc(sec_title)
                continue

        # 有两个以上 `###` 子块 → 两栏
        if len(subs) >= 2:
            cols = [
                {"title": item["title"], "items": (item["items"] or ["—"])[:5]}
                for item in subs[:2]
            ]
            two_sub = explicit_sub or (_clip_phrase(paras[0], 64) if paras and len(paras[0]) <= 90 else "")
            emit({"layout": "two_col", "title": sec_title, "subtitle": two_sub, "columns": cols})
            add_toc(sec_title)
            continue

        # 纯表格小节 → 原生表格（表前一段短结论做副题；多张表按续页接上）
        if tables and not bullets and not subs and hint not in ("cards", "kpi", "quote", "statement"):
            takeaway = explicit_sub
            rest_paras: list[str] = []
            if paras:
                if explicit_sub:
                    rest_paras = paras
                elif len(paras[0]) <= 90:
                    takeaway = _clip_phrase(paras[0], 68)
                    rest_paras = paras[1:]
                else:
                    rest_paras = paras
            if rest_paras:
                # 表格后的补充句并入表格页脚注，不再拆成只有一句话的独立图文页
                # （那种页没有要点，配图会顶到标题上并造成重叠）。
                table_pages(sec_title, tables, takeaway, note=" ".join(rest_paras))
            else:
                table_pages(sec_title, tables, takeaway)
            add_toc(sec_title)
            continue

        # 引言页
        if not tables and (hint == "quote" or (quotes and not bullets and not paras)):
            if quotes:
                quote_text = quotes[0]
                attribution = paras[0] if paras else ""
            elif paras:
                quote_text = paras[0]
                attribution = paras[1] if len(paras) > 1 else ""
            else:
                quote_text, attribution = "", ""
            lines = [line.strip() for line in quote_text.splitlines() if line.strip()]
            if len(lines) > 1:
                quote_text = " ".join(lines[:-1])
                attribution = attribution or lines[-1]
            elif "——" in quote_text:
                quote_text, tail = quote_text.rsplit("——", 1)
                attribution = attribution or tail.strip()
            attribution = attribution.lstrip("—- ").strip()
            emit(
                {
                    "layout": "quote",
                    "quote": quote_text.strip(),
                    "attribution": attribution,
                    "title": sec_title,
                    "bullets": bullets[:4],
                }
            )
            add_toc(sec_title)
            continue

        # 结论副题：正文节首段是一句短判断时，提到标题下，不再混进要点
        page_subtitle = explicit_sub
        para_items = list(paras)
        # {kpi} 节首说明常写成「示例口径：……」这种带冒号的句子，_card_like 会误判成卡片；
        # 只要它本身不是 KPI 条目，就应提取为副题，否则 hint=="kpi" 时会被静默丢弃。
        kpi_intro = bool(
            para_items
            and hint == "kpi"
            and bullets
            and not _kpi_like(para_items[0])
        )
        if (
            para_items
            and bullets
            and len(para_items[0]) <= 96
            and not page_subtitle
            and (kpi_intro or not _card_like(para_items[0]))
        ):
            page_subtitle = _clip_phrase(para_items.pop(0), 68)
        elif para_items and hint in ("cards", "kpi") and len(para_items) >= 2 and len(para_items[0]) <= 96 and not page_subtitle:
            first_is_kpi = _kpi_like(para_items[0]) and not str(para_items[0]).rstrip().endswith("。")
            if (hint == "cards" and not _card_like(para_items[0])) or (hint == "kpi" and not first_is_kpi):
                page_subtitle = _clip_phrase(para_items.pop(0), 68)
        elif para_items and not bullets and hint not in ("cards", "kpi", "statement") and len(para_items) >= 2 and len(para_items[0]) <= 72 and not _card_like(para_items[0]):
            page_subtitle = _clip_phrase(para_items.pop(0), 64)

        items: list[str] = []
        if bullets:
            items.extend(bullets)
            if para_items and hint != "kpi":
                items.extend(para_items)
        else:
            items.extend(para_items)
        if hint == "kpi":
            # 模型写成连续多行（无项目符号、无空行）时也拆成一个个 KPI，避免整段塞进同一个数字块
            expanded: list[str] = []
            for it in items:
                expanded.extend(part.strip() for part in re.split(r"[\r\n]+", str(it)) if part.strip())
            items = expanded

        if hint == "table" and tables:
            # 模型标了 {table} 又补了几条要点时，旧逻辑会先出一页卡片、再出一页「（数据表）」，
            # 同一标题连出两页。这里只保留完整数据表，把要点压成表下一行注释。
            note = ""
            if bullets:
                heads = []
                for b in bullets[:3]:
                    head = re.split(r"[：:]", re.sub(r"\*\*|__", "", str(b)))[0].strip()
                    if head:
                        heads.append(head)
                note = " · ".join(heads)
            table_pages(sec_title, tables, note=note)
            add_toc(sec_title)
            continue

        if not items:
            if tables:
                table_pages(sec_title, tables)
                add_toc(sec_title)
            elif figs:
                emit({"layout": "image", "title": sec_title, "image": figs[0]})
                add_toc(sec_title)
            continue

        width = len(items)
        if hint == "cards" or (
            not hint and 2 <= width <= 6 and sum(1 for item in items if _card_like(item)) >= max(2, width - 1)
        ):
            emit({"layout": "cards", "title": sec_title, "cards": items, "subtitle": page_subtitle})
        elif hint == "kpi" or (not hint and 2 <= width <= 4 and all(_kpi_like(item) for item in items)):
            emit({"layout": "kpi", "title": sec_title, "kpis": items, "subtitle": page_subtitle})
        elif hint == "statement" or (
            not hint and len(paras) == 1 and not bullets and len(paras[0]) <= 64
        ):
            emit(
                {
                    "layout": "statement",
                    "title": sec_title,
                    "statement": paras[0],
                    "subtitle": paras[1] if len(paras) > 1 else "",
                    "bullets": bullets[:4],
                }
            )
        else:
            emit(
                {
                    "layout": "bullets",
                    "title": sec_title,
                    "bullets": items,
                    "subtitle": page_subtitle,
                }
            )
        if tables:
            table_pages(f"{sec_title}（数据表）", tables)
        add_toc(sec_title)

    # 内容小节够多时自动加一页目录（最多列 8 条，再多就不适合放目录了）。
    # 模型自己已经写过目录页就不再补：2026-12-18 验收里第 2、3 页都叫「目录」，
    # 一页是模型写的、一页是这里自动插的，条目一长一短，用户一眼就看出是重复。
    has_explicit_toc = any(page.get("layout") == "toc" for page in pages)
    toc_entries = part_titles if len(part_titles) >= 2 else toc_items
    # 有 2 个以上篇章就按篇章生成目录（与过渡页一一对应）；没有分章的稿子仍按内容节
    # 达到 5 节才补目录，短稿不硬凑目录。
    if not has_explicit_toc and (len(part_titles) >= 3 or len(toc_items) >= 5):
        pages.insert(1, {"layout": "toc", "title": "目录", "items": toc_entries[:9]})
    # R106：模型漏写尾页时由内核补齐首尾页模板，保证每份稿子都有收尾页。
    if len(pages) > 1 and str(pages[-1].get("layout") or "") != "closing":
        pages.append({"layout": "closing", "title": "感谢观看", "subtitle": _clip_phrase(title, 36)})
    if len(pages) == 1:
        emit({"title": "正文", "bullets": []})
    _fill_ppt_section_pages(pages)
    return pages


def _resolve_pptx_figures(
    pages: list[dict[str, Any]], figures: list[dict[str, Any]] | None
) -> list[dict[str, Any]]:
    """把 Markdown 里的 `![图注](figure:1)` / 本地路径映射到真实素材图片字节。"""
    pool = [fig for fig in (figures or []) if isinstance(fig, dict) and fig.get("data")]
    cursor = 0
    resolved: list[dict[str, Any]] = []
    for page in pages:
        if page.get("layout") == "gallery":
            raw_images = page.get("images") or []
            gallery: list[dict[str, Any]] = []
            seen_data: set[int] = set()
            for raw in raw_images:
                if not isinstance(raw, dict):
                    continue
                g_path = str(raw.get("path") or "").strip()
                g_caption = str(raw.get("caption") or "").strip()
                chosen_img: dict[str, Any] | None = None
                g_match = re.search(r"(\d+)\s*$", g_path)
                if pool and g_path and re.match(
                    r"^(?:figure|fig|image|素材|图)\s*[:：/\\]?\s*\d+$", g_path, re.I
                ) and g_match:
                    g_index = int(g_match.group(1)) - 1
                    if 0 <= g_index < len(pool):
                        chosen_img = pool[g_index]
                if chosen_img is None and g_path and Path(g_path).is_file():
                    gallery.append({"path": g_path, "caption": g_caption})
                    continue
                if chosen_img is None and pool and g_caption:
                    chosen_img = next(
                        (
                            fig for fig in pool
                            if fig.get("caption") and (str(fig["caption"]) in g_caption or g_caption in str(fig["caption"]))
                        ),
                        None,
                    )
                if chosen_img is None and pool and cursor < len(pool):
                    chosen_img = pool[cursor]
                    cursor += 1
                if chosen_img is not None:
                    key = id(chosen_img.get("data")) if chosen_img.get("data") is not None else hash(str(chosen_img.get("path")))
                    if key in seen_data:
                        continue
                    seen_data.add(key)
                    gallery.append(
                        {
                            "data": chosen_img.get("data"),
                            "caption": g_caption or str(chosen_img.get("caption") or ""),
                        }
                    )
            if not gallery and pool:
                for fig in pool[cursor : cursor + 6]:
                    gallery.append(
                        {
                            "data": fig.get("data"),
                            "caption": str(fig.get("caption") or ""),
                        }
                    )
                cursor += len(gallery)
            if gallery:
                resolved.append({**page, "images": gallery[:6]})
            else:
                fallback = {**page, "layout": "bullets"}
                fallback.pop("images", None)
                fallback["bullets"] = [str(page.get("subtitle") or "").strip() or "图片素材缺失"]
                resolved.append(fallback)
            continue
        image = page.get("image")
        if not isinstance(image, dict):
            resolved.append(page)
            continue
        path = str(image.get("path") or "").strip()
        caption = str(image.get("caption") or "").strip()
        chosen: dict[str, Any] | None = None
        match = re.search(r"(\d+)\s*$", path)
        if pool and path and re.match(r"^(?:figure|fig|image|素材|图)\s*[:：/\\]?\s*\d+$", path, re.I) and match:
            index = int(match.group(1)) - 1
            if 0 <= index < len(pool):
                chosen = pool[index]
        if chosen is None and path and Path(path).is_file():
            resolved.append({**page, "image": {"path": path, "caption": caption}})
            continue
        if chosen is None and pool and caption:
            chosen = next(
                (
                    fig for fig in pool
                    if fig.get("caption") and (str(fig["caption"]) in caption or caption in str(fig["caption"]))
                ),
                None,
            )
        if chosen is None and pool and cursor < len(pool):
            chosen = pool[cursor]
        if chosen is not None:
            cursor += 1
            resolved.append(
                {
                    **page,
                    "image": {
                        "data": chosen.get("data"),
                        "caption": caption or str(chosen.get("caption") or ""),
                    },
                }
            )
            continue
        # 图片引用失效：退回要点页，别让整页空着
        fallback = {**page, "layout": "bullets"}
        fallback.pop("image", None)
        if not fallback.get("bullets"):
            fallback["bullets"] = [caption] if caption else [fallback.get("subtitle") or "图片素材缺失"]
        resolved.append(fallback)
    return resolved


def _ppt_online_enabled() -> bool:
    """在线真实模板总开关：OFFICE_AGENT_PPT_ONLINE=0 时只用内置兜底（单测默认关闭，避免联网）。"""
    raw = str(os.environ.get("OFFICE_AGENT_PPT_ONLINE", "1")).strip().lower()
    return raw not in ("0", "false", "off", "no")


def _ppt_web_images_enabled() -> bool:
    """在线配图排版开关：真实服务默认开启；pytest 环境默认关闭避免联网拖慢单测。"""
    raw = str(os.environ.get("OFFICE_AGENT_PPT_WEB_IMAGES", "")).strip().lower()
    if raw in ("0", "false", "off", "no"):
        return False
    if raw in ("1", "true", "on", "yes"):
        return True
    return not bool(os.environ.get("PYTEST_CURRENT_TEST"))


def render_pptx(
    title: str,
    sections: list[DocSection],
    path: Path,
    meta: dict[str, Any],
    body: str = "",
    subtitle: str = "",
    theme: str = "",
    figures: list[dict[str, Any]] | None = None,
    animate: bool = True,
    family: str = "",
    template_query: str = "",
    allow_online_templates: bool = False,
    online_only: bool = False,
    template_cache_dir: Path | None = None,
    template_timeout: float = 24.0,
) -> dict[str, Any] | None:
    """pptx 产物：默认走动态图片版式引擎（任何主题同一链路，不按题材分类）。"""
    from ...services import pptx_utils

    meta_line = " · ".join(
        part for part in (str(meta.get("generated_at") or "")[:10], str(meta.get("source_names") or "")) if part
    )
    if body.strip():
        pages = _pptx_pages_from_markdown(
            title, subtitle or meta.get("source_names") or "", body, meta_line=meta_line
        )
        pages = _resolve_pptx_figures(pages, figures)
    else:
        from ...services.slide_lexicon import MAX_BULLETS_PER_SLIDE

        pages = [
            {
                "layout": "cover",
                "title": title,
                "subtitle": subtitle or meta.get("source_names") or "",
                "meta": meta_line,
            }
        ]
        for section in sections:
            lines = [text for text in (section.get("paragraphs") or []) if text]
            lines.extend(_figure_note(figure) for figure in section.get("images") or [])
            if not lines:
                pages.append({"layout": "section", "title": section["heading"]})
                continue
            chunk = MAX_BULLETS_PER_SLIDE
            for start in range(0, len(lines), chunk):
                heading = section["heading"] if start == 0 else f"{section['heading']}（续）"
                pages.append(
                    {"layout": "bullets", "title": heading, "bullets": lines[start : start + chunk]}
                )
    if not animate:
        pages = [{**page, "animate": False} for page in pages]
    # R96：所有非宣传类 PPT 走在线图片策展引擎：逐页实时检索真实配图、
    # 按首图取色或输入哈希配色、逐页变化构图 + 封面几何按输入哈希轮换，不按题材分类。
    # 宣传/展示型交付先走动态图片杂志引擎（同一套主体抽取/在线检索，不预置题材分类）；
    # 检索不到图时回退在线图片策展或在线模板。
    promo_intent = False
    if _ppt_web_images_enabled():
        try:
            from ...services.ppt_brand import is_promotional_request

            promo_intent = bool(is_promotional_request(title, body, template_query))
        except Exception:  # noqa: BLE001
            promo_intent = False
    style_hint = str(family or "").strip()
    if style_hint.lower() in ("", "auto", "dynamic", "default", "none"):
        style_hint = ""
        try:
            import re as _re
            from ...services.ppt_masks import style_dna, style_names

            haystack = f"{title}\n{subtitle}\n{body}\n{template_query}"
            # 用户/提示词直接写 `cover=1,toc=6,cards=9,...` 时，把整段基因组串当作显式风格。
            gmatch = _re.search(r"(?:cover|toc|cards|closing|封面|目录|卡片|结尾)\s*(?:=\s*[^，,。\n；;]{1,30}|[:：]\s*\d{1,2})", haystack, _re.I)
            if gmatch:
                raw_spec = gmatch.group(0).strip()
                # 尽量把后续逗号连接的基因项一起收进来
                tail = haystack[gmatch.end() :]
                extra_parts = _re.findall(r"[,，;；]\s*(?:(?:cover|toc|cards|closing|mask|palette|surface|title_align|header|accent|density|radius|texture|border|badge|封面|目录|卡片|结尾|蒙版|配色|纸面|标题对齐|页眉|强调|密度|圆角|底纹|描边|标签)\s*[=:：]\s*[^，,。\n；;]{1,30})", tail, _re.I)
                for part in extra_parts:
                    raw_spec += part
                if "=" in raw_spec or ":" in raw_spec or "：" in raw_spec:
                    style_hint = raw_spec.replace("：", "=").replace(":", "=")
            if not style_hint:
                for sid in style_names():
                    label = str(style_dna(sid).get("label") or "")
                    if (label and label in haystack) or sid in haystack.lower():
                        style_hint = sid
                        break
        except Exception:  # noqa: BLE001
            style_hint = ""
    # 显式风格（预设名或基因组串）优先级高于宣传意图：用户/模型已经点名了版式风格，
    # 就不该被“介绍/展示”等普通措辞劫持到宣传模板。
    promo_intent = bool(promo_intent and not style_hint)
    if promo_intent:
        try:
            from ...services.ppt_promo import build_promo_deck

            promo_meta = build_promo_deck(
                pages, path, title=title, subtitle=subtitle, body=body, template_query=template_query,
                style=style_hint,
            )
        except Exception:  # noqa: BLE001
            promo_meta = None
        if promo_meta is not None and path.exists() and path.stat().st_size > 0:
            if animate:
                from ...services.ppt_animation import apply_deck_animations, verify_animations

                promo_meta["animations"] = verify_animations(apply_deck_animations(path))
            return promo_meta
    if _ppt_web_images_enabled():
        try:
            from ...services.ppt_editorial import build_editorial_deck

            editorial_meta = build_editorial_deck(
                pages,
                path,
                title=title,
                subtitle=subtitle,
                template_query=template_query,
                theme=theme,
                style=style_hint,
                animate=animate,
            )
        except Exception:  # noqa: BLE001
            editorial_meta = None
        if editorial_meta is not None and path.exists() and path.stat().st_size > 0:
            if animate:
                from ...services.ppt_animation import apply_deck_animations, verify_animations

                editorial_meta["animations"] = verify_animations(apply_deck_animations(path))
            return editorial_meta
    if allow_online_templates:
        try:
            from ...services.ppt_templates import render_with_online_template

            cache_dir = template_cache_dir or Path("./data/ppt-templates")
            online_meta = render_with_online_template(
                pages,
                path,
                title=title,
                template_query=template_query,
                body=body,
                subtitle=subtitle,
                cache_dir=cache_dir,
                timeout=template_timeout,
            )
        except Exception:  # noqa: BLE001
            online_meta = None
        if online_meta is not None and path.exists() and path.stat().st_size > 0:
            if animate:
                # 模板自带动画常常指向已被删掉的占位 shape；统一按当前实际 shape 重建可播放动画
                from ...services.ppt_animation import apply_deck_animations, verify_animations

                online_meta["animations"] = verify_animations(apply_deck_animations(path))
            return online_meta
        if online_only:
            return None
    pptx_utils.write_deck(path, pages, title=title, theme=theme, family=family, figures=figures or [])
    if not path.exists() or path.stat().st_size == 0:
        raise RuntimeError("PPTX 保存失败")
    if animate:
        from ...services.ppt_animation import apply_deck_animations, verify_animations

        verify_animations(apply_deck_animations(path))
    return None


def _pdf_blocks_from_markdown(body: str) -> list[dict[str, Any]]:
    """Markdown body → pdf_utils 的块；表格保留为真表格，不再拍成一行文字。"""
    from ...services.doc_render import parse_markdown

    blocks: list[dict[str, Any]] = []
    for block in parse_markdown(body):
        if block.kind == "heading":
            blocks.append(
                {
                    "type": "h1" if block.level <= 2 else "h2",
                    "text": block.text.strip(),
                }
            )
        elif block.kind == "paragraph":
            if block.text.strip():
                blocks.append({"type": "p", "text": block.text.strip()})
        elif block.kind == "bullet":
            blocks.extend(
                {"type": "bullet", "text": item.strip()}
                for item in block.items
                if item.strip()
            )
        elif block.kind == "number":
            blocks.extend(
                {"type": "p", "text": f"{index}. {item.strip()}"}
                for index, item in enumerate(block.items, start=1)
                if item.strip()
            )
        elif block.kind == "table":
            rows = ([block.header] if block.header else []) + block.rows
            if rows:
                blocks.append({"type": "table", "rows": rows})
        elif block.kind == "quote":
            if block.text.strip():
                blocks.append({"type": "p", "text": block.text.strip()})
        elif block.kind == "figure":
            if block.caption.strip():
                blocks.append({"type": "bullet", "text": block.caption.strip()})
        elif block.kind == "code" and block.text.strip():
            blocks.append({"type": "p", "text": block.text.strip()})
    return blocks


def render_pdf(
    title: str,
    sections: list[DocSection],
    path: Path,
    meta: dict[str, Any],
    subtitle: str = "",
    body: str = "",
) -> None:
    """pdf 产物：走 pdf_utils 的统一版式（中文字体、页码、转义都在那一层处理）。

    给了 body 就用 body 的块：表格进真表格，标题层级按 Markdown 走。
    以前 PDF 只认素材抽出来的 sections，模型写好的正文和表格在 PDF 里看不到，
    同一份稿 Word 与 PDF 会变成两篇不同的文章。
    """
    from ...services import pdf_utils

    if body.strip():
        blocks = _pdf_blocks_from_markdown(body)
    else:
        blocks = []
        for section in sections:
            blocks.append({"type": "h1", "text": section["heading"]})
            for text in section.get("paragraphs") or [""]:
                blocks.append({"type": "p", "text": text})
            for figure in section.get("images") or []:
                # PDF 版式不走图片解码，给一行图注占位，图文对照章节至少不是空的
                blocks.append({"type": "bullet", "text": _figure_note(figure)})
    # 副标题显式传进去：docx 那边也是分开传的，两边要显示同一行字
    pdf_utils.make_pdf(
        path, title=title, blocks=blocks, subtitle=subtitle, footer_text="Office Agent 生成"
    )
    if not path.exists() or path.stat().st_size == 0:
        raise RuntimeError("PDF 保存失败")


#: 「按素材原文排版」用到的标题/表格识别规则。素材解析出来的是纯文本（表格是
#: `a | b | c` 这样的裸行），这里只做结构识别，不改写、不删减任何一个字。
_MD_SOURCE_TAG = re.compile(r"^【[^【】]+】$")
_MD_PART_HEADING = re.compile(r"^第[一二三四五六七八九十百千零〇\d]+(?:篇|部分)(?:[\s　].*)?$")
_MD_CHAPTER_HEADING = re.compile(r"^第[一二三四五六七八九十百千零〇\d]+(?:章|节|单元|讲)(?:[\s　].*)?$")
_MD_NUMBERED_HEADING = re.compile(r"^\d+(?:\.\d+){1,2}[\s　]+\S.*$")
_MD_PLAIN_HEADING = re.compile(r"^(?:前言|序言|目录|后记|结语|结束语|参考文献|附录.*)$")


def _markdown_heading_level(line: str) -> str:
    """判断素材里的一行是不是标题，返回 Markdown 前缀；不是就返回空串。"""
    text = line.strip()
    if not text or len(text) > 40:
        return ""
    if text.endswith(("。", "；", "！", "？", ".", ";", "!", "?")):
        return ""
    if _MD_PART_HEADING.match(text) or _MD_CHAPTER_HEADING.match(text):
        return "##"
    if _MD_PLAIN_HEADING.match(text):
        return "##"
    if _MD_NUMBERED_HEADING.match(text):
        return "###"
    return ""


def _markdown_from_material(text: str, *, title: str = "") -> str:
    """把素材原文改排成 Markdown（标题层级 + 段落 + 表格），不删减、不改写。

    超长素材（几万字）不可能让模型整篇重打进 `body`：单次回复有输出上限，硬写
    要么被截断、要么反复重试烧完预算。`from_source=true` 时由内核直接把原文按
    结构排进 Markdown，保真且一次完成。
    """
    lines = (text or "").splitlines()
    cleaned: list[str] = []
    for raw in lines:
        stripped = raw.strip()
        if stripped and _MD_SOURCE_TAG.match(stripped):
            continue
        cleaned.append(stripped)
    first = next((index for index, line in enumerate(cleaned) if line), None)
    if first is not None and title and cleaned[first] == title.strip():
        cleaned[first] = ""

    out: list[str] = []
    table: list[list[str]] = []

    def flush_table() -> None:
        if not table:
            return
        rows = table[:]
        table.clear()
        width = max(len(row) for row in rows)

        def fmt(cells: list[str]) -> str:
            padded = cells + [""] * (width - len(cells))
            return "| " + " | ".join(padded) + " |"

        out.append(fmt(rows[0]))
        out.append("| " + " | ".join(["---"] * width) + " |")
        for row in rows[1:]:
            out.append(fmt(row))
        out.append("")

    for line in cleaned:
        if not line:
            flush_table()
            continue
        if line.startswith("|") or re.search(r"\s\|\s", line):
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if cells and all(set(cell) <= set("-: ") for cell in cells if cell):
                continue  # 已有表格分隔行
            table.append(cells)
            continue
        flush_table()
        prefix = _markdown_heading_level(line)
        out.append(f"{prefix} {line}" if prefix else line)
        out.append("")
    flush_table()
    return "\n".join(out).strip()


@tool(
    "doc.generate_report",
    "根据会话素材与模板生成报告文件（weekly/meeting/summary），登记产物并返回路径。"
    f"format 支持 {describe_output_formats()}，缺省 {DEFAULT_OUTPUT_FORMAT}；"
    "用户指定过格式时按用户格式输出，没指定就别自己换。"
    "**长文档 / 原文整理用 from_source**：素材较长（超过约 3000 字），或用户只是要「按素材原内容整理 / 转成 PDF、Word、纯文本」"
    "而不需要改写时，传 `from_source=true` 并留空 body——内核会按素材原文的标题层级、段落和表格整篇排版进目标格式，"
    "不删减、不压缩，一次完成。**不要**把几万字的原文手打进 body（单次输出装不下，会被截断或反复重试）。"
    "**正文用 body 传**：把你写好的整篇内容按 Markdown 交进来——`## 一节` 是小节（自动编号一、二、三），"
    "`### 一小节` 是下级，`| 表头 |` 加一行 `|---|---|` 就是表格，`> ` 是引用，`**加粗**` 会保留。"
    "`- ` 开头的行会排成正文段落（中文稿不带项目符号，靠空两格分句）；"
    "`1. ` 开头的行把序号写进行首。给了 body 就照它的结构排版（标题层级、表格都如实还原）。"
    "标题里已经写了「2.1」这类序号也没关系：会按 numbering 那套重排，全篇只用一套。"
    "不给 body 时按素材自己的小节成文：素材写「一、退款率复盘」就是「一、退款率复盘」，"
    "素材没写的节不出现；连小节标题都没有才用最常见的周报分节（摘要/进展/数据/风险/下周计划）。"
    "结构由这一次的素材决定，不要每篇都套同一套。"
    "**摘要不是纪要**：用户要「摘要/总结」时，body 只留 3–4 个由内容决定的标题，"
    "不要把素材小节名整套抄来，也不要固定「会议概况/本周进展/风险与阻塞/下周计划/决议」五段；"
    "没有内容的方面不设节。用户要「完整纪要」时才按议题、结论、待办展开。"
    "换格式不换内容，但排版方式跟着意图走："
    "**Excel（xlsx）**：样式固定为白底黑字（单元格不填任何底色、表头与合计行只加粗、表格内外统一正常黑色细线，不按主题上色、不加状态色或彩色链接）；金额统一换算为元并用 ¥ 保留两位小数，表内数字与概览工作表名/合计值默认居中，指标型表格不强行合计，"
    "重点在内容准确与实用功能：每个 `## 小节` 是一张业务工作表，`##` 直接写表名"
    "（如「退款明细」「项目排期」「预算执行」），表头写业务字段，数据行写真实记录——不要写空话、"
    "不要写「见某表」。日期写 `YYYY-MM-DD`（会转真日期）；百分比、金额写纯数值带单位或 `%`（如 `34.5%`、`12000元`）；"
    "需要对比时列名用「目标/预算/计划」+「实际/完成」成对出现，引擎会自动加「差异」「完成率」公式列；"
    "有「单价」+「数量」会自动生成「金额」公式列；有「开始日期」+「结束日期」会自动生成「工期(天)」；"
    "金额/完成率/合计/平均用公式，汇总行自动加；状态/优先级列自动加下拉可选值；多张表时「概览」页"
    "会自动加跨表计数/求和与跳转链接；表名含「占比/分布/构成/排名」会自动在表格右侧配占比条形图，"
    "表名含「趋势/走势」或名为「月度汇总」会自动配折线图（明细表不加图）。列名要简洁专业、数据类型统一，不要合并单元格、不要在单元格里写说明长句。"
    "**PPT（pptx）**：目标是可以直接拿去讲的演示稿，靠真实内容与真实配图说话：每页标题写成一句有信息量的结论"
    "（如「转化率提升 6.2 个百分点，带动周活增长」而不是「本周进展」）；标题下可紧接 1 段不超过 60 字的结论副题；"
    "要点每条写成「**判断/动作**：数据/原因/影响/责任人」两层结构，2–6 条，禁止空话和编造数字，所有事实必须来自本次素材。"
    "**去模板化 + 在线配图（R89 硬要求）**：不套固定模板、不套固定版式家族，每份 PPT 都由内核按内容现场检索真实配图、"
    "从封面图取色、逐页变化构图。**风格多样性**：除非用户明确点名某种风格，否则不要主动传 family 基因组/预设名，留空交给内核按本次内容组合不同版式；"
    "不要把同一段 cover=…,toc=…,cards=… 基因组复制给每份 PPT，否则四份稿子会排布一模一样。"
    "**封面已自动生成**：body 里不要再写 `## 封面` 或与文档标题同名的封面节，直接写正文内容节；否则会多出一页重复封面/导语。"
    "**R107 版式铁律（按用途自动分型）**：任何页面都不显示页码；图片/卡片/装饰形状一律不加纯色描边或顶部色条，图片只用矩形/圆角矩形/椭圆蒙版完整裁切；"
    "整套中间页统一用同一张轻肌理或渐变背景，不再像纸片一样纯色平涂。宣传/文旅/校园导览/品牌展示等对外展示型，首尾页自动用全幅实拍+渐变蒙版+艺术文字，尾页自动换与封面不同的实拍图；"
    "教学课堂讲解/学术汇报/工作总结/方案计划等简洁信息型，首尾页自动用统一肌理浅底+清晰大字，不用全幅蒙版；其中教学课堂讲解默认学院蓝配色，简洁通俗。"
    "**教学/课堂讲解类内容要求**：按知识点真实配套 `{formula}` 主公式页、`{chart=line|bar}` 曲线/数据页（紧跟一张 Markdown 数据表）与 `{table}` 对照表，"
    "公式页写法：`## 标题 {formula}` 下先写主公式（写成一行可读文本，如 `G(s)=C(s)/R(s)`，支持 `s^m`、`b_m`、τ/ω/≈/→，不要输出整段 LaTeX 源码），"
    "再写 `说明：…` 与 2–4 条 `- 名称：解释`；图表页在表格后写 `公式：…`（只写这一条纯公式，不要把中文结论写在公式行里）和 2–3 条 `- 标签：说明`（每条标签用不同的小标题，如「整体趋势」「关键点」「结论」，不要都写成「读数」），不要给公式/图表/表格页写配图指令；"
    "没有公式的课不要硬造公式；教学类的 template_query 传「教学课件」或「课堂讲解」即可。"
    "**配图指令**：需要网图的宣传/展示及普通图文内容节，单独一行写 `![图注](img:检索词)`。"
    "规则：`{cards}` / `{kpi}` 需要配图时，每张卡必须单独一行（禁止把多张卡挤在同一段），按条目顺序每张卡写一行 `![图注](img:检索词)`（2–6 行）；`![图注](img:检索词)` 必须独立成行，不要贴在句子末尾；"
    "`{timeline}` / `{table}` / `{chart}` / 纯要点节可写 1–2 行配图指令；`{formula}` 与教学类页面不写 `img:` 检索词；`{gallery}` / `{image}` 用上传素材时仍写 `![图注](figure:1)`。"
    "检索词写 2–4 个具体中文名词，能直接搜到实景/实物/界面（如「分布式光伏 屋顶 逆变器」「储能电池柜 集装箱」「代码评审 团队」「软件测试 看板」），"
    "禁止「商务背景」「PPT配图」「科技感」这类空泛词，同一页不同条目检索词不要相同。"
    "**版式提示只是语义建议**：标题尾部可写 `{cards}`（2–6 张卡）、`{kpi}`（2–4 个数字卡）、`{two_col}`（`###` 分左右两组）、"
    "`{formula}`（主公式 + 2–4 条说明卡）、`{table}`、`{chart=line|bar|pie}`、`{image}` / `{image=right}`、`{timeline}`（3–5 个带年份/阶段的节点）、"
    "`{matrix}`（2–4 个 `###` 象限名）、`{gallery}`、`{quote}`、`{statement}`、`{section}`、`{closing}`；不写则按内容自动判断。"
    "不要为套版式硬造内容：没有数据就不生成图表页；相邻两页避免同一种构图，页序与页数由内容决定，不强制目录/KPI/图表/结语页。"
    "封面与目录图由内核按标题与 template_query 现场检索（简洁信息型不必检索封面图）；同一份稿子全篇统一、不同稿子不雷同。"
    "每个内容页自动配演讲备注、整页统一淡入淡出动画（所有元素同一时刻淡入，不错峰、不位移）与淡入淡出页切换，用户说“不要动画”时传 `animate=false`。"
    "**template_query 建议传（仅 PPT）**：写 1–3 个最能代表实际用途/行业/场景的短词，空格分隔，越准越好，"
    "如「新能源 风电」「电商 直播带货」「毕业答辩」「教学课件 自动控制」「科技 互联网」「党建工作汇报」「国风 传统文化」；它用于图片检索、主题气质与首尾页用途识别，不套任何固定模板。"
    "不要传配色词（商务蓝/极简），不要传「PPT模板」这种泛词，也不要把标题整句抄进去。"
    "**配色/版式**：theme 留空时内核会按标题与内容自动选择主题与版式风格，直接出稿，不反问用户；"
    "用户点名了配色/风格再传 theme/style，没点名就不要自行追问或套默认模板；教学/课堂讲解未点名配色时由内核默认走学院蓝简洁模板；用户只给一句话需求时，你要自行把标题、正文与配图检索词补全成完整成稿。"
    "**文案去模板化**：标题和要点必须从本次素材里长出来，用具体事实、动作、数字和对象说话；禁止“赋能/闭环/抓手/全面提升/持续推进/多维度”等空泛词，"
    "禁止连续多页套同一种“背景-举措-成效-展望”句式，同一份稿子句式长短要有变化。"
    "**PDF/纯文本**：PDF 保留真表格，txt 保留【小节】标记；同一份 body 在四种格式里必须看到同一件事。"
    "title 是用户最终看到的文内标题与产物文件名：按「用户这次要什么 + 素材实际讲什么」起一个"
    "具体、可直接当文件名的名字（如「产品周会摘要（2026-W43）」「退款率复盘」），"
    "不要照抄上传文件名，也不要只写「文件摘要」「工作周报」这类模板词；"
    "系统会直接用 title 命名产物，不再追加素材前缀、类型后缀或日期/周次。"
    "title 留空时才回退到素材首行标题 → 素材名 → 类型+日期。"
    "subtitle 是标题下面那行小字（如「登录模块联调 · 结论先行」），空着就不显示。"
    "layout 选版式：report（默认，就是大标题居中、小节标题左起分档、正文空两格那种）/ "
    "gongwen（公文）/ compact（紧凑：排版规则和默认一样，只是字更小、行更紧、页边距更窄，"
    "一页能装更多，资料和说明书才用）。"
    "用户没提「紧凑 / 扁平 / 密排」就用默认的，别主动换。"
    "doc_type 是文档类型（周报 / 会议纪要 / 技术方案 / 论文 / 公文 / 合同…），只用来挑标题编号："
    "周报是「一、（一）1.」，论文与技术方案是「1. / 1.1 / 1.1.1」，合同是「第一条」，"
    "纪要和手册不编号。空着就从标题里认（标题写着「周报」就按周报排）。"
    "**用户对编号有具体要求时传 numbering，它盖掉 doc_type 的默认**："
    "cn（一、（一）1.）/ decimal（1. / 1.1 / 1.1.1）/ gb（公文体）/ article（第一条）/ none（不编号）。"
    "例：用户说「周报，但小节用 1. 2. 3. 编号」→ doc_type=周报、numbering=decimal；"
    "说「纪要，还是要编号」→ doc_type=会议纪要、numbering=cn。"
    "用户没提编号就别传，让 doc_type 自己定。"
    "line_spacing 单独改正文行距：单倍 / 1.15 / 1.5（默认）/ 双倍 / 固定值28磅，空着跟版式走。"
    "用户在输入区「文档格式」里点过字体/字号/字型/行距/首行缩进/对齐的，那几项已经自动生效，"
    "不用再靠 layout 或 line_spacing 去猜——他点的优先。"
    "facts 填 doc.analyze_material 返回的结构数据：份数/段数/字数/图片/表格/图注会写进「关键数据」，"
    "缺了就只能按正文猜。"
    "summary 模板可直接用 outline 传入自己写的摘要与要点（读过全文才写得准）："
    'outline={"摘要": "两句话讲清这是什么文档、整体写了什么", '
    '"要点": ["每条一句话，抓落点而不是抄原句", "按小节/图片分组列，3-5 条"]}；'
    "不给则按素材结构自动抽取。源文档里的照片会随「图文对照」章节一起搬进产品文档",
    risk="high",
    # 只往产物目录写一份新文件，不会动已有文件——和「删 / 覆盖」不是一个门槛。
    effect=lambda _args: EFFECT_OUTPUT,
)
def generate_report(
    ctx: ToolContext,
    title: str = "",
    template: str = "weekly",
    files: list[str] | None = None,
    format: str = "",
    facts: dict[str, Any] | None = None,
    outline: dict[str, Any] | None = None,
    body: str = "",
    subtitle: str = "",
    layout: str = "",
    line_spacing: str = "",
    doc_type: str = "",
    numbering: str = "",
    theme: str = "",
    family: str = "",
    template_query: str = "",
    from_source: bool = False,
    allow_defaults: bool = False,
    animate: bool = True,
) -> dict[str, Any]:
    custom_templates = _load_custom_templates(ctx.settings.templates_path)
    custom = custom_templates.get(template)
    # 入参优先；没给就用本轮脚本体检的结果（mock 主链路就是这么传的）
    facts = facts or (ctx.material_facts or None)
    if template not in TEMPLATES and custom is None:
        template = "weekly"
    today = now_iso()
    sources = ctx.material_sources
    # 标题默认带素材名：产物列表里「素材摘要（2026-10-26）」这种名字一天能撞出好几份。
    # 素材首行本身就是标题时优先用它——「退款率复盘」比「数据分析报告」更像人话。
    doc_title = (title or "").strip() or title_from_material(
        template, sources, ctx.material_text or ""
    )

    if not ctx.material_text:
        from .file import read_files

        read_files(ctx, files)

    # 配图池 = docx 素材内嵌图 + 用户直接上传的图片（如「用上传的 tea_hero.png」）。
    # 以前这里只认 docx，导致上传图片明明在会话里，PPT 图文页却总是缺图回退。
    figures = _figures_from_sources(sources, ctx.uploads) if template == "summary" else []
    image_figures = _image_figures_from_uploads(ctx.uploads)

    body = _strip_source_notes((body or "").strip())
    # 「按原文整理 / 转格式」：长素材不让模型重打全文，内核直接把原文按结构排成正文
    if from_source and not body and (ctx.material_text or "").strip():
        body = _markdown_from_material(ctx.material_text, title=doc_title)
    # 文件摘要必须真有东西可摘：没有素材、也没写正文/要点时，生成出来只是一张
    # 写着「框架 · 待补素材」的空壳，模型却会把它当成交付物报给用户
    # （2026-12-15 真跑：没有素材的一轮里凭空多出《文件摘要_2026-12-15.docx》）。
    if (
        template == "summary"
        and not body
        and not outline
        and not (ctx.material_text or "").strip()
        and not sources
    ):
        return {
            "ok": False,
            "error": "没有可摘要的素材：先让用户上传文件，或把摘要正文写进 body / outline",
            "_summary": "没有可摘要的素材，未生成文件",
        }
    # 模型写的摘要里也可能粘一句「来源：…」：成稿不要再出现出处
    llm_text = _strip_source_notes(ctx.llm_text or "")
    subtitle = (subtitle or "").strip()
    # 没素材、模型也没自己写正文：给一个干净的空架子，并在标题下留一行说明。
    # 以前这里每节都写「素材里没有…」，一份周报五句「没有」，用户既不能交付也改不动。
    if not body and not (ctx.material_text or "").strip() and not sources:
        subtitle = subtitle or f"{TYPE_LABEL.get(template, '报告')}框架 · 待补素材"
    preset = layout.strip().lower() if layout else "report"
    line = (line_spacing or "").strip()
    # 编号方案：三级取值，谁更具体听谁的。
    #
    #   1. `numbering`——这一篇想怎么编，用户说了「用 1. 2. 3.」就是它；
    #   2. `doc_type`——这是什么文，周报默认「一、」、论文默认「1.1.1」；
    #   3. 标题里认出来的类型——什么都没给时的兜底（「W46 周报」→ 周报）。
    #
    # 为什么 numbering 要排在 doc_type 前面：类型只说明「这是什么文」，编号是
    # 「这一篇排版上要什么」。同一份周报，有人要「一、（一）」有人要「1. / 1.1」，
    # 用户既然开口说了编号，就不该被类型盖掉。以前只有 doc_type 一条路，
    # 想换编号只能去改类型名，把版式一起带着歪。
    #
    # 只取「编号」这一项，不动字号与行距——类型判错一档，代价应该只是编号款式不对。
    from ...services.doc_lexicon import guess_doc_type, resolve_numbering

    scheme = resolve_numbering(
        (numbering or "").strip()
        or (doc_type or "").strip()
        or guess_doc_type(doc_title)
    )

    sections: list[DocSection]
    if custom is not None:
        base = _build_sections("weekly", ctx.material_text, sources, llm_text, facts)
        base_map = {section["heading"]: section["paragraphs"] for section in base}
        sections = [
            DocSection(
                heading=str(section.get("heading", "小节")),
                paragraphs=base_map.get(
                    _SOURCE_TO_HEADING.get(str(section.get("source", "")), ""), [""]
                ),
            )
            for section in (custom.get("sections") or [])
            if isinstance(section, dict)
        ]
    else:
        sections = _build_sections(template, ctx.material_text, sources, llm_text, facts, figures)
        sections = _apply_outline(sections, outline)

    output_format = (format or "").strip().lower()
    if output_format not in OUTPUT_FORMATS:
        output_format = DEFAULT_OUTPUT_FORMAT
    format_spec = OUTPUT_FORMATS[output_format]

    # 文件名不再机械拼接「素材名_类型_日期」：那会把模型按用户需求起好的标题
    # 又裹成《meeting_notes_产品周会摘要（2026-W43）_2026-W51.docx》。现在有标题
    # 直接用标题；没标题才按素材首行标题 → 素材名 → 类型+日期 回退。
    stem = artifact_stem(title, template, sources, ctx.material_text or "", today=today)
    # R85：同一会话里的后续修改，在原产物上迭代更新，不再每次新建 (2)/(3)/(4) 和新的产物卡。
    # 判据：同类型同格式 + 标题高度相近（或用户消息带「修改/优化/动画/排版/第X页」等迭代意图）。
    existing_artifact = None
    existing_revision = 1
    try:
        candidates = ctx.artifacts.list(
            thread_id=ctx.thread_id, type=format_spec["artifact_type"], limit=20
        )
    except Exception:  # noqa: BLE001
        candidates = []
    refine_words = (
        "修改", "优化", "更新", "调整", "改一下", "改成", "改为", "重做", "完善", "去掉",
        "加上", "加上", "换成", "第", "页", "动画", "排版", "字体", "配图", "图片", "这个ppt",
        "上一版", "当前", "基础上", "再改", "细化", "补上",
    )
    refining = any(word in (ctx.message or "").lower() for word in refine_words)

    def _tokens(text: str) -> set[str]:
        pure = re.sub(r"[\(\（\[【].*?[\)\）\]】]", "", text)
        pure = re.sub(r"(终稿|终版|定稿|最终版|优化版|修改版|动画版|新版|第\d+版|R\d+)", "", pure)
        pure = re.sub(r"[\s_\-·.·、，,/\\]+", "", pure)
        return {pure[i : i + 2] for i in range(max(0, len(pure) - 1))}

    new_tokens = _tokens(Path(stem).stem)
    for cand in candidates:
        cand_path = Path(cand.path)
        if cand_path.suffix.lower() != f".{output_format}" or not cand_path.exists():
            continue
        cand_format = str((cand.extra or {}).get("format") or cand_path.suffix.lstrip(".").lower())
        if cand_format != output_format:
            continue
        old_tokens = _tokens(cand_path.stem)
        union = new_tokens | old_tokens
        similarity = len(new_tokens & old_tokens) / len(union) if union else 0.0
        same_base = Path(cand_path.stem).stem == Path(stem).stem
        if same_base or similarity >= 0.5 or (refining and similarity >= 0.22):
            existing_artifact = cand
            existing_revision = int((cand.extra or {}).get("revision") or 1) + 1
            break
    if existing_artifact is not None:
        path = Path(existing_artifact.path)
        filename = existing_artifact.filename
    else:
        path = ctx.storage.new_artifact_path(f"{stem}.{output_format}")
        filename = path.name
    meta = {
        "generated_at": today,
        "mode": ctx.mode,
        "source_names": "、".join(source["filename"] for source in sources),
    }

    if output_format == "docx":
        render_docx(
            doc_title,
            sections,
            path,
            meta,
            body=body,
            subtitle=subtitle,
            preset=preset,
            line=line,
            numbering=scheme,
            style=ctx.doc_style,
        )
    elif output_format == "pdf":
        render_pdf(doc_title, sections, path, meta, subtitle=subtitle, body=body)
    elif output_format == "xlsx":
        render_xlsx(doc_title, sections, path, meta, body=body, subtitle=subtitle, theme=theme)
    elif output_format == "pptx":
        ppt_figures = figures or _figures_from_sources(sources, ctx.uploads) or image_figures
        resolved_theme = (theme or "").strip()
        theme_reason = ""
        # R88：不再走在线固定模板（模板槽位会带入占位残留/库存图并压垮版式与动画校验），
        # 一律走内置动态版式引擎；主题留空时按内容自动推断。
        if not resolved_theme:
            from ...services.slide_lexicon import infer_theme_choice

            hint_text = "\n".join(
                part
                for part in (
                    str(getattr(ctx, "message", "") or ""),
                    doc_title,
                    subtitle,
                    str(template_query or ""),
                    str(body or "")[:800],
                )
                if part
            )
            choice = infer_theme_choice(hint_text)
            if choice.get("confident") and choice.get("theme"):
                resolved_theme = str(choice["theme"])
                theme_reason = str(choice.get("reason") or "")
            else:
                # R106：一句话简单需求也必须直接出稿，不反问配色。
                # 未命中题材规则时按内容气质给出推荐方向，后续版式由 editorial 自动风格池接管。
                resolved_theme = str(choice.get("suggested") or "极简")
                theme_reason = f"未点名配色 → 按内容气质自动匹配：{resolved_theme}"
        render_meta = render_pptx(
            doc_title, sections, path, meta, body=body, subtitle=subtitle, theme=resolved_theme,
            figures=ppt_figures, animate=animate, family=family, template_query=template_query,
        )
    else:
        # 只剩纯文本一种：md 已经从产物格式里摘掉了（不再承诺做不到的事）
        ctx.storage.write_text(path, render_text(doc_title, sections, meta, body=body))

    extra: dict[str, Any] = {
        "template": template,
        "title": doc_title,
        "chars": count_chars(ctx.material_text),
        "sections": _body_headings(body) or [section["heading"] for section in sections],
        "sources": [source["filename"] for source in sources],
        "format": output_format,
        # 有脚本体检数据时，产物里的数字才可信；没有就只是按正文猜的骨架
        "analyzed": bool(facts),
    }
    if output_format == "pptx":
        anim_report = None
        try:
            from ...services.ppt_animation import inspect_deck_animations

            anim_report = inspect_deck_animations(path)
        except Exception:  # noqa: BLE001
            anim_report = None
        if anim_report:
            extra["animations"] = {
                "slides": anim_report["slides"],
                "animated_slides": anim_report["animated_slides"],
                "anim_effects": anim_report["anim_effects"],
                "transitions": anim_report["transitions"],
                "all_valid": anim_report["all_valid"],
            }
        if render_meta is not None and render_meta.get("builder") == "web_editorial":
            style_id = str(render_meta.get("style_family") or "")
            style_label = str(render_meta.get("style_label") or style_id or "动态风格")
            extra["theme"] = "图片取色"
            extra["template_source"] = "web_editorial"
            extra["family"] = f"web_editorial/{style_id}" if style_id else "web_editorial"
            extra["family_label"] = f"{style_label}（在线图片策展排版）"
            extra["family_reason"] = f"按「{style_label}」15 基因组合 DNA 组织封面、目录、卡片、结尾与图片蒙版；支持自由混搭与内容哈希即兴基因组，配图逐页在线检索"
            extra["style_family"] = style_id
            extra["style_label"] = style_label
            extra["style_count"] = render_meta.get("style_count") or 0
            extra["style_dna"] = render_meta.get("style_dna") or {}
            extra["genome"] = render_meta.get("genome") or ""
            extra["axes"] = render_meta.get("axes") or {}
            extra["gene_count"] = render_meta.get("gene_count") or 15
            extra["style_space"] = render_meta.get("style_space") or 0
            extra["variants"] = render_meta.get("variants") or []
            extra["images"] = render_meta.get("images", 0)
            extra["image_sources"] = render_meta.get("image_sources") or []
            extra["layouts"] = render_meta.get("layouts") or []
        elif render_meta is not None and render_meta.get("builder") == "promo_photo_magazine_dynamic":
            style_id = str(render_meta.get("style") or "")
            style_label = str(render_meta.get("style_label") or style_id or "动态风格")
            extra["theme"] = "动态主题色"
            extra["template_source"] = "promo_photo_magazine_dynamic"
            extra["family"] = f"promo_photo_magazine_dynamic/{style_id}" if style_id else "promo_photo_magazine_dynamic"
            extra["family_label"] = f"{style_label}（动态图片杂志版式）"
            extra["family_reason"] = f"按指定/内容轮转的「{style_label}」风格 DNA 动态抽取主体、在线检索实拍并按首图取色"
            extra["style_family"] = style_id
            extra["style_label"] = style_label
            extra["style_count"] = render_meta.get("style_count") or 0
            extra["style_dna"] = render_meta.get("style_dna") or {}
            extra["images"] = render_meta.get("photo_assets", 0)
            extra["layouts"] = render_meta.get("layouts") or []
            extra["queries"] = render_meta.get("queries") or []
        elif render_meta is not None:
            extra["theme"] = resolved_theme or "在线模板"
            extra["template_source"] = "online"
            extra["template_site"] = render_meta.get("template_site") or "优品PPT"
            extra["template_title"] = render_meta.get("template_title") or ""
            extra["template_url"] = render_meta.get("template_url") or ""
            extra["template_queries"] = render_meta.get("queries") or []
            extra["family"] = "online_template"
            extra["family_label"] = f"在线模板·{render_meta.get('template_title') or '真实模板'}"
            extra["family_reason"] = (
                f"按用途关键词「{' '.join(str(q) for q in (render_meta.get('queries') or []))}」"
                f"从{extra['template_site']}检索到的真实整套模板"
            )
            if theme_reason:
                extra["theme_reason"] = theme_reason
        else:
            from ...services.slide_lexicon import DESIGN_FAMILIES, explain_family, resolve_family

            resolved_family = resolve_family(family, resolved_theme)
            extra["theme"] = resolved_theme
            extra["template_source"] = "builtin"
            extra["family"] = resolved_family
            extra["family_label"] = DESIGN_FAMILIES.get(resolved_family, {}).get("label", resolved_family)
            extra["family_reason"] = explain_family(family, resolved_theme)
            if theme_reason:
                extra["theme_reason"] = theme_reason
    # 预览策略：docx 落 HTML 预览；xlsx/pdf/pptx 落纯文本预览；其余文本格式直接读原文件
    if output_format == "docx":
        preview_path = ctx.storage.preview_path(path)
        ctx.storage.write_text(
            preview_path,
            render_preview_html(
                doc_title,
                sections,
                meta,
                body=body,
                subtitle=subtitle,
                preset=preset,
                numbering=scheme,
                style=ctx.doc_style,
            ),
        )
        extra["preview_path"] = str(preview_path)
    elif output_format in ("xlsx", "pdf", "pptx"):
        text_preview = path.with_suffix(".preview.txt")
        ctx.storage.write_text(text_preview, render_text(doc_title, sections, meta, body=body))
        extra["text_path"] = str(text_preview)

    sha = sha256_file(path)
    size = path.stat().st_size

    # PDF 体检：页数与末页字数。2026-12-18 验收里要 3–4 页的指引出了 6 页，
    # 第 6 页只有 200 字、是「常用消毒方法对照表」的尾巴——模型看不到自己出了几页，
    # 也就没机会收敛。把页数摆进返回值，末页太稀就明说，让它自己删减或合并。
    pdf_pages = 0
    pdf_tail_chars = 0
    if output_format == "pdf":
        try:
            from ...services import pdf_utils

            report = pdf_utils.read_report(path)
            pdf_pages = int(report.get("pages") or 0)
            per_page = report.get("per_page_chars") or []
            if per_page:
                pdf_tail_chars = int(per_page[-1][1])
        except Exception:  # noqa: BLE001 - 体检失败不影响交付
            pdf_pages = 0

    # 落地自检：产物正文里的数字，素材里到底有没有出处。
    # 模板抽取出来的数字当然都来自素材，正常情况下这里是空的；一旦非空，说明
    # 有内容是模型顺手写进 llm_text 的、或者模板自带了示例值——这两类都是会
    # 被用户当成真数据的编造。只报告不阻断：把「12000」写成「1.2 万」这种等价
    # 表述也会被抓出来，硬拦就会把正常交付打回。
    body_text = body or "\n".join(
        f"{section['heading']}\n" + "\n".join(section["paragraphs"]) for section in sections
    )
    unverified = unsupported_facts(body_text, sources)
    if unverified:
        extra["unverified_numbers"] = unverified

    if existing_artifact is not None:
        extra["revision"] = existing_revision
        extra["updated_at"] = today
        extra["updated_in_place"] = True
        replacer = getattr(ctx.artifacts, "replace_file", None)
        if callable(replacer):
            replacer(
                existing_artifact.id,
                size=size,
                sha256=sha,
                created_at=today,
            )
        updater = getattr(ctx.artifacts, "update_extra", None)
        if callable(updater):
            updater(existing_artifact.id, extra)
        elif callable(replacer):
            # replace_file 没有 extra 入参时用 add 兜底会重复；这里保持旧记录不动，仅返回新内容
            pass
        artifact = Artifact(
            id=existing_artifact.id,
            thread_id=ctx.thread_id,
            run_id=ctx.run_id,
            type=format_spec["artifact_type"],
            filename=existing_artifact.filename,
            path=str(path),
            size=size,
            sha256=sha,
            content_type=format_spec["content_type"],
            created_at=today,
            extra=extra,
        )
    else:
        artifact = Artifact(
            id=new_id("art"),
            thread_id=ctx.thread_id,
            run_id=ctx.run_id,
            type=format_spec["artifact_type"],
            filename=filename,
            path=str(path),
            size=size,
            sha256=sha,
            content_type=format_spec["content_type"],
            created_at=today,
            extra=extra,
        )
        ctx.artifacts.add(artifact)
    ctx.register_artifact(artifact)

    summary = (
        f"已更新原文件《{artifact.filename}》（第 {existing_revision} 版，{len(sections)} 个章节，{size:,} 字节）"
        if existing_artifact is not None
        else (
            f"已生成 {format_spec['label']}《{artifact.filename}》，"
            f"{len(sections)} 个章节，{size:,} 字节"
        )
    )
    if pdf_pages:
        summary += f"，共 {pdf_pages} 页"
        if pdf_pages > 1 and pdf_tail_chars and pdf_tail_chars < 300:
            summary += (
                f"；末页只有 {pdf_tail_chars} 字，多半是表格或段落的尾巴，"
                "页数超出要求时先删减正文或把长表压到一页，别留一页残表"
            )
    if unverified:
        places = "、".join(item["value"] for item in unverified[:5])
        summary += (
            f"；有 {len(unverified)} 处数字在素材里找不到出处（{places}），交付前要核实或删掉"
        )
    return {
        "artifact_id": artifact.id,
        "filename": artifact.filename,
        "path": str(path),
        "size": size,
        "sha256": sha,
        "template": template,
        "format": output_format,
        "updated_existing": existing_artifact is not None,
        "revision": existing_revision if existing_artifact is not None else 1,
        "pages": pdf_pages or None,
        "last_page_chars": pdf_tail_chars or None,
        "sections": _body_headings(body) or [section["heading"] for section in sections],
        "source_count": len(sources),
        "unverified_numbers": unverified,
        "_summary": summary,
    }
