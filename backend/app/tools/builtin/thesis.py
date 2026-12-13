"""论文格式工具：doc.format_thesis。

为什么单独一个工具、而不是继续塞进 `doc.generate_report`：论文的「正文」只是
整份文件的一部分，封面、摘要、目录、参考文献、分节页码各有自己的版式；把它
伪装成「报告 + 论文编号」会在第一页就露馅。

它仍然是**高风险写工具**，`effect=EFFECT_OUTPUT`：只往产物目录写新文件，不覆盖
用户已有文件。门控与其它写工具走同一条 `policy.decide_write`。
"""

from __future__ import annotations

from typing import Any

from ...core.security import safe_filename
from ...core.utils import count_chars, new_id, now_iso, sha256_file
from ...domain.entities import Artifact
from ...domain.enums import ArtifactType
from ...domain.formats import OUTPUT_FORMATS
from ..spec import EFFECT_OUTPUT, ToolContext, tool


@tool(
    "doc.format_thesis",
    "按学位论文版式生成 DOCX：封面、中英文摘要、关键词、目录域、正文、参考文献、分节页码。"
    "版式与引用规则优先采用知网学位论文风格画像（GB/T 7713.1、GB/T 7714），学校模板优先于画像。"
    "正文用 body 传 Markdown（`## 一级标题` / `### 二级标题` / 表格 / 列表），标题层级会自动编号为 1 / 1.1 / 1.1.1。"
    "references 每行一条，或传 {authors,title,source,year,volume,issue,pages,publisher,place,doi,url,kind} 数组；"
    "材料不足时传 reference_note 说明待补，不要编造文献；"
    "citation_style 支持 GB/T 7714-2025 / GB/T 7714-2015 / APA 7 / MLA 9 / IEEE，缺省 2015，学校未指定时可用 2025。"
    "封面字段（author/student_id/college/major/advisor/date）没给就留空，不要编造。"
    "摘要与关键词没给就跳过对应页；目录是 Word 域，打开后右键更新即可。"
    "只产出 docx，不覆盖已有文件；生成后会按知网画像返回摘要字数、关键词数量、标题层级和参考文献检查结果。",
    risk="high",
    effect=lambda _args: EFFECT_OUTPUT,
)
def format_thesis(
    ctx: ToolContext,
    title: str,
    body: str,
    author: str = "",
    student_id: str = "",
    college: str = "",
    major: str = "",
    advisor: str = "",
    date: str = "",
    abstract: str = "",
    keywords: str = "",
    english_title: str = "",
    english_abstract: str = "",
    english_keywords: str = "",
    references: list[str] | str | None = None,
    reference_note: str = "",
    citation_style: str = "",
    include_toc: bool = True,
    page_number: bool = True,
) -> dict[str, Any]:
    if not (body or "").strip():
        return {
            "ok": False,
            "error": "body 不能为空：论文正文要用 Markdown 传入，封面与摘要由参数单独给。",
            "_summary": "论文正文为空，未生成文件",
        }
    # 延迟导入：services/__init__ 会反向依赖 agents，工具模块在注册阶段不能
    # 顶层 import services，否则 engine_protocol → registry → builtin → services
    # → run_service → engine_protocol 形成循环。
    from ...services.citation_formats import resolve_citation_style
    from ...services.cnki_thesis import style_brief, validate_thesis
    from ...services.thesis_render import ThesisMeta, render_thesis

    meta = ThesisMeta(
        title=(title or "").strip() or "学位论文",
        author=(author or "").strip(),
        student_id=(student_id or "").strip(),
        college=(college or "").strip(),
        major=(major or "").strip(),
        advisor=(advisor or "").strip(),
        date=(date or "").strip(),
        abstract=(abstract or "").strip(),
        keywords=(keywords or "").strip(),
        english_title=(english_title or "").strip(),
        english_abstract=(english_abstract or "").strip(),
        english_keywords=(english_keywords or "").strip(),
        citation_style=resolve_citation_style(citation_style),
        include_toc=bool(include_toc),
        page_number=bool(page_number),
        references=references or [],
        reference_note=(reference_note or "").strip(),
    )
    validation = validate_thesis(
        title=meta.title,
        abstract=meta.abstract,
        keywords=meta.keywords,
        body=body,
        references=meta.references,
        reference_note=meta.reference_note,
        citation_style=meta.citation_style,
    )
    stem = safe_filename(meta.title)[:80] or "学位论文"
    path = ctx.storage.new_artifact_path(f"{stem}.docx")
    result = render_thesis(path, meta=meta, body=body, style=ctx.doc_style)
    if not path.exists() or path.stat().st_size == 0:
        return {"ok": False, "error": "论文 DOCX 保存失败", "_summary": "论文生成失败"}

    preview_path = ctx.storage.preview_path(path)
    ctx.storage.write_text(preview_path, result["preview_html"])
    today = now_iso()
    sha = sha256_file(path)
    size = path.stat().st_size
    extra = {
        "template": "thesis",
        "title": meta.title,
        "author": meta.author,
        "chars": count_chars(body),
        "sections": result["sections"],
        "references": result["references"],
        "citation_style": meta.citation_style,
        "cnki_profile_version": validation.get("profile_version", ""),
        "cnki_warnings": validation.get("warnings", 0),
        "format": "docx",
        "preview_path": str(preview_path),
    }
    artifact = Artifact(
        id=new_id("art"),
        thread_id=ctx.thread_id,
        run_id=ctx.run_id,
        type=ArtifactType.DOCX,
        filename=path.name,
        path=str(path),
        size=size,
        sha256=sha,
        content_type=OUTPUT_FORMATS["docx"]["content_type"],
        created_at=today,
        extra=extra,
    )
    ctx.artifacts.add(artifact)
    ctx.register_artifact(artifact)
    review_note = (
        f"；知网画像 {validation.get('profile_version', '')} 提示 {validation.get('warnings', 0)} 项待核对"
        if validation.get("issues")
        else "；知网画像检查通过"
    )
    return {
        "artifact_id": artifact.id,
        "filename": artifact.filename,
        "path": str(path),
        "size": size,
        "sha256": sha,
        "format": "docx",
        "template": "thesis",
        "sections": result["sections"],
        "references": result["references"],
        "citation_style": meta.citation_style,
        "cnki_profile": style_brief(),
        "validation": validation,
        "_summary": (
            f"已生成论文 DOCX《{artifact.filename}》，{result['sections']} 个正文小节，"
            f"{result['references']} 条参考文献，{size:,} 字节{review_note}"
        ),
    }


@tool(
    "doc.cnki_style_profile",
    "读取当前知网学位论文风格画像：结构顺序、版式、摘要与关键词口径、GB/T 7714 引用规则、"
    "学术表达与术语。写论文、改论文、翻译论文前先读一次；画像可通过授权样本更新，"
    "学校模板始终优先。",
    risk="low",
)
def cnki_style_profile(ctx: ToolContext) -> dict[str, Any]:
    del ctx
    from ...services.cnki_thesis import profile_summary

    profile = profile_summary()
    return {
        "ok": profile.get("ok", True),
        "profile": profile,
        "_summary": (
            f"知网论文风格画像 {profile.get('version', '')}，"
            f"{profile.get('source_count', 0)} 个公开来源，"
            f"已聚合 {profile.get('corpus_stats', {}).get('documents', 0)} 份授权样本"
        ),
    }


__all__ = ["cnki_style_profile", "format_thesis"]
