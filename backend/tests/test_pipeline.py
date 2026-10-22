"""主链路端到端用例：批准 / 拒绝 / 超时 / 审批幂等，全部真起 uvicorn 跑 SSE。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from .helpers import (
    docx_text,
    first_index,
    make_docx,
    names,
    read_events,
    tool_events,
)

SAMPLE_LINES = [
    "本周完成登录模块联调，覆盖 12 个接口，平均响应时间下降 18%。",
    "修复 3 个线上缺陷，完成权限校验改造。",
    "风险：第三方支付接口联调延期 2 天，可能影响下周上线。",
    "下周计划：完成支付联调，补齐压测数据后复核。",
    "产品确认了周报模板，下周一评审。",
]


@pytest.fixture()
def prepared_thread(client) -> dict:
    thread = client.post("/api/threads", json={"title": "周报任务"}).json()
    tid = thread["thread_id"]
    resp = client.post(
        f"/api/threads/{tid}/files",
        files={
            "file": (
                "会议记录.docx",
                make_docx(SAMPLE_LINES),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert resp.status_code == 201, resp.text
    return thread


def _start_stream(client, tid: str, message: str = "把这份材料整理成 600 字周报，发我邮箱草稿"):
    return client.stream(
        "POST", f"/api/threads/{tid}/runs/stream", json={"message": message, "mode": "mock"}
    )


def _assert_event_order(events: list[tuple[str, dict]]) -> None:
    """验证 8 类事件齐全且主链路顺序正确。"""
    event_names = set(names(events))
    for required in [
        "run.started",
        "message.delta",
        "message.completed",
        "plan.updated",
        "tool.finished",
        "approval.required",
        "artifact.ready",
        "run.completed",
    ]:
        assert required in event_names, f"缺少事件 {required}: {other_names(events)}"

    assert events[0][0] == "run.started"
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
    assert all(i >= 0 for i in order), f"事件缺失：{order} / {other_names(events)}"
    assert order == sorted(order), f"事件顺序错误：{order} / {other_names(events)}"

    # 每个 data 都带 version / run_id
    run_ids = set()
    for _name, data in events:
        assert data.get("version") == 1
        assert data.get("run_id")
        run_ids.add(data["run_id"])
    assert len(run_ids) == 1

    started = events[0][1]
    assert started["mode"] == "mock"
    assert started["degraded"] is False

    # 计划 4 条且逐步更新
    plans = [data["todos"] for name, data in events if name == "plan.updated"]
    assert plans and len(plans[0]) == 4
    assert [t["id"] for t in plans[0]] == ["t1", "t2", "t3", "t4"]
    statuses = {t["id"]: t["status"] for t in plans[-1]}
    assert statuses["t1"] == "completed" and statuses["t3"] == "completed"

    # tool.finished 关键字段
    for tool_data in tool_events(events):
        for key in ("tool", "ok", "risk", "summary", "duration_ms", "input", "output"):
            assert key in tool_data, f"tool.finished 缺少 {key}: {tool_data}"
    read_data = next(d for d in tool_events(events) if d["tool"] == "file.read")
    assert "字" in read_data["summary"] and read_data["output"]["chars"] > 0
    list_data = next(d for d in tool_events(events) if d["tool"] == "file.list")
    assert list_data["ok"] is True


def other_names(events):
    return names(events)


def test_full_run_approved(client, prepared_thread, data_dir):
    tid = prepared_thread["thread_id"]
    outbox = data_dir / "outbox"
    before = set(outbox.glob("*.eml")) if outbox.exists() else set()

    with _start_stream(client, tid) as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")

        lines = resp.iter_lines()
        events = read_events(lines, stop_at="approval.required")
        approval = events[-1][1]
        assert approval["tool"] == "mail.send"
        assert approval["risk"] == "high"
        assert approval["preview"]["to"]
        assert approval["preview"]["subject"]
        assert "不会真实外发" in approval["preview"]["impact"]
        approval_id = approval["approval_id"]

        decision = client.post(
            f"/api/threads/{tid}/approvals/{approval_id}",
            json={"decision": "approved", "comment": "可以"},
        )
        assert decision.status_code == 200
        assert decision.json()["resumed"] is True

        events += read_events(lines)

    _assert_event_order(events)

    completed = events[-1]
    assert completed[0] == "run.completed"
    final = completed[1]
    assert final["status"] == "completed"
    assert final["tokens"] > 0
    assert final["cost_cny"] >= 0
    assert final["elapsed_ms"] >= 0
    assert len(final["artifact_ids"]) == 1
    assert final["approvals"][0]["decision"] == "approved"
    assert final["degraded"] is False

    mail_data = next(
        d for d in tool_events(events) if d["tool"] == "mail.send"
    )
    assert mail_data["ok"] is True
    assert "outbox" in (mail_data["output"].get("outbox_path") or "")

    # ---- 产物：下载后用 python-docx 重新打开，校验结构 ----
    artifact_id = final["artifact_ids"][0]
    meta = client.get(f"/api/artifacts/{artifact_id}").json()
    assert meta["type"] == "docx"
    assert meta["size"] > 10000
    assert len(meta["sha256"]) == 64

    download = client.get(meta["download_url"])
    assert download.status_code == 200
    paragraphs, headings = docx_text(download.content)
    full_text = "\n".join(paragraphs)
    for section in ["摘要", "本周进展", "关键数据", "风险与问题", "下周计划", "来源引用"]:
        assert section in headings, f"DOCX 缺少章节 {section}，标题={headings}"
    assert "会议记录.docx" in full_text, "来源引用应包含上传文件名"
    assert "第 1 段" in full_text

    # ---- 预览接口返回 HTML 片段 ----
    preview = client.get(meta["preview_url"])
    assert preview.status_code == 200
    assert "text/html" in preview.headers["content-type"]
    assert "本周进展" in preview.text

    # ---- outbox 恰好新增 1 封 .eml ----
    after = set(outbox.glob("*.eml"))
    assert len(after - before) == 1
    eml = (after - before).pop()
    content = eml.read_text(encoding="utf-8", errors="replace")
    assert "Subject:" in content and "邮件" not in content.split("Subject:")[0]

    # ---- 审计 ----
    audit = client.get(f"/api/threads/{tid}/audit").json()
    run = next(r for r in audit["runs"] if r["run_id"] == final["run_id"])
    assert run["status"] == "completed"
    assert run["tokens"] == final["tokens"]
    assert run["elapsed_ms"] == final["elapsed_ms"]
    assert run["approvals"][0]["approval_id"] == approval_id

    # ---- 四张表都有数据 ----
    conn = sqlite3.connect(str(data_dir / "app.db"))
    try:
        counts = {
            t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            for t in ("threads", "messages", "approvals", "artifacts")
        }
        decisions = conn.execute(
            "SELECT decision FROM approvals WHERE id=?", (approval_id,)
        ).fetchone()
    finally:
        conn.close()
    assert all(v > 0 for v in counts.values()), counts
    assert decisions[0] == "approved"


def test_full_run_rejected(client, prepared_thread, data_dir):
    tid = prepared_thread["thread_id"]
    outbox = data_dir / "outbox"
    before = sorted(outbox.glob("*.eml")) if outbox.exists() else []

    with _start_stream(client, tid, "整理周报并发邮件") as resp:
        lines = resp.iter_lines()
        events = read_events(lines, stop_at="approval.required")
        approval_id = events[-1][1]["approval_id"]
        resp_decision = client.post(
            f"/api/threads/{tid}/approvals/{approval_id}",
            json={"decision": "rejected", "comment": "先不发"},
        )
        assert resp_decision.status_code == 200
        events += read_events(lines)

    final_event, final = events[-1]
    assert final_event == "run.completed"
    assert final["status"] == "rejected"

    mail_data = next(d for d in tool_events(events) if d["tool"] == "mail.send")
    assert mail_data["ok"] is False
    assert mail_data["output"]["skipped"] is True
    assert mail_data["output"]["external_send"] is False
    assert mail_data["error"]["code"] == "TOOL_ERROR"

    plan = [d for name, d in events if name == "plan.updated"][-1]
    assert {t["id"]: t["status"] for t in plan["todos"]}["t4"] == "cancelled"

    # 拒绝后 outbox 无新增
    after = sorted(outbox.glob("*.eml")) if outbox.exists() else []
    assert after == before

    # 产物仍保留可下载
    artifact_id = final["artifact_ids"][0]
    assert client.get(f"/api/artifacts/{artifact_id}/download").status_code == 200


def test_approval_timeout(client, prepared_thread):
    tid = prepared_thread["thread_id"]
    with _start_stream(client, tid, "整理周报") as resp:
        lines = resp.iter_lines()
        events = read_events(lines, stop_at="approval.required")
        assert events[-1][1]["tool"] == "mail.send"
        # 不提交审批，等待 3s 超时
        events += read_events(lines, stop_at="run.failed")
    final_event, final = events[-1]
    assert final_event == "run.failed"
    assert final["error"]["code"] == "APPROVAL_TIMEOUT"
    assert final["error"]["retryable"] is True


def test_approval_duplicate_and_unknown(client, prepared_thread):
    tid = prepared_thread["thread_id"]
    with _start_stream(client, tid, "整理周报") as resp:
        lines = resp.iter_lines()
        events = read_events(lines, stop_at="approval.required")
        approval_id = events[-1][1]["approval_id"]

        first = client.post(
            f"/api/threads/{tid}/approvals/{approval_id}", json={"decision": "approved"}
        )
        assert first.status_code == 200
        second = client.post(
            f"/api/threads/{tid}/approvals/{approval_id}", json={"decision": "approved"}
        )
        assert second.status_code == 409
        assert second.json()["error"]["code"] == "APPROVAL_ALREADY_DECIDED"

        read_events(lines)  # 收尾，保持流干净关闭

    missing = client.post(
        f"/api/threads/{tid}/approvals/a_not_exist", json={"decision": "approved"}
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"

    bad = client.post(
        f"/api/threads/{tid}/approvals/{approval_id}", json={"decision": "maybe"}
    )
    assert bad.status_code in (400, 409)


def test_run_requires_message(client, thread):
    tid = thread["thread_id"]
    resp = client.post(f"/api/threads/{tid}/runs/stream", json={"message": "  "})
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "BAD_REQUEST"


def test_run_unknown_thread(client):
    resp = client.post(
        "/api/threads/th_missing/runs/stream", json={"message": "测试"}
    )
    assert resp.status_code == 404


def test_run_without_upload_still_generates_docx(client):
    """无素材也应完整跑通（默认模板），保证首次演示不为空。"""
    tid = client.post("/api/threads", json={"title": "空素材"}).json()["thread_id"]
    with _start_stream(client, tid, "写一份周报") as resp:
        lines = resp.iter_lines()
        events = read_events(lines, stop_at="approval.required")
        approval_id = events[-1][1]["approval_id"]
        client.post(
            f"/api/threads/{tid}/approvals/{approval_id}", json={"decision": "rejected"}
        )
        events += read_events(lines)
    assert events[-1][0] == "run.completed"
    artifact_id = events[-1][1]["artifact_ids"][0]
    download = client.get(f"/api/artifacts/{artifact_id}/download")
    assert download.status_code == 200
    paragraphs, headings = docx_text(download.content)
    assert "摘要" in headings
