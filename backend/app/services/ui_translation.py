"""界面文本批量翻译（英文界面用）。

前端的静态字典只覆盖常见按钮/标签；会话标题、产物文件名、技能与知识包说明
等动态内容不可能手写全。这里在真实模式下调用当前模型批量翻译，内存缓存命中后
不重复消耗调用；失败或未配置模型时返回空结果，界面保留原文，不阻断使用。
"""

from __future__ import annotations

import asyncio
import json
import re
from collections import OrderedDict
from typing import Any

from ..core.logging import get_logger

logger = get_logger("app.services.ui_translation")

_max_cache = 6000
_cache: "OrderedDict[tuple[str, str], str]" = OrderedDict()
_CJK_RE = re.compile(r"[\u3400-\u9fff]")

_BATCH_SIZE = 25
_BATCH_CHARS = 6000
_TIMEOUT_SECONDS = 18.0

_SYSTEM_PROMPT = (
    "You are a professional UI localizer for a desktop office assistant application. "
    "Translate each Chinese UI string into concise, natural English suitable for a polished software interface. "
    "Keep the meaning accurate and the translation short where the source is a button, label, menu item, or badge. "
    "Preserve product/brand names (Office Agent, WPS, Windows, Word, Excel, PowerPoint), numbers, placeholders such as {name}, %s, and file extensions. "
    "For file names, translate only the Chinese part and keep separators, dates and extensions intact. "
    "Do not explain, do not add notes, and never omit an item. "
    "Return ONLY a JSON object mapping each input id string to its English translation, for example {\"0\": \"...\", \"1\": \"...\"}."
)


def normalize_target(target: str | None) -> str:
    value = (target or "").strip().lower()
    return "en" if value.startswith("en") else "zh"


def _needs_translation(text: str) -> bool:
    return bool(_CJK_RE.search(text or ""))


def _cache_get(target: str, text: str) -> str | None:
    value = _cache.get((target, text))
    if value is not None:
        _cache.move_to_end((target, text))
    return value


def _cache_put(target: str, text: str, value: str) -> None:
    _cache[(target, text)] = value
    _cache.move_to_end((target, text))
    while len(_cache) > _max_cache:
        _cache.popitem(last=False)


def _extract_json(text: str) -> Any:
    raw = (text or "").strip()
    if not raw:
        return None
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"\s*```$", "", raw)
    start = raw.find("{")
    end = raw.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(raw[start : end + 1])
        except Exception:
            pass
    # 少数模型会直接回一个数组，也接受
    start = raw.find("[")
    end = raw.rfind("]")
    if start >= 0 and end > start:
        try:
            return json.loads(raw[start : end + 1])
        except Exception:
            pass
    return None


def _chunks(items: list[str]) -> list[list[str]]:
    result: list[list[str]] = []
    current: list[str] = []
    chars = 0
    for text in items:
        size = len(text)
        if current and (len(current) >= _BATCH_SIZE or chars + size > _BATCH_CHARS):
            result.append(current)
            current = []
            chars = 0
        current.append(text)
        chars += size
    if current:
        result.append(current)
    return result


async def _translate_batch(router: Any, texts: list[str], target: str) -> dict[str, str]:
    payload = {str(i): text for i, text in enumerate(texts)}
    user_prompt = (
        f"Target language: {target}. Translate every value in the following JSON object. "
        "Return only the JSON object with the same string keys.\n"
        + json.dumps(payload, ensure_ascii=False)
    )
    result = await asyncio.wait_for(
        router.chat_with_tools(
            [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            tools=None,
            temperature=0.1,
            max_tokens=min(4096, max(512, sum(len(t) for t in texts) * 2 + 128)),
            purpose="ui_translation",
        ),
        timeout=_TIMEOUT_SECONDS,
    )
    raw_text = getattr(result, "text", "")
    parsed = _extract_json(raw_text)
    translations: dict[str, str] = {}
    if isinstance(parsed, dict):
        for index, text in enumerate(texts):
            value = parsed.get(str(index), parsed.get(index))  # type: ignore[arg-type]
            if isinstance(value, str) and value.strip():
                translations[text] = value.strip()
    elif isinstance(parsed, list):
        for index, text in enumerate(texts):
            if index < len(parsed) and isinstance(parsed[index], str) and parsed[index].strip():
                translations[text] = parsed[index].strip()
    if len(translations) < len(texts):
        logger.warning(
            "界面文本批量翻译不完整：%d/%d raw=%r",
            len(translations),
            len(texts),
            raw_text[:300],
        )
    return translations


async def _translate_single(router: Any, text: str, target: str) -> str:
    """单条兜底：纯文本输出，避免整批 JSON 里某一条翻译把解析带崩。"""
    try:
        result = await asyncio.wait_for(
            router.chat_with_tools(
                [
                    {
                        "role": "system",
                        "content": (
                            f"Translate the following Chinese UI text into concise, natural English ({target}). "
                            "Output only the English translation itself, with no quotes, labels, or explanation."
                        ),
                    },
                    {"role": "user", "content": text},
                ],
                tools=None,
                temperature=0.1,
                max_tokens=min(1200, max(128, len(text) * 3 + 64)),
                purpose="ui_translation",
            ),
            timeout=_TIMEOUT_SECONDS,
        )
        value = (getattr(result, "text", "") or "").strip()
        value = re.sub(r"^```[a-zA-Z]*\s*", "", value)
        value = re.sub(r"\s*```$", "", value).strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'“”":
            value = value[1:-1].strip()
        if value and value != text:
            return value
    except Exception as exc:
        logger.info("单条界面文本翻译失败：%s", exc)
    return ""


async def _translate_group(router: Any, texts: list[str], target: str, depth: int = 0) -> dict[str, str]:
    if not texts:
        return {}
    if len(texts) == 1:
        value = await _translate_single(router, texts[0], target)
        return {texts[0]: value} if value else {}
    try:
        translated = await _translate_batch(router, texts, target)
    except Exception as exc:
        logger.info("界面文本批量翻译失败：%s", exc)
        translated = {}
    missing = [text for text in texts if text not in translated]
    if not missing:
        return translated
    if depth < 5:
        # 整批解析失败/漏条：拆半重试；小到单条时走纯文本兜底，避免永远漏翻。
        mid = max(1, len(missing) // 2)
        left = await _translate_group(router, missing[:mid], target, depth + 1)
        right = await _translate_group(router, missing[mid:], target, depth + 1)
        translated.update(left)
        translated.update(right)
    return translated


async def translate_texts(router: Any, texts: list[str], target: str = "en") -> dict[str, str]:
    """翻译界面文本；同一文本命中缓存直接返回，其余交给模型批量翻译。"""
    normalized = normalize_target(target)
    if normalized != "en":
        return {}

    unique: list[str] = []
    seen: set[str] = set()
    for raw in texts:
        if not isinstance(raw, str):
            continue
        text = raw.strip()
        if not text or text in seen or len(text) > 800 or not _needs_translation(text):
            continue
        seen.add(text)
        unique.append(text)
        if len(unique) >= 120:
            break

    out: dict[str, str] = {}
    missing: list[str] = []
    for text in unique:
        cached = _cache_get(normalized, text)
        if cached is not None:
            out[text] = cached
        else:
            missing.append(text)

    if not missing:
        return out

    for group in _chunks(missing):
        translated = await _translate_group(router, group, normalized)
        for text, value in translated.items():
            if text in seen and value and value != text:
                _cache_put(normalized, text, value)
                out[text] = value

    return out


__all__ = ["normalize_target", "translate_texts"]