"""提示词增强：模型可用时改写，不可用时按规则补全。

这个按钮就摆在输入框上，「点了报错」比「没有这个按钮」更糟，所以两条底线要在测试里钉住：
1. 任何失败（没配模型 / 超时 / 模型回了一句废话）都退回规则版，且 note 说清来源；
2. 规则版只补结构与约束，不替用户编内容。
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from app.services.prompt_enhancer import (
    MAX_OUTPUT_CHARS,
    clean_enhanced,
    enhance_prompt,
    looks_templated,
    rule_based_prompt,
)


class FakeRouter:
    """只实现 enhancer 用到的 chat_with_tools；text 可以是队列，按调用顺序回。"""

    def __init__(self, text: str = "", model: str = "deepseek-chat", boom: bool = False):
        self.text = text
        self.model = model
        self.boom = boom
        self.calls: list[dict[str, object]] = []

    async def chat_with_tools(self, messages, **kwargs):
        self.calls.append({"messages": messages, "kwargs": kwargs})
        if self.boom:
            raise RuntimeError("网络断了")
        if isinstance(self.text, list):
            index = min(len(self.calls) - 1, len(self.text) - 1)
            return SimpleNamespace(text=self.text[index], model=self.model)
        return SimpleNamespace(text=self.text, model=self.model)


def settings(real: bool = True) -> SimpleNamespace:
    return SimpleNamespace(real_model_configured=real)


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------- 本地规则
def test_rule_based_keeps_request_and_available_format():
    text = rule_based_prompt("把这份会议记录整理成周报", "docx")
    assert text.startswith("把这份会议记录整理成周报。")
    assert "Word 文档" in text
    assert "任务：" not in text
    assert "输出格式：" not in text


def test_rule_based_picks_length_from_source():
    assert "约 600 字" in rule_based_prompt("整理成 600 字的周报")
    # 没写篇幅就别替用户拍一个数字
    assert "按内容长短自适应" in rule_based_prompt("整理成周报")


def test_rule_based_without_format_has_no_structure_sentence():
    text = rule_based_prompt("整理成周报", None)
    assert "成品是" not in text
    assert text.startswith("整理成周报。")


def test_rule_based_uses_material_names_and_headings():
    """有素材时要点名、并带上素材里的小标题，而不是换份文件也照样能用的模板。"""
    context = {
        "materials": [
            {
                "filename": "评审会纪要.docx",
                "ext": "docx",
                "chars": 3200,
                "excerpt": "一、项目进展\n本周完成主视觉定稿，海报下周一交付。\n二、预算\n比原计划省了 12%。",
            }
        ]
    }
    text = rule_based_prompt("整理成周报", "docx", context)
    assert "《评审会纪要.docx》" in text
    assert "「一、项目进展」" in text
    assert "「二、预算」" in text
    assert "素材里没有的内容不要补" not in text  # 有小标题时用更具体的那句


def test_rule_based_marks_material_usage_when_no_headings():
    context = {"materials": [{"filename": "合同.pdf", "ext": "pdf", "chars": 900, "excerpt": ""}]}
    text = rule_based_prompt("汇总成台账", None, context)
    assert "《合同.pdf》" in text
    assert "只依据上传的素材写" in text


# ---------------------------------------------------------------- 输出清洗
def test_clean_strips_code_fence_and_prefix():
    raw = "```text\n以下是改写后的提示词：\n整理这份纪要，先给结论，再补依据\n```"
    cleaned = clean_enhanced(raw)
    assert cleaned.startswith("整理这份纪要")
    assert "```" not in cleaned
    assert "以下是改写后的提示词" not in cleaned


def test_clean_strips_lone_task_label():
    """残留一个「任务：」标签也不算内容，去掉更自然。"""
    assert clean_enhanced("任务：把合同汇总成台账，输出 5 列，只用素材里的信息") == (
        "把合同汇总成台账，输出 5 列，只用素材里的信息"
    )


def test_looks_templated_detects_fixed_skeleton():
    assert looks_templated("任务：整理成周报\n- 对象：会议纪要\n- 交付：Word 文档")
    assert not looks_templated("把这周的评审会整理成一份周报，材料用《纪要.docx》。")


def test_clean_strips_wrapping_quotes():
    raw = "「把合同汇总成台账，输出 5 列，只用素材里的信息」"
    assert clean_enhanced(raw) == "把合同汇总成台账，输出 5 列，只用素材里的信息"


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "好的",  # 太短
        "抱歉，我无法完成这个改写",  # 在拒绝
        "请提供更详细的材料，我才能帮你改写",  # 在反问
    ],
)
def test_clean_rejects_unusable_output(raw: str):
    assert clean_enhanced(raw) == ""


def test_clean_truncates_long_output():
    cleaned = clean_enhanced("很长" + "的描述" * 500)
    assert len(cleaned) == MAX_OUTPUT_CHARS + 1
    assert cleaned.endswith("…")


# ---------------------------------------------------------------- 两条来源
def test_no_model_falls_back_to_rules_with_note():
    result = run(
        enhance_prompt(FakeRouter(), settings(real=False), "整理成周报", output_format="xlsx")
    )
    assert result["source"] == "rules"
    assert result["model"] == ""
    assert "没有可用的模型" in result["note"]
    assert "Excel 表格" in result["text"]


def test_model_success_returns_model_text():
    router = FakeRouter(
        text="把这周的评审会整理成一份 600 字的周报：先给本周进展，再列预算与风险，最后写下周计划，只用材料里的数字。"
    )
    result = run(enhance_prompt(router, settings(), "整理成周报", output_format="docx"))
    assert result["source"] == "model"
    assert result["model"] == "deepseek-chat"
    assert result["note"] == ""
    assert result["text"].startswith("把这周的评审会")
    # 格式与素材摘要都作为改写依据传给了模型
    user_message = str(router.calls[0]["messages"][1]["content"])
    assert "期望产物：Word 文档（docx）" in user_message


def test_material_excerpt_is_sent_to_model():
    """素材正文开头要进改写请求，否则模型只能照着原句套模板。"""
    router = FakeRouter(text="把《评审会纪要.docx》里的一、项目进展与二、预算整理成周报，先给结论再列数字。")
    context = {
        "materials": [
            {
                "filename": "评审会纪要.docx",
                "ext": "docx",
                "chars": 3200,
                "excerpt": "一、项目进展\n主视觉已定稿。\n二、预算\n比原计划省了 12%。",
            }
        ]
    }
    result = run(enhance_prompt(router, settings(), "整理成周报", context=context))
    message = str(router.calls[0]["messages"][1]["content"])
    assert "评审会纪要.docx" in message
    assert "主视觉已定稿" in message
    assert "素材要点" in result["additions"]


def test_templated_answer_is_retried_once():
    """模型又写成「任务：/要求：」的填空模板时要再要一版，而不是直接塞进输入框。"""
    router = FakeRouter(
        text=[
            "任务：整理成周报\n- 对象：会议纪要\n- 交付：Word 文档",
            "把《纪要.docx》里的项目进展和预算整理成周报：先给结论，再用表格列对比数字。",
        ]
    )
    result = run(enhance_prompt(router, settings(), "整理成周报", output_format="docx"))
    assert len(router.calls) == 2
    assert "任务：" not in result["text"]
    assert result["text"].startswith("把《纪要.docx》")


def test_model_failure_falls_back_to_rules():
    router = FakeRouter(boom=True)
    result = run(enhance_prompt(router, settings(), "整理成周报"))
    assert result["source"] == "rules"
    assert "没调通" in result["note"]
    assert result["text"].startswith("整理成周报。")


def test_model_echoing_source_falls_back_to_rules():
    """模型原样退回原文等于没增强，不如给结构骨架。"""
    source = "整理成周报"
    result = run(enhance_prompt(FakeRouter(text=source), settings(), source))
    assert result["source"] == "rules"
    assert "不理想" in result["note"]


def test_blank_input_returns_empty_text():
    result = run(enhance_prompt(FakeRouter(), settings(), "   "))
    assert result["text"] == ""
    assert "先写一句需求" in result["note"]
