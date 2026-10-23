"""通用工具：时间/ID/文本/进程信息。"""

from __future__ import annotations

import hashlib
import re
import subprocess
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import PROJECT_ROOT

TZ = timezone(timedelta(hours=8))


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def now_dt() -> datetime:
    return datetime.now(TZ)


def new_id(prefix: str) -> str:
    if prefix == "r":
        return f"r_{datetime.now(TZ):%Y%m%d}_{uuid.uuid4().hex[:6]}"
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(256 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def count_chars(text: str) -> int:
    return len(re.sub(r"\s", "", text or ""))


def week_label(dt: datetime | None = None) -> str:
    dt = dt or now_dt()
    year, week, _ = dt.isocalendar()
    return f"{year}-W{week:02d}"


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
    return (title or "").strip().lower() in DEFAULT_THREAD_TITLES


def derive_thread_title(message: str, limit: int = 24) -> str:
    text = re.sub(r"\s+", " ", message or "").strip()
    if not text:
        return ""
    return text if len(text) <= limit else text[:limit] + "…"


def detect_git_sha() -> str:
    """读取当前 commit（只读，失败返回空串）。"""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607 - 只读调用，git 由 PATH 提供
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        return result.stdout.strip() if result.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):  # pragma: no cover - 环境差异
        return ""
