"""小节抽取用例：带标题素材按节切段、各节不串味；无标题时保持旧兜底。"""

from __future__ import annotations

from backend.tools.doc_tools import _data_points, _split_sections, _build_sections


WEEKLY = """会议记录
时间：2026-10-20 14:00
参会人员：张三、李四
一、本周进展
工作台原型完成三栏布局与 SSE 流式渲染。
Agent 主链路联调通过，覆盖 12 个接口。
文档生成工具支持 weekly/meeting/summary 三种模板。
二、关键数据
周报生成耗时 1.1 秒，DOCX 平均 37KB。
审批拦截率 100%，mock 发件箱新增 5 封测试邮件。
三、风险与问题
前端在 1024px 以下右栏抽屉有闪烁风险。
真实模型接入延期 2 天，可能影响联调。
四、下周计划
完成真实模型错误降级验证。
补齐审计导出脚本与部署文档。"""

NUMBERED = """1. 本周进展
完成登录模块联调。
2. 关键数据
覆盖 12 个接口。
3. 风险与问题
支付联调延期 2 天。
4. 下周计划
完成压测数据复核。"""

BRACKETED = """（一）本周进展
完成登录模块联调。
（二）关键数据
覆盖 12 个接口。
（三）风险与问题
支付联调延期 2 天。
（四）下周计划
完成压测数据复核。"""

MARKDOWN = """## 一、本周进展
完成登录模块联调。
## 二、关键数据
覆盖 12 个接口。
## 三、风险与问题
支付联调延期 2 天。
## 四、下周计划
完成压测数据复核。"""


def sections(text: str, template: str = "weekly") -> dict[str, list[str]]:
    return {
        s["heading"]: s["paragraphs"]
        for s in _build_sections(
            template, text, [{"filename": "会议记录.docx", "text": text}], ""
        )
    }


def test_numbering_variants_split_correctly():
    for text in (WEEKLY, NUMBERED, BRACKETED, MARKDOWN):
        parts, _preamble = _split_sections(text)
        assert {"progress", "data", "risk", "plan"} <= set(parts), text[:20]
        assert "完成" in parts["progress"]
        assert "下周计划" not in parts["progress"]
        if "压测" in text:
            assert "压测" in parts["plan"]
            assert "压测" not in parts["progress"]
        else:
            assert "真实模型错误降级验证" in parts["plan"]
            assert "真实模型错误降级验证" not in parts["progress"]


def test_weekly_sections_do_not_bleed():
    secs = sections(WEEKLY)
    progress = secs["本周进展"]
    plan = secs["下周计划"]
    data = secs["关键数据"]
    risk = secs["风险与问题"]

    assert any("工作台原型" in p for p in progress)
    assert any("Agent 主链路" in p for p in progress)
    assert not any("真实模型错误降级验证" in p for p in progress), "下周计划串进本周进展"
    assert not any("补齐审计导出脚本" in p for p in progress)

    assert any("真实模型错误降级验证" in p for p in plan)
    assert not any("工作台原型" in p for p in plan)

    assert any("37KB" in p or "1.1 秒" in p for p in data)
    assert not any("12 个接口" in p for p in data), "本周进展的句子串进关键数据"
    assert not any("时间" in p or "参会" in p for p in data), "会议抬头混入关键数据"

    assert any("闪烁风险" in p for p in risk)
    assert not any("完成真实模型" in p for p in risk)


def test_summary_uses_first_two_progress_sentences():
    summary = sections(WEEKLY)["摘要"][0]
    assert "工作台原型" in summary
    assert "Agent 主链路" in summary
    assert "真实模型错误降级验证" not in summary
    assert "。；" not in summary, "摘要拼接出现连续标点"


def test_meeting_sections():
    text = """会议纪要
时间：2026-10-20 14:00
一、议题与讨论
讨论周报模板与审批流程。
确认下周演示范围。
二、结论与待办
下周一评审周报模板。"""
    secs = sections(text, "meeting")
    topics = secs["议题与讨论"]
    conclusion = secs["结论与待办"]
    assert any("周报模板" in p for p in topics)
    assert not any("下周一评审" in p for p in topics)
    assert any("下周一评审" in p for p in conclusion)


def test_numbered_list_items_are_not_headings():
    parts, _ = _split_sections("一、本周进展\n1. 完成登录联调。\n2. 修复 3 个缺陷。")
    assert set(parts) == {"progress"}
    assert "完成登录联调" in parts["progress"]
    assert "修复 3 个缺陷" in parts["progress"]


def test_no_headings_keeps_global_fallback():
    text = "本周完成登录联调，覆盖 12 个接口。\n风险：支付延期 2 天。\n下周计划完成压测。"
    parts, _ = _split_sections(text)
    assert parts == {}
    secs = sections(text)
    assert any("登录联调" in p for p in secs["本周进展"])
    assert any("支付延期" in p for p in secs["风险与问题"])
    assert any("压测" in p for p in secs["下周计划"])


def test_data_points_skip_meeting_headers():
    points = _data_points("时间：2026-10-20 14:00\n参会人员：3 人\n周报生成耗时 1.1 秒。")
    assert points == ["周报生成耗时 1.1 秒。"]
