"""专题知识包的读取层：页面看到的包，后端也要能打开。

知识库页面直接 import `packs/*.json`，但 Agent 的知识线此前只挂了语料片段
（`corpus.jsonl`）——页面上那 27 个专题包，模型一个都读不到。地图写得再清楚，
指过去是空的，比不写更糟。这里把同一份 JSON 给后端读，页面与 Agent 不分家。

目录按优先级探测，找不到就返回空：地图退化成「本机没有专题包」，不假装有。
"""

from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from ..core.paths import RESOURCE_ROOT

#: 允许用环境变量把「专题包目录」指到别处（测试与外部资料目录都用得上）。
PACK_DIR_ENV = "OA_KNOWLEDGE_PACKS_DIR"


def candidate_dirs() -> list[Path]:
    """候选目录：自定义目录 → 打包副本 → 源码树。"""
    custom = os.environ.get(PACK_DIR_ENV, "").strip()
    dirs: list[Path] = []
    if custom:
        dirs.append(Path(custom).expanduser())
    # 打包时如果带了一份副本，优先用副本；源码态通常不存在，探测成本可忽略。
    dirs.append(RESOURCE_ROOT / "backend" / "app" / "knowledge_packs")
    dirs.append(RESOURCE_ROOT / "frontend" / "src" / "features" / "knowledge" / "packs")
    return dirs


def pack_dir() -> Path | None:
    for directory in candidate_dirs():
        try:
            if directory.is_dir() and any(directory.glob("*.json")):
                return directory
        except OSError:
            continue
    return None


def _stamp(directory: Path) -> tuple[tuple[str, float, int], ...]:
    try:
        files = sorted(directory.glob("*.json"))
        return tuple((str(path), path.stat().st_mtime, path.stat().st_size) for path in files)
    except OSError:
        return ()


@lru_cache(maxsize=8)
def _load_cached(directory: str, stamp: tuple[tuple[str, float, int], ...]) -> tuple[dict[str, Any], ...]:
    del stamp  # 只用来失效缓存
    packs: list[dict[str, Any]] = []
    for path in sorted(Path(directory).glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("id") and data.get("title"):
            packs.append(data)
    return tuple(packs)


def load_packs() -> tuple[dict[str, Any], ...]:
    directory = pack_dir()
    if directory is None:
        return ()
    return _load_cached(str(directory), _stamp(directory))


def get_pack(pack_id: str) -> dict[str, Any] | None:
    wanted = str(pack_id or "").strip().lower()
    if not wanted:
        return None
    for pack in load_packs():
        if str(pack.get("id") or "").strip().lower() == wanted:
            return pack
    return None


def _tokens(text: str) -> set[str]:
    """中英混排的粗切词：中文取二字窗，英文取长度 ≥2 的词。

    以前 `match_packs` 拿整句话做子串匹配，用户说「帮我做一份会议纪要」时，
    没有哪个包的标题/标签会完整包含这句话，结果一个候选都召回不了。
    改成按词打分，才能真的缩小范围。
    """
    lowered = str(text or "").lower()
    tokens: set[str] = set()
    for word in re.findall(r"[a-z][a-z0-9\-]{1,}", lowered):
        tokens.add(word)
    for run in re.findall(r"[\u4e00-\u9fff]+", lowered):
        for index in range(len(run) - 1):
            tokens.add(run[index : index + 2])
    return tokens


def match_packs(query: str, *, limit: int = 8) -> list[dict[str, Any]]:
    """按标题 / 分类 / 标签 / 摘要做字面匹配；只用来缩小候选，不做语义猜测。"""
    needle = str(query or "").strip().lower()
    if not needle:
        return list(load_packs())[:limit]
    query_tokens = _tokens(needle)
    if not query_tokens:
        return []
    hits: list[tuple[int, dict[str, Any]]] = []
    for pack in load_packs():
        title = str(pack.get("title") or "").lower()
        category = str(pack.get("category") or "").lower()
        summary = str(pack.get("summary") or "").lower()
        tags = " ".join(str(tag) for tag in pack.get("tags") or []).lower()
        title_hits = len(query_tokens & _tokens(title))
        category_hits = len(query_tokens & _tokens(category))
        tag_hits = len(query_tokens & _tokens(tags))
        summary_hits = len(query_tokens & _tokens(summary))
        score = title_hits * 3 + category_hits * 2 + tag_hits * 2 + summary_hits
        if score:
            hits.append((score, pack))
    hits.sort(key=lambda item: (-item[0], str(item[1].get("id") or "")))
    return [pack for _, pack in hits[: max(1, limit)]]
