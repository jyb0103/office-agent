"""文档工具：doc.generate_report（唯一的"真实产出"工具，低风险）。

默认生成 DOCX：标题 / 摘要 / 本周进展 / 关键数据 / 风险与问题 / 下周计划 / 来源引用，
同时落一份同名 .preview.html；模板 weekly 完整，meeting / summary 简化可用。
素材带小节标题时按标题切段，各节只取本节内容。

format 参数支持多格式输出（docx / pdf / xlsx / md / txt）：
前端「产物格式」选择器会把用户选的格式传进来（默认与上传素材同格式），
模型也可在 tool call 里显式指定 format。
"""

from __future__ import annotations

import base64
import contextlib
import html
import io
import json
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
from ...domain.enums import ArtifactType
from ..spec import ToolContext, tool

TEMPLATES = ("weekly", "meeting", "summary")

DEFAULT_OUTPUT_FORMAT = "docx"

# 支持的产物格式：label 用于提示词/摘要，artifact_type/content_type 决定登记与下载头。
# md 归入 TXT 产物类型（预览按纯文本读取）。
OUTPUT_FORMATS: dict[str, dict[str, str]] = {
    "docx": {
        "label": "DOCX",
        "artifact_type": ArtifactType.DOCX.value,
        "content_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    },
    "pdf": {
        "label": "PDF",
        "artifact_type": ArtifactType.PDF.value,
        "content_type": "application/pdf",
    },
    "xlsx": {
        "label": "XLSX",
        "artifact_type": ArtifactType.XLSX.value,
        "content_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    },
    "txt": {
        "label": "TXT",
        "artifact_type": ArtifactType.TXT.value,
        "content_type": "text/plain; charset=utf-8",
    },
}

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

# ---------- 小节识别 ----------
_HEADING_PREFIX = re.compile(
    r"^\s*(?:"
    r"#{1,4}\s*"
    r"|(?:[一二三四五六七八九十]+|\d{1,2})\s*[、.．)）]\s*"
    r"|[（(]\s*(?:[一二三四五六七八九十]+|\d{1,2})\s*[)）]\s*"
    r"|【\s*"
    r")"
)

_HEADING_KEYS: tuple[tuple[str, str], ...] = (
    ("风险与问题", "risk"),
    ("风险与挑战", "risk"),
    ("风险与应对", "risk"),
    ("关键数据", "data"),
    ("关键指标", "data"),
    ("数据", "data"),
    ("指标", "data"),
    ("本周进展", "progress"),
    ("工作进展", "progress"),
    ("本周工作", "progress"),
    ("完成情况", "progress"),
    ("进展", "progress"),
    ("下周计划", "plan"),
    ("后续计划", "plan"),
    ("下周工作", "plan"),
    ("下一步", "plan"),
    ("待办", "plan"),
    ("计划", "plan"),
    ("议题与讨论", "topics"),
    ("会议议题", "topics"),
    ("讨论", "topics"),
    ("议题", "topics"),
    ("结论与待办", "conclusion"),
    ("讨论与结论", "conclusion"),
    ("结论", "conclusion"),
    ("决议", "conclusion"),
    ("来源引用", "sources"),
    ("来源", "sources"),
    ("摘要", "summary"),
    ("概述", "summary"),
    ("总结", "summary"),
)
_HEADING_KEYS_SORTED = tuple(sorted(_HEADING_KEYS, key=lambda item: -len(item[0])))

_HEADER_LINE = re.compile(
    r"^\s*(?:时间|地点|参会(?:人员)?|与会(?:人员)?|主持人?|记录人?|日期|"
    r"会议主题|会议名称|列席(?:人员)?)\s*[:：]"
)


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


def _split_sections(text: str) -> tuple[dict[str, str], str]:
    sections: dict[str, list[str]] = {}
    preamble: list[str] = []
    current: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        canonical = _canonical_section(_strip_heading_prefix(line))
        if canonical:
            current = canonical
            sections.setdefault(current, [])
            continue
        if current is None:
            preamble.append(line)
        else:
            sections[current].append(line)
    if not sections:
        return {}, text
    return {key: "\n".join(value) for key, value in sections.items()}, "\n".join(preamble)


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


def _paragraph_refs(sources: list[dict[str, Any]], limit: int = 3) -> list[str]:
    """来源引用：同一条引用只出现一次。

    一份材料被重复上传（`x.docx` 与 `x(2).docx`）、或同一段在原稿里写了两遍时，
    以前会把「第 4 段」原样列两遍——用户看到的就是四条引用里两条重复。
    现在按「去标点后的正文」判重，并优先引用第一份素材。
    """
    refs: list[str] = []
    seen: set[str] = set()
    for source in sources:
        filename = source.get("filename", "未知文件")
        paragraphs = [p.strip() for p in re.split(r"\n+", source.get("text", "")) if p.strip()]
        picked = 0
        for index, paragraph in enumerate(paragraphs, start=1):
            if _HEADER_LINE.match(paragraph) or _FIGURE_LINE.match(paragraph):
                continue
            if _canonical_section(_strip_heading_prefix(paragraph)):
                continue
            if len(paragraph) < 6:
                continue
            key = _norm_text(paragraph)
            if key in seen:
                continue
            seen.add(key)
            excerpt = paragraph[:80] + ("…" if len(paragraph) > 80 else "")
            refs.append(f"{filename} · 第 {index} 段：{excerpt}")
            picked += 1
            if len(refs) >= limit:
                return refs
            if picked >= 2:
                break
    return refs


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
    判重按「去标点后相同」：同一份材料重复上传时，摘要与来源引用会整段重复。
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


def _build_sections(
    template: str,
    text: str,
    sources: list[dict[str, Any]],
    llm_text: str,
    facts: dict[str, Any] | None = None,
    figures: list[dict[str, Any]] | None = None,
) -> list[DocSection]:
    parts, preamble = _split_sections(text)
    has_parts = bool(parts)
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

    if llm_text:
        summary = llm_text.strip()[:600]
    elif progress_sents:
        summary = f"本报告基于 {len(sources)} 份素材整理：{_join_sents(progress_sents, 2)[:180]}"
    elif has_parts:
        lead_sents = _sentences(preamble or text)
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
            {"heading": "来源引用", "paragraphs": _paragraph_refs(sources) or ["（未上传素材）"]},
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
        sections.append(
            {"heading": "来源引用", "paragraphs": _paragraph_refs(sources) or ["（未上传素材）"]}
        )
        return sections
    return [
        {"heading": "摘要", "paragraphs": [summary]},
        {"heading": "本周进展", "paragraphs": progress},
        {"heading": "关键数据", "paragraphs": data},
        {"heading": "风险与问题", "paragraphs": risk},
        {"heading": "下周计划", "paragraphs": plan},
        {"heading": "来源引用", "paragraphs": _paragraph_refs(sources) or ["（未上传素材）"]},
    ]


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


def _figures_from_sources(sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按素材顺序收集配图；同一张图（字节相同）只放一次。"""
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
    return figures


# ---------- 渲染 ----------
def _set_cn_font(style: object, font_name: str = "Microsoft YaHei") -> None:
    from docx.oxml.ns import qn

    style.font.name = font_name  # type: ignore[attr-defined]
    style.element.rPr.rFonts.set(qn("w:eastAsia"), font_name)  # type: ignore[attr-defined]


def _add_figure(document: Any, figure: dict[str, Any], width_cm: float = 14.5) -> None:
    """一张图 + 图注：图居中按正文宽度铺开，图注用灰色小字跟在下面。

    版式对齐「正式 Word 文档」的读法：图在上、注在下、正文段落跟在后面，
    不留一段空行把图和说明隔开。
    """
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm, Pt, RGBColor

    data = figure.get("data") or b""
    if not data:
        return
    try:
        document.add_picture(io.BytesIO(data), width=Cm(width_cm))
    except Exception:  # 图坏了不该让文档生成失败
        return
    document.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption = str(figure.get("caption") or "").strip()
    if not caption:
        return
    paragraph = None
    with contextlib.suppress(Exception):
        # Caption 是 Word 的内置样式名：写进去之后 mammoth 能按样式名认出「这是图注」
        paragraph = document.add_paragraph(caption, style="Caption")
    if paragraph is None:
        paragraph = document.add_paragraph(caption)
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if paragraph.runs:
        paragraph.runs[0].font.size = Pt(9)
        paragraph.runs[0].font.color.rgb = RGBColor(0x6B, 0x72, 0x80)


def render_docx(title: str, sections: list[DocSection], path: Path, meta: dict[str, Any]) -> None:
    from docx import Document
    from docx.shared import Pt

    document = Document()
    with contextlib.suppress(Exception):  # 样式差异不应导致生成失败
        _set_cn_font(document.styles["Normal"])
    document.add_heading(title, level=0)
    meta_line = "生成时间：{time} ｜ 模式：{mode} ｜ 来源：{sources}".format(
        time=meta.get("generated_at", now_iso()),
        mode=meta.get("mode", "mock"),
        sources=meta.get("source_names") or "无上传素材",
    )
    paragraph = document.add_paragraph(meta_line)
    paragraph.runs[0].font.size = Pt(9)
    for section in sections:
        document.add_heading(section["heading"], level=1)
        # 空段落列表不能补一个空段：图文对照这类章节只有图，补空段会在图前多一行空白
        for text in section.get("paragraphs") or []:
            style = "List Bullet" if section["heading"] == "来源引用" else None
            document.add_paragraph(text, style=style)
        for figure in section.get("images") or []:
            _add_figure(document, figure)
    document.save(str(path))
    if not path.exists() or path.stat().st_size == 0:
        raise RuntimeError("DOCX 保存失败")


def _figure_note(figure: dict[str, Any]) -> str:
    """纯文本 / 表格 / PDF 里的图：给一行占位，图注保留，别让「图文对照」变成空章节。"""
    caption = str(figure.get("caption") or "").strip()
    return f"（图：{caption}）" if caption else "（图：原素材内嵌图片）"


def render_preview_html(title: str, sections: list[DocSection], meta: dict[str, Any]) -> str:
    parts = [
        '<div class="doc-preview">',
        f"<h1>{html.escape(title)}</h1>",
        '<p class="meta">生成时间：{time} ｜ 模式：{mode} ｜ 来源：{sources}</p>'.format(
            time=html.escape(str(meta.get("generated_at", ""))),
            mode=html.escape(str(meta.get("mode", "mock"))),
            sources=html.escape(str(meta.get("source_names") or "无上传素材")),
        ),
    ]
    for section in sections:
        parts.append(f"<h2>{html.escape(section['heading'])}</h2>")
        if section["heading"] == "来源引用":
            parts.append("<ul>")
            parts.extend(
                f"<li>{html.escape(text)}</li>" for text in section.get("paragraphs") or []
            )
            parts.append("</ul>")
        else:
            parts.extend(
                f"<p>{html.escape(text)}</p>" for text in section.get("paragraphs") or [""]
            )
        for figure in section.get("images") or []:
            data = figure.get("data") or b""
            if not data:
                continue
            encoded = base64.b64encode(data).decode("ascii")
            caption = html.escape(str(figure.get("caption") or ""))
            parts.append(
                f'<figure><img src="data:image/jpeg;base64,{encoded}" alt="{caption}"/>'
                + (f"<figcaption>{caption}</figcaption>" if caption else "")
                + "</figure>"
            )
    parts.append("</div>")
    return "\n".join(parts)


# ---------- 多格式渲染 ----------
def _meta_line(meta: dict[str, Any]) -> str:
    return "生成时间：{time} ｜ 模式：{mode} ｜ 来源：{sources}".format(
        time=meta.get("generated_at", now_iso()),
        mode=meta.get("mode", "mock"),
        sources=meta.get("source_names") or "无上传素材",
    )


def render_markdown(title: str, sections: list[DocSection], meta: dict[str, Any]) -> str:
    lines = [f"# {title}", "", _meta_line(meta), ""]
    for section in sections:
        lines.append(f"## {section['heading']}")
        lines.append("")
        for text in section.get("paragraphs") or [""]:
            lines.append(f"- {text}" if section["heading"] == "来源引用" else text)
        for figure in section.get("images") or []:
            lines.append(_figure_note(figure))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_text(title: str, sections: list[DocSection], meta: dict[str, Any]) -> str:
    lines = [title, _meta_line(meta), ""]
    for section in sections:
        lines.append(f"【{section['heading']}】")
        for text in section.get("paragraphs") or [""]:
            lines.append(f"  - {text}" if section["heading"] == "来源引用" else text)
        for figure in section.get("images") or []:
            lines.append(_figure_note(figure))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_xlsx(title: str, sections: list[DocSection], path: Path, meta: dict[str, Any]) -> None:
    """xlsx 产物：一张「内容」表，章节名单独成行并加粗，方便再加工。"""
    from ...services import xlsx_utils

    rows: list[list[Any]] = [[_meta_line(meta)]]
    for section in sections:
        rows.append([section["heading"]])
        for text in section.get("paragraphs") or [""]:
            rows.append([text])
        for figure in section.get("images") or []:
            rows.append([_figure_note(figure)])
    xlsx_utils.write_table(path, rows, headers=["内容"], sheet="报告", widths={"A": 90})
    if not path.exists() or path.stat().st_size == 0:
        raise RuntimeError("XLSX 保存失败")


def render_pdf(title: str, sections: list[DocSection], path: Path, meta: dict[str, Any]) -> None:
    """pdf 产物：走 pdf_utils 的统一版式（中文字体、页码、转义都在那一层处理）。"""
    from ...services import pdf_utils

    blocks: list[dict[str, Any]] = [{"type": "p", "text": _meta_line(meta)}]
    for section in sections:
        blocks.append({"type": "h1", "text": section["heading"]})
        for text in section.get("paragraphs") or [""]:
            blocks.append({"type": "p", "text": text})
        for figure in section.get("images") or []:
            # PDF 版式不走图片解码，给一行图注占位，图文对照章节至少不是空的
            blocks.append({"type": "bullet", "text": _figure_note(figure)})
    pdf_utils.make_pdf(path, title=title, blocks=blocks, footer_text="Office Agent 生成")
    if not path.exists() or path.stat().st_size == 0:
        raise RuntimeError("PDF 保存失败")


@tool(
    "doc.generate_report",
    "根据会话素材与模板生成报告文件（weekly/meeting/summary），登记产物并返回路径。"
    "format 支持 docx/pdf/xlsx/md/txt，缺省 docx；用户指定过格式时按用户格式输出。"
    "facts 填 doc.analyze_material 返回的结构数据：份数/段数/字数/图片/表格/图注会写进「关键数据」，"
    "缺了就只能按正文猜。"
    "summary 模板可直接用 outline 传入自己写的摘要与要点（读过全文才写得准）："
    'outline={"摘要": "两句话讲清这是什么文档、整体写了什么", '
    '"要点": ["每条一句话，抓落点而不是抄原句", "按小节/图片分组列，3-5 条"]}；'
    "不给则按素材结构自动抽取。源文档里的照片会随「图文对照」章节一起搬进产品文档",
    risk="high",
)
def generate_report(
    ctx: ToolContext,
    title: str = "",
    template: str = "weekly",
    files: list[str] | None = None,
    format: str = "",
    facts: dict[str, Any] | None = None,
    outline: dict[str, Any] | None = None,
) -> dict[str, Any]:
    custom_templates = _load_custom_templates(ctx.settings.templates_path)
    custom = custom_templates.get(template)
    # 入参优先；没给就用本轮脚本体检的结果（mock 主链路就是这么传的）
    facts = facts or (ctx.material_facts or None)
    if template not in TEMPLATES and custom is None:
        template = "weekly"
    today = now_iso()
    sources = ctx.material_sources
    # 标题默认带素材名：产物列表里「素材摘要（2026-10-26）」这种名字一天能撞出好几份
    doc_title = (title or doc_title_for(template, sources)).strip()

    if not ctx.material_text:
        from .file import read_files

        read_files(ctx, files)

    # 只搬 docx 素材里的图：其它格式没有稳定的图片读取路径，宁可不放也不放错
    figures = _figures_from_sources(sources) if template == "summary" else []

    sections: list[DocSection]
    if custom is not None:
        base = _build_sections("weekly", ctx.material_text, sources, ctx.llm_text, facts)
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
        sections.append(DocSection(heading="来源引用", paragraphs=base_map["来源引用"]))
    else:
        sections = _build_sections(
            template, ctx.material_text, sources, ctx.llm_text, facts, figures
        )
        sections = _apply_outline(sections, outline)

    output_format = (format or "").strip().lower()
    if output_format not in OUTPUT_FORMATS:
        output_format = DEFAULT_OUTPUT_FORMAT
    format_spec = OUTPUT_FORMATS[output_format]

    prefix = TYPE_LABEL.get(template, safe_filename(str((custom or {}).get("name") or "自定义")))
    date_part = week_label() if template == "weekly" else today[:10]
    # 顺序：素材名_类型_日期。素材名打头，产物列表里一眼就知道是哪份材料出的稿
    stem = safe_filename(
        "_".join(part for part in (sources_label(sources), prefix, date_part) if part)
    )
    path = ctx.storage.new_artifact_path(f"{stem}.{output_format}")
    meta = {
        "generated_at": today,
        "mode": ctx.mode,
        "source_names": "、".join(source["filename"] for source in sources),
    }

    if output_format == "docx":
        render_docx(doc_title, sections, path, meta)
    elif output_format == "pdf":
        render_pdf(doc_title, sections, path, meta)
    elif output_format == "xlsx":
        render_xlsx(doc_title, sections, path, meta)
    else:
        text_renderers = {
            "md": render_markdown,
            "txt": render_text,
        }
        ctx.storage.write_text(path, text_renderers[output_format](doc_title, sections, meta))

    extra: dict[str, Any] = {
        "template": template,
        "title": doc_title,
        "chars": count_chars(ctx.material_text),
        "sections": [section["heading"] for section in sections],
        "sources": [source["filename"] for source in sources],
        "format": output_format,
        # 有脚本体检数据时，产物里的数字才可信；没有就只是按正文猜的骨架
        "analyzed": bool(facts),
    }
    # 预览策略：docx 落 HTML 预览；xlsx/pdf 落纯文本预览；其余文本格式直接读原文件
    if output_format == "docx":
        preview_path = ctx.storage.preview_path(path)
        ctx.storage.write_text(preview_path, render_preview_html(doc_title, sections, meta))
        extra["preview_path"] = str(preview_path)
    elif output_format in ("xlsx", "pdf"):
        text_preview = path.with_suffix(".preview.txt")
        ctx.storage.write_text(text_preview, render_text(doc_title, sections, meta))
        extra["text_path"] = str(text_preview)

    sha = sha256_file(path)
    size = path.stat().st_size
    artifact = Artifact(
        id=new_id("art"),
        thread_id=ctx.thread_id,
        run_id=ctx.run_id,
        type=format_spec["artifact_type"],
        filename=path.name,
        path=str(path),
        size=size,
        sha256=sha,
        content_type=format_spec["content_type"],
        created_at=today,
        extra=extra,
    )
    ctx.artifacts.add(artifact)
    ctx.register_artifact(artifact)

    return {
        "artifact_id": artifact.id,
        "filename": artifact.filename,
        "path": str(path),
        "size": size,
        "sha256": sha,
        "template": template,
        "format": output_format,
        "sections": [section["heading"] for section in sections],
        "source_count": len(sources),
        "_summary": (
            f"已生成 {format_spec['label']}《{artifact.filename}》，"
            f"{len(sections)} 个章节，{size:,} 字节"
        ),
    }
