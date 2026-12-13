"""提示词增强：把输入框里随手写的一句话，补成「模型能照着做」的指令。

两种来源，对调用方是同一个形状（`{text, source, model, note}`）：

- ``model``：当前配了真实模型，让模型改写；
- ``rules``：演示模式 / 没配 Key / 模型这次没调通，用本地规则补出结构骨架。

为什么要有 rules 兜底：这个按钮就摆在输入框上，点了却报「没配置模型」比没这个按钮更糟。
规则版只补「怎么干」（结构、篇幅、别编造），绝不替用户编内容——补错了比不补更误导。

两件事刻意不做：
1. 不写库、不改运行期状态。用户点一下只是换掉输入框里的字，不满意可以再点、也可以直接改；
2. 不追加历史。每次都只以「当前输入框内容」为起点，连点两次不会越滚越长。
"""

from __future__ import annotations

import asyncio
import re
from typing import Any

from ..core.logging import get_logger
from ..domain.formats import FORMAT_LABELS

logger = get_logger("app.services.prompt_enhancer")

MAX_INPUT_CHARS = 4000
MAX_OUTPUT_CHARS = 1500
TIMEOUT_SECONDS = 20.0
# 太短的改写等于没改（模型常回一句「请描述你的需求」），直接判无效
MIN_OUTPUT_CHARS = 12

# 明显是「在解释自己 / 在向我提问」而不是给改写结果
_REJECT_HINTS = ("无法", "抱歉", "作为", "助手", "请提供", "请描述", "需要你")

_PREFIX_PATTERN = re.compile(
    r"^\s*(?:以下是|下面是)?\s*(?:改写|增强|优化|润色)(?:后|过)?的?\s*(?:提示词|prompt|指令)[:：]?\s*",
    re.IGNORECASE,
)

_SYSTEM_PROMPT = (
    "你是中文办公场景的提示词改写助手。用户会给你一句需求，可能还带上下文"
    "（会话标题、已上传的素材文件名、期望产物格式）。请把它改写成模型能照着做的指令。\n"
    "硬规则：\n"
    "1. 第一行固定写「任务：<用户原句>」——原句保留，只去掉「帮我」「那个」这类口水词，"
    "不许改写成另一个任务，也不许替换掉用户说的对象；\n"
    "2. 之后最多补 5 条，每条以「- 」开头，只补用户没说的维度：\n"
    "   - 对象：要处理哪些材料（上下文里有素材名就点名，没有就写「我提供的素材」）；\n"
    "   - 交付：要什么产物（Word / Excel / PPT / PDF / 纯文本）、什么结构、多长；\n"
    "   - 约束：只用素材里的信息、缺信息标注「素材未提及」、不编造数字与结论；\n"
    "3. 用户已经写清楚的维度不要复述，宁可少补一条；\n"
    "4. 不写「以下是」、不解释、不反问、不加引号、不包代码块；\n"
    "5. 全文不超过 300 字，用短句。\n"
    "如果原需求本身已经足够清楚，就只补「交付」与「约束」两条，不要换掉他的说法。"
)


#: 按产物格式给的「结构要求」：规则版与模型版的共同事实源，避免两处说法打架。
_FORMAT_REQUIREMENTS: dict[str, tuple[str, ...]] = {
    "docx": (
        "结构：按「标题 — 小标题 — 正文」三级组织，小标题加粗",
        "正文：结论先行，一段一个意思，单段不超过 4 行",
        "数据：需要对比的数字放表格，不要用长句罗列",
    ),
    "pdf": (
        "结构：按「标题 — 小标题 — 正文」组织，注意分页处不要切断表格",
        "正文：结论先行，一段一个意思",
        "数据：需要对比的数字放表格",
    ),
    "xlsx": (
        "结构：第一行是表头，一列一个字段，不合并单元格",
        "数值：数值列标明单位，汇总行放最后并加粗",
        "统计：需要分组时给出「分组列 + 汇总列」，不要只给一个总数",
    ),
    "pptx": (
        "结构：按页组织，每页一个观点，标题就是这一页的结论",
        "密度：每页最多 6 条要点，每条不超过 20 字",
        "节奏：首尾各一页，分别是封面与结论",
    ),
    "txt": (
        "结构：纯文本分段，段间空一行，不用 Markdown 标记",
        "正文：结论先行，一段一个意思",
    ),
}

_COMMON_REQUIREMENTS = (
    "约束：只使用我提供的素材；素材里没有的写「素材未提及」，不要编造数字与结论",
    "约束：不确定的地方先列出来问我，不要自己补",
)


def _additions(output_format: str | None) -> list[str]:
    """这次增强补了哪些维度：前端拿它说一句「补了什么」，比只说「已增强」有用。"""
    items = []
    if FORMAT_LABELS.get((output_format or "").strip().lower()):
        items.append("输出格式")
    items.extend(["结构", "篇幅", "约束"])
    return items


