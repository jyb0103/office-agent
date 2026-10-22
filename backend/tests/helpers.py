"""测试辅助：SSE 帧解析 + DOCX 校验。"""

from __future__ import annotations

import io
import json
from typing import Iterable


def read_events(lines: Iterable[str], stop_at: str | None = None) -> list[tuple[str, dict]]:
    """解析 SSE 行流；stop_at 命中时返回（此时流仍保持打开，可继续读）。"""
    events: list[tuple[str, dict]] = []
    event: str | None = None
    data: str | None = None
    for line in lines:
        if line.startswith(":"):
            continue  # 注释心跳
        if line.startswith("event:"):
            event = line[len("event:") :].strip()
        elif line.startswith("data:"):
            data = line[len("data:") :].strip()
        elif line == "":
            if event and data is not None:
                events.append((event, json.loads(data)))
                if stop_at and event == stop_at:
                    return events
            event, data = None, None
    if event and data is not None:
        events.append((event, json.loads(data)))
    return events


def names(events: list[tuple[str, dict]]) -> list[str]:
    return [name for name, _ in events]


def first_index(events: list[tuple[str, dict]], event_name: str, tool: str | None = None) -> int:
    for i, (name, data) in enumerate(events):
        if name != event_name:
            continue
        if tool is None or data.get("tool") == tool:
            return i
    return -1


def tool_events(events: list[tuple[str, dict]]) -> list[dict]:
    return [data for name, data in events if name == "tool.finished"]


def docx_text(content: bytes) -> tuple[list[str], list[str]]:
    """返回 (段落列表, 标题样式段落列表)。"""
    from docx import Document

    doc = Document(io.BytesIO(content))
    paragraphs = [(p.text or "").strip() for p in doc.paragraphs if (p.text or "").strip()]
    headings = [
        (p.text or "").strip()
        for p in doc.paragraphs
        if (p.style.name or "").lower().startswith(("heading", "title"))
    ]
    return paragraphs, headings


def make_docx(text_lines: list[str]) -> bytes:
    from docx import Document

    doc = Document()
    for line in text_lines:
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
