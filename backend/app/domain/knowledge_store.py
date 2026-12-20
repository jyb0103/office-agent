"""知识库检索服务：持久化语料 → 可检索索引，页面与 Agent 工具共用一条链。

语料是 scripts/ingest_knowledge.py 灌进来的 ``DATA_ROOT/data/knowledge/corpus.jsonl``，
每行一个片段。索引按文件 mtime + size 缓存，加书之后下一次请求自动重建。

这一层按《企业知识库主流方案研究与 Office-Agent 知识库设计》的 P1 做三件事：
1. 片段带 ``doc_id``、``version``、``locator``，命中即可回引到原文位置；
2. 除 ``search`` 外提供 ``outline`` / ``open`` / ``find``，让 Agent 先看目录、
   再精读、精确查，不再只能一次性召回；
3. 检索范围可按来源、类型、标签过滤，为后续 ACL / 多库预留同一入口。

规模边界（写清楚，别把这一层误当成「海量」已完成）：
当前是内存 BM25（domain/rag.py），几万块以内够用；到十万 / 百万级要换成
FTS5 / 向量服务 + embedding / rerank，但 ``search()`` 的返回形状不变，
上层页面和 knowledge.search 工具都不用改——这就是留给后续大规模化的接口。
"""

from __future__ import annotations

import hashlib
import json
import threading
import time
from collections import Counter
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from ..core.config import DATA_ROOT
from .knowledge_titles import readable_doc
from .rag import Block, Index, format_passages, match_level

CORPUS_PATH = DATA_ROOT / "data" / "knowledge" / "corpus.jsonl"
MAX_OPEN_CHARS = 8000
MAX_FIND_LIMIT = 50


def _doc_id(source: str) -> str:
    return f"D{hashlib.sha256(source.encode('utf-8')).hexdigest()[:12]}"


@dataclass(frozen=True)
class Passage:
    id: str
    doc_id: str
    source: str
    section: str
    text: str
    kind: str
    tags: tuple[str, ...]
    updated_at: str
    version: str
    chunk_index: int
    start: int
    collection: str = "project"
    doc_type: str = ""
    lang: str = ""
    template: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_block(self) -> Block:
        return Block(
            id=self.id,
            file=self.source,
            seq=self.chunk_index + 1,
            heading=self.section,
            text=self.text,
            start=self.start,
        )

    @property
    def locator(self) -> dict[str, Any]:
        """引用定位：文件 + 章节 + 块号 + 字符起点。

        没有页 / 单元格坐标时先退回块级定位；比只给文件名强，生成引用
        时至少能跳回这一块。后续接 docx / pdf 解析器时可以在这里补 page。
        """
        return {
            "file": self.source,
            "section": self.section,
            "block": self.chunk_index + 1,
            "start": self.start,
        }


@dataclass(frozen=True)
class Document:
    doc_id: str
    source: str
    title: str
    kind: str
    tags: tuple[str, ...]
    updated_at: str
    version: str
    chunk_count: int
    chars: int
    collection: str = "project"
    doc_type: str = ""
    lang: str = ""
    template: str = ""


