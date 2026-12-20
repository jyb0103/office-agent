"""提示词增强：把输入框里随手写的一句话，补成「模型能照着做」的指令。

两种来源，对调用方是同一个形状（`{text, source, model, note}`）：

- ``model``：当前配了真实模型，让模型读着用户的素材改写；
- ``rules``：演示模式 / 没配 Key / 模型这次没调通，用本地规则补出可执行的指令。

改写刻意不套模板：以前固定输出「任务：/对象：/交付：/约束：」四行，用户点两次拿到的
东西一模一样，跟素材也没关系。现在把素材正文的开头一段一起交给模型，让它按这次的材料
（小标题、数字、字段、主题）和用户自己的说法，写一条贴着这份活的指令；任务的形态不同，
写出来的形态也不同——问一张图可能就是一句话，出周报才会分段分点。

两件事刻意不做：
1. 不写库、不改运行期状态。用户点一下只是换掉输入框里的字，不满意可以再点、也可以直接改；
2. 不追加历史。每次都只以「当前输入框内容 + 本次素材摘要」为起点，连点两次不会越滚越长。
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
#: 一次最多带几份素材、每份带多少字进改写请求（总预算约 1800 字，够看清主题）
MAX_MATERIAL_FILES = 3
MATERIAL_EXCERPT_CHARS = 600

# 明显是「在解释自己 / 在向我提问」而不是给改写结果
_REJECT_HINTS = ("无法", "抱歉", "作为", "助手", "请提供", "请描述", "需要你")

_PREFIX_PATTERN = re.compile(
    r"^\s*(?:以下是|下面是)?\s*(?:改写|增强|优化|润色)(?:后|过)?的?\s*(?:提示词|prompt|指令)[:：]?\s*",
    re.IGNORECASE,
)

#: 模板腔的痕迹：「任务：」「- 对象：」这种分节标签。命中就再要一版。
_TEMPLATE_LINE = re.compile(
    r"^\s*(?:[-*·]\s*)?(?:任务|要求|对象|交付|约束|目标|输出格式|结构|篇幅|素材|背景|步骤)\s*[:：]"
)
_BULLET_LINE = re.compile(r"^\s*[-*·]\s+")

_SYSTEM_PROMPT = (
    "你是办公室里那位很会替人补话的资深助理：同事随口说一句「把这个整理成周报」，"
    "你会替他把这句话补成一条照着就能干完的指令。\n"
    "用户会给你：他的原话、想交付的格式、当前会话，以及已上传素材的开头一段。\n"
    "请据此写一条新的指令，要求：\n"
    "1. 用他自己的口吻把话补完整，像同一个人把没说清的部分想清楚了再说一遍；"
    "不要写成模板，不要固定小节标题，不要「任务：」「要求：」「约束：」这类标签，"
    "也不要每条都以「对象/交付/约束」开头；\n"
    "2. 必须用上素材里的具体信息——主题、小标题、字段、数字、时间、人名、地点等，"
    "让人一读就知道你说的是这份材料；素材里没写的绝不替它编；\n"
    "3. 只补他确实没说、且会影响结果的部分：交付什么、覆盖哪些内容、怎么组织、多长、"
    "哪些不能编。他已经说清楚的不要换个说法再讲一遍；\n"
    "4. 形态跟着任务走：一句话能交代清楚的就写成一句话（比如问一张图里写了什么、"
    "把录音转成文字）；要出文档、表格、汇报的，才展开成分点或短段落，一般不超过 250 字，"
    "材料多、步骤多时可以到 300 字；\n"
    "5. 不写「以下是」、不解释、不反问、不加引号、不包代码块；\n"
    "6. 只输出这一条指令本身，不要标题，不要落款。"
)

#: 上一版还是模板腔时的补充要求（只重试一次，不为难用户多等）。
_ANTI_TEMPLATE_HINT = (
    "上一版用了「任务：」「要求：」这类小节标签和整齐的条目，读起来像填空模板。"
    "请改写成一段自然的话，必要的分点也只能是内容本身的分点，不要每项都套同一个标签。"
)


#: 规则版把该补的结构要求揉成一句话（不摆成条目，读起来像人说的话）。
_FORMAT_SENTENCES: dict[str, str] = {
    "docx": "成品是一份 Word 文档：标题、小标题、正文分好层，小标题加粗，"
    "每段先给结论，需要对比的数字放进表格而不是写成一大段。",
    "pdf": "成品导出成 PDF：标题、小标题、正文分好层，段首先给结论，"
    "需要对比的数字用表格，注意别把表格切在分页处。",
    "xlsx": "成品是一份 Excel 表格：第一行表头、一列一个字段、不合并单元格，"
    "数值列标好单位，合计放最后一行；要分组的话给出分组列和汇总列，不要只给一个总数。",
    "pptx": "成品是一套幻灯片：每页只讲一个观点，标题写这一页的结论，"
    "每页最多 6 条要点、一条不超过 20 字，首尾分别是封面和结论页。",
    "txt": "成品是纯文本：分段写、段间空一行，不用 Markdown 标记，每段先说结论。",
}

def _additions(output_format: str | None, has_material: bool = False) -> list[str]:
    """这次增强补了哪些维度：前端拿它说一句「补了什么」，比只说「已增强」有用。"""
    items = []
    if has_material:
        items.append("素材要点")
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


def looks_templated(text: str) -> bool:
    """判断这一版是不是又落回「任务：/要求：」的填空模板。"""
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        return False
    labels = sum(1 for line in lines if _TEMPLATE_LINE.match(line))
    bullets = sum(1 for line in lines if _BULLET_LINE.match(line))
    if labels >= 2:
        return True
    return len(lines) >= 3 and bullets >= 3 and labels >= 1


def clean_enhanced(raw: str) -> str:
    """把模型输出收拾成可以直接放进输入框的文本；不合格返回空串。

    判不合格的三种情况：空的、去掉「以下是改写后的提示词：」这类前缀后仍为空、
    或者干脆是在向我提问（「请提供更多信息」）。
    """
    text = _strip_fence(raw or "")
    if not text:
        return ""
    text = _PREFIX_PATTERN.sub("", text, count=1).strip()
    # 只剩一个「任务：」标签的残留：标签不是内容，去掉更自然
    text = re.sub(r"^(?:任务|要求)\s*[:：]\s*", "", text, count=1).strip()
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


def _materials(context: dict[str, Any] | None) -> list[dict[str, Any]]:
    """取这次要参考的素材摘要（最多 3 份），字段缺失的丢掉。"""
    items: list[dict[str, Any]] = []
    for raw in list((context or {}).get("materials") or [])[:MAX_MATERIAL_FILES]:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("filename") or "").strip()
        if not name:
            continue
        items.append(
            {
                "filename": name,
                "ext": str(raw.get("ext") or ""),
                "chars": int(raw.get("chars") or 0),
                "excerpt": str(raw.get("excerpt") or "").strip()[:MATERIAL_EXCERPT_CHARS],
            }
        )
    return items


def _headings(excerpt: str, limit: int = 3) -> list[str]:
    """从素材开头挑出像小标题的行：短、不是整段正文，用来告诉模型「这份材料有哪些块」。"""
    picks: list[str] = []
    for line in excerpt.splitlines():
        text = line.strip().lstrip("#").strip()
        if not text or len(text) < 2 or len(text) > 24:
            continue
        if text.endswith(("。", "；", ";", "，", ",")):
            continue
        if text in picks:
            continue
        picks.append(text)
        if len(picks) >= limit:
            break
    return picks


def rule_based_prompt(
    text: str, output_format: str | None = None, context: dict[str, Any] | None = None
) -> str:
    """本地规则增强：只补「怎么干」，不替用户编内容。

    写出来是一段话而不是填空表：先说清拿哪些材料做到什么，再按产物格式给一句结构建议，
    最后一句篇幅。素材有小标题就点出来，让指令贴着这份材料，而不是换一份文件也照样能用。
    """
    source = (text or "").strip().rstrip("。.！!？?")
    key = (output_format or "").strip().lower()
    materials = _materials(context)
    names = [item["filename"] for item in materials]
    sentences: list[str] = []

    if names:
        shown = "、".join(f"《{name}》" for name in names[:3])
        sentences.append(f"{source}，材料用{shown}。")
    else:
        sentences.append(f"{source}。")

    headings: list[str] = []
    for item in materials:
        headings.extend(_headings(item["excerpt"]))
    headings = list(dict.fromkeys(headings))[:4]
    if headings:
        quoted = "、".join(f"「{name}」" for name in headings)
        sentences.append(f"素材里{quoted}这些部分都要覆盖到，没提到的不要自己补。")
    elif names:
        sentences.append("只依据上传的素材写，素材里没有的内容不要补。")

    structure = _FORMAT_SENTENCES.get(key)
    if structure:
        sentences.append(structure)

    sentences.append(f"篇幅{_target_length(source)}。")
    return "".join(sentences)


def _same_as_source(result: str, source: str) -> bool:
    def squash(value: str) -> str:
        return re.sub(r"\s+", "", value)

    return squash(result) == squash(source)


def _material_block(materials: list[dict[str, Any]]) -> str:
    if not materials:
        return "这次没有上传素材：只按他这句话写，不要编造文件名、数字或结论。"
    lines = [f"已上传素材（共 {len(materials)} 份，只给了开头一段）："]
    for index, item in enumerate(materials, start=1):
        meta = " · ".join(
            part
            for part in (
                item["ext"],
                f"{item['chars']} 字" if item["chars"] else "",
            )
            if part
        )
        lines.append(f"{index}. {item['filename']}{f'（{meta}）' if meta else ''}")
        excerpt = re.sub(r"\n{2,}", "\n", item["excerpt"]).strip()
        if excerpt:
            lines.append(f"   开头：{excerpt}")
    return "\n".join(lines)


def _request_material(source: str, output_format: str | None, context: dict[str, Any]) -> str:
    parts = [f"原需求：{source}"]
    label = FORMAT_LABELS.get((output_format or "").strip().lower())
    if label:
        parts.append(f"期望产物：{label}")
    title = str(context.get("title") or "").strip()
    if title:
        parts.append(f"当前会话：{title[:60]}")
    parts.append(_material_block(_materials(context)))
    return "\n".join(parts)


async def enhance_prompt(
    router: Any,
    settings: Any,
    text: str,
    *,
    output_format: str | None = None,
    context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """改写一句需求；任何失败都退回规则版，并把原因写进 note。

    ``context`` 是当前会话的可公开信息（标题、已上传素材名与正文开头），只用来让改写
    更贴题，不读消息正文：用户点一下「增强」，不该顺带把整轮对话发给模型。
    """
    source = (text or "").strip()[:MAX_INPUT_CHARS]
    context = context or {}
    materials = _materials(context)
    additions = _additions(output_format, bool(materials))
    if not source:
        return {
            "text": "",
            "source": "rules",
            "model": "",
            "note": "先写一句需求，再点增强",
            "additions": [],
        }

    rules_text = rule_based_prompt(source, output_format, context)
    unavailable_note = "现在没有可用的模型（演示模式或还没配 Key），已按素材与需求补全"

    if router is None or not getattr(settings, "real_model_configured", False):
        return {
            "text": rules_text,
            "source": "rules",
            "model": "",
            "note": unavailable_note,
            "additions": additions,
        }

    material = _request_material(source, output_format, context)

    async def ask(system: str, user: str) -> Any:
        return await asyncio.wait_for(
            router.chat_with_tools(
                [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                tools=None,
                temperature=0.6,
                max_tokens=900,
                purpose="enhance",
            ),
            timeout=TIMEOUT_SECONDS,
        )

    try:
        result = await ask(_SYSTEM_PROMPT, material)
    except Exception as exc:  # 网络 / 超时 / 未配置都不该让按钮变成错误
        logger.info("提示词增强失败，退回本地规则：%s", exc)
        return {
            "text": rules_text,
            "source": "rules",
            "model": "",
            "note": "模型这次没调通，已按素材与需求补全",
            "additions": additions,
        }

    enhanced = clean_enhanced(getattr(result, "text", "") or "")
    # 又落回「任务：/要求：」的填空模板：带上补充要求再要一版，仍不行就用这一版
    if enhanced and looks_templated(enhanced):
        logger.info("提示词增强结果偏模板腔，重试一次")
        try:
            retry = await ask(_SYSTEM_PROMPT, f"{material}\n\n{_ANTI_TEMPLATE_HINT}")
            again = clean_enhanced(getattr(retry, "text", "") or "")
            if again and not _same_as_source(again, source):
                enhanced = again
                result = retry
        except Exception as exc:  # 重试失败就用上一版，不再打扰用户
            logger.info("提示词增强重试失败，沿用上一版：%s", exc)

    if not enhanced or _same_as_source(enhanced, source):
        logger.info(
            "提示词增强结果不可用，退回本地规则：%r", (getattr(result, "text", "") or "")[:80]
        )
        return {
            "text": rules_text,
            "source": "rules",
            "model": "",
            "note": "模型的改写结果不理想，已按素材与需求补全",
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
    "MATERIAL_EXCERPT_CHARS",
    "MAX_INPUT_CHARS",
    "MAX_MATERIAL_FILES",
    "MAX_OUTPUT_CHARS",
    "clean_enhanced",
    "enhance_prompt",
    "looks_templated",
    "rule_based_prompt",
]