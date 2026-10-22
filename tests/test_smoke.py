"""office-agent-mvp 主链路 smoke 用例（10 条）。

设计原则：
- 纯黑盒：只通过 HTTP 访问 /api，不 import backend；
- 契约驱动：断言 docs/api.md 与 docs/events.md 的字段与语义；
- 可离线：默认 mock 模式，无外部网络依赖。

运行：先起后端，再 `pytest tests -v`（详见 tests/README.md）。
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import docx
import httpx
import pytest

from conftest import SSEStream, decide

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------


def upload(client: httpx.Client, thread_id: str, path: Path, content_type: str | None = None):
    with path.open("rb") as fh:
        return client.post(
            f"/api/threads/{thread_id}/files",
            files={"file": (path.name, fh, content_type or "text/plain")},
        )


def run_until_approval(client: httpx.Client, thread_id: str) -> tuple[SSEStream, dict]:
    """发起运行，等到 approval.required（此时运行挂起、流不关闭）。"""
    stream = SSEStream(client, thread_id).start()
    approval = stream.wait_for("approval.required", timeout=90)
    assert stream.get("run.completed") is None, "approval.required 之后不应立刻 run.completed（运行应挂起）"
    assert not stream._done.is_set(), "审批期间 SSE 连接应保持打开"
    return stream, approval


def approve_and_finish(
    client: httpx.Client, stream: SSEStream, thread_id: str, decision: str
) -> httpx.Response:
    approval = stream.get("approval.required") or {}
    resp = decide(client, thread_id, approval.get("approval_id"), decision)
    stream.join(timeout=90)
    return resp


def outbox_snapshot() -> list[str] | None:
    """mock 发件箱文件快照（存在才返回）。用于验证拒绝链路无外部写操作。"""
    for name in ("outbox", "mock_outbox", "mail_outbox"):
        d = PROJECT_ROOT / "data" / name
        if d.is_dir():
            return sorted(str(p.relative_to(d)) for p in d.rglob("*") if p.is_file())
    return None


# ---------------------------------------------------------------------------
# 1. 健康检查
# ---------------------------------------------------------------------------


def test_health(client: httpx.Client) -> None:
    resp = client.get("/api/health")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data.get("mode") in {"mock", "real"}, data
    # 未配置真实 Key 时应为 mock（DoD 第 2 条）
    assert data["mode"] == "mock", f"CI/演示默认应为 mock，实际 {data['mode']}"


# ---------------------------------------------------------------------------
# 2. 新建会话 + 列表
# ---------------------------------------------------------------------------


def test_create_thread_and_list(client: httpx.Client) -> None:
    resp = client.post("/api/threads", json={"title": "冒烟-建会话"})
    assert resp.status_code in (200, 201), resp.text
    data = resp.json()
    assert data.get("thread_id"), data
    assert "created_at" in data

    listed = client.get("/api/threads")
    assert listed.status_code == 200, listed.text
    body = listed.json()
    items = body.get("threads", body) if isinstance(body, dict) else body
    ids = [t.get("thread_id") for t in items]
    assert data["thread_id"] in ids, f"新会话未出现在列表：{ids[:5]}"


# ---------------------------------------------------------------------------
# 3. 上传 txt / docx 并解析（smoke-03 / smoke-04）
# ---------------------------------------------------------------------------


def test_upload_material_txt_and_docx(
    client: httpx.Client, thread: dict, sample_txt: Path, tmp_path: Path
) -> None:
    tid = thread["thread_id"]

    # --- txt ---
    resp = upload(client, tid, sample_txt)
    assert resp.status_code in (200, 201), resp.text
    data = resp.json()
    assert data.get("file_id", "").startswith("art_"), data
    assert data.get("parsed") is True, data
    assert data.get("ext") == "txt", data
    assert (data.get("chars") or 0) > 0, data
    assert data.get("size") == sample_txt.stat().st_size

    # --- docx（用 python-docx 现场生成，避免依赖预置样例文件）---
    docx_path = tmp_path / "会议记录.docx"
    doc = docx.Document()
    doc.add_heading("产品周会会议记录", level=1)
    doc.add_paragraph("本周完成主链路联调；风险是真实模型未接入；下周计划补审计。")
    doc.save(docx_path)

    docx_resp = upload(client, tid, docx_path)
    assert docx_resp.status_code in (200, 201), docx_resp.text
    docx_data = docx_resp.json()
    assert docx_data.get("type") == "docx", docx_data
    assert (docx_data.get("chars") or 0) > 0, docx_data

    # --- 损坏的 docx：结构化 422，不是 500（不中断会话）---
    broken = tmp_path / "broken.docx"
    broken.write_bytes(b"not-a-real-docx")
    broken_resp = upload(client, tid, broken)
    assert broken_resp.status_code == 422, broken_resp.text
    assert broken_resp.json().get("error", {}).get("code") == "FILE_PARSE_ERROR", broken_resp.text

    # --- 素材列表包含两份可解析材料 ---
    files = client.get(f"/api/threads/{tid}/files")
    assert files.status_code == 200, files.text
    body = files.json()
    items = body.get("files", body) if isinstance(body, dict) else body
    names = [f.get("filename") for f in items]
    assert sample_txt.name in names, f"素材列表缺少 {sample_txt.name}: {names}"
    assert docx_path.name in names, f"素材列表缺少 {docx_path.name}: {names}"


# ---------------------------------------------------------------------------
# 4. 错误路径：不支持的文件类型 → 415
# ---------------------------------------------------------------------------


def test_upload_unsupported_type_415(client: httpx.Client, thread: dict, tmp_path: Path) -> None:
    bad = tmp_path / "evil.exe"
    bad.write_bytes(b"MZ\x90\x00fake")
    resp = upload(client, thread["thread_id"], bad, content_type="application/octet-stream")
    assert resp.status_code == 415, resp.text
    body = resp.json()
    assert body.get("error", {}).get("code") == "UNSUPPORTED_FILE_TYPE", body


# ---------------------------------------------------------------------------
# 5. SSE 全链路：事件契约 + 顺序 + 挂起 + 批准 + 产物下载
# ---------------------------------------------------------------------------


def test_full_flow_approve_download_docx(
    client: httpx.Client, thread: dict, sample_txt: Path
) -> None:
    tid = thread["thread_id"]
    assert upload(client, tid, sample_txt).status_code in (200, 201)

    stream, approval = run_until_approval(client, tid)
    assert stream.content_type and "text/event-stream" in stream.content_type, stream.content_type
    assert approval.get("approval_id"), approval
    assert approval.get("tool") == "mail.send", approval
    assert approval.get("risk") == "high", approval
    assert (approval.get("preview") or {}).get("to", "").endswith("@example.com"), approval

    # --- 事件契约：version/run_id 必填，run_id 一致 ---
    events = stream.events
    assert events, "未收到任何 SSE 事件"
    assert events[0]["event"] == "run.started", f"首事件应为 run.started，实际 {events[0]['event']}"
    run_ids = {e["data"].get("run_id") for e in events}
    assert len(run_ids) == 1, f"同一次运行 run_id 不一致：{run_ids}"
    run_id = run_ids.pop()
    for item in events:
        assert item["data"].get("version") == 1, f"{item['event']} 缺 version=1：{item['data']}"
        assert item["data"].get("run_id") == run_id

    # --- 事件顺序：started < 文本/计划/工具 < approval.required ---
    names = stream.names()
    assert "approval.required" in names
    assert "message.delta" in names, f"缺 message.delta（流式输出）：{names}"
    assert "artifact.ready" in names, f"缺 artifact.ready：{names}"
    idx = {n: names.index(n) for n in names}
    assert names.index("approval.required") > 0, names
    assert idx["message.delta"] < idx["approval.required"], names
    if "plan.updated" in names:
        assert idx["plan.updated"] < idx["approval.required"], names

    # --- 批准后恢复执行并收尾 ---
    outbox_before = outbox_snapshot() or []
    resp = approve_and_finish(client, stream, tid, "approved")
    assert resp.status_code == 200, resp.text
    assert resp.json().get("decision") == "approved", resp.text
    assert resp.json().get("resumed") is True, resp.text

    done = stream.get("run.completed")
    assert done is not None, f"批准后未收到 run.completed：{stream.names()}"
    assert done.get("status") == "completed", done
    assert done.get("degraded") is False, done
    assert (done.get("tokens") or 0) > 0, done
    assert (done.get("elapsed_ms") or 0) > 0, done
    assert done.get("artifact_ids"), done
    assert [a.get("decision") for a in done.get("approvals") or []] == ["approved"], done

    # 批准后 mail.send 成功，且确实写入了 1 个 .eml 到 mock 发件箱（绝不外发）
    mail_events = [e for e in stream.all_of("tool.finished") if e.get("tool") == "mail.send"]
    assert mail_events and mail_events[-1].get("ok") is True, mail_events
    outbox_file = (mail_events[-1].get("output") or {}).get("outbox_file")
    if outbox_file:
        assert outbox_file.endswith(".eml"), outbox_file
        outbox_dir = outbox_snapshot()
        assert outbox_dir is not None, "未找到 data/outbox 目录"
        assert outbox_file in outbox_dir, f"发件箱缺少 {outbox_file}：{outbox_dir}"
    outbox_after = outbox_snapshot() or []
    if outbox_before:
        assert set(outbox_after) - set(outbox_before), "批准后 mock 发件箱应新增邮件"

    # artifact.ready 应在 run.completed 之前（批准后事件追加，需重新取事件名）
    all_names = stream.names()
    assert all_names.index("artifact.ready") < all_names.index("run.completed"), all_names

    # --- 下载 DOCX 并用 python-docx 打开校验 ---
    artifact = stream.get("artifact.ready") or {}
    aid = artifact.get("artifact_id") or done["artifact_ids"][0]
    dl = client.get(f"/api/artifacts/{aid}/download")
    assert dl.status_code == 200, dl.text
    assert len(dl.content) > 1000, f"产物过小：{len(dl.content)} 字节"
    document = docx.Document(io.BytesIO(dl.content))
    paragraphs = [p.text for p in document.paragraphs if p.text.strip()]
    assert paragraphs, "DOCX 打开后没有任何文本段落"
    assert any("周报" in p or "本周" in p for p in paragraphs), paragraphs[:5]

    # 结构小节（smoke-09）：摘要 / 本周进展 / 关键数据 / 风险与问题 / 下周计划
    headings = [
        p.text.strip()
        for p in document.paragraphs
        if (p.style.name or "").lower().startswith(("heading", "title"))
    ]
    for expected in ("摘要", "本周进展", "关键数据", "风险与问题", "下周计划"):
        assert any(expected in h for h in headings), f"DOCX 缺小节「{expected}」：{headings}"


# ---------------------------------------------------------------------------
# 6. 审批拒绝链路：run.completed(status=rejected)，outbox 无新增
# ---------------------------------------------------------------------------


def test_approval_rejected(client: httpx.Client, thread: dict, sample_txt: Path) -> None:
    tid = thread["thread_id"]
    assert upload(client, tid, sample_txt).status_code in (200, 201)

    before = outbox_snapshot()
    stream, approval = run_until_approval(client, tid)
    resp = approve_and_finish(client, stream, tid, "rejected")
    assert resp.status_code == 200, resp.text
    assert resp.json().get("decision") == "rejected", resp.text

    done = stream.get("run.completed")
    assert done is not None, f"拒绝后未收到 run.completed：{stream.names()}"
    assert done.get("status") == "rejected", done
    assert "run.failed" not in stream.names(), "审批拒绝是正常结束，不应发 run.failed"

    # 拒绝后不应有任何外部写操作（mock 发件箱不新增文件）
    after = outbox_snapshot()
    if before is not None and after is not None:
        assert after == before, f"拒绝后 mock 发件箱出现新增：{set(after) - set(before)}"

    # 拒绝后产物保留，仍可下载并打开（smoke-07）
    artifact = stream.get("artifact.ready") or {}
    aid = artifact.get("artifact_id") or (done.get("artifact_ids") or [None])[0]
    assert aid, f"拒绝后应保留产物：{stream.names()}"
    dl = client.get(f"/api/artifacts/{aid}/download")
    assert dl.status_code == 200, dl.text
    doc = docx.Document(io.BytesIO(dl.content))
    assert any(p.text.strip() for p in doc.paragraphs), "拒绝后产物 DOCX 应可打开"

    # 审计里该审批应记录 rejected
    audit = client.get(f"/api/threads/{tid}/audit").json()
    runs = audit.get("runs") or []
    assert runs, audit
    latest = runs[-1]
    assert latest.get("status") == "rejected", latest
    decisions = [a.get("decision") for a in latest.get("approvals") or []]
    assert "rejected" in decisions, latest


# ---------------------------------------------------------------------------
# 7. 错误路径：404
# ---------------------------------------------------------------------------


def test_not_found_404(client: httpx.Client) -> None:
    for path in (
        "/api/threads/th_not_exist_000",
        "/api/artifacts/art_not_exist_000",
        "/api/artifacts/art_not_exist_000/download",
    ):
        resp = client.get(path)
        assert resp.status_code == 404, f"{path} 期望 404，实际 {resp.status_code}: {resp.text[:200]}"
        assert resp.json().get("error", {}).get("code") == "NOT_FOUND", resp.text


# ---------------------------------------------------------------------------
# 8. 错误路径：重复审批 → 409
# ---------------------------------------------------------------------------


def test_duplicate_approval_409(client: httpx.Client, thread: dict, sample_txt: Path) -> None:
    tid = thread["thread_id"]
    assert upload(client, tid, sample_txt).status_code in (200, 201)
    stream, approval = run_until_approval(client, tid)
    aid = approval["approval_id"]

    first = decide(client, tid, aid, "approved")
    assert first.status_code == 200, first.text
    second = decide(client, tid, aid, "rejected")
    assert second.status_code == 409, f"重复审批期望 409，实际 {second.status_code}: {second.text[:200]}"
    assert second.json().get("error", {}).get("code") == "APPROVAL_ALREADY_DECIDED", second.text

    # 不存在的审批 → 404（smoke-08 另一半）
    missing = decide(client, tid, "a_not_exist_000", "approved")
    assert missing.status_code == 404, missing.text
    assert missing.json().get("error", {}).get("code") == "NOT_FOUND", missing.text

    stream.join(timeout=90)
    assert (stream.get("run.completed") or {}).get("status") == "completed"


# ---------------------------------------------------------------------------
# 9. 审计接口
# ---------------------------------------------------------------------------


def test_audit(client: httpx.Client, thread: dict, sample_txt: Path) -> None:
    tid = thread["thread_id"]
    assert upload(client, tid, sample_txt).status_code in (200, 201)
    stream, _approval = run_until_approval(client, tid)
    approve_and_finish(client, stream, tid, "approved")
    done = stream.get("run.completed") or {}

    resp = client.get(f"/api/threads/{tid}/audit")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data.get("thread_id") == tid, data
    runs = data.get("runs") or []
    assert len(runs) >= 1, data
    run = runs[-1]
    assert run.get("run_id") == done.get("run_id"), f"审计 run_id 与 SSE 不一致：{run} vs {done}"
    for key in ("run_id", "started_at", "status", "tokens", "elapsed_ms"):
        assert key in run, f"审计 run 缺字段 {key}: {run}"
    assert run["status"] == "completed", run
    assert run.get("approvals"), f"审计缺审批记录：{run}"
    assert run["approvals"][-1].get("decision") == "approved", run["approvals"]
    assert run.get("artifacts"), f"审计缺产物记录：{run}"


# ---------------------------------------------------------------------------
# 10. 预览接口（HTML 片段）
# ---------------------------------------------------------------------------


def test_preview(client: httpx.Client, thread: dict, sample_txt: Path) -> None:
    tid = thread["thread_id"]
    assert upload(client, tid, sample_txt).status_code in (200, 201)
    stream, _approval = run_until_approval(client, tid)
    approve_and_finish(client, stream, tid, "approved")

    artifact = stream.get("artifact.ready") or {}
    aid = artifact.get("artifact_id")
    assert aid, f"未拿到产物 id：{stream.names()}"

    meta = client.get(f"/api/artifacts/{aid}")
    assert meta.status_code == 200, meta.text
    meta_body = meta.json()
    assert meta_body.get("artifact_id") == aid, meta_body
    assert meta_body.get("sha256"), meta_body
    assert meta_body.get("download_url"), meta_body
    assert meta_body.get("preview_url"), meta_body

    preview = client.get(f"/api/artifacts/{aid}/preview")
    assert preview.status_code == 200, preview.text
    ctype = preview.headers.get("content-type", "")
    assert "html" in ctype.lower(), f"预览应为 HTML 片段，实际 {ctype}"
    html = preview.text
    assert "<" in html and len(html) > 50, f"预览内容过短：{html[:100]!r}"
    assert any(word in html for word in ("周报", "本周", "会议", "素材")), html[:300]
