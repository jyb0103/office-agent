"""pytest 公共夹具：黑盒 HTTP 客户端 + SSE 读取器。

默认后端地址 http://127.0.0.1:8000，可用环境变量 BASE_URL 或 pytest 参数覆盖：
    pytest tests -v --base-url=http://127.0.0.1:8000
用例不导入后端模块（只读契约、纯黑盒），因此对实现重构不敏感。
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest

DEFAULT_BASE_URL = "http://127.0.0.1:8000"


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--base-url",
        action="store",
        default=None,
        help="后端地址，默认取环境变量 BASE_URL 或 http://127.0.0.1:8000",
    )


@pytest.fixture(scope="session")
def base_url(request: pytest.FixtureRequest) -> str:
    import os

    return (
        request.config.getoption("--base-url")
        or os.environ.get("BASE_URL")
        or DEFAULT_BASE_URL
    ).rstrip("/")


@pytest.fixture(scope="session")
def client(base_url: str) -> httpx.Client:
    # trust_env=False：避免系统代理变量（HTTP_PROXY / NO_PROXY 等）干扰本地测试，
    # 某些环境里 NO_PROXY 含 [::1]，会让 httpx 解析代理 URL 时报 Invalid port。
    with httpx.Client(
        base_url=base_url, timeout=httpx.Timeout(30.0, read=120.0), trust_env=False
    ) as c:
        yield c


@pytest.fixture(scope="session", autouse=True)
def require_backend(client: httpx.Client) -> None:
    """后端不在线时给出可操作的提示，而不是 10 条连接错误。"""
    try:
        resp = client.get("/api/health")
    except httpx.HTTPError as exc:
        pytest.exit(
            f"后端未就绪（{client.base_url}/api/health）：{exc}\n"
            "请先启动后端：.venv/Scripts/python.exe -m uvicorn backend.main:app "
            "--host 127.0.0.1 --port 8000",
            returncode=2,
        )
    if resp.status_code != 200:
        pytest.exit(
            f"/api/health 返回 {resp.status_code}，后端可能未启动完成：{resp.text[:200]}",
            returncode=2,
        )


@pytest.fixture()
def thread(client: httpx.Client) -> dict[str, Any]:
    """新建一个会话，返回会话 JSON。"""
    resp = client.post("/api/threads", json={"title": f"smoke-{uuid.uuid4().hex[:8]}"})
    assert resp.status_code in (200, 201), resp.text
    data = resp.json()
    assert "thread_id" in data, data
    return data


@pytest.fixture()
def sample_txt(tmp_path: Path) -> Path:
    path = tmp_path / "周报素材.txt"
    path.write_text(
        "本周完成：主链路联调；风险：真实模型未接入；下周：补审计与预览。",
        encoding="utf-8",
    )
    return path


class SSEStream:
    """在后台线程消费 SSE，主线程可等审批事件后提交决议。"""

    def __init__(
        self,
        client: httpx.Client,
        thread_id: str,
        message: str = "整理成 600 字周报并发邮箱草稿",
        payload_extra: dict[str, Any] | None = None,
    ) -> None:
        self.client = client
        self.thread_id = thread_id
        self.message = message
        self.payload_extra = payload_extra or {}
        self.events: list[dict[str, Any]] = []
        self.error: BaseException | None = None
        self.status_code: int | None = None
        self.content_type: str | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._done = threading.Event()

    # ---------- 消费 ----------
    def start(self) -> "SSEStream":
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def _run(self) -> None:
        payload = {"message": self.message, **self.payload_extra}
        try:
            with self.client.stream(
                "POST", f"/api/threads/{self.thread_id}/runs/stream", json=payload
            ) as resp:
                self.status_code = resp.status_code
                self.content_type = resp.headers.get("content-type", "")
                if resp.status_code >= 400:
                    self.error = AssertionError(f"SSE HTTP {resp.status_code}: {resp.read()[:300]}")
                    return
                event_name: str | None = None
                data_lines: list[str] = []
                for line in resp.iter_lines():
                    if line.startswith("id:"):
                        continue
                    if line.startswith("event:"):
                        event_name = line.split(":", 1)[1].strip()
                        continue
                    if line.startswith("data:"):
                        data_lines.append(line.split(":", 1)[1].strip())
                        continue
                    if line.strip() == "":
                        if event_name and data_lines:
                            raw = "\n".join(data_lines)
                            try:
                                data = json.loads(raw)
                            except json.JSONDecodeError:
                                data = {"_raw": raw}
                            with self._lock:
                                self.events.append({"event": event_name, "data": data})
                        event_name, data_lines = None, []
        except BaseException as exc:  # noqa: BLE001 - 记录后在断言处抛出
            self.error = exc
        finally:
            self._done.set()

    # ---------- 等待 ----------
    def wait_for(self, event: str, timeout: float = 60.0) -> dict[str, Any]:
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self._lock:
                for item in self.events:
                    if item["event"] == event:
                        return item["data"]
            if self._done.is_set() and self.error:
                raise self.error
            time.sleep(0.05)
        names = self.names()
        raise AssertionError(f"等待事件 {event} 超时；已收到：{names}；error={self.error}")

    def wait_done(self, timeout: float = 120.0) -> None:
        if not self._done.wait(timeout):
            raise AssertionError(f"SSE 流未在 {timeout}s 内结束；已收到：{self.names()}")
        if self.error:
            raise self.error

    def join(self, timeout: float = 120.0) -> None:
        self.wait_done(timeout)
        if self._thread:
            self._thread.join(timeout=2)

    # ---------- 查询 ----------
    def names(self) -> list[str]:
        with self._lock:
            return [e["event"] for e in self.events]

    def get(self, event: str) -> dict[str, Any] | None:
        with self._lock:
            for item in self.events:
                if item["event"] == event:
                    return item["data"]
        return None

    def all_of(self, event: str) -> list[dict[str, Any]]:
        with self._lock:
            return [e["data"] for e in self.events if e["event"] == event]


def decide(
    client: httpx.Client, thread_id: str, approval_id: str, decision: str = "approved"
) -> httpx.Response:
    return client.post(
        f"/api/threads/{thread_id}/approvals/{approval_id}",
        json={"decision": decision, "comment": "smoke"},
    )
