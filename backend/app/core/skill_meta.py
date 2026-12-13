"""SKILL.md frontmatter 的统一解析。

为什么单独抽一个模块：读取技能的地方有俩——`agents/runtime.py`（装运行时）
和 `services/skill_importer.py`（从 GitHub 导入）。两边各写一份解析器，
迟早会走偏：导入器认得 YAML 折叠块、运行时认不得，就会出现「导进来时
description 是好的，装上之后变空」这种症状。

所以规则只写一份，两边都从这里取。

必须用真的 YAML 解析器（PyYAML 已是后端声明依赖），不能手写 `key: value`
那一套——外部技能的 frontmatter 是 YAML 的完整子集，手写解析会踩三个坑：

1. `description: >` 折叠块：手写解析只读到 `>`，正文整段丢掉 → 描述变空；
2. `triggers:` 下面挂 `- xxx` 的列表：手写解析读不到任何一项 → 触发词全丢；
3. 值里有冒号（`a: b: c`）：手写解析按第一个冒号切，剩下的一起进值里。

PyYAML 万一不在环境里，退回手写解析——不能让导入整个失败。
"""

from __future__ import annotations

from typing import Any

__all__ = ["parse_frontmatter", "split_triggers", "stringify_meta"]


def stringify_meta(value: Any) -> str:
    """把 YAML 里的各种类型压成字符串。

    列表/字典不该直接 str()——那会变成 `['a', 'b']` 这种 Python 字面量文本，
    后面按逗号切触发词就会切出带引号的碎片。列表按逗号连接（触发词本来就是
    这个形状），字典取它的 value。
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple)):
        return ", ".join(stringify_meta(item) for item in value)
    if isinstance(value, dict):
        return ", ".join(stringify_meta(item) for item in value.values())
    return str(value).strip()


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    """拆出 frontmatter 字典与正文。"""
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    raw_meta = parts[1]
    body = parts[2].strip()
    try:
        import yaml

        loaded = yaml.safe_load(raw_meta) or {}
        if isinstance(loaded, dict):
            meta = {
                str(key).strip().lower(): stringify_meta(value)
                for key, value in loaded.items()
            }
            return meta, body
    except Exception:  # noqa: S110 - YAML 解析失败是预期降级，下面手写解析就是兜底
        # YAML 解析不了不致命：退回手写那一套，至少还能读出简单格式。
        pass
    meta = {}
    for line in raw_meta.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip().lower()] = value.strip()
    return meta, body


def split_triggers(raw: str) -> list[str]:
    """切触发词。

    YAML 列表已经拍平成 `a, b, c` 了，这里按逗号切。但单个触发词里也可能
    自带逗号（中文里少见），所以切完再去掉残留的方括号与引号。
    """
    raw = raw.strip()
    if raw.startswith("[") and raw.endswith("]"):
        raw = raw[1:-1]
    out: list[str] = []
    for piece in raw.split(","):
        piece = piece.strip().strip("'\"")
        if piece:
            out.append(piece)
    return out
