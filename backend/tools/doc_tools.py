"""文档工具：doc.generate_report（唯一的"真实产出"工具，低风险）。

用 python-docx 生成 DOCX，结构固定为：
标题 / 摘要 / 本周进展 / 关键数据 / 风险与问题 / 下周计划 / 来源引用
另外落一份同名 .preview.html，供 /preview 接口直接返回 HTML 片段。

模板 weekly 完整实现；meeting / summary 简化但可用（同一渲染器，不同小节）。
"""

from __future__ import annotations

import html
import re
from pathlib import Path

from ..utils import count_chars, new_id, now_iso, safe_filename, sha256_file, week_label
from .registry import ToolContext, tool

TEMPLATES = ("weekly", "meeting", "summary")

# 没有素材时的默认文案（mock 演示也能得到完整 DOCX）
_DEFAULTS = {
    "progress": [
        "完成了本周既定任务的梳理与交付，材料要点已归档。",
        "与相关同事同步了进展，遗留事项已列入下周计划。",
    ],
    "data": ["材料未提供量化数据。"],
    "risk": ["材料未明确风险项，建议补充阻塞点与应对措施。"],
    "plan": ["继续推进本周未完成事项。", "补齐数据与风险说明后复核。"],
}


# ---------- 文本抽取 ----------
def _sentences(text: str) -> list[str]:
    parts: list[str] = []
    for line in re.split(r"\n+", text):
        line = line.strip().strip("•-*# ")
        if not line:
            continue
        for seg in re.split(r"(?<=[。；;！!？?])|\s{2,}", line):
            seg = seg.strip()
            if len(seg) >= 8:
                parts.append(seg[:160])
    # 去重保序
    seen: set[str] = set()
    out: list[str] = []
    for s in parts:
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out


def _pick(sentences: list[str], keywords: tuple[str, ...], limit: int) -> list[str]:
    hit = [s for s in sentences if any(k in s for k in keywords)]
    return hit[:limit]


# ---------- 小节识别 ----------
# 素材常见小节标题：一、本周进展 / 2. 关键数据 / （三）风险与问题 / ## 下周计划 / 【来源引用】
_HEADING_PREFIX = re.compile(
    r"^\s*(?:"
    r"#{1,4}\s*"  # Markdown 标题
    r"|(?:[一二三四五六七八九十]+|\d{1,2})\s*[、.．)）]\s*"  # 一、 / 1. / 1)
    r"|[（(]\s*(?:[一二三四五六七八九十]+|\d{1,2})\s*[)）]\s*"  # （一） / (1)
    r"|【\s*"  # 【本周进展】
    r")"
)

# 小节别名 -> 标准 key（按别名长度降序匹配，避免「风险与问题」被「风险」抢先）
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
_HEADING_KEYS_SORTED = tuple(sorted(_HEADING_KEYS, key=lambda kv: -len(kv[0])))

# 会议抬头（时间/参会/地点…）：关键数据提取时跳过，减少噪音
_HEADER_LINE = re.compile(
    r"^\s*(?:时间|地点|参会(?:人员)?|与会(?:人员)?|主持人?|记录人?|日期|"
    r"会议主题|会议名称|列席(?:人员)?)\s*[:：]"
)


def _strip_heading_prefix(line: str) -> str:
    """去掉「一、」「1.」「（三）」「## 」「【」等标题前缀（最多剥两层）。"""
    candidate = line
    for _ in range(2):
        if _HEADING_PREFIX.match(candidate):
            candidate = _HEADING_PREFIX.sub("", candidate, count=1).strip()
        else:
            break
    return candidate


def _canonical_section(title: str) -> str | None:
    """标题归一化后与已知小节名做精确匹配（容忍「（初稿）」等括号后缀）。"""
    clean = re.sub(r"^[\s\-—–·#【\[]+", "", title.strip())
    clean = re.sub(r"[（(][^）)]*[）)]\s*$", "", clean).strip()  # 去掉「（初稿）」后缀
    clean = re.sub(r"^[\s\-—–·#【\[]+", "", clean)
    clean = re.sub(r"[\s：:、.．)）】\]]+$", "", clean)
    if not clean or len(clean) > 16:
        return None
    for key, canonical in _HEADING_KEYS_SORTED:
        if clean == key:
            return canonical
    return None


