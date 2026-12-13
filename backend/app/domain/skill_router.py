"""技能路由：把「用户这句话」与「已装技能」做一次可解释的匹配。

为什么不用模型来选：选技能这一步必须**稳定、可复现、可审计**。同一句话今天
命中 A、明天命中 B，用户会认为系统坏了；而模型选择还多花一次调用。触发词与
描述里的词面匹配在这个场景足够——技能本来就是按「什么时候用」写的。

路由结果只做两件事：
1. 给模型一份候选（技能名 + 为什么命中），它自己决定要不要读全文；
2. 给日志/界面一份解释（命中哪个触发词、描述覆盖了多少），出问题能追。
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

__all__ = [
    "RouteHit",
    "SkillDoc",
    "available_skills",
    "get_skill",
    "register_provider",
    "route_skills",
]

_ASCII_RE = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]+")

#: 虚词不参与描述覆盖率计算；和 rag 那边保持同一套口径（不引 rag，避免
#: domain 内部为一个停用词表互相依赖）。
_STOP = frozenset(
    {
        "的", "了", "和", "与", "及", "或", "在", "是", "有", "我", "你", "他", "这",
        "那", "就", "都", "也", "要", "会", "能", "把", "被", "从", "到", "对", "为",
        "个", "之", "而", "且", "但", "则", "其", "以", "于", "吗", "呢", "吧", "啊",
        "用于", "一个", "一份",
    }
)


def _terms(text: str) -> set[str]:
    lowered = str(text or "").lower()
    terms = {match.group(0) for match in _ASCII_RE.finditer(lowered)}
    for chunk in _CJK_RE.findall(lowered):
        for index in range(len(chunk) - 1):
            gram = chunk[index : index + 2]
            if gram not in _STOP:
                terms.add(gram)
        if len(chunk) == 1 and chunk not in _STOP:
            terms.add(chunk)
    return terms


@dataclass
class SkillDoc:
    name: str
    title: str = ""
    description: str = ""
    triggers: list[str] = field(default_factory=list)
    category: str = ""
    content: str = ""
    risk: str = ""
    path: str = ""
    enabled: bool = True

    @classmethod
    def from_dict(cls, item: dict[str, Any]) -> SkillDoc:
        return cls(
            name=str(item.get("name") or "").strip(),
            title=str(item.get("title") or "").strip(),
            description=str(item.get("description") or "").strip(),
            triggers=[str(word).strip() for word in item.get("triggers") or [] if str(word).strip()],
            category=str(item.get("category") or "").strip(),
            content=str(item.get("content") or ""),
            risk=str(item.get("risk") or "").strip(),
            path=str(item.get("path") or ""),
            enabled=bool(item.get("enabled", True)),
        )


@dataclass
class RouteHit:
    skill: SkillDoc
    score: float
    reasons: list[str] = field(default_factory=list)

    def to_dict(self, *, with_content: bool = False) -> dict[str, Any]:
        payload = {
            "name": self.skill.name,
            "title": self.skill.title or self.skill.name,
            "description": self.skill.description[:200],
            "triggers": self.skill.triggers[:8],
            "category": self.skill.category,
            "risk": self.skill.risk,
            "score": round(self.score, 3),
            "reasons": list(self.reasons),
        }
        if with_content:
            payload["content"] = self.skill.content[:12000]
        return payload


_provider: Callable[[], list[dict[str, Any]]] | None = None


def register_provider(provider: Callable[[], list[dict[str, Any]]] | None) -> None:
    """由 SkillService 装配：返回当前已加载技能（含 enabled 标记）。"""
    global _provider
    _provider = provider


def available_skills() -> list[SkillDoc]:
    if _provider is None:
        return []
    try:
        raw = _provider() or []
    except Exception:
        return []
    docs: list[SkillDoc] = []
    for item in raw:
        if isinstance(item, dict) and item.get("name"):
            docs.append(SkillDoc.from_dict(item))
    return docs


def get_skill(name: str) -> SkillDoc | None:
    wanted = str(name or "").strip().lower()
    for doc in available_skills():
        if doc.name.lower() == wanted or doc.title.lower() == wanted:
            return doc
    return None


#: 触发词也按二元组算覆盖率。用户的话很少逐字抄触发词：
#: 触发词写「录音转文字」，用户说「录音转成文字」，整词 substring 差一个字就漏。
#: 二元组切完两边共享「录音/音转/文字」，覆盖率 0.75，够认出来。
TRIGGER_COVERAGE_MIN = 0.4
TRIGGER_COVERAGE_MAX_BONUS = 3.0


def route_skills(message: str, *, top_k: int = 3, include_disabled: bool = False) -> list[RouteHit]:
    """按「触发词 > 触发词覆盖 > 名称 > 描述覆盖」打分，返回前 K 个候选。"""
    text = str(message or "").strip()
    if not text:
        return []
    lowered = text.lower()
    query_terms = _terms(text)
    hits: list[RouteHit] = []
    for doc in available_skills():
        if not include_disabled and not doc.enabled:
            continue
        score = 0.0
        reasons: list[str] = []

        triggers = [trigger for trigger in doc.triggers if trigger and trigger.lower() in lowered]
        if triggers:
            score += min(4.0, 2.0 * len(triggers))
            reasons.append("命中触发词：" + "、".join(triggers[:4]))

        # 整词没命中时，再看「触发词的二元组铺了多少」。这一段专治换一个字的说法，
        # 但要求 40% 以上覆盖：只撞上一个「文字」，不足以说明是同一件事。
        if not triggers and query_terms:
            trigger_terms: set[str] = set()
            for trigger in doc.triggers:
                trigger_terms |= _terms(trigger)
            shared = query_terms & trigger_terms
            if trigger_terms and shared:
                coverage = len(shared) / len(trigger_terms)
                if coverage >= TRIGGER_COVERAGE_MIN and len(shared) >= 2:
                    score += min(TRIGGER_COVERAGE_MAX_BONUS, coverage * TRIGGER_COVERAGE_MAX_BONUS)
                    reasons.append(
                        f"触发词覆盖 {int(coverage * 100)}%（{'、'.join(sorted(shared)[:4])}）"
                    )

        names = [name for name in (doc.name, doc.title) if name and name.lower() in lowered]
        if names:
            score += 3.0
            reasons.append(f"提到技能名：{names[0]}")

        if doc.category and doc.category.lower() in lowered:
            score += 1.0
            reasons.append(f"类别匹配：{doc.category}")

        doc_terms = _terms(f"{doc.description} {doc.title} {doc.category}")
        if query_terms and doc_terms:
            overlap = query_terms & doc_terms
            coverage = len(overlap) / len(query_terms)
            if overlap:
                score += min(2.0, coverage * 2.0)
                if coverage >= 0.12:
                    sample = "、".join(sorted(overlap)[:4])
                    reasons.append(f"描述覆盖 {int(coverage * 100)}%（{sample}）")

        # 一个理由都没有的纯噪声直接丢掉
        if not reasons or score < 0.8:
            continue
        hits.append(RouteHit(skill=doc, score=score, reasons=reasons))

    hits.sort(key=lambda hit: (hit.score, len(hit.skill.triggers)), reverse=True)
    return hits[: max(1, top_k)]
