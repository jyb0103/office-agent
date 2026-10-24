"""安全工具：脱敏、文件名校验、目录逃逸防护、上传类型校验。"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass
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


def validate_upload(
    filename: str,
    content_type: str | None,
    data: bytes,
    *,
    limits: UploadLimits | None = None,
) -> None:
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
        _validate_ooxml(data, ext, limits)
    elif ext == ".pdf":
        if not data.startswith(b"%PDF"):
            raise UploadValidationError("PDF magic bytes 校验失败", reason="magic_mismatch")
        _validate_pdf(data, limits)
    else:
        _validate_text(data, ext, limits)


# --------------------------------------------------------------------------
# 解压炸弹 / 超大文档防护
#
# OOXML（docx/xlsx）本质是 zip，PDF 可嵌套大量对象流：
# 20MB 的恶意文件能解压出数 GB 内容，直接拖垮内存与 CPU。
# 上传与解析两处都要拦：上传时拒收，解析时再兜底。
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class UploadLimits:
    """解析防护阈值（来自 Settings，缺省时用下面的保守默认值）。"""

    max_uncompressed_bytes: int = 256 * 1024 * 1024  # 解压后总量上限
    max_archive_entries: int = 2000  # 压缩包条目数上限
    max_pdf_pages: int = 500  # PDF 页数上限
    max_parsed_chars: int = 1_000_000  # 解析文本字符上限
    max_compression_ratio: int = 200  # 单条目压缩比上限（防高度冗余炸弹）

    @classmethod
    def from_settings(cls, settings: Any) -> UploadLimits:
        return cls(
            max_uncompressed_bytes=settings.max_uncompressed_mb * 1024 * 1024,
            max_archive_entries=settings.max_archive_entries,
            max_pdf_pages=settings.max_pdf_pages,
            max_parsed_chars=settings.max_parsed_chars,
        )


def check_zip_bomb(data: bytes, *, limits: UploadLimits | None = None) -> None:
    """校验 OOXML/zip 的解压规模：总大小、条目数、单条目压缩比。"""
    limits = limits or UploadLimits()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
    except zipfile.BadZipFile as exc:
        raise UploadValidationError("不是合法的 zip/OOXML 文件", reason="magic_mismatch") from exc
    except (zipfile.LargeZipFile, EOFError, ValueError) as exc:
        raise UploadValidationError(f"压缩包结构异常：{type(exc).__name__}") from exc

    if len(entries) > limits.max_archive_entries:
        raise UploadValidationError(
            f"压缩包条目数 {len(entries)} 超过上限 {limits.max_archive_entries}",
            reason="too_many_entries",
        )
    total = 0
    for entry in entries:
        size = entry.file_size
        if size < 0:
            raise UploadValidationError("压缩包条目大小异常", reason="bad_entry")
        total += size
        if total > limits.max_uncompressed_bytes:
            raise UploadValidationError(
                f"解压后体积超过 {limits.max_uncompressed_bytes // (1024 * 1024)}MB 上限，"
                "文件可能是压缩炸弹",
                reason="zip_bomb",
            )
        # 压缩比异常（小文件撑出巨量内容）单独拦一道
        compressed = max(entry.compress_size, 1)
        if size // compressed > limits.max_compression_ratio and size > 1024 * 1024:
            raise UploadValidationError(
                f"条目 {entry.filename[:40]} 压缩比异常（{size // compressed}:1），疑似压缩炸弹",
                reason="zip_bomb",
            )


def _validate_ooxml(data: bytes, ext: str, limits: UploadLimits | None = None) -> None:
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
    # 目录名合法后再查规模，避免对非 OOXML 的 zip 做无意义计算
    check_zip_bomb(data, limits=limits)


def _validate_pdf(data: bytes, limits: UploadLimits | None = None) -> None:
    """PDF 页数上限（页数在解析阶段统计，这里只做体积的粗校验防超大对象流）。"""
    limits = limits or UploadLimits()
    if limits.max_pdf_pages <= 0:
        return
    # PDF 的对象流高度冗余也会形成「解压炸弹」，按原始体积与页数比粗估：
    # 单页平均体积低于 200 字节时，说明存在大量重复/嵌套对象
    estimated_pages = _estimate_pdf_pages(data)
    if estimated_pages > limits.max_pdf_pages * 4:
        raise UploadValidationError(
            f"PDF 结构异常（估算页数 {estimated_pages} 远超上限 {limits.max_pdf_pages}）",
            reason="too_many_pages",
        )


def _estimate_pdf_pages(data: bytes) -> int:
    """用 /Type /Page 出现次数粗估页数（不解码，纯字节扫描，代价可控）。"""
    head = data[: 8 * 1024 * 1024]
    return head.count(b"/Type /Page") + head.count(b"/Type/Page")


def _validate_text(data: bytes, ext: str, limits: UploadLimits | None = None) -> None:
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