def _split_sections(text: str) -> tuple[dict[str, str], str]:
    """按素材中的小节标题切段，返回 ({标准key: 本节内容}, 第一个标题之前的前导文本)。

    识别「一、本周进展 / 2. 关键数据 / （三）风险与问题 / ## 下周计划 / 【来源引用】」等变体；
    没有识别到任何标题时返回 ({}, 原文)，调用方沿用旧的全局兜底逻辑。
    """
    sections: dict[str, list[str]] = {}
    preamble: list[str] = []
    current: str | None = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        # 允许「## 一、本周进展」这类叠加前缀（最多剥两层）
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
    return {k: "\n".join(v) for k, v in sections.items()}, "\n".join(preamble)


def _pick(sentences: list[str], keywords: tuple[str, ...], limit: int) -> list[str]:
    hit = [s for s in sentences if any(k in s for k in keywords)]
    return hit[:limit]


def _data_points(text: str, limit: int = 6) -> list[str]:
    """只取含数字的句子，并跳过会议抬头（时间/参会/地点……）。"""
    points: list[str] = []
    for line in re.split(r"\n+", text):
        line = line.strip().strip("•-* ")
        if not line or _HEADER_LINE.match(line):
            continue
        for seg in re.split(r"(?<=[。；;])", line):
            seg = seg.strip()
            if not seg or not re.search(r"\d", seg) or len(seg) < 4:
                continue
            if seg in points:
                continue
            points.append(seg[:120])
            if len(points) >= limit:
                return points
    return points


def _section(parts: dict[str, str], key: str) -> str | None:
    content = (parts.get(key) or "").strip()
    return content or None


def _join_sents(sentences: list[str], limit: int = 2) -> str:
    """把句子拼成摘要片段：去掉句末标点后再用「；」连接，避免出现「。；」。"""
    cleaned = [re.sub(r"[。；;，,、\s]+$", "", s) for s in sentences[:limit]]
    return "；".join(s for s in cleaned if s)


def _paragraph_refs(sources: list[dict], limit: int = 4) -> list[str]:
    """来源引用：文件名 + 段落序号 + 摘录（满足 FR2-05）。

    跳过会议抬头（时间/参会…）与小节标题行，避免引用里全是"时间：…"。
    """
    refs: list[str] = []
    for src in sources:
        filename = src.get("filename", "未知文件")
        paragraphs = [p.strip() for p in re.split(r"\n+", src.get("text", "")) if p.strip()]
        picked = 0
        for idx, para in enumerate(paragraphs, start=1):
            if _HEADER_LINE.match(para):
                continue
            if _canonical_section(_strip_heading_prefix(para)):
                continue
            if len(para) < 6:
                continue
            excerpt = para[:80] + ("…" if len(para) > 80 else "")
            refs.append(f"{filename} · 第 {idx} 段：{excerpt}")
            picked += 1
            if len(refs) >= limit:
                return refs
            if picked >= 2:
                break
    return refs


