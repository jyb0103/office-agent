"""任务框架：把「这一轮要什么」从一段自然语言，压成一份可执行、可追踪的结构。

理解层（`reading.py`）负责读懂，`TaskFrame` 负责把读懂的结论固定下来。
它只增加字段与派生逻辑，不改变原有 `TurnReading.stance / commitment` 的判定，
因此旧调用方、门控与 mock 剧本仍按原来的两维工作。

为什么需要它：同一句「翻译成英文，保留格式」在旧链路里只剩一个 goal，
模型到了写盘那一步才知道要保住版式、术语表和占位符；知识库也不知道该按
「翻译模板 / 术语表」去检索。把这些要求放进 TaskFrame，提示词、预检索、
门控和引用台账才能读同一份口径。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

TASK_FAMILIES: tuple[str, ...] = (
    "chat",
    "document",
    "spreadsheet",
    "presentation",
    "translation",
    "research",
    "other",
)

DELIVERABLE_KINDS: tuple[str, ...] = (
    "answer",
    "report",
    "thesis",
    "meeting_notes",
    "translation",
    "spreadsheet",
    "slides",
    "other",
)

#: 常用目标语言。值统一成 BCP-47 风格，渲染与提示词都读这一份，别在别处再写「英文 / English」。
LANGUAGES: dict[str, str] = {
    "中文": "zh-CN",
    "汉语": "zh-CN",
    "简体中文": "zh-CN",
    "繁体中文": "zh-TW",
    "英文": "en",
    "英语": "en",
    "english": "en",
    "日文": "ja",
    "日语": "ja",
    "japanese": "ja",
    "韩文": "ko",
    "韩语": "ko",
    "korean": "ko",
    "法文": "fr",
    "法语": "fr",
    "french": "fr",
    "德文": "de",
    "德语": "de",
    "german": "de",
    "俄文": "ru",
    "俄语": "ru",
    "russian": "ru",
    "西班牙文": "es",
    "西班牙语": "es",
    "spanish": "es",
    "葡萄牙文": "pt",
    "葡萄牙语": "pt",
    "portuguese": "pt",
    "意大利文": "it",
    "意大利语": "it",
    "italian": "it",
    "阿拉伯文": "ar",
    "阿拉伯语": "ar",
    "arabic": "ar",
    "越南文": "vi",
    "越南语": "vi",
    "vietnamese": "vi",
    "泰文": "th",
    "泰语": "th",
    "thai": "th",
    "马来文": "ms",
    "马来语": "ms",
    "malay": "ms",
    "印尼文": "id",
    "印尼语": "id",
    "indonesian": "id",
    "印地文": "hi",
    "印地语": "hi",
    "hindi": "hi",
    "土耳其文": "tr",
    "土耳其语": "tr",
    "turkish": "tr",
    "荷兰文": "nl",
    "荷兰语": "nl",
    "dutch": "nl",
    "波兰文": "pl",
    "波兰语": "pl",
    "polish": "pl",
}

#: 语言代码 → 中文名（给提示词用，避免模型把 en 写成「英语（美国）」各说一套）。
LANGUAGE_LABELS: dict[str, str] = {
    "zh-CN": "简体中文",
    "zh-TW": "繁体中文",
    "en": "英语",
    "ja": "日语",
    "ko": "韩语",
    "fr": "法语",
    "de": "德语",
    "ru": "俄语",
    "es": "西班牙语",
    "pt": "葡萄牙语",
    "it": "意大利语",
    "ar": "阿拉伯语",
    "vi": "越南语",
    "th": "泰语",
    "ms": "马来语",
    "id": "印尼语",
    "hi": "印地语",
    "tr": "土耳其语",
    "nl": "荷兰语",
    "pl": "波兰语",
}

_TRANSLATION_HINTS = (
    "翻译",
    "译成",
    "译为",
    "中文版",
    "英文版",
    "日文版",
    "韩文版",
    "本地化",
    "translate",
    "translation",
    "localize",
)

_ACADEMIC_HINTS = ("论文", "学位论文", "毕业论文", "毕业设计", "开题报告", "文献综述", "期刊论文")
_THESIS_HINTS = ("论文", "学位论文", "毕业论文", "毕业设计", "开题报告", "文献综述")

_KNOWLEDGE_HINTS = (
    "模板",
    "格式",
    "规范",
    "制度",
    "流程",
    "参考",
    "知识库",
    "引用",
    "参考文献",
    "排版",
    "公文",
    "周报",
    "纪要",
)

_SPREADSHEET_HINTS = ("表格", "excel", "xlsx", "csv", "工作表", "透视表", "统计表")
_PRESENTATION_HINTS = ("ppt", "幻灯片", "演示文稿", "汇报稿", "演示")
_DOCUMENT_HINTS = (
    "文档",
    "报告",
    "周报",
    "纪要",
    "方案",
    "合同",
    "通知",
    "论文",
    "简历",
    "说明书",
    "手册",
    "word",
    "docx",
)

_OVERWRITE_HINTS = ("覆盖", "替换原文件", "改原文件", "在原文件上改", "直接改这份")
_PRESERVE_LAYOUT_HINTS = ("保留格式", "保持格式", "原版式", "原排版", "不改变排版", "版式不变")


def normalize_language(value: Any) -> str:
    """语言名 / 代码 → BCP-47 代码；认不出返回空串，别硬猜。"""
    text = str(value or "").strip()
    if not text:
        return ""
    lowered = text.lower()
    for code, _label in LANGUAGE_LABELS.items():
        if lowered == code.lower():
            return code
    if text in LANGUAGES:
        return LANGUAGES[text]
    if lowered in LANGUAGES:
        return LANGUAGES[lowered]
    return ""


def language_label(code: str) -> str:
    return LANGUAGE_LABELS.get(normalize_language(code), code or "")


def detect_target_language(message: str) -> str:
    """从「翻译成英文 / 中译日 / English version」里认目标语言。"""
    text = (message or "").lower()
    # 「中译日」「英译中」这类四字表述在办公消息里很常见，先认它。
    short = {
        "中": "zh-CN",
        "英": "en",
        "日": "ja",
        "韩": "ko",
        "法": "fr",
        "德": "de",
        "俄": "ru",
        "西": "es",
        "葡": "pt",
        "意": "it",
        "阿": "ar",
    }
    match = re.search(r"([中英日韩法德俄西葡意阿])译([中英日韩法德俄西葡意阿])", text)
    if match:
        return short.get(match.group(2), "")
    # 先认「译成 X / 翻成 X / 翻译为 X」后面的词，避免把源语言当成目标语言
    for marker in ("译成", "译为", "翻成", "翻译成", "翻译为", "translate into", "into"):
        index = text.find(marker)
        if index < 0:
            continue
        tail = text[index + len(marker) : index + len(marker) + 24]
        for name, code in LANGUAGES.items():
            if name.lower() in tail:
                return code
    for name, code in LANGUAGES.items():
        if name.lower() in text:
            return code
    return ""


def _looks_chinese(text: str) -> bool:
    """按字符占比粗判这段字是中文还是外文。只用来选默认方向，不做语言识别。"""
    sample = "".join(ch for ch in (text or "") if not ch.isspace())
    if not sample:
        return False
    cjk = sum(1 for ch in sample if "\u4e00" <= ch <= "\u9fff")
    return cjk / len(sample) >= 0.3


#: 「这份英文文档」这类说法里点名的是**源**语言，不是目标语言。
#: 只认紧挨着「文档/原文/翻译」的写法——「翻译成英文」里的英文是目标，不能抢。
_SOURCE_HINTS: dict[str, tuple[str, ...]] = {
    "en": ("英文", "英语", "english"),
    "zh-CN": ("中文", "汉语", "chinese"),
}
_SOURCE_TAILS = ("文档", "原文", "材料", "论文", "合同", "简历", "报告", "文件", "版", "内容", "翻", "译")


def detect_source_language(message: str) -> str:
    """从「把这份英文文档译一下」里认出源语言；没点名就空串。"""
    text = (message or "").lower()
    for code, words in _SOURCE_HINTS.items():
        for word in words:
            word = word.lower()
            for tail in _SOURCE_TAILS:
                # 「英文翻译成中文」「英文文档」算点名源语言；
                # 「翻译成英文」不匹配，因为「翻译」在「英文」前面。
                if f"{word}{tail}" in text:
                    return code
            if f"从{word}" in text or f"由{word}" in text:
                return code
    return ""


def _contains_any(text: str, words: tuple[str, ...]) -> bool:
    lowered = (text or "").lower()
    return any(word.lower() in lowered for word in words)


def _as_tuple(value: Any, limit: int = 8) -> tuple[str, ...]:
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, (list, tuple, set)):
        items = [str(item) for item in value]
    else:
        items = []
    cleaned: list[str] = []
    for item in items:
        text = item.strip()
        if text and text not in cleaned:
            cleaned.append(text)
    return tuple(cleaned[:limit])


@dataclass(frozen=True)
class TranslationSpec:
    """翻译要求。它不是工具，是这一轮的执行约束。"""

    source_lang: str = "auto"
    target_lang: str = ""
    domain: str = "general"
    tone: str = "formal"
    preserve_layout: bool = True
    bilingual: bool = False
    glossary_id: str = ""
    do_not_translate: tuple[str, ...] = ()

    @property
    def enabled(self) -> bool:
        return bool(self.target_lang)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_lang": self.source_lang,
            "target_lang": self.target_lang,
            "target_label": language_label(self.target_lang),
            "domain": self.domain,
            "tone": self.tone,
            "preserve_layout": self.preserve_layout,
            "bilingual": self.bilingual,
            "glossary_id": self.glossary_id,
            "do_not_translate": list(self.do_not_translate),
        }


@dataclass(frozen=True)
class AcademicSpec:
    is_thesis: bool = False
    citation_style: str = ""
    thesis_level: str = ""
    include_toc: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "is_thesis": self.is_thesis,
            "citation_style": self.citation_style,
            "thesis_level": self.thesis_level,
            "include_toc": self.include_toc,
        }


@dataclass(frozen=True)
class TaskFrame:
    task_family: str = "chat"
    deliverable_kind: str = "answer"
    audience: str = ""
    domain: str = ""
    output_language: str = "zh-CN"
    knowledge_need: str = "none"
    knowledge_scopes: tuple[str, ...] = ()
    template_hint: str = ""
    citation_style: str = ""
    preserve_layout: bool = False
    overwrite: bool = False
    negative_constraints: tuple[str, ...] = ()
    success_criteria: tuple[str, ...] = ()
    confidence: float = 0.0
    route_source: str = "model"
    evidence_spans: tuple[dict[str, Any], ...] = ()
    field_confidence: dict[str, float] = field(default_factory=dict)
    academic: AcademicSpec = field(default_factory=AcademicSpec)
    translation: TranslationSpec = field(default_factory=TranslationSpec)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_family": self.task_family,
            "deliverable_kind": self.deliverable_kind,
            "audience": self.audience,
            "domain": self.domain,
            "output_language": self.output_language,
            "knowledge_need": self.knowledge_need,
            "knowledge_scopes": list(self.knowledge_scopes),
            "template_hint": self.template_hint,
            "citation_style": self.citation_style,
            "preserve_layout": self.preserve_layout,
            "overwrite": self.overwrite,
            "negative_constraints": list(self.negative_constraints),
            "success_criteria": list(self.success_criteria),
            "confidence": round(self.confidence, 3),
            "route_source": self.route_source,
            "evidence_spans": list(self.evidence_spans),
            "field_confidence": dict(self.field_confidence),
            "academic": self.academic.to_dict(),
            "translation": self.translation.to_dict(),
        }


def _infer_family(message: str, reading: Any) -> str:
    explicit = str(getattr(reading, "task_family", "") or "").strip().lower()
    if explicit in TASK_FAMILIES:
        return explicit
    if _contains_any(message, _TRANSLATION_HINTS):
        return "translation"
    if _contains_any(message, _SPREADSHEET_HINTS):
        return "spreadsheet"
    if _contains_any(message, _PRESENTATION_HINTS):
        return "presentation"
    if _contains_any(message, _DOCUMENT_HINTS):
        return "document"
    if _contains_any(message, ("查一下", "检索", "资料", "调研", "知识库")):
        return "research"
    return "other"


def _infer_deliverable(message: str, family: str, reading: Any) -> str:
    output_spec = getattr(reading, "output_spec", None)
    if isinstance(output_spec, dict):
        explicit = str(output_spec.get("deliverable_kind") or "").strip().lower()
        if explicit in DELIVERABLE_KINDS:
            return explicit
    if family == "translation":
        return "translation"
    if family == "spreadsheet":
        return "spreadsheet"
    if family == "presentation":
        return "slides"
    if _contains_any(message, _THESIS_HINTS):
        return "thesis"
    if _contains_any(message, ("会议纪要", "会议记录")):
        return "meeting_notes"
    if family == "document":
        return "report"
    return "answer"


def _citation_style(message: str, reading: Any) -> str:
    academic = getattr(reading, "academic", None)
    if isinstance(academic, dict):
        explicit = str(academic.get("citation_style") or "").strip()
        if explicit:
            return explicit
    lowered = (message or "").lower()
    if "ieee" in lowered:
        return "IEEE"
    if "mla" in lowered:
        return "MLA 9"
    if "apa" in lowered:
        return "APA 7"
    if "gb" in lowered or "国标" in lowered or "7714" in lowered:
        return "GB/T 7714-2015"
    return ""


def _thesis_level(message: str) -> str:
    lowered = (message or "").lower()
    if any(word in lowered for word in ("博士", "phd")):
        return "博士"
    if any(word in lowered for word in ("硕士", "研究生", "master")):
        return "硕士"
    if any(word in lowered for word in ("本科", "学士", "毕业设计", "bachelor")):
        return "本科"
    return ""


def _knowledge_scopes(message: str, reading: Any) -> tuple[str, ...]:
    explicit = _as_tuple(getattr(reading, "knowledge_scopes", None), limit=4)
    if explicit:
        return explicit
    scopes: list[str] = []
    lowered = (message or "").lower()
    if any(word in lowered for word in ("制度", "规范", "流程", "公文", "报销", "考勤")):
        scopes.append("policy")
    if any(word in lowered for word in ("项目", "需求", "排期", "里程碑")):
        scopes.append("project")
    if any(word in lowered for word in ("论文", "文献", "期刊", "引用")):
        scopes.append("academic")
    return tuple(scopes)


def build_task_frame(reading: Any, message: str) -> TaskFrame:
    """从 TurnReading + 原话派生任务框架。

    模型显式给了就尊重模型；没给才按关键词与文档类型兜底。所有兜底都只影响
    「检索什么、提示什么」，不改变 `commitment`，因此不会放宽写权限。
    """
    text = str(message or "").strip()
    family = _infer_family(text, reading)
    deliverable = _infer_deliverable(text, family, reading)
    output_spec = getattr(reading, "output_spec", None)
    output_spec = output_spec if isinstance(output_spec, dict) else {}
    translation_raw = getattr(reading, "translation", None)
    translation_raw = translation_raw if isinstance(translation_raw, dict) else {}

    target_lang = normalize_language(
        translation_raw.get("target_lang") or output_spec.get("target_lang") or ""
    )
    if not target_lang and _contains_any(text, _TRANSLATION_HINTS):
        target_lang = detect_target_language(text)

    # 没点名目标语言时的默认方向：中文原件出英文，英文原件回中文。
    # 以前这里留空，output_language 就回落 zh-CN，于是「把这份中文翻一下」变成中译中；
    # 原文是英文时又会因为句末出现 「英文」 被判成 en，变成英译英。
    source_lang = normalize_language(translation_raw.get("source_lang"))
    if not source_lang or source_lang == "auto":
        source_lang = (
            detect_source_language(text)
            or ("zh-CN" if _looks_chinese(text) else "en")
        )
    if not target_lang and (family == "translation" or _contains_any(text, _TRANSLATION_HINTS)):
        target_lang = "en" if source_lang == "zh-CN" else "zh-CN"
    # 「把这份英文翻成英文」这类自相矛盾的说法：以明说的目标为准，源语言留给后续识别。
    if target_lang and target_lang == source_lang:
        source_lang = "auto"
    translation_enabled = bool(target_lang) or family == "translation"
    preserve_layout = bool(translation_raw.get("preserve_layout", True)) and (
        translation_enabled or _contains_any(text, _PRESERVE_LAYOUT_HINTS)
    )
    if _contains_any(text, _PRESERVE_LAYOUT_HINTS):
        preserve_layout = True
    domain = str(translation_raw.get("domain") or output_spec.get("domain") or "").strip()
    translation = TranslationSpec(
        source_lang=source_lang or "auto",
        target_lang=target_lang,
        domain=domain or "general",
        tone=str(translation_raw.get("tone") or "formal").strip() or "formal",
        preserve_layout=preserve_layout,
        bilingual=bool(translation_raw.get("bilingual", False)),
        glossary_id=str(translation_raw.get("glossary_id") or "").strip(),
        do_not_translate=_as_tuple(
            translation_raw.get("do_not_translate") or output_spec.get("do_not_translate"),
            limit=30,
        ),
    )

    academic_raw = getattr(reading, "academic", None)
    academic_raw = academic_raw if isinstance(academic_raw, dict) else {}
    is_thesis = bool(academic_raw.get("is_thesis")) or _contains_any(text, _THESIS_HINTS)
    citation_style = _citation_style(text, reading)
    if not citation_style and is_thesis:
        citation_style = "GB/T 7714-2015"
    academic = AcademicSpec(
        is_thesis=is_thesis,
        citation_style=citation_style,
        thesis_level=str(academic_raw.get("thesis_level") or _thesis_level(text)).strip(),
        include_toc=bool(academic_raw.get("include_toc", True)),
    )
    if is_thesis and deliverable in ("answer", "report"):
        deliverable = "thesis"

    explicit_need = str(getattr(reading, "knowledge_need", "") or "").strip().lower()
    if explicit_need not in ("none", "optional", "required"):
        explicit_need = ""
    if not explicit_need:
        explicit_need = (
            "required"
            if is_thesis or _contains_any(text, ("模板", "规范", "制度", "格式要求"))
            else "optional"
            if _contains_any(text, _KNOWLEDGE_HINTS)
            else "none"
        )
    if family == "chat" and explicit_need == "optional":
        explicit_need = "none"

    template_hint = str(output_spec.get("template_hint") or "").strip()
    if not template_hint:
        from ..services.doc_lexicon import guess_doc_type

        template_hint = guess_doc_type(text) or ""

    template_hint = template_hint if template_hint != "其他" else ""
    if is_thesis and not template_hint:
        template_hint = "论文"

    confidence = float(getattr(reading, "confidence", 0.0) or 0.0)
    field_confidence = {
        "task_family": confidence,
        "deliverable_kind": confidence,
        "output_language": confidence,
        "knowledge_need": confidence,
        "translation": confidence if translation.enabled else 0.0,
        "academic": confidence if is_thesis else 0.0,
    }
    output_language = normalize_language(output_spec.get("output_language")) or "zh-CN"
    if translation.enabled and translation.target_lang:
        output_language = translation.target_lang

    return TaskFrame(
        task_family=family,
        deliverable_kind=deliverable,
        audience=str(output_spec.get("audience") or "").strip(),
        domain=domain,
        output_language=output_language,
        knowledge_need=explicit_need,
        knowledge_scopes=_knowledge_scopes(text, reading),
        template_hint=template_hint,
        citation_style=citation_style,
        preserve_layout=preserve_layout,
        overwrite=_contains_any(text, _OVERWRITE_HINTS),
        negative_constraints=_as_tuple(getattr(reading, "negative_constraints", None), limit=12),
        success_criteria=_as_tuple(getattr(reading, "success_criteria", None), limit=12),
        confidence=confidence,
        route_source=str(getattr(reading, "source", "model") or "model"),
        evidence_spans=_evidence_spans(getattr(reading, "evidence_spans", None)),
        field_confidence=field_confidence,
        academic=academic,
        translation=translation,
    )


def _evidence_spans(value: Any) -> tuple[dict[str, Any], ...]:
    if not isinstance(value, (list, tuple)):
        return ()
    spans: list[dict[str, Any]] = []
    for item in value[:8]:
        if isinstance(item, dict):
            text = str(item.get("text") or item.get("quote") or "").strip()
            if text:
                spans.append(
                    {
                        "text": text[:240],
                        "start": item.get("start"),
                        "end": item.get("end"),
                    }
                )
        elif isinstance(item, str) and item.strip():
            spans.append({"text": item.strip()[:240]})
    return tuple(spans)


def route_meta(frame: TaskFrame) -> dict[str, Any]:
    """给日志 / 事件用的一行路由信息，别把整个 frame 塞进事件。"""
    return {
        "task_family": frame.task_family,
        "deliverable_kind": frame.deliverable_kind,
        "output_language": frame.output_language,
        "knowledge_need": frame.knowledge_need,
        "template_hint": frame.template_hint,
        "translation": frame.translation.target_lang,
        "academic": frame.academic.is_thesis,
        "confidence": round(frame.confidence, 3),
        "source": frame.route_source,
    }


__all__ = [
    "DELIVERABLE_KINDS",
    "LANGUAGES",
    "LANGUAGE_LABELS",
    "TASK_FAMILIES",
    "AcademicSpec",
    "TaskFrame",
    "TranslationSpec",
    "build_task_frame",
    "detect_target_language",
    "language_label",
    "normalize_language",
    "route_meta",
]
