"""知识库检索 API：页面与 Agent 工具读同一份持久语料。

暴露只读能力：search / outline / open / find / stats / collections，
以及给 Agent 用的 retrieve（带引用台账）与 cite/verify（交付前核对）。
写入仍走 scripts/ingest_knowledge.py；权限、任务队列与增量同步等治理层
按设计文档分到后续阶段，避免把未完成的权限语义伪装成已支持。
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from ...domain.knowledge_store import knowledge_store
from ...services.cnki_thesis import profile_summary

router = APIRouter(prefix="/knowledge", tags=["knowledge"])


class KnowledgeLocatorOut(BaseModel):
    file: str = ""
    section: str = ""
    block: int = 0
    start: int = 0


class KnowledgeHitOut(BaseModel):
    id: str
    doc_id: str = ""
    title: str
    source: str
    section: str = ""
    snippet: str
    kind: str
    tags: list[str] = Field(default_factory=list)
    collection: str = "project"
    doc_type: str = ""
    lang: str = ""
    template: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)
    score: float
    updatedAt: str = ""
    version: str = ""
    locator: KnowledgeLocatorOut | None = None
    citation: str = ""


class KnowledgeSearchOut(BaseModel):
    hits: list[KnowledgeHitOut] = Field(default_factory=list)
    total: int = Field(description="库内片段总量，不等于本次返回条数")
    matched: int = Field(default=0, description="本次返回范围内的命中片段数，不等于全库命中总数")
    level: str = Field(description="browsing | strong | weak | none")
    tookMs: float = 0.0
    passages: str = Field(default="", description="给 Agent 注入的带编号片段文本")


class KnowledgeStatsOut(BaseModel):
    blocks: int
    documents: int
    kinds: list[str] = Field(default_factory=list)
    collections: list[str] = Field(default_factory=list)
    doc_types: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    templates: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    updatedAt: str = ""


class KnowledgeCollectionOut(BaseModel):
    name: str
    documents: int = 0
    chunks: int = 0


class KnowledgeDocumentOut(BaseModel):
    doc_id: str
    source: str
    title: str
    """普通人可读的标题：文件路径对普通用户没有意义"""
    readable_title: str = ""
    """一句话说明这份资料讲什么"""
    summary: str = ""
    kind: str
    """「文档 / 表格 / 模板」这样的中文类型名"""
    kind_label: str = ""
    tags: list[str] = Field(default_factory=list)
    collection: str = "project"
    doc_type: str = ""
    lang: str = ""
    template: str = ""
    updated_at: str = ""
    version: str = ""
    chunks: int = 0
    chars: int = 0


class KnowledgeOutlineSectionOut(BaseModel):
    section: str
    chunks: list[str] = Field(default_factory=list)
    chars: int = 0


class KnowledgeOutlineDocumentOut(BaseModel):
    doc_id: str
    source: str
    title: str
    kind: str
    collection: str = "project"
    doc_type: str = ""
    lang: str = ""
    template: str = ""
    version: str = ""
    updated_at: str = ""
    chunks: int = 0
    sections: list[KnowledgeOutlineSectionOut] = Field(default_factory=list)


class KnowledgeOutlineOut(BaseModel):
    documents: list[KnowledgeOutlineDocumentOut] = Field(default_factory=list)
    total_documents: int = 0
    total_chunks: int = 0


class KnowledgeOpenOut(BaseModel):
    hit: KnowledgeHitOut
    text: str
    truncated: bool = False
    chars: int = 0


class KnowledgeFindMatchOut(KnowledgeHitOut):
    match: str = ""
    context: str = ""


class KnowledgeFindOut(BaseModel):
    pattern: str
    matches: list[KnowledgeFindMatchOut] = Field(default_factory=list)
    total: int = 0


class KnowledgeRetrieveIn(BaseModel):
    query: str = Field(..., min_length=1, max_length=400)
    top_k: int = Field(5, ge=1, le=10)
    collection: str = ""
    doc_type: str = ""
    lang: str = ""
    template: str = ""
    purpose: str = ""


class KnowledgeCitationOut(BaseModel):
    ref_id: str = ""
    chunk_id: str = ""
    doc_id: str = ""
    source: str = ""
    section: str = ""
    title: str = ""
    citation: str = ""
    score: float = 0.0
    query: str = ""
    quote: str = ""
    verified: bool = True


class KnowledgeRetrieveOut(BaseModel):
    hits: list[KnowledgeHitOut] = Field(default_factory=list)
    citations: list[KnowledgeCitationOut] = Field(default_factory=list)
    passages: str = ""
    level: str = "none"
    queries: list[str] = Field(default_factory=list)
    took_ms: float = 0.0
    total_blocks: int = 0
    reason: str = ""


class KnowledgeCiteVerifyIn(BaseModel):
    citations: list[KnowledgeCitationOut] = Field(default_factory=list)


class KnowledgeCiteDetailOut(BaseModel):
    ref_id: str = ""
    chunk_id: str = ""
    found: bool = False
    quote_found: bool = False
    valid: bool = False
    source: str = ""
    section: str = ""


class KnowledgeCiteVerifyOut(BaseModel):
    total: int = 0
    valid: int = 0
    invalid: int = 0
    coverage: float = 0.0
    details: list[KnowledgeCiteDetailOut] = Field(default_factory=list)


class KnowledgeReviewIn(BaseModel):
    """待审的知识包，形状与前端 KnowledgePack 一致。"""

    id: str = ""
    title: str = ""
    category: str = ""
    summary: str = ""
    audience: str = ""
    updatedAt: str = ""
    readMinutes: int = 0
    tags: list[str] = Field(default_factory=list)
    sections: list[dict[str, Any]] = Field(default_factory=list)
    sources: list[dict[str, Any]] = Field(default_factory=list)
    resources: list[dict[str, Any]] = Field(default_factory=list)


class KnowledgeReviewBatchIn(BaseModel):
    """一次审一批。

    页面上每张卡片都要显示自己的准入结论，如果一个包发一次请求，
    打开一次知识库就是几十个来回；一次审完整库才不至于卡住列表。
    """

    # 一次审一整库：知识包已经到 74 个，原来的 60 上限会把整批请求打成 400，
    # 页面每次打开知识库都会在控制台留一条红色错误。上限跟着库容量走。
    packs: list[KnowledgeReviewIn] = Field(default_factory=list, max_length=400)


class KnowledgeReviewIssueOut(BaseModel):
    code: str
    message: str
    severity: str = "fail"


class KnowledgeReviewItemOut(BaseModel):
    subject: str
    """知识包标题，作为人工核对时的标识"""
    pack_id: str = ""
    """知识包 id：标题可能重复，页面要靠 id 把结论对回卡片"""
    verdict: str
    passed: bool
    issues: list[KnowledgeReviewIssueOut] = Field(default_factory=list)


class KnowledgeReviewOut(BaseModel):
    total: int = 0
    passed: int = 0
    warned: int = 0
    failed: int = 0
    items: list[KnowledgeReviewItemOut] = Field(default_factory=list)


@router.get("/search", response_model=KnowledgeSearchOut, summary="检索知识库语料片段")
async def search(
    q: str = "",
    top_k: int = Query(8, ge=1, le=50),
    source: str = "",
    kind: str = "",
    tag: str = "",
    collection: str = "",
    doc_type: str = "",
    lang: str = "",
    template: str = "",
) -> dict[str, Any]:
    return await asyncio.to_thread(
        knowledge_store().search,
        q,
        top_k,
        source=source,
        kind=kind,
        tag=tag,
        collection=collection,
        doc_type=doc_type,
        lang=lang,
        template=template,
    )


@router.get("/stats", response_model=KnowledgeStatsOut, summary="知识库语料规模")
async def stats() -> dict[str, Any]:
    return await asyncio.to_thread(knowledge_store().stats)


@router.get("/cnki-profile", summary="知网学位论文风格画像")
async def cnki_profile() -> dict[str, Any]:
    """论文格式/翻译/修改共用的规则画像；只读，更新走 backend/scripts/update_cnki_corpus.py。"""
    return await asyncio.to_thread(profile_summary)


@router.get("/collections", response_model=list[KnowledgeCollectionOut], summary="知识域清单")
async def collections() -> list[dict[str, Any]]:
    return await asyncio.to_thread(knowledge_store().collections)


@router.get("/documents", response_model=list[KnowledgeDocumentOut], summary="知识库文档清单")
async def documents(collection: str = "") -> list[dict[str, Any]]:
    return await asyncio.to_thread(knowledge_store().documents, collection)


@router.get("/outline", response_model=KnowledgeOutlineOut, summary="知识库目录")
async def outline(source: str = "", collection: str = "") -> dict[str, Any]:
    return await asyncio.to_thread(knowledge_store().outline, source, collection=collection)


@router.get("/open/{chunk_id}", response_model=KnowledgeOpenOut, summary="按片段定位打开原文")
async def open_chunk(
    chunk_id: str,
    max_chars: int = Query(2000, ge=1, le=8000),
) -> dict[str, Any]:
    result = await asyncio.to_thread(knowledge_store().open, chunk_id, max_chars)
    if result is None:
        raise HTTPException(status_code=404, detail="知识库里没有这个片段")
    return result


@router.get("/find", response_model=KnowledgeFindOut, summary="知识库字面精确查找")
async def find(
    pattern: str = Query(..., min_length=1, max_length=200),
    source: str = "",
    limit: int = Query(20, ge=1, le=50),
    collection: str = "",
    doc_type: str = "",
    lang: str = "",
    template: str = "",
) -> dict[str, Any]:
    return await asyncio.to_thread(
        knowledge_store().find,
        pattern,
        source=source,
        limit=limit,
        collection=collection,
        doc_type=doc_type,
        lang=lang,
        template=template,
    )


@router.post("/retrieve", response_model=KnowledgeRetrieveOut, summary="检索并生成知识简报")
async def retrieve(payload: KnowledgeRetrieveIn) -> dict[str, Any]:
    from ...agents.knowledge_planner import KnowledgePlan, build_brief

    plan = KnowledgePlan(
        need="required",
        queries=(payload.query,),
        scopes=(payload.collection,) if payload.collection else (),
        doc_type=payload.doc_type,
        lang=payload.lang,
        template=payload.template,
        top_k=payload.top_k,
        reason=payload.purpose or "页面检索",
    )
    brief = await asyncio.to_thread(build_brief, knowledge_store(), plan)
    return brief.to_dict()


@router.post("/cite/verify", response_model=KnowledgeCiteVerifyOut, summary="核对引用")
async def cite_verify(payload: KnowledgeCiteVerifyIn) -> dict[str, Any]:
    from ...agents.knowledge_planner import verify_citations

    return await asyncio.to_thread(
        verify_citations,
        knowledge_store(),
        [item.model_dump() for item in payload.citations],
    )


@router.post("/review", response_model=KnowledgeReviewOut, summary="知识包准入审查")
async def review(payload: KnowledgeReviewBatchIn) -> dict[str, Any]:
    """给准备入库的知识包做准入审查。

    门禁跟「发送门禁」同一思路：判定发生在入库之前，不通过就不许进。
    这里只做判定、不写盘——写盘走 ``scripts/ingest_knowledge_packs.py``，
    那一侧同样会调这套规则，两边不会出现「接口说合格、脚本说不合格」。

    只判定不写盘，所以前端可以随时拿现有知识包问一遍「这份还合不合格」，
    页面上的准入标记才是真的过了审，而不是前端自己写死的。
    """
    from ...services.knowledge_review import review_batch

    packs = [item.model_dump() for item in payload.packs]
    return await asyncio.to_thread(review_batch, packs)
