"""知识库工具：collections / search / outline / open / find。

与页面 /knowledge/* 共用 KnowledgeStore。工具只返回候选与证据，不返回结论；
没有命中时明确把 level=none 或空结果交给模型，别让它在空结果上补编。
"""

from __future__ import annotations

from typing import Any

from ...agents.knowledge_planner import (
    KnowledgePlan,
    build_brief,
    verify_citations,
)
from ...domain.knowledge_store import knowledge_store
from ...domain.pack_library import get_pack, load_packs, match_packs
from ..spec import ToolContext, tool


def _hit_summary(hit: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": hit["id"],
        "doc_id": hit.get("doc_id", ""),
        "title": hit.get("title", ""),
        "source": hit["source"],
        "section": hit["section"],
        "snippet": str(hit.get("snippet", ""))[:240],
        "kind": hit["kind"],
        "collection": hit.get("collection", "project"),
        "tags": hit.get("tags", []),
        "doc_type": hit.get("doc_type", ""),
        "lang": hit.get("lang", ""),
        "template": hit.get("template", ""),
        "score": hit["score"],
        "version": hit.get("version", ""),
        "locator": hit.get("locator"),
        "citation": hit.get("citation", ""),
    }


@tool(
    "knowledge.search",
    "检索知识库：按问题召回跨领域语料片段（带引用坐标，供思考与回复核对；不要写进用户文档正文）",
    risk="low",
)
def knowledge_search(
    ctx: ToolContext,
    query: str,
    top_k: int = 5,
    source: str = "",
    kind: str = "",
    tag: str = "",
    collection: str = "",
    doc_type: str = "",
    lang: str = "",
    template: str = "",
) -> dict[str, Any]:
    del ctx  # 只读全局语料库，不需要会话里的上传素材
    result = knowledge_store().search(
        query,
        top_k,
        source=source,
        kind=kind,
        tag=tag,
        collection=collection,
        doc_type=doc_type,
        lang=lang,
        template=template,
    )
    return {
        "ok": True,
        "query": query,
        "level": result["level"],
        "total_blocks": result["total"],
        "matched": result.get("matched", 0),
        "passages": result["passages"],
        "hits": [_hit_summary(hit) for hit in result["hits"]],
    }


@tool(
    "knowledge.collections",
    "查看知识库里有哪些知识域（制度、项目、个人、表格等）及各自的文档/片段数",
    risk="low",
)
def knowledge_collections(ctx: ToolContext) -> dict[str, Any]:
    del ctx
    return {"ok": True, "collections": knowledge_store().collections()}


@tool(
    "knowledge.outline",
    "先看知识库目录：列出资料、版本、章节与片段编号，再决定读哪一块",
    risk="low",
)
def knowledge_outline(
    ctx: ToolContext,
    source: str = "",
    doc_id: str = "",
    collection: str = "",
) -> dict[str, Any]:
    del ctx
    store = knowledge_store()
    if doc_id.strip():
        doc = next((item for item in store.documents() if item["doc_id"] == doc_id.strip()), None)
        if doc is None:
            return {"ok": False, "error": "知识库里没有这个文档", "doc_id": doc_id}
        source = doc["source"]
    result = store.outline(source, collection=collection)
    return {"ok": True, **result}


@tool(
    "knowledge.open",
    "按片段编号或文档 locator 打开知识库原文；检索到候选后用它精读并核对上下文",
    risk="low",
)
def knowledge_open(
    ctx: ToolContext,
    chunk_id: str = "",
    doc_id: str = "",
    section: str = "",
    block: int = 0,
    start: int = -1,
    max_chars: int = 2000,
) -> dict[str, Any]:
    del ctx
    store = knowledge_store()
    if chunk_id.strip():
        result = store.open(chunk_id.strip(), max_chars)
    elif doc_id.strip():
        result = store.open_locator(
            doc_id.strip(),
            section=section,
            block=block,
            start=start if start >= 0 else None,
            max_chars=max_chars,
        )
    else:
        return {"ok": False, "error": "需要 chunk_id，或 doc_id 加 locator"}
    if result is None:
        return {
            "ok": False,
            "error": "知识库里没有这个片段",
            "chunk_id": chunk_id,
            "doc_id": doc_id,
        }
    return {"ok": True, **result}


@tool(
    "knowledge.find",
    "在知识库里做字面精确查找：条款号、金额、人名、编号这类查询用它，别靠语义猜",
    risk="low",
)
def knowledge_find(
    ctx: ToolContext,
    pattern: str,
    source: str = "",
    doc_id: str = "",
    collection: str = "",
    limit: int = 20,
) -> dict[str, Any]:
    del ctx
    store = knowledge_store()
    if doc_id.strip():
        doc = next((item for item in store.documents() if item["doc_id"] == doc_id.strip()), None)
        if doc is None:
            return {"ok": False, "error": "知识库里没有这个文档", "doc_id": doc_id}
        source = doc["source"]
    result = store.find(pattern, source=source, limit=limit, collection=collection)
    return {"ok": True, **result}


