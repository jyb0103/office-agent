"""主链路集成测试：批准 / 拒绝 / 超时 / 审计 / DOCX / outbox。"""

from __future__ import annotations

from pathlib import Path

import httpx
from tests.helpers import approved_flow, docx_parts, make_docx, read_sse, start_run

SAMPLE = [
    "一、本周进展",
    "完成 V2.1 分层重构，接口双前缀打通。",
    "Agent 主链路联调通过，事件可持久化重放。",
    "二、关键数据",
    "8 张表迁移成功，mock 链路 30 帧事件。",
    "三、风险与问题",
    "真实模型 ReAct 尚未实现，需 B4 补齐。",
    "四、下周计划",
    "完成 B3 基础功能与前端联调。",
]


def prepared_thread(client: httpx.Client) -> dict:
    thread = client.post("/api/v1/threads", json={"title": "周报任务"}).json()
    response = client.post(
        f"/api/v1/threads/{thread['thread_id']}/files",
        files={
            "file": (
                "会议记录.docx",
                make_docx(SAMPLE),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert response.status_code == 201, response.text
    return thread


def first_index(events: list[tuple[str, dict]], name: str, tool: str | None = None) -> int:
    for index, (event_name, data) in enumerate(events):
        if event_name != name:
            continue
        if tool is None or data.get("tool") == tool:
            return index
    return -1


def tool_events(events: list[tuple[str, dict]]) -> list[dict]:
    return [data for name, data in events if name == "tool.finished"]


def test_full_run_approved(client: httpx.Client, data_dir: Path):
    thread = prepared_thread(client)
    thread_id = thread["thread_id"]
    outbox = data_dir / "outbox"
    before = set(outbox.glob("*.eml")) if outbox.exists() else set()

    events = approved_flow(client, thread_id)
    names = [name for name, _ in events]

    for required in (
        "run.started",
        "message.delta",
        "message.completed",
        "plan.updated",
        "tool.finished",
        "approval.required",
        "artifact.ready",
        "run.completed",
    ):
        assert required in names, required
    assert all(data.get("version") == 1 and data.get("run_id") for _, data in events)
    run_id = events[0][1]["run_id"]
    assert {data["run_id"] for _, data in events} == {run_id}

    order = [
        first_index(events, "run.started"),
        first_index(events, "message.delta"),
        first_index(events, "plan.updated"),
        first_index(events, "tool.finished", "file.list"),
        first_index(events, "tool.finished", "file.read"),
        first_index(events, "tool.finished", "doc.generate_report"),
        first_index(events, "artifact.ready"),
        first_index(events, "approval.required"),
        first_index(events, "tool.finished", "mail.send"),
        first_index(events, "run.completed"),
    ]
    assert all(index >= 0 for index in order), order
    assert order == sorted(order), order

    started = events[0][1]
    assert started["mode"] == "mock" and started["degraded"] is False
    plan = [data for name, data in events if name == "plan.updated"][-1]
    statuses = {item["id"]: item["status"] for item in plan["todos"]}
    assert statuses == {
        "t1": "completed",
        "t2": "completed",
        "t3": "completed",
        "t4": "completed",
    }
    read_data = next(data for data in tool_events(events) if data["tool"] == "file.read")
    assert "字" in read_data["summary"] and read_data["output"]["chars"] > 0
    assert read_data["subagent"]["id"] == "doc_agent"
    mail_data = next(data for data in tool_events(events) if data["tool"] == "mail.send")
    assert mail_data["ok"] is True and "outbox" in mail_data["output"]["outbox_path"]

    final = events[-1][1]
    assert final["status"] == "completed"
    assert final["tokens"] > 0 and final["cost_cny"] >= 0 and final["elapsed_ms"] >= 0
    assert len(final["artifact_ids"]) == 1
    assert final["approvals"][0]["decision"] == "approved"
    artifact_id = final["artifact_ids"][0]

    meta = client.get(f"/api/v1/artifacts/{artifact_id}").json()
    assert meta["type"] == "docx" and meta["size"] > 10000
    content = client.get(meta["download_url"]).content
    paragraphs, headings = docx_parts(content)
    for section in ["摘要", "本周进展", "关键数据", "风险与问题", "下周计划", "来源引用"]:
        assert section in headings, headings
    text = "\n".join(paragraphs)
    assert "会议记录.docx" in text and "第 " in text
    preview = client.get(meta["preview_url"])
    assert preview.status_code == 200 and "text/html" in preview.headers["content-type"]

    after = set(outbox.glob("*.eml"))
    assert len(after - before) == 1

    run = client.get(f"/api/v1/runs/{run_id}").json()
    assert run["status"] == "completed" and run["tokens"] == final["tokens"]

    audit = client.get(f"/api/v1/threads/{thread_id}/audit").json()
    audit_run = next(item for item in audit["runs"] if item["run_id"] == run_id)
    assert audit_run["status"] == "completed"
    assert audit_run["tokens"] == final["tokens"]
    assert audit_run["approvals"][0]["decision"] == "approved"
    assert audit_run["artifacts"][0]["artifact_id"] == artifact_id

    replay = client.get(f"/api/v1/runs/{run_id}/events", params={"after": 0}).json()
    assert len(replay["events"]) == len(events)


def test_full_run_rejected(client: httpx.Client, data_dir: Path):
    thread = prepared_thread(client)
    thread_id = thread["thread_id"]
    outbox = data_dir / "outbox"
    before = sorted(outbox.glob("*.eml")) if outbox.exists() else []

    with start_run(client, thread_id, "整理周报并发邮件") as response:
        assert response.status_code == 200
        lines = response.iter_lines()
        events = read_sse(lines, stop_at="approval.required")
        approval_id = events[-1][1]["approval_id"]
        decision = client.post(
            f"/api/v1/threads/{thread_id}/approvals/{approval_id}",
            json={"decision": "rejected", "comment": "先不发"},
        )
        assert decision.status_code == 200
        events += read_sse(lines)

    final_event, final = events[-1]
    assert final_event == "run.completed"
    assert final["status"] == "rejected"
    mail_data = next(data for data in tool_events(events) if data["tool"] == "mail.send")
    assert mail_data["ok"] is False
    assert mail_data["output"]["skipped"] is True
    assert mail_data["error"]["code"] == "TOOL_ERROR"

    plan = [data for name, data in events if name == "plan.updated"][-1]
    assert {item["id"]: item["status"] for item in plan["todos"]}["t4"] == "cancelled"
    after = sorted(outbox.glob("*.eml")) if outbox.exists() else []
    assert after == before

    artifact_id = final["artifact_ids"][0]
    assert client.get(f"/api/v1/artifacts/{artifact_id}/download").status_code == 200

    audit = client.get(f"/api/v1/threads/{thread_id}/audit").json()
    audit_run = next(item for item in audit["runs"] if item["run_id"] == final["run_id"])
    assert audit_run["status"] == "rejected"


def test_approval_timeout(client: httpx.Client):
    thread = prepared_thread(client)
    thread_id = thread["thread_id"]
    with start_run(client, thread_id, "整理周报") as response:
        lines = response.iter_lines()
        events = read_sse(lines, stop_at="approval.required")
        assert events[-1][0] == "approval.required"
        events += read_sse(lines, stop_at="run.failed")
    final_event, final = events[-1]
    assert final_event == "run.failed"
    assert final["error"]["code"] == "APPROVAL_TIMEOUT"
    assert final["error"]["retryable"] is True

    run = client.get(f"/api/v1/runs/{final['run_id']}").json()
    assert run["status"] == "failed"
    assert run["error_code"] == "APPROVAL_TIMEOUT"


def test_approval_duplicate_and_unknown(client: httpx.Client):
    thread = prepared_thread(client)
    thread_id = thread["thread_id"]
    with start_run(client, thread_id, "整理周报") as response:
        lines = response.iter_lines()
        events = read_sse(lines, stop_at="approval.required")
        approval_id = events[-1][1]["approval_id"]
        first = client.post(
            f"/api/v1/threads/{thread_id}/approvals/{approval_id}",
            json={"decision": "approved"},
        )
        assert first.status_code == 200 and first.json()["resumed"] is True
        duplicate = client.post(
            f"/api/v1/threads/{thread_id}/approvals/{approval_id}",
            json={"decision": "approved"},
        )
        assert duplicate.status_code == 409
        assert duplicate.json()["error"]["code"] == "APPROVAL_ALREADY_DECIDED"
        read_sse(lines)

    missing = client.post(
        f"/api/v1/threads/{thread_id}/approvals/a_missing",
        json={"decision": "approved"},
    )
    assert missing.status_code == 404


def test_run_without_upload_still_generates_docx(client: httpx.Client):
    thread_id = client.post("/api/v1/threads", json={"title": "空素材"}).json()["thread_id"]
    events = approved_flow(client, thread_id, message="写一份周报")
    final = events[-1][1]
    assert final["status"] == "completed"
    artifact_id = final["artifact_ids"][0]
    content = client.get(f"/api/v1/artifacts/{artifact_id}/download").content
    _, headings = docx_parts(content)
    assert "摘要" in headings


def test_run_requires_message_and_unknown_thread(client: httpx.Client, thread: dict):
    bad = client.post(
        f"/api/v1/threads/{thread['thread_id']}/runs/stream",
        json={"message": "   "},
    )
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "BAD_REQUEST"

    missing = client.post("/api/v1/threads/th_missing/runs/stream", json={"message": "测试"})
    assert missing.status_code == 404