def _build_sections(template: str, text: str, sources: list[dict], llm_text: str) -> list[dict]:
    """把素材整理成结构化小节。

    若素材自带小节标题（一、本周进展 / 二、关键数据 / …），按标题切段、各节只取本节内容；
    否则沿用全局关键词兜底。确定性规则优先，真实模型只替换摘要措辞。
    """
    parts, preamble = _split_sections(text)
    has_parts = bool(parts)
    all_sents = _sentences(text)

    # --- 本周进展 ---
    progress_sec = _section(parts, "progress")
    progress_sents = _sentences(progress_sec) if progress_sec else []
    if has_parts:
        # 有标题时严格分节：缺失的节用默认文案，不从其他节"借"句子
        progress = progress_sents[:4] or _DEFAULTS["progress"][:2]
    else:
        progress = _pick(
            all_sents, ("完成", "推进", "上线", "交付", "修复", "支持", "整理", "本周"), 4
        ) or _DEFAULTS["progress"][: 2 if not all_sents else 3]

    # --- 摘要：优先模型正文，其次「本周进展」前两条 ---
    if llm_text:
        summary = llm_text.strip()[:600]
    elif progress_sents:
        summary = "本报告基于 {} 份素材整理：{}".format(
            len(sources), _join_sents(progress_sents, 2)[:180]
        )
    elif has_parts:
        # 有标题但没识别出「本周进展」节：用小节前导文本首句兜底，不跨节借句
        lead_sents = _sentences(preamble or text)
        if lead_sents:
            summary = "本报告基于 {} 份素材整理：{}".format(
                len(sources), _join_sents(lead_sents, 2)[:180]
            )
        else:
            summary = _DEFAULTS["progress"][0]
    elif all_sents:
        summary = "本报告基于 {} 份素材整理：{}".format(
            len(sources), _join_sents(progress, 2)[:180]
        )
    else:
        summary = "本次任务未上传素材，以下为按周报模板生成的占位内容，请补充材料后重试。"

    # --- 关键数据：优先「关键数据」节，否则全篇提取（过滤会议抬头） ---
    data_sec = _section(parts, "data")
    data = _data_points(data_sec) if data_sec else _data_points(text)
    if not data:
        data = _data_points(preamble) if has_parts and preamble else []
    if not data:
        data = _DEFAULTS["data"]

    # --- 风险与问题 ---
    risk_sec = _section(parts, "risk")
    if has_parts:
        risk = _sentences(risk_sec)[:4] if risk_sec else _DEFAULTS["risk"]
    else:
        risk = _pick(
            all_sents, ("风险", "问题", "阻塞", "延期", "不足", "待定", "困难", "依赖"), 4
        ) or _DEFAULTS["risk"]

    # --- 下周计划 ---
    plan_sec = _section(parts, "plan")
    if has_parts:
        plan = _sentences(plan_sec)[:3] if plan_sec else _DEFAULTS["plan"]
    else:
        plan = _pick(
            all_sents, ("下周", "计划", "后续", "待办", "下一步", "将", "准备"), 3
        ) or _DEFAULTS["plan"]

    if template == "meeting":
        topics_sec = _section(parts, "topics")
        if has_parts:
            topics = (
                _sentences(topics_sec)[:4]
                if topics_sec
                else (progress_sents[:4] or _DEFAULTS["progress"][:2])
            )
        else:
            topics = progress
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
        return [
            {"heading": "摘要", "paragraphs": [summary]},
            {"heading": "要点", "paragraphs": progress},
            {"heading": "来源引用", "paragraphs": _paragraph_refs(sources) or ["（未上传素材）"]},
        ]

    # weekly（完整模板）
    return [
        {"heading": "摘要", "paragraphs": [summary]},
        {"heading": "本周进展", "paragraphs": progress},
        {"heading": "关键数据", "paragraphs": data},
        {"heading": "风险与问题", "paragraphs": risk},
        {"heading": "下周计划", "paragraphs": plan},
        {"heading": "来源引用", "paragraphs": _paragraph_refs(sources) or ["（未上传素材）"]},
    ]


# ---------- 渲染 ----------
def _set_cn_font(style, font_name: str = "Microsoft YaHei") -> None:
    from docx.oxml.ns import qn

    style.font.name = font_name
    style.element.rPr.rFonts.set(qn("w:eastAsia"), font_name)


def render_docx(title: str, sections: list[dict], path: Path, meta: dict) -> None:
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    try:
        _set_cn_font(doc.styles["Normal"])
    except Exception:  # noqa: BLE001 - 样式差异不应导致生成失败
        pass

    doc.add_heading(title, level=0)

    meta_line = "生成时间：{time} ｜ 模式：{mode} ｜ 来源：{sources}".format(
        time=meta.get("generated_at", now_iso()),
        mode=meta.get("mode", "mock"),
        sources=meta.get("source_names") or "无上传素材",
    )
    p = doc.add_paragraph(meta_line)
    p.runs[0].font.size = Pt(9)

    for section in sections:
        doc.add_heading(section["heading"], level=1)
        paragraphs = section.get("paragraphs") or [""]
        for para in paragraphs:
            if section["heading"] == "来源引用":
                doc.add_paragraph(para, style="List Bullet")
            else:
                doc.add_paragraph(para)
    doc.save(str(path))
    if not path.exists() or path.stat().st_size == 0:
        raise RuntimeError("DOCX 保存失败")