@tool(
    "knowledge.retrieve",
    "检索知识库并返回一份可核对的简报（带 [K1] 引用坐标）。"
    "适合在写模板、论文、翻译、制度类文档前先拿依据；"
    "返回的引用只用于内部核对，不要写进用户交付文件的正文。",
    risk="low",
)
def knowledge_retrieve(
    ctx: ToolContext,
    query: str,
    top_k: int = 5,
    collection: str = "",
    doc_type: str = "",
    lang: str = "",
    template: str = "",
    purpose: str = "",
) -> dict[str, Any]:
    plan = KnowledgePlan(
        need="required",
        queries=(query,),
        scopes=(collection,) if collection else (),
        doc_type=doc_type,
        lang=lang,
        template=template,
        top_k=max(1, min(int(top_k or 5), 10)),
        reason=purpose or "模型主动检索",
    )
    brief = build_brief(knowledge_store(), plan)
    added = ctx.note_knowledge(brief.citations)
    return {
        "ok": True,
        "query": query,
        "purpose": purpose,
        "level": brief.level,
        "passages": brief.passages,
        "hits": [_hit_summary(hit) for hit in brief.hits],
        "citations": brief.citations,
        "new_citations": added,
        "took_ms": round(brief.took_ms, 2),
        "_summary": f"检索到 {len(brief.hits)} 条知识片段（{brief.level}），已登记 {added} 条引用",
    }


def _clip(text: str, limit: int) -> str:
    value = str(text or "").strip()
    if len(value) <= limit:
        return value
    return value[:limit].rstrip() + "\n…（已截断；需要更多内容请缩小 section/resource 范围）"


def _pack_summary(pack: dict[str, Any]) -> dict[str, Any]:
    scope = pack.get("scope") if isinstance(pack.get("scope"), dict) else {}
    return {
        "id": str(pack.get("id") or ""),
        "title": str(pack.get("title") or ""),
        "category": str(pack.get("category") or ""),
        "summary": str(pack.get("summary") or ""),
        "updated_at": str(pack.get("updatedAt") or ""),
        "scope": {
            "solves": str(scope.get("solves") or ""),
            "notFor": str(scope.get("notFor") or ""),
            "signals": [str(item) for item in scope.get("signals") or []][:4],
            "requires": [str(item) for item in scope.get("requires") or []][:3],
            "handoff": str(scope.get("handoff") or ""),
        },
    }


def _render_pack(
    pack: dict[str, Any],
    *,
    section: str,
    resource: str,
    max_chars: int,
) -> dict[str, Any]:
    sections = pack.get("sections") or []
    headings = [str(item.get("heading") or "") for item in sections if isinstance(item, dict)]
    chosen = sections
    wanted = section.strip().lower()
    if wanted:
        chosen = [
            item
            for item in sections
            if isinstance(item, dict)
            and (
                str(item.get("id") or "").strip().lower() == wanted
                or wanted in str(item.get("heading") or "").lower()
            )
        ]
        if not chosen:
            return {
                "ok": False,
                "error": "这个知识包里没有匹配的章节",
                "section": section,
                "available_sections": headings,
            }

    lines: list[str] = [
        f"# {pack.get('title')}（{pack.get('id')}｜{pack.get('category')}）",
        str(pack.get("summary") or "").strip(),
        f"更新：{pack.get('updatedAt') or '未标注'}；读者：{pack.get('audience') or '通用'}",
    ]
    scope = pack.get("scope") if isinstance(pack.get("scope"), dict) else {}
    if scope.get("solves") or scope.get("notFor"):
        lines.append(f"边界：能解决 {scope.get('solves') or '见正文'}；做不到 {scope.get('notFor') or '未标注'}。")
    signals = [str(item) for item in scope.get("signals") or [] if str(item).strip()]
    if signals:
        lines.append("什么时候该看它：" + "；".join(signals[:4]) + "。")
    requires = [str(item) for item in scope.get("requires") or [] if str(item).strip()]
    if requires:
        lines.append("用之前先拿到：" + "；".join(requires[:3]) + "。缺了先问，别拿空字段硬填。")
    handoff = str(scope.get("handoff") or "").strip()
    if handoff:
        lines.append(f"不适用时换线：{handoff}")
    for item in chosen:
        if not isinstance(item, dict):
            continue
        lines.append(f"\n## {item.get('heading') or ''}".rstrip())
        for paragraph in item.get("body") or []:
            text = str(paragraph).strip()
            if text:
                lines.append(text)
        for bullet in item.get("bullets") or []:
            text = str(bullet).strip()
            if text:
                lines.append(f"- {text}")

    resources = [item for item in pack.get("resources") or [] if isinstance(item, dict)]
    if resource.strip():
        wanted_resource = resource.strip().lower()
        hit = next(
            (
                item
                for item in resources
                if wanted_resource in str(item.get("name") or "").lower()
                or wanted_resource in str(item.get("filename") or "").lower()
            ),
            None,
        )
        if hit is None:
            return {
                "ok": False,
                "error": "这个知识包里没有匹配的资料",
                "resource": resource,
                "available_resources": [str(item.get("name") or "") for item in resources],
            }
        lines.append(f"\n## 资料：{hit.get('name')}（{hit.get('filename')}）".rstrip())
        if hit.get("description"):
            lines.append(str(hit.get("description")).strip())
        table = hit.get("table")
        if isinstance(table, list) and table:
            for row in table:
                if isinstance(row, list):
                    lines.append("| " + " | ".join(str(cell) for cell in row) + " |")
        content = str(hit.get("content") or "").strip()
        if content:
            lines.append(content)
    elif resources:
        lines.append("\n## 可下载资料（要看正文，用 resource=名称再取一次）")
        for item in resources:
            name = str(item.get("name") or "")
            filename = str(item.get("filename") or "")
            description = str(item.get("description") or "").strip()
            lines.append(f"- {name}（{filename}）：{description}".rstrip("："))

    sources = [item for item in pack.get("sources") or [] if isinstance(item, dict)]
    if sources:
        lines.append("\n## 来源（只用于核对；不要把链接写进交付正文）")
        for item in sources:
            title = str(item.get("title") or "")
            publisher = str(item.get("publisher") or "")
            url = str(item.get("url") or "")
            note = str(item.get("note") or "").strip()
            lines.append(f"- {title}｜{publisher}｜{url}" + (f"｜{note}" if note else ""))

    text = _clip("\n".join(line for line in lines if line is not None), max_chars)
    return {
        "ok": True,
        "id": str(pack.get("id") or ""),
        "title": str(pack.get("title") or ""),
        "category": str(pack.get("category") or ""),
        "updated_at": str(pack.get("updatedAt") or ""),
        "sections": headings,
        "resources": [str(item.get("name") or "") for item in resources],
        "text": text,
        "chars": len(text),
        "_summary": f"已打开知识包「{pack.get('title')}」：{len(chosen)} 个章节、{len(resources)} 份资料",
    }


