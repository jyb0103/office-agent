"""知识库 Agent 工具：知识域发现与限定检索。"""

from __future__ import annotations

import json
from pathlib import Path

from app.domain.knowledge_store import knowledge_store
from app.tools.builtin.knowledge import knowledge_collections, knowledge_search


def _write_corpus(path: Path) -> None:
    entries = [
        {
            "id": "K-PROJECT",
            "doc_id": "D-PROJECT",
            "version": "v1",
            "source": "项目/周报.md",
            "section": "本周进展",
            "text": "本周完成了知识库检索。",
            "kind": "document",
            "collection": "project",
            "tags": ["项目"],
            "updated_at": "2026-11-01",
        },
        {
            "id": "K-POLICY",
            "doc_id": "D-POLICY",
            "version": "v1",
            "source": "制度/报销.md",
            "section": "差旅报销",
            "text": "差旅报销需要发票。",
            "kind": "document",
            "collection": "policy",
            "tags": ["制度"],
            "updated_at": "2026-11-02",
        },
    ]
    path.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in entries) + "\n",
        encoding="utf-8",
    )


def test_collections_tool_lists_domains(tmp_path: Path) -> None:
    store = knowledge_store()
    corpus = tmp_path / "corpus.jsonl"
    _write_corpus(corpus)
    old_path = store.path
    store.path = corpus
    store._stamp = None
    store._index = None
    try:
        result = knowledge_collections(None)  # type: ignore[arg-type]
        assert result["ok"] is True
        assert result["collections"] == [
            {"name": "policy", "documents": 1, "chunks": 1},
            {"name": "project", "documents": 1, "chunks": 1},
        ]
    finally:
        store.path = old_path
        store._stamp = None
        store._index = None


def test_search_tool_scopes_to_collection(tmp_path: Path) -> None:
    store = knowledge_store()
    corpus = tmp_path / "corpus.jsonl"
    _write_corpus(corpus)
    old_path = store.path
    store.path = corpus
    store._stamp = None
    store._index = None
    try:
        result = knowledge_search(
            None,  # type: ignore[arg-type]
            "报销",
            collection="policy",
        )
        assert result["ok"] is True
        assert [hit["id"] for hit in result["hits"]] == ["K-POLICY"]
    finally:
        store.path = old_path
        store._stamp = None
        store._index = None