def render_preview_html(title: str, sections: list[dict], meta: dict) -> str:
    parts = [
        "<div class=\"doc-preview\">",
        f"<h1>{html.escape(title)}</h1>",
        (
            "<p class=\"meta\">生成时间：{t} ｜ 模式：{m} ｜ 来源：{s}</p>"
        ).format(
            t=html.escape(str(meta.get("generated_at", ""))),
            m=html.escape(str(meta.get("mode", "mock"))),
            s=html.escape(str(meta.get("source_names") or "无上传素材")),
        ),
    ]
    for section in sections:
        parts.append(f"<h2>{html.escape(section['heading'])}</h2>")
        if section["heading"] == "来源引用":
            parts.append("<ul>")
            for para in section.get("paragraphs") or []:
                parts.append(f"<li>{html.escape(para)}</li>")
            parts.append("</ul>")
        else:
            for para in section.get("paragraphs") or [""]:
                parts.append(f"<p>{html.escape(para)}</p>")
    parts.append("</div>")
    return "\n".join(parts)


# ---------- 工具入口 ----------
@tool(
    "doc.generate_report",
    "根据会话素材与模板生成 DOCX 报告（weekly/meeting/summary），登记产物并返回路径",
    risk="low",
)
def generate_report(
    ctx: ToolContext,
    title: str = "",
    template: str = "weekly",
    files: list[str] | None = None,
) -> dict:
    template = template if template in TEMPLATES else "weekly"
    today = now_iso()
    default_title = {
        "weekly": f"工作周报（{week_label()}）",
        "meeting": f"会议纪要（{today[:10]}）",
        "summary": f"文件摘要（{today[:10]}）",
    }[template]
    doc_title = (title or default_title).strip()

    # 素材：优先用 file.read 已读取的正文，否则自行读取
    if not ctx.material_text:
        from .file_tools import read_files

        read_files(ctx, files)

    sources = ctx.material_sources
    sections = _build_sections(template, ctx.material_text, sources, ctx.llm_text)

    prefix = {"weekly": "周报", "meeting": "纪要", "summary": "摘要"}[template]
    stem = safe_filename(f"{prefix}_{week_label() if template == 'weekly' else today[:10]}")
    filename = f"{stem}.docx"
    out_dir = ctx.settings.artifacts_path
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / filename
    # 防同名覆盖：追加短 ID
    if path.exists():
        path = out_dir / f"{stem}_{new_id('d')[-4:]}.docx"
        filename = path.name

    meta = {
        "generated_at": today,
        "mode": ctx.mode,
        "source_names": "、".join(s["filename"] for s in sources),
    }
    render_docx(doc_title, sections, path, meta)

    preview_path = path.with_suffix(".preview.html")
    preview_path.write_text(
        render_preview_html(doc_title, sections, meta), encoding="utf-8"
    )

    sha = sha256_file(path)
    size = path.stat().st_size
    artifact = ctx.repo.create_artifact(
        thread_id=ctx.thread_id,
        run_id=ctx.run_id,
        type="docx",
        filename=filename,
        path=str(path),
        size=size,
        sha256=sha,
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        extra={
            "template": template,
            "title": doc_title,
            "chars": count_chars(ctx.material_text),
            "sections": [s["heading"] for s in sections],
            "preview_path": str(preview_path),
            "sources": [s["filename"] for s in sources],
        },
    )
    ctx.artifact_ids.append(artifact.id)

    return {
        "artifact_id": artifact.id,
        "filename": filename,
        "path": str(path),
        "size": size,
        "sha256": sha,
        "template": template,
        "sections": [s["heading"] for s in sections],
        "source_count": len(sources),
        "_summary": f"已生成 DOCX《{filename}》，{len(sections)} 个章节，{size:,} 字节",
    }
