"""文件解析：docx / txt / md / csv / pdf -> 纯文本。

失败一律抛 ParseError（由接口层转 422 FILE_PARSE_ERROR），不抛裸异常。
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

SUPPORTED_EXTS = {".docx", ".txt", ".md", ".csv", ".pdf"}


class ParseError(Exception):
    def __init__(self, message: str, code: str = "FILE_PARSE_ERROR"):
        super().__init__(message)
        self.code = code
        self.message = message


def _decode_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ParseError("文本编码无法识别，请另存为 UTF-8 后重试")


def _parse_docx(data: bytes) -> str:
    try:
        from docx import Document
    except ImportError as exc:  # pragma: no cover - 依赖缺失时给出可读提示
        raise ParseError("docx 解析依赖 python-docx 未安装") from exc
    try:
        doc = Document(io.BytesIO(data))
    except Exception as exc:
        raise ParseError(f"DOCX 文件损坏或格式不正确：{exc}") from exc
    parts: list[str] = []
    for para in doc.paragraphs:
        text = (para.text or "").strip()
        if text:
            parts.append(text)
    for table in doc.tables:
        for row in table.rows:
            cells = [(c.text or "").strip() for c in row.cells]
            line = " | ".join(c for c in cells if c)
            if line:
                parts.append(line)
    if not parts:
        raise ParseError("DOCX 中没有可提取的文字（可能是纯图片文档）")
    return "\n".join(parts)


def _parse_pdf(data: bytes) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ParseError("PDF 解析依赖 pypdf 未安装，请先安装 pypdf") from exc
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
    except Exception as exc:
        raise ParseError(f"PDF 解析失败：{exc}") from exc
    text = "\n".join(p for p in pages if p)
    if not text.strip():
        raise ParseError("PDF 中没有可提取的文字（可能是扫描件，需 OCR）")
    return text


def _parse_csv(data: bytes) -> str:
    text = _decode_text(data)
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error as exc:
        raise ParseError(f"CSV 解析失败：{exc}") from exc
    lines = [" | ".join(cell.strip() for cell in row if cell.strip()) for row in rows]
    lines = [ln for ln in lines if ln]
    if not lines:
        raise ParseError("CSV 内容为空")
    return "\n".join(lines)


def parse_bytes(data: bytes, ext: str) -> str:
    """按扩展名解析为文本；ext 带点（.docx）。"""
    ext = ext.lower()
    if ext not in SUPPORTED_EXTS:
        raise ParseError(f"不支持的文件类型 {ext}，支持：{', '.join(sorted(SUPPORTED_EXTS))}")
    if not data:
        raise ParseError("文件内容为空")
    if ext == ".docx":
        text = _parse_docx(data)
    elif ext == ".pdf":
        text = _parse_pdf(data)
    elif ext == ".csv":
        text = _parse_csv(data)
    else:  # .txt / .md
        text = _decode_text(data)
    text = text.replace("\r\n", "\n").strip()
    if not text:
        raise ParseError("文件中没有可用文字")
    return text


def parse_file(path: Path, ext: str | None = None) -> str:
    return parse_bytes(path.read_bytes(), ext or path.suffix)
