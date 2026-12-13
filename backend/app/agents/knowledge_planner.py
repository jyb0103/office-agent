"""知识库「第二大脑」：先规划检索，再生成一份可核对的知识简报。

它不做两件事：不编造知识、不把 `[K...]` 写进用户的交付正文。检索结果只作为
内部证据，进入 system 尾段与引用台账；交付文件由模型按内容重写，引用样式另走
论文格式工具。

为什么先规划再检索：用户的「按模板改一份周报」里，真正该查的是「周报模板 /
排版规范」，而不是把整句话丢给 BM25。`KnowledgePlanner` 把 task_frame 里的
template_hint、translation、academic 拆成几条短查询，召回更稳，也更容易解释
「为什么这条知识被带进来」。
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

from ..domain.knowledge_store import KnowledgeStore, knowledge_store
from .task_frame import TaskFrame, language_label

logger = logging.getLogger("app.agents.knowledge_planner")

MAX_QUERIES = 4
MAX_BRIEF_HITS = 6
MAX_SNIPPET_CHARS = 260
MAX_BRIEF_CHARS = 1800

#: 这些 query 太泛，检索只会把整库的前几块带进来；直接跳过。
_STOPWORDS = frozenset(
    {
        "帮我",
        "一下",
        "这个",
        "那个",
        "怎么",
        "如何",
        "可以",
        "需要",
        "进行",
        "一个",
        "一份",
        "文档",
        "文件",
        "内容",
        "谢谢",
        "你好",
    }
)


@dataclass(frozen=True)
class KnowledgePlan:
    need: str = "none"
    queries: tuple[str, ...] = ()
    scopes: tuple[str, ...] = ()
    doc_type: str = ""
    lang: str = ""
    template: str = ""
    top_k: int = 5
    reason: str = ""

    @property
    def enabled(self) -> bool:
        return self.need != "none" and bool(self.queries)

    def to_dict(self) -> dict[str, Any]:
        return {
            "need": self.need,
            "queries": list(self.queries),
            "scopes": list(self.scopes),
            "doc_type": self.doc_type,
            "lang": self.lang,
            "template": self.template,
            "top_k": self.top_k,
            "reason": self.reason,
        }


@dataclass
class KnowledgeBrief:
    hits: list[dict[str, Any]] = field(default_factory=list)
    citations: list[dict[str, Any]] = field(default_factory=list)
    passages: str = ""
    level: str = "none"
    queries: list[str] = field(default_factory=list)
    took_ms: float = 0.0
    total_blocks: int = 0
    reason: str = ""

    @property
    def used(self) -> bool:
        return bool(self.hits)

    def to_dict(self) -> dict[str, Any]:
        return {
            "hits": self.hits,
            "citations": self.citations,
            "passages": self.passages,
            "level": self.level,
            "queries": self.queries,
            "tookMs": round(self.took_ms, 2),
            "total_blocks": self.total_blocks,
            "reason": self.reason,
        }


def _clean_query(text: str, limit: int = 80) -> str:
    value = re.sub(r"\s+", " ", str(text or "")).strip(" ，。；：,.;:!?！？")
    if not value:
        return ""
    # 去掉太上位的词，BM25 对「帮我 / 一下」没有区分度
    for word in _STOPWORDS:
        value = value.replace(word, "")
    value = value.strip()
    return value[:limit]


def plan_knowledge(frame: TaskFrame, message: str, *, goal: str = "") -> KnowledgePlan:
    """把任务框架拆成几条短查询；没有必要时明确返回 none。"""
    if frame.task_family == "chat" and frame.knowledge_need == "none":
        return KnowledgePlan(need="none", reason="纯对话，不查知识库")

    queries: list[str] = []

    def add(query: str) -> None:
        cleaned = _clean_query(query)
        if cleaned and cleaned not in queries:
            queries.append(cleaned)

    if frame.template_hint:
        add(f"{frame.template_hint} 模板 格式 规范")
    if frame.academic.is_thesis:
        add("论文 格式 封面 摘要 目录 参考文献")
        if frame.citation_style:
            add(f"{frame.citation_style} 参考文献 著录格式")
    if frame.translation.enabled:
        add(f"{language_label(frame.translation.target_lang)} 术语 翻译 规范")
    if frame.task_family == "document" and not frame.template_hint:
        add("文档 排版 模板 规范")
    add(goal)
    add(message)

    need = frame.knowledge_need
    if not queries:
        return KnowledgePlan(
            need="none" if need == "none" else need,
            scopes=frame.knowledge_scopes,
            reason="没有可用的检索词",
        )
    if need == "none" and frame.task_family in ("document", "translation", "research"):
        need = "optional"

    return KnowledgePlan(
        need=need,
        queries=tuple(queries[:MAX_QUERIES]),
        scopes=frame.knowledge_scopes,
        doc_type=frame.template_hint if frame.template_hint in ("论文", "周报", "会议纪要") else "",
        lang=frame.translation.target_lang if frame.translation.enabled else "",
        template=frame.template_hint,
        top_k=5,
        reason=(
            "任务需要模板 / 规范 / 术语支撑" if need == "required" else "可能有帮助，先召回少量片段"
        ),
    )


def _snippet(text: str, query: str) -> str:
    value = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(value) <= MAX_SNIPPET_CHARS:
        return value
    lowered = value.casefold()
    needle = _clean_query(query, 40).casefold()
    index = lowered.find(needle) if needle else -1
    if index < 0:
        return value[:MAX_SNIPPET_CHARS].rstrip() + "…"
    start = max(0, index - 70)
    end = min(len(value), start + MAX_SNIPPET_CHARS)
    return ("…" if start else "") + value[start:end].rstrip() + ("…" if end < len(value) else "")


def _citation_of(hit: dict[str, Any], ref_id: str, query: str) -> dict[str, Any]:
    return {
        "ref_id": ref_id,
        "chunk_id": str(hit.get("id") or ""),
        "doc_id": str(hit.get("doc_id") or ""),
        "source": str(hit.get("source") or ""),
        "section": str(hit.get("section") or ""),
        "title": str(hit.get("title") or ""),
        "citation": str(hit.get("citation") or ""),
        "score": round(float(hit.get("score") or 0.0), 4),
        "query": query,
        "quote": _snippet(str(hit.get("snippet") or ""), query)[:160],
        "verified": True,
    }


def _tokens(text: str) -> set[str]:
    """检索重排用的轻量词袋：中文 bigram + 英文/数字词。"""
    lowered = str(text or "").lower()
    terms = {match.group(0) for match in re.finditer(r"[a-z0-9]+(?:[._-][a-z0-9]+)*", lowered)}
    for chunk in re.findall(r"[\u4e00-\u9fff]+", lowered):
        terms.update(chunk[index : index + 2] for index in range(max(0, len(chunk) - 1)))
    return terms


def _jaccard(left: set[str], right: set[str]) -> float:
    if not left or not right:
        return 0.0
    union = left | right
    return len(left & right) / len(union) if union else 0.0


def rerank_hits(
    hits: list[dict[str, Any]],
    queries: list[str],
    *,
    limit: int = MAX_BRIEF_HITS,
) -> list[dict[str, Any]]:
    """把多路召回的结果重排并做 MMR 去重。

    为什么不能只按 BM25 排：同一条规范常被切进相邻两块，前六名里可能四块
    都在讲同一句「参考文献用 GB/T 7714」。简报预算有限，重复块把别的主题
    全挤掉了。这里在相关性之外加一个「与已选块的最大相似度」惩罚。
    """
    if not hits:
        return []
    query_terms = _tokens(" ".join(queries))
    max_score = max(float(hit.get("score") or 0.0) for hit in hits) or 1.0
    candidates: list[tuple[dict[str, Any], float, set[str]]] = []
    for hit in hits:
        text = f"{hit.get('title', '')} {hit.get('section', '')} {hit.get('snippet', '')}"
        terms = _tokens(text)
        relevance = 0.55 * (float(hit.get("score") or 0.0) / max_score)
        if query_terms:
            coverage = len(terms & query_terms) / len(query_terms)
            relevance += 0.35 * min(1.0, coverage * 2.2)
        # 标题/小节名命中比正文命中更可信（正文里的词常是顺带提到的）
        title_terms = _tokens(f"{hit.get('title', '')} {hit.get('section', '')}")
        if query_terms and title_terms & query_terms:
            relevance += 0.1
        candidates.append((hit, relevance, terms))

    candidates.sort(key=lambda item: item[1], reverse=True)
    selected: list[tuple[dict[str, Any], float, set[str]]] = []
    while candidates and len(selected) < max(1, limit):
        best_index = 0
        best_value = -1.0
        for index, (_, relevance, terms) in enumerate(candidates):
            penalty = max((_jaccard(terms, chosen[2]) for chosen in selected), default=0.0)
            value = relevance - 0.7 * penalty
            if value > best_value:
                best_value = value
                best_index = index
        selected.append(candidates.pop(best_index))
    return [item[0] for item in selected]


def build_brief(store: KnowledgeStore, plan: KnowledgePlan) -> KnowledgeBrief:
    """按 plan 检索并合并去重。任何一条查询失败都不影响其它查询。"""
    if not plan.enabled:
        return KnowledgeBrief(reason=plan.reason or "无需检索")
    started = time.perf_counter()
    merged: dict[str, dict[str, Any]] = {}
    score_by_id: dict[str, float] = {}
    levels: list[str] = []
    total_blocks = 0
    # 老语料没有 doc_type / lang / template 字段。若硬按这些字段过滤，会把
    # 整库过滤成 0 条——「知识库明明有，它却说没有」。只有当库里真的存在该
    # 维度值时，才把它当过滤器；否则退化为纯 BM25，靠 query 命中。
    try:
        stats = store.stats()
    except Exception:
        stats = {}
    known_doc_types = set(stats.get("doc_types") or [])
    known_langs = set(stats.get("languages") or [])
    known_templates = set(stats.get("templates") or [])
    known_collections = set(stats.get("collections") or [])
    doc_type_filter = plan.doc_type if plan.doc_type in known_doc_types else ""
    lang_filter = plan.lang if plan.lang in known_langs else ""
    template_filter = plan.template if plan.template in known_templates else ""
    scope = plan.scopes[0] if len(plan.scopes) == 1 else ""
    # 语义域（academic / policy）不等于语料库的 collection 名；只有库里真有
    # 这个 collection 时才过滤，否则会把「论文」检索过滤成 0 条。
    collection_filter = scope if scope in known_collections else ""
    for query in plan.queries:
        try:
            result = store.search(
                query,
                top_k=plan.top_k,
                collection=collection_filter,
                doc_type=doc_type_filter,
                lang=lang_filter,
                template="" if doc_type_filter else template_filter,
            )
        except Exception as exc:
            logger.debug("知识检索失败 query=%s：%s", query, str(exc)[:120])
            continue
        total_blocks = max(total_blocks, int(result.get("total") or 0))
        levels.append(str(result.get("level") or "none"))
        for hit in result.get("hits") or []:
            chunk_id = str(hit.get("id") or "")
            if not chunk_id:
                continue
            snippet_text = str(hit.get("snippet") or "").lstrip()
            # 提示词包 / Markdown 文件的元数据注释不是知识，别让它占据简报名额。
            if snippet_text.startswith("<!--"):
                continue
            score = float(hit.get("score") or 0.0)
            if chunk_id not in merged or score > score_by_id.get(chunk_id, 0.0):
                merged[chunk_id] = {**hit, "query": query}
                score_by_id[chunk_id] = score

    ranked = rerank_hits(
        list(merged.values()),
        list(plan.queries),
        limit=MAX_BRIEF_HITS,
    )
    citations: list[dict[str, Any]] = []
    lines: list[str] = []
    for index, hit in enumerate(ranked, start=1):
        ref_id = f"K{index}"
        hit["ref_id"] = ref_id
        snippet = _snippet(str(hit.get("snippet") or ""), str(hit.get("query") or ""))
        hit["snippet"] = snippet
        citations.append(_citation_of(hit, ref_id, str(hit.get("query") or "")))
        source = str(hit.get("source") or "").replace("\\", "/").split("/")[-1]
        section = str(hit.get("section") or "").strip()
        lines.append(f"[{ref_id}] 《{source}》{('§' + section) if section else ''}：{snippet}")

    passages = "\n".join(lines)[:MAX_BRIEF_CHARS]
    level_order = {"strong": 3, "weak": 2, "browsing": 1, "none": 0}
    best_level = max(levels, key=lambda item: level_order.get(item, 0), default="none")
    return KnowledgeBrief(
        hits=ranked,
        citations=citations,
        passages=passages,
        level=best_level,
        queries=list(plan.queries),
        took_ms=(time.perf_counter() - started) * 1000,
        total_blocks=total_blocks,
        reason=plan.reason,
    )


def verify_citations(
    store: KnowledgeStore,
    citations: list[dict[str, Any]],
) -> dict[str, Any]:
    """核对引用：片段还在不在、引文是否真能在原文里找到。"""
    store._load()
    details: list[dict[str, Any]] = []
    valid = 0
    for index, citation in enumerate(citations or [], start=1):
        chunk_id = str(citation.get("chunk_id") or citation.get("id") or "").strip()
        quote = re.sub(r"\s+", " ", str(citation.get("quote") or "")).strip()
        passage = store._by_id.get(chunk_id)
        found = passage is not None
        quote_found = False
        if passage is not None and quote:
            haystack = re.sub(r"\s+", " ", passage.text)
            # 去掉省略号再比对：简报里的 quote 可能被截断
            needle = quote.strip("…").strip()
            quote_found = bool(needle) and needle in haystack
        ok = found and (quote_found or not quote)
        if ok:
            valid += 1
        details.append(
            {
                "ref_id": str(citation.get("ref_id") or f"K{index}"),
                "chunk_id": chunk_id,
                "found": found,
                "quote_found": quote_found,
                "valid": ok,
                "source": str(citation.get("source") or ""),
                "section": str(citation.get("section") or ""),
            }
        )
    total = len(details)
    return {
        "total": total,
        "valid": valid,
        "invalid": total - valid,
        "coverage": round(valid / total, 3) if total else 0.0,
        "details": details,
    }


class KnowledgePlanner:
    """给引擎用的小门面：规划 + 检索 + 核对，共用同一个 store。"""

    def __init__(self, store: KnowledgeStore | None = None) -> None:
        self.store = store or knowledge_store()

    def plan(self, frame: TaskFrame, message: str, *, goal: str = "") -> KnowledgePlan:
        return plan_knowledge(frame, message, goal=goal)

    def brief(self, frame: TaskFrame, message: str, *, goal: str = "") -> KnowledgeBrief:
        return build_brief(self.store, self.plan(frame, message, goal=goal))

    def verify(self, citations: list[dict[str, Any]]) -> dict[str, Any]:
        return verify_citations(self.store, citations)


__all__ = [
    "MAX_BRIEF_CHARS",
    "KnowledgeBrief",
    "KnowledgePlan",
    "KnowledgePlanner",
    "build_brief",
    "plan_knowledge",
    "rerank_hits",
    "verify_citations",
]
