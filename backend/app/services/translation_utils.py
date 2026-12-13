"""翻译内化用的内部工具：语言、术语、占位符、质检。

**不注册成工具。** 翻译是 Office-Agent 的一种任务形态，不是「调一次翻译器」：
它要读懂原文、保住版式、按术语表统一译名、把结果写回 docx。因此这里只提供
纯函数，由引擎的提示词与 `code.run_python` / `docx_utils` 共同使用。

真正的执行链：
`file.read` 读原文 → 模型按 `translation.md` 逐段翻译 → `code.run_python`
用 docx_utils 回填并保留段落 / 表格 / 样式 → 本模块的 `translation_qa` 做一次
占位符与数字核对。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..agents.task_frame import TranslationSpec, language_label

#: 占位符 / 不可译内容。只认「一眼就不该动」的：代码、URL、邮箱、花括号占位、
#: 文件路径、纯编号。人名与品牌由 glossary 的 do_not_translate 控制。
_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("url", re.compile(r"https?://[^\s<>()]+|www\.[^\s<>()]+", re.I)),
    ("email", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    (
        "placeholder",
        re.compile(r"\{\{[^{}]+\}\}|\{[A-Za-z_][^{}]*\}|%\([^)]+\)[sdifr]|%\d*\$?[sdifr]"),
    ),
    ("path", re.compile(r"[A-Za-z]:\\[^\s，。；]+|(?:\.{0,2}/)[^\s，。；]+")),
    ("code", re.compile(r"`[^`\n]+`")),
)


@dataclass
class ProtectedText:
    text: str
    tokens: dict[str, str] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)

    def restore(self, translated: str) -> str:
        restored = translated
        for token, original in self.tokens.items():
            restored = restored.replace(token, original)
        return restored

    def to_dict(self) -> dict[str, Any]:
        return {"tokens": dict(self.tokens), "counts": dict(self.counts)}


def protect_text(text: str) -> ProtectedText:
    """把不该翻译的片段换成 `[[OA_T0]]`，翻译完再换回来。

    这不是让模型「看见占位符就跳过」——模型仍可能改写它。占位符只是给回填
    脚本一个可校验的锚点：数量对不上，质检就能指出来。
    """
    tokens: dict[str, str] = {}
    counts: dict[str, int] = {}
    output = str(text or "")
    index = 0
    for name, pattern in _PATTERNS:

        def repl(match: re.Match[str], pattern_name: str = name) -> str:
            nonlocal index
            value = match.group(0)
            key = f"[[OA_T{index}]]"
            index += 1
            tokens[key] = value
            counts[pattern_name] = counts.get(pattern_name, 0) + 1
            return key

        output = pattern.sub(repl, output)
    return ProtectedText(text=output, tokens=tokens, counts=counts)


def restore_text(translated: str, protected: ProtectedText) -> str:
    return protected.restore(translated)


def _numbers(text: str) -> list[str]:
    return re.findall(r"\d+(?:[.,]\d+)?%?", str(text or ""))


#: ISO 日期是机器可核对的「不得本地化」项：`2026-12-02` 不能变成 `December 2, 2026`。
_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


def _iso_dates(text: str) -> list[str]:
    return _ISO_DATE.findall(str(text or ""))


def translation_qa(
    source: str, translated: str, protected: ProtectedText | None = None
) -> dict[str, Any]:
    """轻量质检：占位符、数字、空段、长度比。

    不判「译得好不好」——那是模型与术语表的活。这里只抓机器能确定的事：
    漏译（空段）、数字被改、占位符丢失。
    """
    src = str(source or "")
    dst = str(translated or "")
    # 质检数字前先抹掉占位符：`[[OA_T1]]` 里的 1 不是原文数字。
    src_for_numbers = re.sub(r"\[\[OA_T\d+\]\]", "", src)
    dst_for_numbers = re.sub(r"\[\[OA_T\d+\]\]", "", dst)
    src_paragraphs = [line for line in src.splitlines() if line.strip()]
    dst_paragraphs = [line for line in dst.splitlines() if line.strip()]
    missing_tokens: list[str] = []
    if protected is not None:
        missing_tokens = [token for token in protected.tokens if token not in dst]
    src_numbers = _numbers(src_for_numbers)
    dst_numbers = _numbers(dst_for_numbers)
    src_dates = _iso_dates(src_for_numbers)
    dst_dates = _iso_dates(dst_for_numbers)
    return {
        "ok": not missing_tokens and bool(dst.strip()),
        "source_chars": len(src),
        "translated_chars": len(dst),
        "length_ratio": round(len(dst) / len(src), 3) if src else 0.0,
        "source_paragraphs": len(src_paragraphs),
        "translated_paragraphs": len(dst_paragraphs),
        "missing_paragraphs": max(0, len(src_paragraphs) - len(dst_paragraphs)),
        "missing_tokens": missing_tokens,
        "source_numbers": src_numbers[:30],
        "translated_numbers": dst_numbers[:30],
        "numbers_match": sorted(src_numbers) == sorted(dst_numbers),
        "source_iso_dates": src_dates[:30],
        "translated_iso_dates": dst_dates[:30],
        "iso_dates_match": sorted(src_dates) == sorted(dst_dates),
    }


def glossary_pairs(entries: list[dict[str, Any]] | dict[str, str] | None) -> list[tuple[str, str]]:
    """术语表统一成 [(source, target)]；接受 dict 或 [{source,target}]。"""
    if not entries:
        return []
    if isinstance(entries, dict):
        return [
            (str(key).strip(), str(value).strip())
            for key, value in entries.items()
            if str(key).strip()
        ]
    pairs: list[tuple[str, str]] = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        source = str(item.get("source") or item.get("term") or "").strip()
        target = str(item.get("target") or item.get("translation") or "").strip()
        if source and target:
            pairs.append((source, target))
    return pairs


def apply_glossary(text: str, entries: list[dict[str, Any]] | dict[str, str] | None) -> str:
    """按术语表做一次确定性替换（长词优先，避免「人工智能」被「人工」先拆）。"""
    output = str(text or "")
    for source, target in sorted(glossary_pairs(entries), key=lambda pair: -len(pair[0])):
        output = output.replace(source, target)
    return output


def translation_prompt(spec: TranslationSpec) -> str:
    """给 system 尾段的一段翻译执行规程。"""
    if not spec.enabled:
        return ""
    target = language_label(spec.target_lang) or spec.target_lang
    source = "自动识别" if spec.source_lang == "auto" else language_label(spec.source_lang)
    lines = [
        "# 本轮翻译执行规程",
        f"- 源语言：{source}；目标语言：{target}。不要在中途改成别的语言。",
        f"- 领域：{spec.domain or 'general'}；语气：{spec.tone or 'formal'}。",
        "- 这是文档任务，不是「调翻译接口」：先读原文结构，再逐段翻译，最后写回同格式文件。",
        "- 保留原文的标题层级、段落顺序、表格、图片、页眉页脚、编号与样式；"
        "原文有分页/分节时不要合并。",
        "- 数字、日期、金额、条款号、引用编号必须原样保留；原文是 `2026-12-02` 这类 ISO 日期时"
        "原样保留，不要本地化成 `December 2, 2026`。专有名词按术语表统一，"
        "术语表没有的，首次出现时可在括号里保留原文。",
        "- 代码、URL、邮箱、文件路径、占位符（如 `{{name}}`、`%s`）一律不译。",
    ]
    if spec.bilingual:
        lines.append("- 采用双语对照：先原文段，再译文段；不要打乱段落对应关系。")
    if spec.preserve_layout:
        lines.append("- 版式优先：宁可译文略长，也不要把表格列宽/段落缩进/标题样式改掉。")
    if spec.do_not_translate:
        lines.append("- 不译清单：" + "、".join(spec.do_not_translate[:30]) + "。")
    domain = str(spec.domain or "").strip().lower()
    if domain in {"academic", "thesis", "paper", "论文", "学术", "学位论文"}:
        try:
            from .cnki_thesis import translation_guidance

            lines.append("")
            lines.append(translation_guidance())
        except Exception:
            # 规则画像只是增强项；读不到时退回通用学术翻译要求，不阻断交付。
            lines.append(
                "- 论文：学术书面语，摘要写“目的—方法—结果—结论”，术语全篇统一，"
                "首次出现的缩写给全称。"
            )
    lines.append(
        "- 交付前自检：空段、漏段、数字变化、占位符丢失。"
        "交付文件正文不要写 `[K...]` / `[S...]` 这类内部引用标记。"
    )
    return "\n".join(lines)


__all__ = [
    "ProtectedText",
    "apply_glossary",
    "glossary_pairs",
    "protect_text",
    "restore_text",
    "translation_prompt",
    "translation_qa",
]
