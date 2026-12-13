"""知识库 P1：search / outline / open / find 的回归测试。"""

from __future__ import annotations

import json
from pathlib import Path

from app.domain.knowledge_store import KnowledgeStore


def _write_corpus(path: Path) -> None:
    entries = [
        {
            "id": "K001",
            "sha": "sha-a1",
            "doc_id": "D-A",
            "version": "v1",
            "source": "制度/报销.md",
            "section": "差旅报销",
            "text": "差旅报销需要发票，金额超过 500 元要附审批单。",
            "kind": "document",
            "tags": ["制度", "财务"],
            "updated_at": "2026-11-01",
            "start": 0,
        },
        {
            "id": "K002",
            "sha": "sha-a2",
            "doc_id": "D-A",
            "version": "v1",
            "source": "制度/报销.md",
            "section": "打车报销",
            "text": "打车报销上限为 120 元，超出部分自理。",
            "kind": "document",
            "tags": ["制度", "财务"],
            "updated_at": "2026-11-01",
            "start": 42,
        },
        {
            "id": "K003",
            "sha": "sha-b1",
            "doc_id": "D-B",
            "version": "v2",
            "source": "表格/预算.csv",
            "section": "预算表",
            "text": "部门,预算\n研发,1000\n市场,800",
            "kind": "spreadsheet",
            "collection": "policy",
            "tags": ["财务"],
            "updated_at": "2026-11-02",
            "start": 0,
        },
    ]
    path.write_text(
        "\n".join(json.dumps(entry, ensure_ascii=False) for entry in entries) + "\n",
        encoding="utf-8",
    )


def _store(tmp_path: Path) -> KnowledgeStore:
    path = tmp_path / "corpus.jsonl"
    _write_corpus(path)
    return KnowledgeStore(path)


def test_search_returns_citation_and_locator(tmp_path: Path) -> None:
    result = _store(tmp_path).search("差旅报销", top_k=3)
    assert result["level"] in {"strong", "weak"}
    hit = result["hits"][0]
    assert hit["id"] == "K001"
    assert hit["doc_id"] == "D-A"
    assert hit["version"] == "v1"
    assert hit["locator"] == {
        "file": "制度/报销.md",
        "section": "差旅报销",
        "block": 1,
        "start": 0,
    }
    assert "K001" in hit["citation"]
    assert "报销.md" in hit["citation"]


def test_outline_groups_sections_by_document(tmp_path: Path) -> None:
    result = _store(tmp_path).outline()
    assert result["total_documents"] == 2
    assert result["total_chunks"] == 3
    first = next(doc for doc in result["documents"] if doc["doc_id"] == "D-A")
    assert first["chunks"] == 2
    assert [section["section"] for section in first["sections"]] == ["差旅报销", "打车报销"]


def test_latest_version_hides_stale_chunks(tmp_path: Path) -> None:
    path = tmp_path / "corpus.jsonl"
    entries = [
        {
            "id": "K-OLD",
            "sha": "old",
            "doc_id": "D-VER",
            "version": "v1",
            "source": "制度/版本.md",
            "section": "旧条款",
            "text": "旧版：报销上限 500 元。",
            "updated_at": "2026-10-01",
            "start": 0,
        },
        {
            "id": "K-NEW-1",
            "sha": "new1",
            "doc_id": "D-VER",
            "version": "v2",
            "source": "制度/版本.md",
            "section": "新条款",
            "text": "新版：报销上限 800 元。",
            "updated_at": "2026-11-01",
            "start": 0,
        },
        {
            "id": "K-NEW-2",
            "sha": "new2",
            "doc_id": "D-VER",
            "version": "v2",
            "source": "制度/版本.md",
            "section": "新条款补充",
            "text": "新版补充：需要发票。",
            "updated_at": "2026-11-01",
            "start": 12,
        },
    ]
    path.write_text("\n".join(json.dumps(item, ensure_ascii=False) for item in entries), encoding="utf-8")
    store = KnowledgeStore(path)
    assert store.search("报销上限")["hits"][0]["version"] == "v2"
    assert all(hit["version"] != "v1" for hit in store.search("")["hits"])
    outline = store.outline()
    assert outline["documents"][0]["chunks"] == 2
    assert outline["documents"][0]["sections"][0]["chunks"] == ["K-NEW-1"]
    assert outline["documents"][0]["sections"][1]["chunks"] == ["K-NEW-2"]


def test_open_reads_full_chunk_and_truncates(tmp_path: Path) -> None:
    store = _store(tmp_path)
    result = store.open("K002", max_chars=5)
    assert result is not None
    assert result["text"] == "打车报销上"
    assert result["chars"] == len("打车报销上限为 120 元，超出部分自理。")
    assert result["truncated"] is True
    assert result["hit"]["citation"].startswith("[K002]")
    assert store.open("missing") is None


def test_open_locator_resolves_doc_section_and_block(tmp_path: Path) -> None:
    store = _store(tmp_path)
    result = store.open_locator("D-A", section="打车报销", block=2, max_chars=200)
    assert result is not None
    assert result["hit"]["id"] == "K002"
    assert result["hit"]["locator"]["start"] == 42
    assert store.open_locator("D-A", start=999) is None


def test_find_is_literal_and_can_scope_to_source(tmp_path: Path) -> None:
    store = _store(tmp_path)
    result = store.find("120", source="制度/报销.md")
    assert result["total"] == 1
    assert result["matches"][0]["id"] == "K002"
    assert result["matches"][0]["match"] == "120"
    assert "120" in result["matches"][0]["context"]
    assert store.find("A-1001")["matches"] == []


def test_search_can_filter_by_kind_and_tag(tmp_path: Path) -> None:
    store = _store(tmp_path)
    spreadsheet = store.search("预算", kind="spreadsheet")
    assert [hit["id"] for hit in spreadsheet["hits"]] == ["K003"]
    tagged = store.search("预算", tag="制度")
    assert tagged["hits"] == []
    assert store.search("", source="制度/报销.md")["matched"] == 2


def test_collection_is_a_first_class_scope(tmp_path: Path) -> None:
    store = _store(tmp_path)
    assert store.collections() == [
        {"name": "policy", "documents": 1, "chunks": 1},
        {"name": "project", "documents": 1, "chunks": 2},
    ]
    assert [doc["doc_id"] for doc in store.documents("policy")] == ["D-B"]
    assert store.outline(collection="policy")["total_documents"] == 1
    assert [hit["id"] for hit in store.search("预算", collection="policy")["hits"]] == ["K003"]
    assert store.search("预算", collection="project")["hits"] == []
    assert store.find("1000", collection="policy")["total"] == 1


def test_stats_counts_documents_and_chunks(tmp_path: Path) -> None:
    stats = _store(tmp_path).stats()
    assert stats["blocks"] == 3
    assert stats["documents"] == 2
    assert stats["updatedAt"] == "2026-11-02"
    assert "spreadsheet" in stats["kinds"]
