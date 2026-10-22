"""扩展点用例：工具注册表 / 审批策略 / 子智能体声明 / 文件解析。"""

from __future__ import annotations

import pytest

from backend.engine.parsing import ParseError, parse_bytes
from backend.subagents.registry import SUBAGENTS, load_subagents
from backend.tools.registry import TOOLS, approval_tools, build_schema, tool


BASE_TOOLS = {
    "file.list",
    "file.read",
    "doc.generate_report",
    "todo.write",
    "todo.list",
    "mail.send",
}


def test_base_tools_registered():
    assert BASE_TOOLS <= set(TOOLS)
    assert TOOLS["mail.send"].risk == "high"
    assert TOOLS["file.read"].risk == "low"
    assert all(spec.description for spec in TOOLS.values())


def test_add_tool_without_touching_main_flow():
    before = set(TOOLS)

    @tool("test.echo", "回显文本（扩展点测试）", risk="low")
    def echo(ctx, text: str, times: int = 1) -> dict:
        return {"text": text * times, "_summary": "已回显"}

    try:
        assert "test.echo" in TOOLS
        schema = TOOLS["test.echo"].schema
        assert schema["type"] == "object"
        assert schema["properties"]["text"] == {"type": "string"}
        assert schema["properties"]["times"]["type"] == "integer"
        assert schema["required"] == ["text"]
        # ctx 不应出现在 schema 里
        assert "ctx" not in schema["properties"]
    finally:
        TOOLS.pop("test.echo", None)
    assert set(TOOLS) == before


def test_schema_skips_context_and_marks_required():
    def sample(ctx, a: str, b: int = 2):
        pass

    schema = build_schema(sample)
    assert set(schema["properties"]) == {"a", "b"}
    assert schema["required"] == ["a"]


def test_approval_rules_intersect_risk():
    assert approval_tools({"mail.send"}) == ["mail.send"]
    # low 风险工具即使写进规则也不审批
    assert approval_tools({"file.read"}) == []
    # 未配置则不审批
    assert approval_tools(set()) == []


def test_invalid_risk_rejected():
    with pytest.raises(ValueError):

        @tool("test.bad", "bad", risk="unknown")
        def bad(ctx):
            return {}


def test_subagents_one_impl_two_placeholders():
    load_subagents()
    assert SUBAGENTS["doc_agent"].status == "implemented"
    assert SUBAGENTS["doc_agent"].tools == ["file.read", "doc.generate_report"]
    for name in ("sheet_agent", "research_agent"):
        assert SUBAGENTS[name].status == "placeholder"
        assert SUBAGENTS[name].tools == []
        assert SUBAGENTS[name].runner is not None


def test_parse_txt_and_csv():
    assert parse_bytes("本周完成 3 项。".encode("gb18030"), ".txt") == "本周完成 3 项。"
    assert "姓名 | 进度" in parse_bytes("姓名,进度\n张三,80%".encode("utf-8"), ".csv")


def test_parse_unsupported_and_empty():
    with pytest.raises(ParseError):
        parse_bytes(b"x", ".exe")
    with pytest.raises(ParseError):
        parse_bytes(b"", ".txt")
    with pytest.raises(ParseError):
        parse_bytes(b"not a docx", ".docx")
