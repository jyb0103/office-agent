"""文档工具：doc.generate_report（唯一的"真实产出"工具，低风险）。

默认生成 DOCX：标题 / 摘要 / 本周进展 / 关键数据 / 风险与问题 / 下周计划 / 来源引用，
同时落一份同名 .preview.html；模板 weekly 完整，meeting / summary 简化可用。
素材带小节标题时按标题切段，各节只取本节内容。

format 参数支持多格式输出（docx / pdf / xlsx / md / txt / csv / html）：
前端「产物格式」选择器会把用户选的格式传进来（默认与上传素材同格式），
模型也可在 tool call 里显式指定 format。
"""

from __future__ import annotations

import contextlib
import csv
import html
import io
import json
import re
from pathlib import Path
from typing import Any, TypedDict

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
# md / csv / html 归入 TXT 产物类型（预览按纯文本读取）。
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
    "md": {
        "label": "Markdown",
        "artifact_type": ArtifactType.TXT.value,
        "content_type": "text/markdown; charset=utf-8",
    },
    "csv": {
        "label": "CSV",
        "artifact_type": ArtifactType.TXT.value,
        "content_type": "text/csv; charset=utf-8",
    },
    "html": {
        "label": "HTML",
        "artifact_type": ArtifactType.TXT.value,
        "content_type": "text/html; charset=utf-8",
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


_DEFAULTS: dict[str, list[str]] = {
    "progress": [
        "完成了本周既定任务的梳理与交付，材料要点已归档。",
        "与相关同事同步了进展，遗留事项已列入下周计划。",
    ],
    "data": ["材料未提供量化数据。"],
    "risk": ["材料未明确风险项，建议补充阻塞点与应对措施。"],
    "plan": ["继续推进本周未完成事项。", "补齐数据与风险说明后复核。"],
}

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
        if not line:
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
        if not line or _HEADER_LINE.match(line):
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


def _paragraph_refs(sources: list[dict[str, Any]], limit: int = 4) -> list[str]:
    refs: list[str] = []
    for source in sources:
        filename = source.get("filename", "未知文件")
        paragraphs = [p.strip() for p in re.split(r"\n+", source.get("text", "")) if p.strip()]
        picked = 0
        for index, paragraph in enumerate(paragraphs, start=1):
            if _HEADER_LINE.match(paragraph):
                continue
            if _canonical_section(_strip_heading_prefix(paragraph)):
                continue
            if len(paragraph) < 6:
                continue
            excerpt = paragraph[:80] + ("…" if len(paragraph) > 80 else "")
            refs.append(f"{filename} · 第 {index} 段：{excerpt}")
            picked += 1
            if len(refs) >= limit:
                return refs
            if picked >= 2:
                break
    return refs


def _build_sections(
    template: str, text: str, sources: list[dict[str, Any]], llm_text: str
) -> list[DocSection]:
    parts, preamble = _split_sections(text)
    has_parts = bool(parts)
    all_sents = _sentences(text)

    progress_sec = _section(parts, "progress")
    progress_sents = _sentences(progress_sec) if progress_sec else []
    if has_parts:
        progress = progress_sents[:4] or _DEFAULTS["progress"][:2]
    else:
        progress = (
            _pick(all_sents, ("完成", "推进", "上线", "交付", "修复", "支持", "整理", "本周"), 4)
            or _DEFAULTS["progress"][: 2 if not all_sents else 3]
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
            summary = _DEFAULTS["progress"][0]
    elif all_sents:
        summary = f"本报告基于 {len(sources)} 份素材整理：{_join_sents(progress, 2)[:180]}"
    else:
        summary = "本次任务未上传素材，以下为按周报模板生成的占位内容，请补充材料后重试。"

    data_sec = _section(parts, "data")
    data = _data_points(data_sec) if data_sec else _data_points(text)
    if not data:
        data = _data_points(preamble) if has_parts and preamble else []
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
    return [
        {"heading": "摘要", "paragraphs": [summary]},
        {"heading": "本周进展", "paragraphs": progress},
        {"heading": "关键数据", "paragraphs": data},
        {"heading": "风险与问题", "paragraphs": risk},
        {"heading": "下周计划", "paragraphs": plan},
        {"heading": "来源引用", "paragraphs": _paragraph_refs(sources) or ["（未上传素材）"]},
    ]


# ---------- 渲染 ----------
def _set_cn_font(style: object, font_name: str = "Microsoft YaHei") -> None:
    from docx.oxml.ns import qn

    style.font.name = font_name  # type: ignore[attr-defined]
    style.element.rPr.rFonts.set(qn("w:eastAsia"), font_name)  # type: ignore[attr-defined]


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
        for text in section.get("paragraphs") or [""]:
            style = "List Bullet" if section["heading"] == "来源引用" else None
            document.add_paragraph(text, style=style)
    document.save(str(path))
    if not path.exists() or path.stat().st_size == 0:
        raise RuntimeError("DOCX 保存失败")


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
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_text(title: str, sections: list[DocSection], meta: dict[str, Any]) -> str:
    lines = [title, _meta_line(meta), ""]
    for section in sections:
        lines.append(f"【{section['heading']}】")
        for text in section.get("paragraphs") or [""]:
            lines.append(f"  - {text}" if section["heading"] == "来源引用" else text)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_csv(title: str, sections: list[DocSection], meta: dict[str, Any]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["标题", title])
    writer.writerow(["元信息", _meta_line(meta)])
    writer.writerow([])
    writer.writerow(["章节", "内容"])
    for section in sections:
        for text in section.get("paragraphs") or [""]:
            writer.writerow([section["heading"], text])
    return buffer.getvalue()


def render_html_file(title: str, sections: list[DocSection], meta: dict[str, Any]) -> str:
    body = render_preview_html(title, sections, meta)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN">\n<head>\n<meta charset="utf-8" />\n'
        f"<title>{html.escape(title)}</title>\n"
        "<style>body{font-family:'Microsoft YaHei',sans-serif;max-width:760px;margin:24px auto;"
        "padding:0 16px;color:#1f2937;line-height:1.7}h1{font-size:22px}.meta{color:#6b7280;"
        "font-size:12px}h2{font-size:16px;margin-top:20px}ul{padding-left:20px}</style>\n"
        "</head>\n<body>\n" + body + "\n</body>\n</html>\n"
    )


def render_xlsx(title: str, sections: list[DocSection], path: Path, meta: dict[str, Any]) -> None:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "报告"
    sheet.append([title])
    sheet.append([_meta_line(meta)])
    sheet.append([])
    for section in sections:
        sheet.append([section["heading"]])
        for text in section.get("paragraphs") or [""]:
            sheet.append([text])
    sheet.column_dimensions["A"].width = 90
    workbook.save(str(path))
    if not path.exists() or path.stat().st_size == 0:
        raise RuntimeError("XLSX 保存失败")


def render_pdf(title: str, sections: list[DocSection], path: Path, meta: dict[str, Any]) -> None:
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    # STSong-Light 为 PDF 内置 CID 中文字体，无需外部字体文件
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    title_style = ParagraphStyle("TitleCN", fontName="STSong-Light", fontSize=18, leading=26)
    heading_style = ParagraphStyle("HeadingCN", fontName="STSong-Light", fontSize=13, leading=20)
    body_style = ParagraphStyle("BodyCN", fontName="STSong-Light", fontSize=10.5, leading=17)
    meta_style = ParagraphStyle("MetaCN", fontName="STSong-Light", fontSize=8.5, leading=14)

    story: list[Any] = [Paragraph(html.escape(title), title_style), Spacer(1, 4 * mm)]
    story.append(Paragraph(html.escape(_meta_line(meta)), meta_style))
    story.append(Spacer(1, 6 * mm))
    for section in sections:
        story.append(Paragraph(html.escape(section["heading"]), heading_style))
        story.append(Spacer(1, 2 * mm))
        for text in section.get("paragraphs") or [""]:
            story.append(Paragraph(html.escape(text), body_style))
            story.append(Spacer(1, 1.5 * mm))
    document = SimpleDocTemplate(
        str(path),
        title=title,
        author="Office Agent",
    )
    document.build(story)
    if not path.exists() or path.stat().st_size == 0:
        raise RuntimeError("PDF 保存失败")


@tool(
    "doc.generate_report",
    "根据会话素材与模板生成报告文件（weekly/meeting/summary），登记产物并返回路径。"
    "format 支持 docx/pdf/xlsx/md/txt/csv/html，缺省 docx；用户指定过格式时按用户格式输出",
    risk="high",
)
def generate_report(
    ctx: ToolContext,
    title: str = "",
    template: str = "weekly",
    files: list[str] | None = None,
    format: str = "",
) -> dict[str, Any]:
    custom_templates = _load_custom_templates(ctx.settings.templates_path)
    custom = custom_templates.get(template)
    if template not in TEMPLATES and custom is None:
        template = "weekly"
    today = now_iso()
    default_title = {
        "weekly": f"工作周报（{week_label()}）",
        "meeting": f"会议纪要（{today[:10]}）",
        "summary": f"文件摘要（{today[:10]}）",
    }.get(template, str((custom or {}).get("name") or "自定义模板报告"))
    doc_title = (title or default_title).strip()

    if not ctx.material_text:
        from .file import read_files

        read_files(ctx, files)

    sources = ctx.material_sources
    sections: list[DocSection]
    if custom is not None:
        base = _build_sections("weekly", ctx.material_text, sources, ctx.llm_text)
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
        sections = _build_sections(template, ctx.material_text, sources, ctx.llm_text)

    output_format = (format or "").strip().lower()
    if output_format not in OUTPUT_FORMATS:
        output_format = DEFAULT_OUTPUT_FORMAT
    format_spec = OUTPUT_FORMATS[output_format]

    prefix = {
        "weekly": "周报",
        "meeting": "纪要",
        "summary": "摘要",
    }.get(template, safe_filename(str((custom or {}).get("name") or "自定义")))
    stem = safe_filename(f"{prefix}_{week_label() if template == 'weekly' else today[:10]}")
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
            "csv": render_csv,
            "html": render_html_file,
        }
        ctx.storage.write_text(path, text_renderers[output_format](doc_title, sections, meta))

    extra: dict[str, Any] = {
        "template": template,
        "title": doc_title,
        "chars": count_chars(ctx.material_text),
        "sections": [section["heading"] for section in sections],
        "sources": [source["filename"] for source in sources],
        "format": output_format,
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
