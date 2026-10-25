"""审批策略走完整条链路：请求体 → RunContext → 引擎判定 → SSE 事件。

只测「模式有没有真的传下去」，判定矩阵的细节在 unit/test_approval_modes.py。
"""

from __future__ import annotations

import httpx
from tests.helpers import read_sse

PREFIX = "/api/v1"


def _run_events(
    client: httpx.Client, thread_id: str, *, approval_mode: str | None
) -> list[tuple[str, dict]]:
    body: dict[str, object] = {"message": "把这份材料整理成 600 字周报", "mode": "mock"}
    if approval_mode is not None:
        body["approval_mode"] = approval_mode
    with client.stream("POST", f"{PREFIX}/threads/{thread_id}/runs/stream", json=body) as response:
        assert response.status_code == 200, response.text
        return read_sse(response.iter_lines(), stop_at="approval.required")


def test_all_allow_runs_without_approval(client: httpx.Client) -> None:
    thread_id = client.post(f"{PREFIX}/threads", json={}).json()["thread_id"]

    events = _run_events(client, thread_id, approval_mode="all_allow")
    names = [name for name, _ in events]
    assert "approval.required" not in names
    assert "run.started" in names


def test_default_mode_still_asks_for_high_risk_write(client: httpx.Client) -> None:
    thread_id = client.post(f"{PREFIX}/threads", json={}).json()["thread_id"]

    events = _run_events(client, thread_id, approval_mode=None)
    names = [name for name, _ in events]
    # conftest 把 doc.generate_report 配进了审批规则，默认档必须停下来问
    assert "approval.required" in names


def test_unknown_mode_falls_back_to_default(client: httpx.Client) -> None:
    thread_id = client.post(f"{PREFIX}/threads", json={}).json()["thread_id"]

    events = _run_events(client, thread_id, approval_mode="放行吧")
    assert "approval.required" in [name for name, _ in events]
