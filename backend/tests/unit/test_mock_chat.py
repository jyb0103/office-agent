"""演示模式的对话兜底：乱码、寒暄、简单问题都要有不同回应，不能只回同一段。"""

from __future__ import annotations

import time
from types import SimpleNamespace

from app.agents.mock_engine import (
    MockEngine,
    _wants_web_demo,
    _web_demo_failure_text,
    _web_demo_query,
    _web_demo_result_text,
)
from app.domain.enums import Risk


def _ctx(message: str) -> SimpleNamespace:
    return SimpleNamespace(message=message, uploads=[])


async def _reply_event_ids(run_id: str) -> set[str]:
    engine = MockEngine(tools=None, approval_tools=[], prompt="")
    ctx = SimpleNamespace(
        run_id=run_id,
        thread_id="th_test",
        degraded=False,
        model="mock-scripted",
        message="你好",
        messages=SimpleNamespace(add=lambda item: None),
    )
    ids: set[str] = set()
    async for item in engine._reply_only(
        ctx, lambda name, **payload: payload, 0, "你好，我在。", time.perf_counter(), 8
    ):
        if item.event == "message.delta":
            ids.add(str(item.data.get("message_id")))
    return ids


def test_reply_message_ids_are_unique_across_runs() -> None:
    import asyncio

    first = asyncio.run(_reply_event_ids("r_first"))
    second = asyncio.run(_reply_event_ids("r_second"))

    assert first and second
    assert first.isdisjoint(second)
    assert all("r_first" in item for item in first)
    assert all("r_second" in item for item in second)


def test_mock_chat_replies_differ_by_input() -> None:
    engine = MockEngine(tools=None, approval_tools=[], prompt="")
    greeting = engine._chat_reply(_ctx("圣诞快乐"))
    gibberish = engine._chat_reply(_ctx("阿斯顿圣诞快乐"))
    noise = engine._chat_reply(_ctx("2121212121"))
    question = engine._chat_reply(_ctx("为什么天是蓝的？"))

    assert "圣诞快乐" in greeting
    assert "阿斯顿圣诞快乐" in gibberish
    assert "随手敲的" in noise
    assert "为什么天是蓝的" in question
    assert len({greeting, gibberish, noise, question}) == 4


def test_mock_chat_understands_praise_insult_and_venting() -> None:
    """夸奖不是「还缺一个动作」，责骂也不该被当成派活。

    这三类话的回应要像人：接住夸奖、先找不满点、给发泄一个低负担的下一步。
    """
    engine = MockEngine(tools=None, approval_tools=[], prompt="")
    praise = engine._chat_reply(_ctx("你很棒"))
    insult = engine._chat_reply(_ctx("你傻逼"))
    vent = engine._chat_reply(_ctx("累死了"))

    assert "谢谢" in praise and "还缺一个明确动作" not in praise
    assert "不辩解" in insult and "还缺一个明确动作" not in insult
    assert "缓" in vent or "不用硬撑" in vent
    assert len({praise, insult, vent}) == 3


def test_mock_praise_with_material_offers_the_unfinished_step() -> None:
    """上文明明有材料，夸奖之后的下一步要落到那份材料上，不能泛泛反问。"""
    engine = MockEngine(tools=None, approval_tools=[], prompt="")
    upload = SimpleNamespace(filename="会议记录.docx")
    ctx = SimpleNamespace(message="你很棒", uploads=[upload])
    reply = engine._chat_reply(ctx)
    assert "谢谢" in reply
    assert "会议记录.docx" in reply


def test_mock_chat_understands_more_social_intents() -> None:
    """除了夸奖/责骂/发泄，感谢、道歉、闲聊、分享、亲近、关心也要各有回应。"""
    engine = MockEngine(tools=None, approval_tools=[], prompt="")
    thanks = engine._chat_reply(_ctx("费心了"))
    apology = engine._chat_reply(_ctx("对不起"))
    smalltalk = engine._chat_reply(_ctx("哈哈"))
    share = engine._chat_reply(_ctx("我今天升职了"))
    affection = engine._chat_reply(_ctx("想你了"))
    support = engine._chat_reply(_ctx("加油"))

    assert "不客气" in thanks
    assert "不用一直道歉" in apology
    assert "这句我接住了" in smalltalk
    assert "听你讲这一段" in share
    assert "记着" in affection
    assert "别把自己绷太紧" in support
    assert len({thanks, apology, smalltalk, share, affection, support}) == 6


