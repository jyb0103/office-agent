"""工具注册表 / 子智能体 / 技能 / 文档小节抽取 单元测试。"""

from __future__ import annotations

from app.agents.runtime import load_skills
from app.subagents.registry import REGISTRY as SUBAGENTS
from app.tools.builtin.doc import _build_sections, _data_points, _split_sections
from app.tools.registry import REGISTRY, build_schema

BASE_TOOLS = {
    "file.list",
    "file.read",
    "file.delete",
    "doc.generate_report",
    "code.run_python",
    "todo.write",
    "todo.list",
}

# 高风险工具：执行前需人工审批
HIGH_RISK_TOOLS = {"doc.generate_report", "file.delete", "code.run_python"}


def test_base_tools_registered_with_risk():
    assert set(REGISTRY.names()) >= BASE_TOOLS
    assert REGISTRY.get("doc.generate_report") is not None
    assert REGISTRY.get("doc.generate_report").risk.value == "high"
    assert REGISTRY.get("file.read").risk.value == "low"
    assert REGISTRY.get("file.delete").risk.value == "high"


def test_high_risk_tools_require_approval_by_default():
    """高风险工具的 requires_approval_default 必须为 True。"""
    for name in HIGH_RISK_TOOLS:
        spec = REGISTRY.get(name)
        assert spec is not None, f"{name} 未注册"
        assert spec.requires_approval_default is True, f"{name} 应默认需要审批"


def test_add_tool_without_touching_core():
    def echo(ctx, text: str, times: int = 1) -> dict:
        return {"text": text * times, "_summary": "已回显"}

    REGISTRY.register("test.echo", "回显文本（扩展点测试）", risk="low")(echo)
    try:
        spec = REGISTRY.get("test.echo")
        assert spec is not None
        properties = spec.schema["properties"]
        assert properties["text"] == {"type": "string"}
        assert properties["times"]["type"] == "integer"
        assert spec.schema["required"] == ["text"]
        assert "ctx" not in properties
    finally:
        REGISTRY.remove("test.echo")
    assert "test.echo" not in REGISTRY.names()


def test_schema_infers_types_from_future_annotations():
    def sample(ctx, text: str, count: int, flag: bool = False) -> dict:
        return {}

    schema = build_schema(sample)
    assert schema["properties"]["count"]["type"] == "integer"
    assert schema["properties"]["flag"]["type"] == "boolean"
    assert schema["required"] == ["text", "count"]


def test_approval_rules_intersect_high_risk():
    assert REGISTRY.approval_tools({"doc.generate_report"}) == ["doc.generate_report"]
    assert REGISTRY.approval_tools({"file.read"}) == []
    assert REGISTRY.approval_tools(set()) == []


def test_subagents_one_impl_two_placeholders():
    names = {spec.name: spec for spec in SUBAGENTS.all()}
    assert names["doc_agent"].status == "implemented"
    assert names["doc_agent"].tools == ["file.read", "doc.generate_report"]
    for name in ("sheet_agent", "research_agent"):
        assert names[name].status == "placeholder"
        assert names[name].tools == []


def test_skills_loaded_with_frontmatter():
    skills = load_skills()
    assert "weekly-report" in skills
    skill = skills["weekly-report"]
    assert skill.enabled is True
    assert "周报" in skill.triggers
    assert "来源引用" in skill.content


# ---------- 文档小节抽取 ----------
WEEKLY = """会议记录
时间：2026-10-20 14:00
参会人员：张三、李四
一、本周进展
工作台原型完成三栏布局与 SSE 流式渲染。
Agent 主链路联调通过，覆盖 12 个接口。
二、关键数据
周报生成耗时 1.1 秒，DOCX 平均 37KB。
三、风险与问题
前端在 1024px 以下右栏抽屉有闪烁风险。
四、下周计划
完成真实模型错误降级验证。"""


def sections(text: str, template: str = "weekly") -> dict[str, list[str]]:
    return {
        section["heading"]: section["paragraphs"]
        for section in _build_sections(
            template, text, [{"filename": "会议记录.docx", "text": text}], ""
        )
    }


def test_split_numbering_variants():
    variants = [
        WEEKLY,
        "1. 本周进展\n完成登录联调。\n2. 关键数据\n覆盖 12 个接口。\n3. 风险与问题\n延期 2 天。\n4. 下周计划\n完成压测。",
        "（一）本周进展\n完成登录联调。\n（二）关键数据\n覆盖 12 个接口。\n（三）风险与问题\n延期 2 天。\n（四）下周计划\n完成压测。",
        "## 一、本周进展\n完成登录联调。\n## 二、关键数据\n覆盖 12 个接口。\n## 三、风险与问题\n延期 2 天。\n## 四、下周计划\n完成压测。",
    ]
    for text in variants:
        parts, _preamble = _split_sections(text)
        assert {"progress", "data", "risk", "plan"} <= set(parts)
        assert "完成" in parts["progress"]


def test_weekly_sections_do_not_bleed():
    parsed = sections(WEEKLY)
    progress = parsed["本周进展"]
    plan = parsed["下周计划"]
    data = parsed["关键数据"]
    assert any("工作台原型" in line for line in progress)
    assert not any("完成真实模型错误降级验证" in line for line in progress)
    assert any("完成真实模型错误降级验证" in line for line in plan)
    assert not any("工作台原型" in line for line in plan)
    assert any("37KB" in line for line in data)
    assert not any("时间" in line or "参会" in line for line in data)


def test_summary_uses_first_two_progress_sentences():
    summary = sections(WEEKLY)["摘要"][0]
    assert "工作台原型" in summary
    assert "Agent 主链路" in summary
    assert "真实模型错误降级验证" not in summary
    assert "。；" not in summary


def test_meeting_sections():
    text = (
        "会议纪要\n时间：2026-10-20\n一、议题与讨论\n讨论周报模板与审批流程。\n"
        "二、结论与待办\n下周一评审周报模板。"
    )
    parsed = sections(text, "meeting")
    assert any("周报模板" in line for line in parsed["议题与讨论"])
    assert not any("下周一评审" in line for line in parsed["议题与讨论"])
    assert any("下周一评审" in line for line in parsed["结论与待办"])


def test_no_headings_keeps_global_fallback():
    text = "本周完成登录联调，覆盖 12 个接口。\n风险：支付延期 2 天。\n下周计划完成压测。"
    assert _split_sections(text)[0] == {}
    parsed = sections(text)
    assert any("登录联调" in line for line in parsed["本周进展"])
    assert any("支付延期" in line for line in parsed["风险与问题"])
    assert any("压测" in line for line in parsed["下周计划"])


def test_data_points_skip_headers():
    assert _data_points("时间：2030-01-01 14:00\n参会人员：3 人\n周报耗时 1.1 秒。") == [
        "周报耗时 1.1 秒。"
    ]


def test_todo_write_empty_plan_is_not_error():
    from types import SimpleNamespace

    ctx = SimpleNamespace(todos=[{"id": "t1", "content": "x", "status": "pending"}])
    result = REGISTRY.get("todo.write").handler(ctx, [])
    assert result["ok"] is True
    assert result["_summary"] == "计划为空，已忽略"
    assert result["todos"] == ctx.todos
