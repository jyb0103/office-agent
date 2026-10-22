"""接口基础用例：健康检查、会话、上传、错误码。"""

from __future__ import annotations

import sqlite3

from backend.utils import derive_thread_title

from .helpers import make_docx, read_events


def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["mode"] == "mock"
    assert body["mock"] is True
    assert body["model"] == "mock-scripted"
    assert body["version"]
    assert body["trace_id"]
    assert resp.headers.get("X-Trace-ID") == body["trace_id"]


def test_thread_create_and_list(client):
    created = client.post("/api/threads", json={"title": "整理周报"})
    assert created.status_code == 201
    thread = created.json()
    assert thread["thread_id"].startswith("th_")
    assert thread["title"] == "整理周报"
    assert thread["message_count"] == 0

    listed = client.get("/api/threads").json()
    assert any(t["thread_id"] == thread["thread_id"] for t in listed["threads"])

    detail = client.get(f"/api/threads/{thread['thread_id']}").json()
    assert detail["thread_id"] == thread["thread_id"]
    assert detail["messages"] == []


def test_thread_not_found(client):
    resp = client.get("/api/threads/th_not_exist")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "NOT_FOUND"


def test_upload_txt(client, thread):
    tid = thread["thread_id"]
    files = {"file": ("进展材料.txt", "本周完成登录联调。\n风险：接口延期。".encode("utf-8"), "text/plain")}
    resp = client.post(f"/api/threads/{tid}/files", files=files)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["file_id"].startswith("art_")
    assert body["filename"] == "进展材料.txt"
    assert body["type"] == "txt"
    assert body["chars"] > 0
    assert body["parsed"] is True

    listed = client.get(f"/api/threads/{tid}/files").json()
    assert len(listed["files"]) == 1
    assert listed["files"][0]["file_id"] == body["file_id"]
    assert listed["files"][0]["chars"] == body["chars"]


def test_upload_docx(client, thread):
    tid = thread["thread_id"]
    content = make_docx(["本周完成登录模块联调，覆盖 12 个接口。", "风险：支付联调延期。"])
    resp = client.post(
        f"/api/threads/{tid}/files",
        files={"file": ("会议记录.docx", content, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["type"] == "docx"
    assert body["chars"] > 10


def test_upload_unsupported_type(client, thread):
    tid = thread["thread_id"]
    resp = client.post(f"/api/threads/{tid}/files", files={"file": ("x.exe", b"MZ", "application/octet-stream")})
    assert resp.status_code == 415
    assert resp.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"


def test_upload_broken_docx_structured_error(client, thread):
    tid = thread["thread_id"]
    resp = client.post(f"/api/threads/{tid}/files", files={"file": ("坏文件.docx", b"not a docx", "application/octet-stream")})
    assert resp.status_code == 422
    body = resp.json()
    assert body["error"]["code"] == "FILE_PARSE_ERROR"
    assert "docx" in body["error"]["message"].lower()
    # 错误后会话仍可用
    assert client.get(f"/api/threads/{tid}").status_code == 200


def test_artifact_meta_and_preview_for_upload(client, thread):
    tid = thread["thread_id"]
    resp = client.post(
        f"/api/threads/{tid}/files",
        files={"file": ("素材.md", "# 标题\n本周完成 3 个任务。".encode("utf-8"), "text/markdown")},
    )
    file_id = resp.json()["file_id"]
    meta = client.get(f"/api/artifacts/{file_id}").json()
    assert meta["artifact_id"] == file_id
    assert meta["download_url"] == f"/api/artifacts/{file_id}/download"
    assert meta["preview_url"] == f"/api/artifacts/{file_id}/preview"

    preview = client.get(f"/api/artifacts/{file_id}/preview")
    assert preview.status_code == 200
    assert "text/html" in preview.headers["content-type"]
    assert "本周完成" in preview.text

    download = client.get(f"/api/artifacts/{file_id}/download")
    assert download.status_code == 200
    assert download.content == "# 标题\n本周完成 3 个任务。".encode("utf-8")


def test_sqlite_tables_initialized(client, data_dir):
    # 触发一次会话写入
    client.post("/api/threads", json={"title": "建表检查"})
    db = data_dir / "app.db"
    assert db.exists()
    conn = sqlite3.connect(str(db))
    try:
        names = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
    finally:
        conn.close()
    assert {"threads", "messages", "approvals", "artifacts"} <= names


def _start_run_and_close(client, thread_id: str, message: str) -> None:
    """发一次运行，收到 run.started 就关闭连接（标题回填在响应前已完成）。"""
    with client.stream(
        "POST", f"/api/threads/{thread_id}/runs/stream", json={"message": message}
    ) as resp:
        assert resp.status_code == 200
        lines = resp.iter_lines()
        events = read_events(lines, stop_at="run.started")
        assert events and events[0][0] == "run.started"


def test_run_backfills_default_thread_title(client):
    created = client.post("/api/threads", json={}).json()
    thread_id = created["thread_id"]
    assert created["title"] in ("新会话", "新的会话")

    # 首条用户消息：折叠换行/空白、取前 24 字、超长加「…」
    first_message = "  把这份材料整理成 600 字周报，\n发我邮箱草稿，并标注来源文件  "
    _start_run_and_close(client, thread_id, first_message)

    title = client.get(f"/api/threads/{thread_id}").json()["title"]
    expected = derive_thread_title(first_message)
    assert title == expected
    assert title.startswith("把这份材料整理成")
    assert title.endswith("…")
    assert len(title) == 25
    assert "\n" not in title and "  " not in title

    listed = client.get("/api/threads").json()["threads"]
    assert any(t["thread_id"] == thread_id and t["title"] == title for t in listed)

    # 第二条消息：标题保持不变
    _start_run_and_close(client, thread_id, "换成会议纪要模板重做")
    assert client.get(f"/api/threads/{thread_id}").json()["title"] == title

    # 用户自定义标题：不被覆盖
    custom = client.post("/api/threads", json={"title": "我的自定义标题"}).json()
    _start_run_and_close(client, custom["thread_id"], "另一个任务")
    assert client.get(f"/api/threads/{custom['thread_id']}").json()["title"] == "我的自定义标题"
