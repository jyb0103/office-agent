"""安全工具：脱敏、文件名校验、目录逃逸防护、上传类型校验。"""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from typing import Any

SUPPORTED_UPLOAD_EXTS = {".docx", ".txt", ".md", ".csv", ".pdf", ".xlsx"}

# 扩展名 -> 允许的 MIME（application/octet-stream 与空值按浏览器兼容放行）
ALLOWED_MIME: dict[str, set[str]] = {
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/zip",
        "application/octet-stream",
        "",
    },
    ".xlsx": {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-excel",
        "application/zip",
        "application/octet-stream",
        "",
    },
    ".pdf": {"application/pdf", "application/octet-stream", ""},
    ".csv": {
        "text/csv",
        "application/csv",
        "text/plain",
        "application/vnd.ms-excel",
        "application/octet-stream",
        "",
    },
    ".txt": {"text/plain", "application/octet-stream", ""},
    ".md": {"text/markdown", "text/plain", "application/octet-stream", ""},
}


class UploadValidationError(ValueError):
    """上传校验失败：扩展名/MIME/magic bytes/大小。"""

    def __init__(self, message: str, *, reason: str = "invalid"):
        super().__init__(message)
        self.message = message
        self.reason = reason


def validate_upload(filename: str, content_type: str | None, data: bytes) -> None:
    """扩展名 + MIME + magic bytes 三重校验（xlsx/docx 用 zip 内目录区分）。"""
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_UPLOAD_EXTS:
        raise UploadValidationError(
            f"不支持的文件类型 {ext or '（无扩展名）'}，支持：{', '.join(sorted(SUPPORTED_UPLOAD_EXTS))}",
            reason="unsupported_type",
        )
    mime = (content_type or "").split(";", 1)[0].strip().lower()
    if mime not in ALLOWED_MIME.get(ext, set()):
        raise UploadValidationError(
            f"文件 MIME 与扩展名不符：{mime or '（空）'}（{ext}）", reason="mime_mismatch"
        )
    if not data:
        raise UploadValidationError("文件内容为空", reason="empty")
    if ext in (".docx", ".xlsx"):
        _validate_ooxml(data, ext)
    elif ext == ".pdf":
        if not data.startswith(b"%PDF"):
            raise UploadValidationError("PDF magic bytes 校验失败", reason="magic_mismatch")
    else:
        _validate_text(data, ext)


def _validate_ooxml(data: bytes, ext: str) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = archive.namelist()
    except zipfile.BadZipFile as exc:
        raise UploadValidationError(
            f"{ext} magic bytes 校验失败（不是合法 zip/OOXML）", reason="magic_mismatch"
        ) from exc
    expected = "word/" if ext == ".docx" else "xl/"
    if not any(name.startswith(expected) for name in names):
        raise UploadValidationError(
            f"文件内容与扩展名不符：{ext} 但缺少 {expected} 目录", reason="magic_mismatch"
        )


def _validate_text(data: bytes, ext: str) -> None:
    if ext in (".csv", ".txt", ".md") and b"\x00" in data[:4096]:
        raise UploadValidationError("文本文件包含二进制内容", reason="magic_mismatch")
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            data.decode(encoding)
            return
        except UnicodeDecodeError:
            continue
    raise UploadValidationError("文本编码无法识别（支持 UTF-8/GB18030）", reason="magic_mismatch")


_SENSITIVE_KEYS = (
    "password",
    "passwd",
    "secret",
    "api_key",
    "apikey",
    "token",
    "credential",
    "authorization",
)


def sanitize(value: Any) -> Any:
    """按字段名递归脱敏；邮箱允许展示（契约要求），但日志里用 mask_email。"""
    if isinstance(value, dict):
        return {
            key: "***" if any(s in str(key).lower() for s in _SENSITIVE_KEYS) else sanitize(val)
            for key, val in value.items()
        }
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    if isinstance(value, str):
        return value if len(value) <= 2000 else value[:2000] + "…(截断)"
    return value


def mask_email(value: str) -> str:
    """日志脱敏：a***@example.com。"""
    match = re.match(r"^([^@\s]{1,2})[^@\s]*(@[^@\s]+)$", value or "")
    return f"{match.group(1)}***{match.group(2)}" if match else value


def safe_filename(name: str) -> str:
    """保留中文，去掉路径与 Windows 非法字符，限制长度。"""
    base = Path(name or "artifact").name
    base = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", base).strip(" .")
    return base[:120] or "artifact"


def ensure_within(path: Path, root: Path) -> Path:
    """防止路径穿越：解析后的文件必须位于 root 内。"""
    resolved = path.resolve()
    root_resolved = root.resolve()
    if root_resolved not in resolved.parents and resolved != root_resolved:
        raise ValueError(f"路径越界：{path}")
    return resolved


def is_supported_upload(filename: str) -> bool:
    return Path(filename).suffix.lower() in SUPPORTED_UPLOAD_EXTS


def masked_secret(value: str) -> str:
    """密钥脱敏展示：sk-****abcd。"""
    if not value:
        return ""
    return f"{value[:3]}****{value[-4:]}" if len(value) > 8 else "****"
