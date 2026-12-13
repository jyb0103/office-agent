"""能力地图与专题包读取：地图要能自动列出边界，包要真能打开。"""

from __future__ import annotations

import json
from pathlib import Path

from app.domain.skill_router import register_provider
from app.services import capability_catalog
from app.tools.builtin.knowledge import knowledge_pack


def _write_pack(directory: Path, pack_id: str = "KB-TEST-01") -> None:
    data = {
        "id": pack_id,
        "title": "测试专题：从模板到成稿",
        "category": "测试专题",
        "summary": "把测试素材整理成文档。",
        "scope": {"solves": "整理测试素材", "notFor": "真实业务判断"},
        "audience": "测试",
        "updatedAt": "2026-12-07",
        "readMinutes": 3,
        "tags": ["测试", "模板"],
        "sections": [
            {
                "id": "one",
                "heading": "1. 先看素材",
                "body": ["先读用户素材的字段，再决定用哪张表。"],
                "bullets": ["对不上的补一列"],
            },
            {
                "id": "two",
                "heading": "2. 再成稿",
                "body": ["按素材结构组织章节。"],
                "bullets": [],
            },
        ],
        "sources": [
            {"title": "示例来源", "publisher": "测试", "url": "https://example.com", "note": "", "origin": "cn"}
        ],
        "resources": [
            {
                "name": "测试参数表",
                "filename": "测试参数表.csv",
                "description": "两列示例",
                "content": "# 测试参数表\n\n用法：先对字段，再填。",
                "table": [["字段", "取值"], ["纸张", "A4"]],
            }
        ],
    }
    (directory / f"{pack_id}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def test_pack_tool_lists_opens_and_reads_resource(tmp_path: Path, monkeypatch) -> None:
    _write_pack(tmp_path)
    monkeypatch.setenv("OA_KNOWLEDGE_PACKS_DIR", str(tmp_path))

    listed = knowledge_pack(None)  # type: ignore[arg-type]
    assert listed["ok"] is True
    assert [item["id"] for item in listed["packs"]] == ["KB-TEST-01"]

    found = knowledge_pack(None, query="测试")  # type: ignore[arg-type]
    assert found["ok"] is True
    assert found["packs"][0]["title"].startswith("测试专题")

    opened = knowledge_pack(None, pack_id="KB-TEST-01")  # type: ignore[arg-type]
    assert opened["ok"] is True
    assert "先看素材" in opened["text"]
    assert "对不上的补一列" in opened["text"]
    assert opened["resources"] == ["测试参数表"]

    section = knowledge_pack(None, pack_id="KB-TEST-01", section="two")  # type: ignore[arg-type]
    assert section["ok"] is True
    assert "再成稿" in section["text"]
    assert "先看素材" not in section["text"]

    resource = knowledge_pack(None, pack_id="KB-TEST-01", resource="测试参数表")  # type: ignore[arg-type]
    assert resource["ok"] is True
    assert "A4" in resource["text"]
    assert "用法：先对字段，再填。" in resource["text"]


def test_pack_tool_reports_missing_pack_and_section(tmp_path: Path, monkeypatch) -> None:
    _write_pack(tmp_path)
    monkeypatch.setenv("OA_KNOWLEDGE_PACKS_DIR", str(tmp_path))

    missing = knowledge_pack(None, pack_id="KB-NOPE")  # type: ignore[arg-type]
    assert missing["ok"] is False
    assert "KB-TEST-01" in missing["available_packs"]

    wrong_section = knowledge_pack(None, pack_id="KB-TEST-01", section="不存在")  # type: ignore[arg-type]
    assert wrong_section["ok"] is False
    assert "1. 先看素材" in wrong_section["available_sections"]


def test_capability_map_lists_scope_and_boundaries(tmp_path: Path, monkeypatch) -> None:
    _write_pack(tmp_path)
    monkeypatch.setenv("OA_KNOWLEDGE_PACKS_DIR", str(tmp_path))
    register_provider(
        lambda: [
            {
                "name": "doc-layout",
                "title": "文档排版",
                "description": "Word 文档骨架与字号行距规范",
                "category": "办公文档",
                "enabled": True,
                "triggers": ["排版"],
            },
            {
                "name": "disabled-skill",
                "title": "停用技能",
                "description": "不该出现",
                "category": "办公文档",
                "enabled": False,
                "triggers": [],
            },
        ]
    )
    tools = [
        {"name": "doc.generate_report", "description": "生成报告", "enabled": True, "risk": "high"},
        {"name": "file.read", "description": "读素材", "enabled": True, "risk": "low"},
        {"name": "web.search", "description": "搜公开网页", "enabled": True, "risk": "low"},
        {"name": "mcp.call", "description": "调用外部工具", "enabled": True, "risk": "high"},
    ]
    try:
        text = capability_catalog.build_capability_map(tools, mcp_configured=False)
        assert "能力地图" in text
        assert "KB-TEST-01" in text
        assert "整理测试素材" in text
        assert "真实业务判断" in text
        assert "文档排版（doc-layout" in text
        assert "停用技能" not in text
        assert "文档成稿（doc.*" in text
        assert "公开网页（web.*" in text
        assert "source_tier" in text
        assert "什么时候用" in text
        assert "绝不编内容补空" in text
        assert "mcp.call" not in text
        assert "素材优先" in text
        assert len(text) <= capability_catalog.MAX_MAP_CHARS

        with_mcp = capability_catalog.build_capability_map(tools, mcp_configured=True)
        assert "mcp.call" in with_mcp
    finally:
        register_provider(None)