def _strip_fence(text: str) -> str:
    """模型爱把结果包进 ``` 代码块；围栏不是提示词的一部分。"""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```[a-zA-Z]*\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def clean_enhanced(raw: str) -> str:
    """把模型输出收拾成可以直接放进输入框的文本；不合格返回空串。

    判不合格的三种情况：空的、去掉「以下是改写后的提示词：」这类前缀后仍为空、
    或者干脆是在向我提问（「请提供更多信息」）。
    """
    text = _strip_fence(raw or "")
    if not text:
        return ""
    text = _PREFIX_PATTERN.sub("", text, count=1).strip()
    # 整段被引号/书名号包住时去掉外层（模型喜欢「」包住整段）
    if len(text) >= 2 and text[0] in "「“\"'《" and text[-1] in "」”\"'》":
        text = text[1:-1].strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    if not text:
        return ""
    if len(text) < MIN_OUTPUT_CHARS:
        return ""
    head = text.splitlines()[0]
    if any(hint in head for hint in _REJECT_HINTS):
        return ""
    if len(text) > MAX_OUTPUT_CHARS:
        text = text[:MAX_OUTPUT_CHARS].rstrip() + "…"
    return text


def _target_length(text: str) -> str:
    """从原话里捡「600 字」「约 800 字」这类篇幅要求，捡不到就不写，别硬塞一个数。"""
    match = re.search(r"(\d{2,5})\s*(?:字|词|words?)", text, re.IGNORECASE)
    return f"约 {match.group(1)} 字" if match else "按内容长短自适应"


def rule_based_prompt(
    text: str, output_format: str | None = None, context: dict[str, Any] | None = None
) -> str:
    """本地规则增强：只补「怎么干」，不替用户编内容。

    按产物格式给不同的结构建议——周报和表格的「好结构」不是一回事，
    一套通用模板套到表格上只会写出没法看的段落。
    """
    source = (text or "").strip()
    key = (output_format or "").strip().lower()
    lines = [f"任务：{source}"]
    label = FORMAT_LABELS.get(key)
    if label:
        lines.append(f"输出格式：{label}")
    files = [str(name).strip() for name in (context or {}).get("files", []) if str(name).strip()]
    if files:
        shown = "、".join(files[:6])
        more = f" 等 {len(files)} 个" if len(files) > 6 else ""
        lines.append(f"素材：{shown}{more}（只依据这些素材）")
    lines.append(f"目标篇幅：{_target_length(source)}")
    requirements = _FORMAT_REQUIREMENTS.get(key)
    if requirements:
        lines.extend(requirements)
    else:
        lines.append("结构：结论先行，分点分段，小标题加粗")
    lines.extend(_COMMON_REQUIREMENTS)
    return "\n".join(lines)


def _same_as_source(result: str, source: str) -> bool:
    def squash(value: str) -> str:
        return re.sub(r"\s+", "", value)

    return squash(result) == squash(source)


async def enhance_prompt(
    router: Any,
    settings: Any,
    text: str,
    *,
    output_format: str | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """改写一句需求；任何失败都退回规则版，并把原因写进 note。

    ``context`` 是当前会话的可公开信息（标题、已上传素材名），只用来让改写更贴题，
    不读消息正文：用户点一下「增强」，不该顺带把整轮对话发给模型。
    """
    source = (text or "").strip()[:MAX_INPUT_CHARS]
    additions = _additions(output_format)
    if not source:
        return {
            "text": "",
            "source": "rules",
            "model": "",
            "note": "先写一句需求，再点增强",
            "additions": [],
        }

    rules_text = rule_based_prompt(source, output_format, context)
    unavailable_note = "现在没有可用的模型（演示模式或还没配 Key），已按通用结构补全"

    if router is None or not getattr(settings, "real_model_configured", False):
        return {
            "text": rules_text,
            "source": "rules",
            "model": "",
            "note": unavailable_note,
            "additions": additions,
        }

    material = f"原需求：{source}"
    label = FORMAT_LABELS.get((output_format or "").strip().lower())
    if label:
        material += f"\n期望产物格式：{label}"
    title = str((context or {}).get("title") or "").strip()
    if title:
        material += f"\n当前会话：{title[:60]}"
    files = [str(name).strip() for name in (context or {}).get("files", []) if str(name).strip()]
    if files:
        material += f"\n已上传素材：{'、'.join(files[:8])}"
    try:
        result = await asyncio.wait_for(
            router.chat_with_tools(
                [
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": material},
                ],
                tools=None,
                temperature=0.35,
                max_tokens=900,
                purpose="enhance",
            ),
            timeout=TIMEOUT_SECONDS,
        )
    except Exception as exc:  # 网络 / 超时 / 未配置都不该让按钮变成错误
        logger.info("提示词增强失败，退回本地规则：%s", exc)
        return {
            "text": rules_text,
            "source": "rules",
            "model": "",
            "note": "模型这次没调通，已按通用结构补全",
            "additions": additions,
        }

    enhanced = clean_enhanced(getattr(result, "text", "") or "")
    if not enhanced or _same_as_source(enhanced, source):
        logger.info(
            "提示词增强结果不可用，退回本地规则：%r", (getattr(result, "text", "") or "")[:80]
        )
        return {
            "text": rules_text,
            "source": "rules",
            "model": "",
            "note": "模型的改写结果不理想，已按通用结构补全",
            "additions": additions,
        }

    return {
        "text": enhanced,
        "source": "model",
        "model": getattr(result, "model", "") or "",
        "note": "",
        "additions": additions,
    }


__all__ = [
    "MAX_INPUT_CHARS",
    "MAX_OUTPUT_CHARS",
    "clean_enhanced",
    "enhance_prompt",
    "rule_based_prompt",
]
