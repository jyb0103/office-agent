"""知识简报重排：相关性之外要去重，别让同一段规范占满名额。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.agents.knowledge_planner import rerank_hits  # noqa: E402


def _hit(chunk_id: str, text: str, score: float, title: str = "") -> dict:
    return {
        "id": chunk_id,
        "title": title,
        "section": "",
        "snippet": text,
        "score": score,
    }


def test_near_duplicate_is_pushed_down() -> None:
    hits = [
        _hit("A", "参考文献用 GB/T 7714 著录，作者、题名、出处、年份齐全", 10.0),
        _hit("B", "参考文献用 GB/T 7714 著录，作者、题名、出处、年份要齐全", 9.8),
        _hit("C", "摘要控制在 300 字以内，关键词三到五个，英文摘要与中文对应", 6.0),
    ]
    ranked = rerank_hits(hits, ["参考文献 著录格式", "摘要 字数"], limit=2)
    ids = [item["id"] for item in ranked]
    assert ids[0] == "A"
    assert "C" in ids
    assert "B" not in ids


def test_title_match_beats_body_only() -> None:
    hits = [
        _hit("body", "正文里顺带提到一次参考文献，但没有讲格式", 7.0, "附录"),
        _hit("title", "本节讲格式", 6.8, "参考文献"),
    ]
    ranked = rerank_hits(hits, ["参考文献 格式"], limit=1)
    assert ranked[0]["id"] == "title"


def test_empty_input() -> None:
    assert rerank_hits([], ["x"]) == []