class KnowledgeStore:
    """只读语料库；写入一律走灌入脚本，避免运行中的请求改动语料。"""

    def __init__(self, path: Path = CORPUS_PATH) -> None:
        self.path = path
        self._stamp: tuple[int, int] | None = None
        self._passages: list[Passage] = []
        self._by_id: dict[str, Passage] = {}
        self._documents: dict[str, Document] = {}
        self._index: Index | None = None
        self._filtered_indexes: dict[tuple[str, str, str, str, str, str, str], Index] = {}
        # 接口层会把检索/审查放进线程池执行（见 api/v1/knowledge.py），
        # 懒加载与过滤索引缓存需要在并发线程下串行化。
        self._lock = threading.RLock()

    def _stamp_of(self) -> tuple[int, int]:
        try:
            stat = self.path.stat()
        except OSError:
            return (0, 0)
        return (stat.st_mtime_ns, stat.st_size)

    def _load(self) -> None:
        with self._lock:
            self._load_unlocked()

    def _load_unlocked(self) -> None:
        stamp = self._stamp_of()
        if self._index is not None and self._stamp == stamp:
            return

        passages: list[Passage] = []
        counters: Counter[str] = Counter()
        if self.path.is_file():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    raw = json.loads(line)
                except ValueError:
                    continue
                source = str(raw.get("source") or "")
                if not source:
                    continue
                chunk_index = counters[source]
                counters[source] += 1
                start = raw.get("start", 0)
                try:
                    start = int(start)
                except (TypeError, ValueError):
                    start = 0
                version = str(raw.get("version") or "")
                passages.append(
                    Passage(
                        id=str(raw.get("id") or ""),
                        doc_id=str(raw.get("doc_id") or _doc_id(source)),
                        source=source,
                        section=str(raw.get("section") or ""),
                        text=str(raw.get("text") or ""),
                        kind=str(raw.get("kind") or "document"),
                        tags=tuple(str(tag) for tag in (raw.get("tags") or [])),
                        updated_at=str(raw.get("updated_at") or ""),
                        version=version,
                        chunk_index=chunk_index,
                        start=start,
                        collection=str(raw.get("collection") or "project"),
                        doc_type=str(raw.get("doc_type") or ""),
                        lang=str(raw.get("lang") or ""),
                        template=str(raw.get("template") or ""),
                        metadata=dict(raw.get("metadata") or {}),
                    )
                )

        # 同一文档被重灌后，旧版本片段仍留在 corpus 里做快照；检索只认最新版，
        # 否则旧制度会和现行制度一起被召回。只有显式 doc 版本才参与过滤：
        # 老语料没有 version 字段，不能拿每个 chunk 的 sha 当版本，否则一份文档
        # 会被误删到只剩一块。
        latest: dict[str, tuple[str, str]] = {}
        versioned_docs: set[str] = set()
        for passage in passages:
            if passage.version:
                versioned_docs.add(passage.doc_id)
                key = (passage.updated_at, passage.version)
                if passage.doc_id not in latest or key > latest[passage.doc_id]:
                    latest[passage.doc_id] = key
        passages = [
            passage
            for passage in passages
            if passage.doc_id not in versioned_docs
            or latest.get(passage.doc_id) == (passage.updated_at, passage.version)
        ]
        # 过滤旧版后重新编号，引用里的「第几块」才对应当前版本，而不是历史累积值。
        indexes: dict[str, int] = {}
        normalized: list[Passage] = []
        for passage in passages:
            index = indexes.get(passage.doc_id, 0)
            indexes[passage.doc_id] = index + 1
            normalized.append(replace(passage, chunk_index=index))
        passages = normalized

        docs: dict[str, Document] = {}
        for passage in passages:
            current = docs.get(passage.doc_id)
            if current is None:
                docs[passage.doc_id] = Document(
                    doc_id=passage.doc_id,
                    source=passage.source,
                    title=Path(passage.source).name or passage.source,
                    kind=passage.kind,
                    tags=passage.tags,
                    updated_at=passage.updated_at,
                    version=passage.version,
                    chunk_count=1,
                    chars=len(passage.text),
                    collection=passage.collection,
                    doc_type=passage.doc_type,
                    lang=passage.lang,
                    template=passage.template,
                )
                continue
            docs[passage.doc_id] = Document(
                doc_id=current.doc_id,
                source=current.source,
                title=current.title,
                kind=current.kind,
                tags=tuple(dict.fromkeys((*current.tags, *passage.tags))),
                updated_at=max(current.updated_at, passage.updated_at),
                # 版本跟最新更新走，而不是字符串 max，避免 v9 / v10 排错
                version=passage.version
                if passage.updated_at >= current.updated_at
                else current.version,
                chunk_count=current.chunk_count + 1,
                chars=current.chars + len(passage.text),
                collection=current.collection,
                doc_type=current.doc_type or passage.doc_type,
                lang=current.lang or passage.lang,
                template=current.template or passage.template,
            )

        self._passages = passages
        self._by_id = {passage.id: passage for passage in passages if passage.id}
        self._documents = docs
        self._index = Index([passage.to_block() for passage in passages])
        self._filtered_indexes = {}
        self._stamp = stamp

    def _filtered(
        self,
        source: str = "",
        kind: str = "",
        tag: str = "",
        collection: str = "",
        doc_type: str = "",
        lang: str = "",
        template: str = "",
    ) -> list[Passage]:
        source = source.strip()
        kind = kind.strip()
        tag = tag.strip()
        collection = collection.strip()
        doc_type = doc_type.strip()
        lang = lang.strip().lower()
        template = template.strip()
        return [
            passage
            for passage in self._passages
            if (not source or passage.source == source)
            and (not kind or passage.kind == kind)
            and (not tag or tag in passage.tags)
            and (not collection or passage.collection == collection)
            and (not doc_type or passage.doc_type == doc_type)
            and (not lang or passage.lang.lower() == lang)
            and (not template or passage.template == template)
        ]

    def _index_for(
        self,
        source: str,
        kind: str,
        tag: str,
        collection: str = "",
        doc_type: str = "",
        lang: str = "",
        template: str = "",
    ) -> Index:
        key = (
            source.strip(),
            kind.strip(),
            tag.strip(),
            collection.strip(),
            doc_type.strip(),
            lang.strip().lower(),
            template.strip(),
        )
        with self._lock:
            if not any(key):
                return self._index or Index([])
            index = self._filtered_indexes.get(key)
            if index is None:
                index = Index(
                    [
                        passage.to_block()
                        for passage in self._filtered(
                            source,
                            kind,
                            tag,
                            collection,
                            doc_type,
                            lang,
                            template,
                        )
                    ]
                )
                self._filtered_indexes[key] = index
            return index

    def _hit(self, passage: Passage, score: float) -> dict[str, Any]:
        section = f"§{passage.section}" if passage.section else f"第 {passage.chunk_index + 1} 块"
        return {
            "id": passage.id,
            "doc_id": passage.doc_id,
            "title": passage.section or Path(passage.source).name or passage.source,
            "source": passage.source,
            "section": passage.section,
            "snippet": passage.text,
            "kind": passage.kind,
            "tags": list(passage.tags),
            "collection": passage.collection,
            "doc_type": passage.doc_type,
            "lang": passage.lang,
            "template": passage.template,
            "metadata": dict(passage.metadata),
            "score": round(score, 4),
            "updatedAt": passage.updated_at,
            "version": passage.version,
            "locator": passage.locator,
            "citation": f"[{passage.id}] 《{Path(passage.source).name or passage.source}》{section}",
        }

    def stats(self) -> dict[str, Any]:
        self._load()
        return {
            "blocks": len(self._passages),
            "documents": len(self._documents),
            "kinds": sorted({passage.kind for passage in self._passages}),
            "collections": sorted({passage.collection for passage in self._passages}),
            "doc_types": sorted(
                {passage.doc_type for passage in self._passages if passage.doc_type}
            ),
            "languages": sorted({passage.lang for passage in self._passages if passage.lang}),
            "templates": sorted(
                {passage.template for passage in self._passages if passage.template}
            ),
            "tags": sorted({tag for passage in self._passages for tag in passage.tags})[:40],
            "updatedAt": max((passage.updated_at for passage in self._passages), default=""),
        }

    def documents(self, collection: str = "") -> list[dict[str, Any]]:
        self._load()
        collection = collection.strip()
        result: list[dict[str, Any]] = []
        for doc in sorted(self._documents.values(), key=lambda item: item.source):
            if collection and doc.collection != collection:
                continue
            # 给前端一份「普通人看得懂」的描述：文件名只作为位置线索保留，
            # 标题与用途说明另给，前端展示用后者。
            readable = readable_doc(doc.source, doc.kind)
            result.append(
                {
                    "doc_id": doc.doc_id,
                    "source": doc.source,
                    "title": doc.title,
                    "readable_title": readable.title,
                    "summary": readable.summary,
                    "kind": doc.kind,
                    "kind_label": readable.kind_label,
                    "tags": list(doc.tags),
                    "collection": doc.collection,
                    "doc_type": doc.doc_type,
                    "lang": doc.lang,
                    "template": doc.template,
                    "updated_at": doc.updated_at,
                    "version": doc.version,
                    "chunks": doc.chunk_count,
                    "chars": doc.chars,
                }
            )
        return result

    def collections(self) -> list[dict[str, Any]]:
        """知识域清单：新增业务域只需要往 corpus 写入新的 collection，不改检索代码。"""
        self._load()
        counts: Counter[str] = Counter()
        docs: Counter[str] = Counter()
        for passage in self._passages:
            counts[passage.collection] += 1
        for doc in self._documents.values():
            docs[doc.collection] += 1
        return [
            {"name": name, "documents": docs[name], "chunks": counts[name]}
            for name in sorted(counts)
        ]

    def outline(self, source: str = "", collection: str = "") -> dict[str, Any]:
        """文档目录：先让 Agent 知道有哪些资料、每份资料有哪些章节。"""
        self._load()
        collection = collection.strip()
        selected = [
            doc
            for doc in self._documents.values()
            if (not source.strip() or doc.source == source)
            and (not collection or doc.collection == collection)
        ]
        result: list[dict[str, Any]] = []
        for doc in sorted(selected, key=lambda item: item.source):
            sections: dict[str, dict[str, Any]] = {}
            for passage in self._passages:
                if passage.doc_id != doc.doc_id:
                    continue
                key = passage.section or f"第 {passage.chunk_index + 1} 块"
                entry = sections.setdefault(key, {"section": key, "chunks": [], "chars": 0})
                entry["chunks"].append(passage.id)
                entry["chars"] += len(passage.text)
            result.append(
                {
                    "doc_id": doc.doc_id,
                    "source": doc.source,
                    "title": doc.title,
                    "kind": doc.kind,
                    "collection": doc.collection,
                    "doc_type": doc.doc_type,
                    "lang": doc.lang,
                    "template": doc.template,
                    "version": doc.version,
                    "updated_at": doc.updated_at,
                    "chunks": doc.chunk_count,
                    "sections": list(sections.values()),
                }
            )
        return {
            "documents": result,
            "total_documents": len(result),
            "total_chunks": sum(doc["chunks"] for doc in result),
        }

    def open(self, chunk_id: str, max_chars: int = 2000) -> dict[str, Any] | None:
        """按片段 ID 打开原文；和 search 的 snippet 分开，避免精读时重新召回。"""
        self._load()
        passage = self._by_id.get(chunk_id)
        if passage is None:
            return None
        return self._open_passage(passage, max_chars)

    def find_chunk(
        self,
        doc_id: str = "",
        section: str = "",
        block: int = 0,
        start: int | None = None,
    ) -> Passage | None:
        """按文档 + 章节 / 块号 / 字符起点定位片段，供只有 locator 的工具使用。"""
        self._load()
        doc_id = doc_id.strip()
        section = section.strip()
        for passage in self._passages:
            if doc_id and passage.doc_id != doc_id:
                continue
            if section and passage.section != section:
                continue
            if block > 0 and passage.chunk_index != block - 1:
                continue
            if start is not None and passage.start != start:
                continue
            return passage
        return None

    def open_locator(
        self,
        doc_id: str,
        section: str = "",
        block: int = 0,
        start: int | None = None,
        max_chars: int = 2000,
    ) -> dict[str, Any] | None:
        passage = self.find_chunk(doc_id, section=section, block=block, start=start)
        if passage is None:
            return None
        return self._open_passage(passage, max_chars)

    def _open_passage(self, passage: Passage, max_chars: int) -> dict[str, Any]:
        limit = max(1, min(int(max_chars), MAX_OPEN_CHARS))
        text = passage.text[:limit]
        return {
            "hit": self._hit(passage, 0.0),
            "text": text,
            "truncated": len(passage.text) > limit,
            "chars": len(passage.text),
        }

    def find(
        self,
        pattern: str,
        source: str = "",
        limit: int = 20,
        collection: str = "",
        doc_type: str = "",
        lang: str = "",
        template: str = "",
    ) -> dict[str, Any]:
        """字面精确查找：编号、金额、人名这类查询不依赖语义召回。"""
        self._load()
        needle = pattern.strip()
        if not needle:
            return {"pattern": pattern, "matches": [], "total": 0}
        limit = max(1, min(int(limit), MAX_FIND_LIMIT))
        matches: list[dict[str, Any]] = []
        total = 0
        lowered = needle.casefold()
        for passage in self._passages:
            if source.strip() and passage.source != source.strip():
                continue
            if collection.strip() and passage.collection != collection.strip():
                continue
            if doc_type.strip() and passage.doc_type != doc_type.strip():
                continue
            if lang.strip() and passage.lang.lower() != lang.strip().lower():
                continue
            if template.strip() and passage.template != template.strip():
                continue
            haystack = passage.text.casefold()
            index = haystack.find(lowered)
            if index < 0:
                continue
            total += 1
            if len(matches) >= limit:
                continue
            context = passage.text[max(0, index - 60) : index + len(needle) + 60].replace("\n", " ")
            matches.append(
                {
                    **self._hit(passage, 0.0),
                    "match": passage.text[index : index + len(needle)],
                    "context": context.strip(),
                }
            )
        return {"pattern": pattern, "matches": matches, "total": total}

    def search(
        self,
        query: str,
        top_k: int = 8,
        source: str = "",
        kind: str = "",
        tag: str = "",
        collection: str = "",
        doc_type: str = "",
        lang: str = "",
        template: str = "",
    ) -> dict[str, Any]:
        started = time.perf_counter()
        self._load()
        index = self._index_for(source, kind, tag, collection, doc_type, lang, template)
        limit = max(1, min(top_k, 50))
        filtered = self._filtered(source, kind, tag, collection, doc_type, lang, template)
        by_id = {passage.id: passage for passage in filtered}

        # 空查询 = 浏览书架（前 N 块），不假装是「检索命中」
        if not query.strip():
            hits = [self._hit(passage, 0.0) for passage in filtered[:limit]]
            return {
                "hits": hits,
                "total": len(self._passages),
                "matched": len(filtered),
                "level": "browsing",
                "tookMs": round((time.perf_counter() - started) * 1000, 2),
                "passages": "",
            }

        ranked = index.search(query, top_k=limit)
        hits = [
            self._hit(by_id[hit.block.id], hit.score) for hit in ranked if hit.block.id in by_id
        ]
        return {
            "hits": hits,
            "total": len(self._passages),
            "matched": len(ranked),
            "level": match_level(ranked),
            "tookMs": round((time.perf_counter() - started) * 1000, 2),
            "passages": format_passages(ranked, len(filtered), match_level(ranked))
            if ranked
            else "",
        }


_STORE = KnowledgeStore()


def knowledge_store() -> KnowledgeStore:
    return _STORE
