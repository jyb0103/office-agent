"""测试辅助：SSE 解析、DOCX 校验、运行发起。"""

from __future__ import annotations

import io
import json
from collections.abc import Iterable

import httpx


def read_sse(lines: Iterable[str], stop_at: str | None = None) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    event: str | None = None
    data: str | None = None
    for line in lines:
        if line.startswith(":"):
            continue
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


def make_docx(lines: list[str]) -> bytes:
    from docx import Document

    document = Document()
    for line in lines:
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def docx_parts(content: bytes) -> tuple[list[str], list[str]]:
    """返回 (全部段落文本, 标题样式段落)。"""
    from docx import Document

    document = Document(io.BytesIO(content))
    paragraphs = [
        (paragraph.text or "").strip()
        for paragraph in document.paragraphs
        if (paragraph.text or "").strip()
    ]
    headings = [
        (paragraph.text or "").strip()
        for paragraph in document.paragraphs
        if (paragraph.style.name or "").lower().startswith(("heading", "title"))
    ]
    return paragraphs, headings


def start_run(
    client: httpx.Client,
    thread_id: str,
    message: str = "把这份材料整理成 600 字周报，发我邮箱草稿",
    *,
    prefix: str = "/api/v1",
):
    return client.stream(
        "POST",
        f"{prefix}/threads/{thread_id}/runs/stream",
        json={"message": message, "mode": "mock"},
    )


def approved_flow(
    client: httpx.Client,
    thread_id: str,
    *,
    prefix: str = "/api/v1",
    message: str = "把这份材料整理成 600 字周报，发我邮箱草稿",
) -> list[tuple[str, dict]]:
    """走完整批准链路，返回全部事件。"""
    with start_run(client, thread_id, message, prefix=prefix) as response:
        assert response.status_code == 200, response.text
        lines = response.iter_lines()
        events = read_sse(lines, stop_at="approval.required")
        approval_id = events[-1][1]["approval_id"]
        decision = client.post(
            f"{prefix}/threads/{thread_id}/approvals/{approval_id}",
            json={"decision": "approved", "comment": "可以"},
        )
        assert decision.status_code == 200, decision.text
        events += read_sse(lines)
    return events
