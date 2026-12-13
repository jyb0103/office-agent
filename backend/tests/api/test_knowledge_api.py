"""知识库 API 契约：search / outline / open / find / stats 的 P1 形状。"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
from app.domain.knowledge_store import knowledge_store

PREFIX = "/api/v1/knowledge"


def _write_corpus(path: Path) -> None:
    entries = [
        {
            "id": "K101",
            "sha": "sha-101",
            "doc_id": "D-API-A",
            "version": "v3",
            "source": "制度/报销.md",
            "section": "差旅报销",
            "text": "差旅报销需要发票，金额超过 500 元要附审批单。",
            "kind": "document",
            "tags": ["制度", "财务"],
            "updated_at": "2026-11-01",
            "start": 0,
        },
        {
            "id": "K102",
            "sha": "sha-102",
            "doc_id": "D-API-A",
            "version": "v3",
            "source": "制度/报销.md",
            "section": "打车报销",
            "text": "打车报销上限为 120 元。",
            "kind": "document",
            "tags": ["制度", "财务"],
            "updated_at": "2026-11-01",
            "start": 24,
        },
    ]
    path.write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in entries) + "\n",
        encoding="utf-8",
    )


def test_knowledge_api_contract(api_client: httpx.Client, tmp_path: Path) -> None:
    store = knowledge_store()
    corpus = tmp_path / "corpus.jsonl"
    _write_corpus(corpus)
    old_path = store.path
    store.path = corpus
    store._stamp = None
    store._index = None
    try:
        stats = api_client.get(f"{PREFIX}/stats")
        assert stats.status_code == 200
        assert stats.json()["blocks"] == 2
        assert stats.json()["documents"] == 1
        assert stats.json()["collections"] == ["project"]

        collections = api_client.get(f"{PREFIX}/collections")
        assert collections.status_code == 200
        assert collections.json() == [{"name": "project", "documents": 1, "chunks": 2}]

        documents = api_client.get(f"{PREFIX}/documents", params={"collection": "project"})
        assert documents.status_code == 200
        assert documents.json()[0]["collection"] == "project"

        search = api_client.get(f"{PREFIX}/search", params={"q": "差旅报销", "top_k": 2})
        assert search.status_code == 200
        body = search.json()
        assert body["hits"][0]["id"] == "K101"
        assert body["hits"][0]["locator"]["start"] == 0
        assert body["hits"][0]["citation"].startswith("[K101]")

        outline = api_client.get(f"{PREFIX}/outline")
        assert outline.status_code == 200
        assert outline.json()["total_documents"] == 1
        assert outline.json()["documents"][0]["version"] == "v3"

        opened = api_client.get(f"{PREFIX}/open/K102", params={"max_chars": 4})
        assert opened.status_code == 200
        assert opened.json()["text"] == "打车报销"
        assert opened.json()["truncated"] is True
        assert opened.json()["hit"]["citation"].startswith("[K102]")

        found = api_client.get(f"{PREFIX}/find", params={"pattern": "120", "limit": 1})
        assert found.status_code == 200
        assert found.json()["total"] == 1
        assert found.json()["matches"][0]["context"].find("120") >= 0

        missing = api_client.get(f"{PREFIX}/open/not-exist")
        assert missing.status_code == 404
    finally:
        store.path = old_path
        store._stamp = None
        store._index = None
