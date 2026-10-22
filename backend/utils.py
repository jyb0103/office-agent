"""通用小工具：时间、ID、哈希、脱敏。"""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

# 项目统一使用北京时间（契约要求 ISO-8601 带时区）
TZ = timezone(timedelta(hours=8))


def now_iso() -> str:
    """当前时间，ISO-8601 带 +08:00 时区。"""
    return datetime.now(TZ).isoformat(timespec="seconds")


def now_dt() -> datetime:
    return datetime.now(TZ)


def new_id(prefix: str) -> str:
    """生成短 ID，例如 th_1a2b3c4d / r_20261022_9f3a。"""
    if prefix == "r":
        return f"r_{datetime.now(TZ):%Y%m%d}_{uuid.uuid4().hex[:4]}"
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 256), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# 敏感字段名（事件 input/output 脱敏用）
_SENSITIVE_KEYS = ("password", "passwd", "secret", "api_key", "apikey", "token", "credential")


def sanitize(value: Any) -> Any:
    """递归脱敏：只按字段名屏蔽，不做激进内容替换（邮箱在契约里允许展示）。"""
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if any(s in str(k).lower() for s in _SENSITIVE_KEYS):
                out[k] = "***"
            else:
                out[k] = sanitize(v)
        return out
    if isinstance(value, list):
        return [sanitize(v) for v in value]
    if isinstance(value, str):
        # 过长字符串在事件里截断，避免 SSE 帧过大
        return value if len(value) <= 2000 else value[:2000] + "…(截断)"
    return value


def safe_filename(name: str) -> str:
    """生成可安全落盘的文件名（保留中文，去掉路径与 Windows 非法字符）。"""
    name = Path(name or "artifact").name
    name = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", name).strip(" .")
    return name[:120] or "artifact"


def week_label(dt: datetime | None = None) -> str:
    """ISO 周标签，例如 2026-W43。"""
    dt = dt or now_dt()
    year, week, _ = dt.isocalendar()
    return f"{year}-W{week:02d}"


def count_chars(text: str) -> int:
    """按去空白字符计数（中文办公场景更符合直觉）。"""
    return len(re.sub(r"\s", "", text or ""))


# 未命名会话的默认标题（新建后、用户还没发首条消息时显示）
DEFAULT_THREAD_TITLES = {
    "",
    "新的会话",
    "新会话",
    "未命名会话",
    "未命名",
    "new chat",
    "new conversation",
}


def is_default_thread_title(title: str | None) -> bool:
    """判断是否为默认/空标题；只有默认标题才允许用首条消息回填。"""
    return (title or "").strip().lower() in DEFAULT_THREAD_TITLES


def derive_thread_title(message: str, limit: int = 24) -> str:
    """用首条用户消息生成会话标题：折叠换行/连续空白，取前 limit 个字符，超长加「…」。"""
    text = re.sub(r"\s+", " ", message or "").strip()
    if not text:
        return ""
    return text if len(text) <= limit else text[:limit] + "…"