@tool(
    "knowledge.pack",
    "读取专题知识包（与知识库页面同款内容）：给 pack_id 展开章节；给 resource 取模板正文；"
    "给 query 先按标题/标签找包；都不给则列清单。包里的参数表和骨架是参照物，"
    "先按用户素材调整字段，不要硬套模板。打开前先看包边界；确实需要但和这一轮字面"
    "对不上时，用 reason 说明为什么非它不可。",
    risk="low",
)
def knowledge_pack(
    ctx: ToolContext,
    pack_id: str = "",
    query: str = "",
    section: str = "",
    resource: str = "",
    max_chars: int = 6000,
    reason: str = "",
) -> dict[str, Any]:
    limit = max(800, min(int(max_chars or 6000), 12000))
    if pack_id.strip():
        pack = get_pack(pack_id)
        if pack is None:
            return {
                "ok": False,
                "error": "没有这个知识包",
                "pack_id": pack_id,
                "available_packs": [str(item.get("id") or "") for item in load_packs()],
            }
        pack_key = str(pack.get("id") or pack_id)
        opened = getattr(ctx, "opened_packs", None)
        if opened is not None and pack_key not in opened:
            opened.append(pack_key)
        result = _render_pack(pack, section=section, resource=resource, max_chars=limit)
        if reason.strip():
            result["reason"] = reason.strip()
        return result

    if query.strip():
        hits = match_packs(query)
        candidates = getattr(ctx, "pack_candidates", None)
        if candidates is not None:
            candidates[:] = [str(pack.get("id") or "") for pack in hits]
        return {
            "ok": True,
            "query": query,
            "packs": [_pack_summary(pack) for pack in hits],
            "_summary": f"按「{query}」找到 {len(hits)} 个候选知识包；选定后再用 pack_id 打开",
        }

    packs = list(load_packs())
    return {
        "ok": True,
        "packs": [_pack_summary(pack) for pack in packs],
        "_summary": f"本机共有 {len(packs)} 个专题知识包；用 pack_id 打开，或用 query 先找",
    }


@tool(
    "knowledge.verify",
    "核对本轮引用台账：片段是否还在、引文是否真能在原文里找到。"
    "交付前调用一次；不通过时改引用或删掉无依据的句子，别硬写。",
    risk="low",
)
def knowledge_verify(
    ctx: ToolContext,
    citations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    target = citations or ctx.knowledge_citations
    result = verify_citations(knowledge_store(), target)
    return {
        "ok": True,
        **result,
        "_summary": f"引用核对：{result['valid']}/{result['total']} 条通过",
    }

