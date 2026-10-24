"""文件解析实现：docx / txt / md / csv / pdf -> 纯文本。

失败统一抛 ParseFailure（服务层转 AppError(FILE_PARSE_ERROR)），不抛裸异常。
"""

from __future__ import annotations

import csv
import io
import zipfile
from typing import Any

from ..core.security import SUPPORTED_UPLOAD_EXTS, UploadLimits, check_zip_bomb
from ..domain.enums import ErrorCode


class ParseFailure(Exception):
    def __init__(self, message: str, code: ErrorCode = ErrorCode.FILE_PARSE_ERROR):
        super().__init__(message)
        self.message = message
        self.code = code


def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ParseFailure("文本编码无法识别，请另存为 UTF-8 后重试")


def _guard_zip(data: bytes, limits: UploadLimits | None = None) -> None:
    """OOXML 解析前先查解压规模，挡住压缩炸弹。"""
    try:
        check_zip_bomb(data, limits=limits)
    except ValueError as exc:
        raise ParseFailure(f"文件结构异常：{exc}") from exc


def _parse_docx(data: bytes, limits: UploadLimits | None = None) -> str:
    _guard_zip(data, limits)
    try:
        from docx import Document
    except ImportError as exc:  # pragma: no cover - 依赖缺失
        raise ParseFailure("docx 解析依赖 python-docx 未安装") from exc
    try:
        document = Document(io.BytesIO(data))
    except (zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise ParseFailure(f"DOCX 文件损坏或格式不正确：{exc}") from exc
    except Exception as exc:
        raise ParseFailure(f"DOCX 解析失败：{type(exc).__name__}") from exc
    parts: list[str] = []
    for para in document.paragraphs:
        text = (para.text or "").strip()
        if text:
            parts.append(text)
    for table in document.tables:
        for row in table.rows:
            cells = [(cell.text or "").strip() for cell in row.cells]
            line = " | ".join(cell for cell in cells if cell)
            if line:
                parts.append(line)
    if not parts:
        raise ParseFailure("DOCX 中没有可提取的文字（可能是纯图片文档）")
    return "\n".join(parts)


def _parse_pdf(data: bytes, limits: UploadLimits | None = None) -> str:
    limits = limits or UploadLimits()
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ParseFailure("PDF 解析依赖 pypdf 未安装，请先安装 pypdf") from exc
    try:
        reader = PdfReader(io.BytesIO(data))
    except Exception as exc:
        raise ParseFailure(f"PDF 解析失败：{exc}") from exc
    # 页数上限：超大 PDF 逐页抽取文本会长时间占用 CPU
    if len(reader.pages) > limits.max_pdf_pages:
        raise ParseFailure(
            f"PDF 共 {len(reader.pages)} 页，超过 {limits.max_pdf_pages} 页上限，请拆分后再上传"
        )
    try:
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
    except Exception as exc:
        raise ParseFailure(f"PDF 文本抽取失败：{type(exc).__name__}") from exc
    text = "\n".join(page for page in pages if page)
    if not text.strip():
        raise ParseFailure("PDF 中没有可提取的文字（可能是扫描件，需 OCR）")
    return text


def _parse_xlsx(data: bytes, limits: UploadLimits | None = None) -> str:
    """xlsx 解析为「表头 + 行摘要」文本（最多 200 行，避免超大文件拖垮提示词）。"""
    _guard_zip(data, limits)
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover - 依赖缺失
        raise ParseFailure("xlsx 解析依赖 openpyxl 未安装") from exc
    try:
        workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise ParseFailure(f"XLSX 解析失败：{exc}") from exc
    try:
        sheet = workbook.worksheets[0]
        rows: list[list[str]] = []
        for index, row in enumerate(sheet.iter_rows(values_only=True)):
            if index >= 201:
                break
            cells = ["" if value is None else str(value).strip() for value in row]
            if any(cells):
                rows.append(cells)
    finally:
        workbook.close()
    if not rows:
        raise ParseFailure("XLSX 中没有可用数据")
    header = rows[0]
    lines = ["【工作表】" + sheet.title, "【表头】" + " | ".join(header)]
    for index, row in enumerate(rows[1:], start=1):
        pairs = [
            f"{header[column] if column < len(header) and header[column] else f'列{column + 1}'}={value}"
            for column, value in enumerate(row)
            if value
        ]
        if pairs:
            lines.append(f"第{index}行：" + "；".join(pairs))
    if sheet.max_row and sheet.max_row > 201:
        lines.append(f"（已截断，原表共 {sheet.max_row} 行）")
    return "\n".join(lines)


def _parse_csv(data: bytes) -> str:
    text = _decode_text(data)
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error as exc:
        raise ParseFailure(f"CSV 解析失败：{exc}") from exc
    lines = [" | ".join(cell.strip() for cell in row if cell.strip()) for row in rows]
    lines = [line for line in lines if line]
    if not lines:
        raise ParseFailure("CSV 内容为空")
    return "\n".join(lines)


def parse_bytes(data: bytes, ext: str, limits: UploadLimits | None = None) -> str:
    ext = ext.lower()
    if ext not in SUPPORTED_UPLOAD_EXTS:
        raise ParseFailure(
            f"不支持的文件类型 {ext}，支持：{', '.join(sorted(SUPPORTED_UPLOAD_EXTS))}"
        )
    if not data:
        raise ParseFailure("文件内容为空")
    limits = limits or UploadLimits()
    if ext == ".docx":
        text = _parse_docx(data, limits)
    elif ext == ".pdf":
        text = _parse_pdf(data, limits)
    elif ext == ".csv":
        text = _parse_csv(data)
    elif ext == ".xlsx":
        text = _parse_xlsx(data, limits)
    else:
        text = _decode_text(data)
    text = text.replace("\r\n", "\n").strip()
    if not text:
        raise ParseFailure("文件中没有可用文字")
    # 文本长度上限：防止把超长内容整段塞进提示词（成本与超时双重风险）
    if len(text) > limits.max_parsed_chars:
        text = (
            text[: limits.max_parsed_chars]
            + f"\n\n（已截断：原文 {len(text):,} 字，仅保留前 {limits.max_parsed_chars:,} 字）"
        )
    return text


class LocalFileParser:
    """FileParser 端口实现。"""

    def __init__(self, settings: Any = None) -> None:
        self.limits = (
            UploadLimits.from_settings(settings) if settings is not None else UploadLimits()
        )

    @property
    def supported_exts(self) -> set[str]:
        return set(SUPPORTED_UPLOAD_EXTS)

    def parse(self, data: bytes, ext: str) -> str:
        return parse_bytes(data, ext, self.limits)