def test_mock_read_reply_uses_question_shape_and_material() -> None:
    engine = MockEngine(tools=None, approval_tools=[], prompt="")
    material = "第一章 研究背景。智慧能源系统需要协调源网荷储。第二章 方法。"
    metrics = engine._read_reply(_ctx("这份材料有多少字、几段？"), material)
    summary = engine._read_reply(_ctx("这份材料讲了什么？"), material)

    assert "字" in metrics and "段落" in metrics
    assert "研究背景" in summary
    assert metrics != summary


# ---------------------------------------------------------------------------
# 受控联网：只有明确说“联网搜索 / 查公开网页”才出网；失败不补假内容
# ---------------------------------------------------------------------------


def test_web_demo_triggers_only_on_explicit_web_actions() -> None:
    assert _wants_web_demo("联网搜索 周口师范学院 智慧能源")
    assert _wants_web_demo("帮我查一下公开网页上周口师范学院的通知")
    assert _wants_web_demo("去看看学校官网最新通知")

    assert not _wants_web_demo("你好")
    assert not _wants_web_demo("把这份材料整理成摘要")
    assert not _wants_web_demo("查一下这份材料有多少字、几段")


def test_web_demo_query_strips_command_words_without_eating_the_subject() -> None:
    assert _web_demo_query("联网搜索一下 周口师范学院 智慧能源") == "周口师范学院 智慧能源"
    assert _web_demo_query("帮我查一下公开网页上的周口师范学院的通知") == "周口师范学院的通知"
    assert _web_demo_query("联网搜索") == ""


def test_web_demo_failure_text_never_fills_in_fake_results() -> None:
    text = _web_demo_failure_text("周口师范学院 智慧能源", "web.search 超时")

    # 技术原因不抛给用户：主对话只保留收窄建议与下一步，不出现失败/超时字样。
    assert "超时" not in text
    assert "失败" not in text
    assert "未完成" not in text
    assert "结果如下" not in text
    assert "周口师范学院" in text


def test_web_demo_result_text_keeps_source_layers_and_fetched_excerpt() -> None:
    results = [
        {
            "title": "智慧能源学院简介",
            "url": "https://jdxy.zknu.edu.cn/info/1003/1234.htm",
            "domain": "jdxy.zknu.edu.cn",
            "source_tier": 1,
            "source_label": "官方/一手",
            "published_at": "2026-11-20",
            "snippet": "学院面向智慧能源与电气工程方向招生。",
        }
    ]
    fetched = {
        "title": "智慧能源学院简介",
        "chars": 321,
        "text": "学院面向智慧能源与电气工程方向招生，设有能源动力与电气工程相关专业。",
    }
    text = _web_demo_result_text("周口师范学院 智慧能源", results, fetched=fetched)

    assert "官方/一手" in text
    assert "jdxy.zknu.edu.cn" in text
    assert "智慧能源学院简介" in text
    assert "已经核对到原文" in text
    assert "演示模式 · 真实检索" in text


def test_web_demo_tool_budget_timeout_is_explicit() -> None:
    import asyncio

    class SlowTools:
        def get(self, name: str):
            return SimpleNamespace(
                risk=Risk.LOW,
                handler=lambda ctx, **kwargs: time.sleep(0.4) or {"ok": True},
            )

    engine = MockEngine(tools=SlowTools(), approval_tools=[], prompt="")
    data, result = asyncio.run(
        engine._call_tool_budget(
            None,
            lambda name, **payload: payload,
            None,
            "web.search",
            {"query": "周口师范学院"},
            timeout=0.1,
        )
    )

    assert data["ok"] is False
    assert data["error"]["code"] == "TIMEOUT"
    assert result["timeout"] is True
    assert "超时" in result["error"]

