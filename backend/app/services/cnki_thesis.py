"""知网学位论文风格画像：一条可更新的规则数据链。

为什么单独一层：
- 论文格式不是写死在提示词里的几张字号表。知网收录论文、国家标准和学校模板
  会更新，规则必须以数据形式保存，才能「持续更新」而不是每次改代码。
- 这一层只做**规则与校验**，不保存知网全文，也不抓取付费内容。导入样本时只
  聚合结构统计（章节数、关键词数、文献类型分布等），原文留在用户自己的目录。

数据落点：
- 可写画像：`DATA_ROOT/data/cnki_thesis/profile.json`
- 首次运行的种子：`RESOURCE_ROOT/backend/data/cnki_thesis/profile.json`
读取时优先可写画像；没有就回退种子，更新脚本负责把种子复制到可写位置。
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from ..core.config import DATA_ROOT
from ..core.paths import RESOURCE_ROOT

PROFILE_RELATIVE = Path("data") / "cnki_thesis" / "profile.json"
SEED_PROFILE_PATH = RESOURCE_ROOT / "backend" / "data" / "cnki_thesis" / "profile.json"


def profile_path() -> Path:
    """当前运行期可写的画像路径（源码态在仓库根/data，打包态在用户数据目录）。"""
    return DATA_ROOT / PROFILE_RELATIVE


def load_profile(path: Path | None = None) -> dict[str, Any]:
    """读画像；可写文件不存在时回退到随程序发布的种子，不让页面 500。"""
    candidates = [path or profile_path(), SEED_PROFILE_PATH]
    for candidate in candidates:
        try:
            if candidate.is_file():
                data = json.loads(candidate.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    data["_path"] = str(candidate)
                    return data
        except (OSError, ValueError):
            continue
    return {
        "schema_version": 1,
        "profile_id": "cnki-thesis-zh",
        "title": "知网学位论文风格画像",
        "version": "unavailable",
        "updated_at": "",
        "sources": [],
        "rules": {},
        "corpus_stats": {},
        "_path": "",
        "_error": "画像文件缺失或无法解析",
    }


def save_profile(data: Mapping[str, Any], path: Path | None = None) -> Path:
    """原子写入可写画像；调用方负责先更新 version / updated_at。"""
    target = path or profile_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {key: value for key, value in data.items() if not key.startswith("_")}
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(target)
    return target


def _rule(data: Mapping[str, Any], *keys: str, default: Any = None) -> Any:
    current: Any = data.get("rules") or {}
    for key in keys:
        if not isinstance(current, Mapping):
            return default
        current = current.get(key)
    return default if current is None else current


def profile_summary(data: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """给工具 / API 的精简画像：不把整份规则重复吐给模型。"""
    profile = dict(data or load_profile())
    rules = profile.get("rules") or {}
    sources = profile.get("sources") or []
    return {
        "ok": not profile.get("_error"),
        "profile_id": profile.get("profile_id", ""),
        "title": profile.get("title", ""),
        "version": profile.get("version", ""),
        "updated_at": profile.get("updated_at", ""),
        "path": profile.get("_path", ""),
        "source_policy": profile.get("source_policy", ""),
        "source_count": len(sources),
        "sources": [
            {
                "id": item.get("id", ""),
                "title": item.get("title", ""),
                "publisher": item.get("publisher", ""),
                "kind": item.get("kind", ""),
                "authority": item.get("authority", ""),
                "url": item.get("url", ""),
            }
            for item in sources
            if isinstance(item, Mapping)
        ],
        "corpus_stats": dict(profile.get("corpus_stats") or {}),
        "rules": {
            "structure": rules.get("structure", {}),
            "layout": rules.get("layout", {}),
            "abstract": rules.get("abstract", {}),
            "keywords": rules.get("keywords", {}),
            "citations": rules.get("citations", {}),
            "academic_style": rules.get("academic_style", {}),
            "terminology": rules.get("terminology", {}),
        },
        "updates": list(profile.get("updates") or [])[-5:],
        "error": profile.get("_error", ""),
    }


def _clip_sentence(value: Any) -> str:
    """拼接多段规则时去掉尾部的句号/分号，避免出现「。；」。"""
    return str(value or "").strip().rstrip("。；")


def style_brief(data: Mapping[str, Any] | None = None) -> str:
    """压缩成一小段可注入提示词/工具结果的执行口径。"""
    profile = dict(data or load_profile())
    rules = profile.get("rules") or {}
    abstract = rules.get("abstract") or {}
    keywords = rules.get("keywords") or {}
    citations = rules.get("citations") or {}
    style = rules.get("academic_style") or {}
    layout = rules.get("layout") or {}
    structure = rules.get("structure") or {}
    preferred = "；".join((style.get("preferred_phrases") or [])[:5])
    avoid = "；".join((style.get("avoid_phrases") or [])[:5])
    return "\n".join(
        [
            f"【知网论文风格画像 {profile.get('version', '')}】",
            "结构顺序：" + " → ".join((structure.get("order") or [])[:12]),
            "版式：" + _clip_sentence(layout.get("body", "")) + "；" + _clip_sentence(layout.get("heading_numbering", "")),
            "摘要：" + f"{abstract.get('zh_chars_min', 300)}～{abstract.get('zh_chars_max', 1000)} 字，"
            "必须写清研究目的、方法、结果、结论。",
            "关键词：" + f"{keywords.get('min', 3)}～{keywords.get('max', 8)} 个，用「"
            + str(keywords.get("separator", "；"))
            + "」分隔。",
            "引用：" + _clip_sentence(citations.get("default_style", "GB/T 7714-2025"))
            + "；"
            + _clip_sentence(citations.get("consistency", "")),
            "表达：" + "；".join(_clip_sentence(item) for item in (style.get("principles") or [])[:4]),
            "推荐句式：" + preferred if preferred else "",
            "避免：" + avoid if avoid else "",
            "规则来源：" + "、".join(
                str(item.get("title", "")) for item in (profile.get("sources") or [])[:3]
            ),
            "注意：学校模板优先于本画像；没有的字段留空，不编造文献、数据或作者。",
        ]
    ).strip()


_SPLIT_KEYWORDS = re.compile(r"[;；,，、]")


def _count_keywords(value: str) -> tuple[list[str], int]:
    parts = [part.strip() for part in _SPLIT_KEYWORDS.split(str(value or "")) if part.strip()]
    return parts, len(parts)


def _heading_lines(body: str) -> list[tuple[int, str]]:
    headings: list[tuple[int, str]] = []
    for line in str(body or "").splitlines():
        match = re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
        if match:
            headings.append((len(match.group(1)), match.group(2).strip()))
    return headings


def _reference_entries(references: Any) -> list[str]:
    if not references:
        return []
    if isinstance(references, str):
        return [line.strip() for line in references.splitlines() if line.strip()]
    if isinstance(references, Mapping):
        return [str(references)]
    if isinstance(references, Iterable):
        return [str(item).strip() for item in references if str(item).strip()]
    return []


def _issue(level: str, code: str, message: str, hint: str = "", field: str = "") -> dict[str, str]:
    return {"level": level, "code": code, "message": message, "hint": hint, "field": field}


def validate_thesis(
    *,
    title: str = "",
    abstract: str = "",
    keywords: str = "",
    body: str = "",
    references: Any = None,
    reference_note: str = "",
    citation_style: str = "",
) -> dict[str, Any]:
    """按画像做结构检查；返回可读的 issues，不阻断生成。

    论文材料经常不完整，这里不把「缺内容」当失败：它只告诉调用方哪里要补，
    真正的交付判断交给用户。这样不会因为摘要没写就拒绝生成一份可继续编辑的稿子。
    """
    profile = load_profile()
    rules = profile.get("rules") or {}
    abstract_rule = rules.get("abstract") or {}
    keyword_rule = rules.get("keywords") or {}
    citation_rule = rules.get("citations") or {}
    issues: list[dict[str, str]] = []

    title_text = str(title or "").strip()
    if not title_text:
        issues.append(_issue("warn", "title_missing", "没有题名，封面会写成“学位论文”。", "补一个能概括研究对象的题名。", "title"))
    elif len(title_text) > 40:
        issues.append(_issue("warn", "title_long", f"题名 {len(title_text)} 字，偏长。", "常见学位论文题名控制在 25～30 字，必要时用副题名。", "title"))

    abstract_text = re.sub(r"\s+", "", str(abstract or ""))
    abstract_min = int(abstract_rule.get("zh_chars_min", 300) or 300)
    abstract_max = int(abstract_rule.get("zh_chars_max", 1000) or 1000)
    if not abstract_text:
        issues.append(_issue("warn", "abstract_missing", "没有中文摘要。", "按“目的—方法—结果—结论”补写，至少 300 字。", "abstract"))
    elif len(abstract_text) < abstract_min:
        issues.append(
            _issue(
                "warn",
                "abstract_short",
                f"中文摘要 {len(abstract_text)} 字，低于常见下限 {abstract_min} 字。",
                "补研究目的、方法、主要结果和结论；不要用空话凑字数。",
                "abstract",
            )
        )
    elif len(abstract_text) > abstract_max:
        issues.append(
            _issue(
                "info",
                "abstract_long",
                f"中文摘要 {len(abstract_text)} 字，超过画像常见上限 {abstract_max} 字。",
                "博士论文或学校特殊要求可放宽；否则压缩背景，保留结果与结论。",
                "abstract",
            )
        )

    keyword_list, keyword_count = _count_keywords(keywords)
    keyword_min = int(keyword_rule.get("min", 3) or 3)
    keyword_max = int(keyword_rule.get("max", 8) or 8)
    if not keyword_list:
        issues.append(_issue("warn", "keywords_missing", "没有关键词。", "补 3～8 个能检索到这篇论文的规范词。", "keywords"))
    elif keyword_count < keyword_min or keyword_count > keyword_max:
        issues.append(
            _issue(
                "warn",
                "keywords_count",
                f"关键词 {keyword_count} 个，画像建议 {keyword_min}～{keyword_max} 个。",
                "删掉过泛词，补研究对象、方法或主要观点。",
                "keywords",
            )
        )

    headings = _heading_lines(body)
    levels = [level for level, _ in headings]
    if headings:
        if max(levels) > 4:
            issues.append(_issue("warn", "heading_depth", f"标题最深 {max(levels)} 级，超过常见的 4 级。", "把第 5 级以下内容改成段落或列表。", "body"))
        previous = 0
        for level, text in headings:
            if previous and level > previous + 1:
                issues.append(
                    _issue(
                        "warn",
                        "heading_skip",
                        f"标题层级跳级：从 {previous} 级直接到 {level} 级（{text[:20]}）。",
                        "补中间一级，或把该标题降为段落。",
                        "body",
                    )
                )
                break
            previous = level
        numbered = [text for _, text in headings if re.match(r"^\d+(?:\.\d+){0,3}\s+", text)]
        if not numbered:
            issues.append(
                _issue(
                    "info",
                    "heading_unnumbered",
                    "正文标题没有检测到 1 / 1.1 / 1.1.1 编号。",
                    "学位论文通常需要阿拉伯数字分级编号；如果学校用“一、（一）”体系则忽略。",
                    "body",
                )
            )
    else:
        issues.append(_issue("warn", "body_no_heading", "正文没有 Markdown 标题。", "至少给出一级、二级标题，方便生成目录。", "body"))

    entries = _reference_entries(references)
    note = str(reference_note or "").strip()
    if not entries and not note:
        issues.append(_issue("warn", "references_missing", "没有参考文献，也没有待补说明。", "补真实文献，或写清“待补充”原因，不要编造条目。", "references"))
    elif entries:
        typed = [entry for entry in entries if re.search(r"\[[A-Z]{1,2}(?:/[A-Z]{2})?\]", entry)]
        if not typed:
            issues.append(
                _issue(
                    "warn",
                    "references_no_type",
                    "参考文献没有文献类型标识（如 [J]、[M]、[D]）。",
                    "按 GB/T 7714 补 [J]/[M]/[D]/[C]/[S]/[EB/OL] 等标识。",
                    "references",
                )
            )
        thesis_entries = [entry for entry in entries if "[D" in entry]
        if not thesis_entries:
            issues.append(_issue("info", "references_no_thesis", "参考文献里没有学位论文 [D]。", "如果确实引用了学位论文，按“所在地：授予单位，年份：页码”补全。", "references"))

    style = str(citation_style or "").strip()
    if style and "2025" not in style and "2015" in style:
        issues.append(
            _issue(
                "info",
                "citation_2015",
                "当前用 GB/T 7714-2015；知网公开标准已更新到 2025 版。",
                "学校未指定时可用 2025 版；学校模板仍要求 2015 时保持不变。",
                "citation_style",
            )
        )

    errors = sum(1 for item in issues if item["level"] == "error")
    warnings = sum(1 for item in issues if item["level"] == "warn")
    return {
        "ok": errors == 0,
        "status": "ok" if not issues else ("review" if errors == 0 else "error"),
        "profile_version": profile.get("version", ""),
        "profile_path": profile.get("_path", ""),
        "checks": {
            "title_chars": len(title_text),
            "abstract_chars": len(abstract_text),
            "keywords": keyword_list,
            "keyword_count": keyword_count,
            "headings": len(headings),
            "max_heading_level": max(levels) if levels else 0,
            "references": len(entries),
            "citation_style": style or citation_rule.get("default_style", ""),
        },
        "errors": errors,
        "warnings": warnings,
        "issues": issues,
    }


def translation_guidance(data: Mapping[str, Any] | None = None) -> str:
    """论文翻译的短口径：只讲学术表达、术语和引用，不重复整份版式。"""
    profile = dict(data or load_profile())
    rules = profile.get("rules") or {}
    style = rules.get("academic_style") or {}
    citations = rules.get("citations") or {}
    terms = definition_terms()
    lines = [
        "# 知网论文翻译口径",
        f"- 画像版本：{profile.get('version', '')}；学校模板优先于画像。",
        "- 摘要按“目的—方法—结果—结论”译，英文用一般现在时陈述结论、一般过去时陈述已完成的方法与实验。",
        "- 方法名、模型名、指标名按领域惯例翻译；首次出现给英文全称和缩写，后文统一用缩写。",
        "- 中文“本文”按语境译为 this paper / this study，不逐字译成 this article。",
        "- 中文长句拆成英文短句；不增加原文没有的因果、评价或程度词。",
        f"- 引用体系保持全文一致：{citations.get('default_style', 'GB/T 7714-2025')}；正文引用编号与文后条目一一对应。",
    ]
    preferred = "；".join((style.get("preferred_phrases") or [])[:4])
    if preferred:
        lines.append(f"- 可借用学术句式：{preferred}。")
    if terms:
        lines.append("- 术语优先按：" + "；".join(f"{cn} → {en}" for cn, en in terms[:8]) + "。")
    lines.append("- 不编造作者、文献、数据或示例人名；材料不足处保留“待补充”的语义。")
    return "\n".join(lines)


def build_update_entry(*, kind: str, note: str, documents: int) -> dict[str, Any]:
    """更新记录统一格式，脚本和手工维护都走这里。"""
    return {
        "at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "kind": kind,
        "note": note,
        "documents": int(documents),
    }


def definition_terms() -> list[tuple[str, str]]:
    """给翻译/写作提示词用的术语对：中文 → 英文/缩写，只取画像里明确给出的。"""
    profile = load_profile()
    rules = profile.get("rules") or {}
    terminology = rules.get("terminology") or {}
    pairs: list[tuple[str, str]] = []
    for item in terminology.get("examples") or []:
        if not isinstance(item, Mapping):
            continue
        term = str(item.get("term") or "").strip()
        use = str(item.get("use") or "").strip()
        match = re.search(r"([A-Za-z][A-Za-z0-9 ,\-/]+(?:,\s*[A-Z]{2,})?)", use)
        if term and match:
            pairs.append((term, match.group(1).strip(" .;")))
    return pairs


__all__ = [
    "PROFILE_RELATIVE",
    "SEED_PROFILE_PATH",
    "build_update_entry",
    "definition_terms",
    "load_profile",
    "profile_path",
    "profile_summary",
    "save_profile",
    "style_brief",
    "translation_guidance",
    "validate_thesis",
]
