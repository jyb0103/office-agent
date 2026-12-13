"""工具参数 JSON 的保守修复。

真实链路上偶发两类坏参数，都不是模型「故意乱写」：

1. 输出在参数中间被截断（`finish_reason=length`），JSON 少最后几个括号；
2. 模型习惯性加了 ```json 围栏，或在 JSON 后面又补一句解释。

这两类都能在不猜内容的前提下修回来：去掉围栏、砍掉尾随文字、补齐未闭合的
引号/括号、删掉尾逗号。**修不了的一律不猜**——`{not json` 这种连键值对都
没有的串必须继续报错，否则工具会拿着一个凭空造出来的参数去执行。
"""

from __future__ import annotations

import json
import re
from typing import Any

__all__ = ["extract_object", "repair_json_object"]

_FENCE_RE = re.compile(r"^\s*```(?:json|JSON)?\s*|\s*```\s*$")


def _strip_fence(text: str) -> str:
    value = text.strip()
    if value.startswith("```"):
        value = _FENCE_RE.sub("", value, count=1)
        if value.rstrip().endswith("```"):
            value = value.rstrip()[:-3]
    return value.strip()


def _balanced_end(text: str) -> int:
    """返回第一个顶层对象结束的位置；没闭合返回 -1。"""
    depth = 0
    in_string = False
    escaped = False
    for index, char in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index + 1
    return -1


def _has_key_value(text: str) -> bool:
    """至少有一个 `"key":` 的形状，才值得尝试修复。"""
    in_string = False
    escaped = False
    last_quote = -1
    for index, char in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
                last_quote = index
            continue
        if char == '"':
            in_string = True
        elif char == ":" and last_quote >= 0:
            return True
    return False


def _close_open_structures(text: str) -> tuple[str, list[str]]:
    """补齐未闭合的字符串与括号，返回（修好的串, 做了哪些修补）。"""
    fixes: list[str] = []
    stack: list[str] = []
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            stack.append("}")
        elif char == "[":
            stack.append("]")
        elif char in "}]" and stack:
            stack.pop()
    repaired = text
    if in_string:
        # 结尾是半个转义符时先补一个反斜杠，避免把引号转义掉
        if escaped:
            repaired += "\\"
        repaired += '"'
        fixes.append("补齐未闭合字符串")
    while stack:
        repaired += stack.pop()
        fixes.append("补齐未闭合括号")
    return repaired, fixes


def _trim_last_item(text: str) -> str | None:
    """丢掉末尾那个「没写完的元素」，返回剩下的串；没得丢返回 None。

    只在「补齐括号之后仍然解析不了」时才用。丢的东西必须能确认是不完整的——
    最后一个元素分隔逗号之前那段，结尾得是 `}` / `]` / `"`，才说明前面的元素
    已经写完了，后面那截才是半句。

    `[{"content":"写 Root.tsx","status":"in_progress"},{"content":"渲 2 张静帧（第 300`
    丢掉最后那条，剩下第一条——比整份参数作废强。**这不是造数据**：留下来的每一项
    都是模型自己写完整的；丢掉的那一项本来就没写完，执行它反而会拿到半截内容。
    """
    depth = 0
    in_string = False
    escaped = False
    last_sep = -1
    for index, char in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char in "{[":
            depth += 1
        elif char in "}]":
            depth -= 1
        elif char == "," and depth >= 1:
            last_sep = index
    if last_sep < 0:
        return None
    head = text[:last_sep].rstrip()
    if not head.endswith(("}", "]", '"')):
        return None
    return head


def _escape_controls(text: str) -> str:
    """把字符串内部的裸控制字符转义（`换行` → `\\n`），字符串外的不动。

    JSON 规范不允许字符串里有裸换行，而模型写长中文参数时特别爱按回车——
    这是 `finish_reason=tool_calls`（模型自己写完、不是被预算切断）那类坏参数
    最常见的成因。旧版这里是把控制字符**直接删掉**，正则还故意放过了 `\\n` `\\t`，
    等于这一类一直没被处理：两个词粘在一起，或者干脆解析失败。

    只在字符串内部动，`{` / `,` 之间的格式换行是合法的，转了反而会坏。
    """
    out: list[str] = []
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
                out.append(char)
                continue
            if char == "\\":
                escaped = True
                out.append(char)
                continue
            if char == '"':
                in_string = False
                out.append(char)
                continue
            if char == "\n":
                out.append("\\n")
                continue
            if char == "\r":
                out.append("\\r")
                continue
            if char == "\t":
                out.append("\\t")
                continue
            if ord(char) < 0x20:
                out.append("\\u%04x" % ord(char))
                continue
            out.append(char)
            continue
        if char == '"':
            in_string = True
        out.append(char)
    return "".join(out)


def _loads(text: str) -> Any | None:
    """json.loads 三代兜底：原样 → 转义字符串内控制字符 → 删控制字符。

    顺序有讲究：先试原样，正常的参数一条都不动；转义优先于删除，因为删除会让
    「第一行\n第二行」变成「第一行第二行」，语义丢了但解析成功——那比报错更坏。
    """
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    escaped = _escape_controls(text)
    if escaped != text:
        try:
            return json.loads(escaped)
        except json.JSONDecodeError:
            pass
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    if cleaned != text:
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            pass
    return None


def repair_json_object(raw: str) -> tuple[dict[str, Any] | None, str]:
    """尽量把一段工具参数修成 dict；修不了返回 (None, 原因)。"""
    text = _strip_fence(str(raw or ""))
    if not text:
        return None, "空参数"
    start = text.find("{")
    if start < 0:
        return None, "没有对象起始符"
    text = text[start:]
    end = _balanced_end(text)
    if end > 0:
        text = text[:end]
    if not _has_key_value(text):
        return None, "没有可识别的键值对"

    fixes: list[str] = []
    # 尾逗号：{"a": 1,} / [1, 2,]
    stripped = re.sub(r",(\s*[}\]])", r"\1", text)
    if stripped != text:
        fixes.append("删除尾逗号")
        text = stripped

    # 补括号要在**原串**上做一次；同时留一份给「丢尾巴」用
    closed, close_fixes = _close_open_structures(text)
    fixes.extend(close_fixes)
    if _escape_controls(closed) != closed:
        # 字符串里有裸换行/制表符：`_loads` 会转义后再试，这里记一笔便于排查
        fixes.append("转义字符串内控制字符")
    parsed = _loads(closed)
    if isinstance(parsed, dict):
        return parsed, "；".join(fixes) or "无需修复"

    # 补括号救不回来：多半是预算把某个数组元素从中间切断了。
    # 丢掉那一项再来一次——这条对 `todos` / `files` 这类数组最有效。
    trimmed = _trim_last_item(text)
    if trimmed is None:
        return None, "仍不是合法 JSON，且没有可丢弃的末尾元素"
    retry, more = _close_open_structures(trimmed)
    parsed = _loads(retry)
    if isinstance(parsed, dict):
        fixes.append("丢掉末尾未写完的一项")
        fixes.extend(more)
        return parsed, "；".join(fixes) or "无需修复"
    return None, "丢掉末尾元素后仍不是合法 JSON"


def extract_object(text: str) -> dict[str, Any] | None:
    """从一段自然语言里抠出第一个完整的 JSON 对象（用于兜底解析）。"""
    value = str(text or "")
    for start in [index for index, char in enumerate(value) if char == "{"][:20]:
        candidate = value[start:]
        end = _balanced_end(candidate)
        if end <= 0:
            continue
        try:
            parsed = json.loads(candidate[:end])
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    return None
