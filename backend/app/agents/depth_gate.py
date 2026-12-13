"""深度思考的难度闸门。

用户抱怨的不是「思考太少」，而是「每句话都先摆一套推理」：寒暄、乱码、
一句「在吗」也会先跑六段分析，Agent 反而像固定剧本。这里只回答一个
产品问题：这一轮值不值得展开推理？

判据只看**这一轮真正需要承担的工作量**：

- 聊天 / 寒暄 / 纯情绪 / 乱码：不展开；
- 单点读取、单句问答：不展开；
- 有素材且要成文，或要比较多份材料、核对规范、改版式、做完整交付：展开。

这不是安全门。深度思考只是展示层，判错最多是少给一段过程或早给一段
过程；真正能不能写文件仍由 policy 与门控决定。因此这里宁可保守地
少展开，不为了「看起来聪明」把每一轮都拖进长篇推理。
"""

from __future__ import annotations

from dataclasses import dataclass

from .intent import INTENT_CHAT, INTENT_READ, INTENT_WRITE, greeting_only, is_blank

#: 这些话本身不是任务，最多带一句情绪。出现它们且没有其他硬信号时，
#: 不展开深度思考。
_SOCIAL_WORDS: tuple[str, ...] = (
    "圣诞快乐",
    "新年快乐",
    "生日快乐",
    "节日快乐",
    "中秋快乐",
    "国庆快乐",
    "元宵快乐",
    "端午快乐",
    "春节快乐",
    "情人节快乐",
    "周末快乐",
    "在吗",
    "在不在",
    "早上好",
    "早安",
    "晚安",
    "辛苦了",
    "谢谢",
    "多谢",
    "不客气",
    "好的",
    "可以",
    "行",
    "收到",
    "哈哈",
    "笑死",
    "我累了",
    "好累",
    "困了",
    "烦死了",
    "心情不好",
)

#: 这些不是「动作词」，而是**交付复杂度**的信号。单个出现只说明话题相关；
#: 要结合素材数量或长度，才会把闸门打开。
_COMPLEX_SIGNALS: tuple[str, ...] = (
    "对比",
    "比较",
    "差异",
    "分别",
    "逐条",
    "逐页",
    "逐段",
    "归纳",
    "概括",
    "摘要",
    "总结",
    "提炼",
    "梳理",
    "核对",
    "校验",
    "审查",
    "排版",
    "格式",
    "版式",
    "论文",
    "知网",
    "周报",
    "月报",
    "报告",
    "方案",
    "纪要",
    "目录",
    "参考文献",
    "多份",
    "所有",
    "完整",
    "翻译",
    "术语",
    "口径",
    "图表",
    "表格",
    "拆解",
    "合并",
)

#: 「只是问一句」的短句，不展开。用问号或疑问词判断，不用长度一刀切：
#: 「这份材料讲了什么」很短，但它确实需要读原文；「为什么天是蓝的」也很短，
#: 却只是知识问答。两者的区别在于有没有素材/交付物，不在字数。
_QUESTION_WORDS: tuple[str, ...] = (
    "是什么",
    "为什么",
    "怎么",
    "如何",
    "多少",
    "哪一",
    "哪个",
    "谁",
    "吗",
    "呢",
    "?",
    "？",
)


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= char <= "\u9fff" for char in text)


def _is_social(text: str) -> bool:
    stripped = text.strip()
    # 只把「整句就是社交/情绪」拦下来：一句「可以帮我写周报吗」里也有「可以」，
    # 若按包含关系判断，会把真正的任务误伤成闲聊。
    if not stripped or len(stripped) > 12:
        return False
    return any(word in stripped for word in _SOCIAL_WORDS)


def _is_gibberish(text: str) -> bool:
    """乱码/无意义串：没有中文、没有常见英文词，且几乎没有空格。

    不是「短就无意义」——「周报」也是短词，但它是明确任务；这里只拦
    键盘乱按、长数字串、连续拉丁噪声这类连话题都没有的输入。
    """
    stripped = text.strip()
    if not stripped or _has_cjk(stripped):
        return False
    if greeting_only(stripped):
        return False
    letters = sum(1 for char in stripped if char.isalpha())
    digits = sum(1 for char in stripped if char.isdigit())
    spaces = sum(1 for char in stripped if char.isspace())
    if spaces >= 2:
        return False
    if letters and len(stripped) >= 12 and " " not in stripped:
        return True
    if digits >= 6 and letters < 4:
        return True
    return False


def _complex_signal_count(text: str) -> int:
    return sum(1 for word in _COMPLEX_SIGNALS if word in text)


@dataclass(frozen=True)
class DepthDecision:
    deep: bool
    reason: str


def assess_depth(
    message: str,
    *,
    upload_count: int = 0,
    scope_count: int = 0,
    intent: str = INTENT_READ,
) -> DepthDecision:
    """判断这一轮要不要展开深度思考。

    `scope_count` 是理解层解析出的「这一轮要碰几份材料」；没有理解结果时
    退到 `upload_count`。它只用于判断工作量，不参与权限。
    """
    text = (message or "").strip()
    files = max(scope_count, upload_count, 0)
    sig = _complex_signal_count(text)

    if is_blank(text):
        return DepthDecision(False, "空消息")
    if greeting_only(text):
        return DepthDecision(False, "整句寒暄")
    if _is_social(text):
        return DepthDecision(False, "社交/情绪短句")
    if _is_gibberish(text):
        return DepthDecision(False, "没有可执行话题的乱码或噪声")

    if intent == INTENT_CHAT:
        return DepthDecision(False, "聊天档")
    if intent == INTENT_READ:
        # 单点读取不展开；要比较多份材料、做归纳或核对时才值得展开。
        if files >= 2 and sig >= 1:
            return DepthDecision(True, "多份材料需要比较")
        if files >= 1 and sig >= 2 and len(text) >= 28:
            return DepthDecision(True, "有素材且要求归纳/核对")
        return DepthDecision(False, "单点读取")

    # 写档：只有素材足够、或需求本身是多步交付时，才展开。
    if files >= 1 and sig >= 1:
        return DepthDecision(True, "有素材且要成文/整理")
    if files >= 1 and len(text) >= 24:
        return DepthDecision(True, "有素材，需要判断结构与写法")
    if files >= 2:
        return DepthDecision(True, "多份材料需要合并")
    if sig >= 2 and len(text) >= 36:
        return DepthDecision(True, "多步交付，需要先排路线")
    if len(text) >= 80 and sig >= 1:
        return DepthDecision(True, "长需求，先拆约束")
    return DepthDecision(False, "简单交付，不需要展开推理")


__all__ = ["DepthDecision", "assess_depth"]
