"""本地文件存储：上传目录 / 产物目录，统一做路径逃逸防护与文件名清洗。"""

from __future__ import annotations

import contextlib
from pathlib import Path

from ..core.config import Settings
from ..core.security import ensure_within, safe_filename
from ..core.utils import new_id


class LocalFileStorage:
    def __init__(self, settings: Settings):
        self.uploads_root = settings.uploads_path
        self.artifacts_root = settings.artifacts_path
        self.trash_root = settings.trash_path
        self.uploads_root.mkdir(parents=True, exist_ok=True)
        self.artifacts_root.mkdir(parents=True, exist_ok=True)
        self.trash_root.mkdir(parents=True, exist_ok=True)

    def save_upload(self, thread_id: str, filename: str, data: bytes) -> tuple[Path, str]:
        ext = Path(safe_filename(filename)).suffix.lower()
        stored = self.uploads_root / f"{new_id('f')}{ext}"
        stored.write_bytes(data)
        return ensure_within(stored, self.uploads_root), ext

    def save_text(self, stored_path: Path, text: str) -> Path:
        # 注意不能与原文件同名（txt/md 上传时 with_suffix 会覆盖原文件）
        text_path = stored_path.with_suffix(".parsed.txt")
        text_path.write_text(text, encoding="utf-8", newline="\n")
        return text_path

    def new_artifact_path(self, filename: str) -> Path:
        target = self.artifacts_root / safe_filename(filename)
        if target.exists():
            target = self.artifacts_root / f"{target.stem}_{new_id('d')[-4:]}{target.suffix}"
        return ensure_within(target, self.artifacts_root)

    def preview_path(self, artifact_path: Path) -> Path:
        return artifact_path.with_suffix(".preview.html")

    def write_text(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def read_text(self, path: str) -> str:
        return Path(path).read_text(encoding="utf-8", errors="replace")

    def exists(self, path: str) -> bool:
        return bool(path) and Path(path).exists()

    def trash(self, path: str) -> str:
        """软删配套：把文件移入 data/trash/（保留原文件名 + 短 ID，避免重名）。"""
        source = Path(path)
        if not source.exists():
            return ""
        target = self.trash_root / f"{new_id('t')}_{safe_filename(source.name)}"
        with contextlib.suppress(OSError):
            source.replace(target)
            return str(target)
        return ""

    def delete(self, path: str) -> None:
        with contextlib.suppress(OSError):
            Path(path).unlink(missing_ok=True)
