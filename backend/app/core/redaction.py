"""密钥脱敏：只处理**高置信度**的密钥形状，不碰普通业务文本。

为什么放在 core：供应商适配层（模型输出）与安全服务（工具结果）都要用，
放在任一侧都会让另一侧反向依赖。规则必须窄——把「合同编号」「金额」误判成
密钥并打码，比漏打一次更伤可用性。
"""

from __future__ import annotations

import re

__all__ = ["has_secret", "redact_secrets"]

_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bsk-[A-Za-z0-9]{16,}\b"), "sk-***"),
    (re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"), "ghp_***"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"), "github_pat_***"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AKIA***"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), "***JWT***"),
    # key=value / key: value 形式：只打码值，保留键名，便于排查是哪一项泄漏
    (
        re.compile(
            r"(?i)\b(api[_-]?key|access[_-]?token|secret[_-]?key|password|passwd)\b"
            r"(\s*[:=]\s*)([\"']?)([A-Za-z0-9_\-./+]{12,})(\3)"
        ),
        r"\1\2\3***\5",
    ),
)


def has_secret(text: str) -> bool:
    value = str(text or "")
    return any(pattern.search(value) for pattern, _ in _PATTERNS)


def redact_secrets(text: str) -> str:
    """把疑似密钥替换成占位符；没有命中就原样返回（不做任何规范化）。"""
    value = str(text or "")
    if not value:
        return value
    for pattern, replacement in _PATTERNS:
        value = pattern.sub(replacement, value)
    return value
