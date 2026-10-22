"""pytest 配置：真实起一个 uvicorn（随机端口）+ 独立临时数据目录。

不用 TestClient/ASGITransport，因为它们会缓冲整个 SSE 响应，
无法在“审批挂起时 POST 决议”这个关键时序上做端到端验证。
"""

from __future__ import annotations

import os
import tempfile
import threading
import time
from pathlib import Path

import httpx
import pytest

TMP = Path(tempfile.mkdtemp(prefix="oam_test_"))

# 必须在 import backend.main 之前设置（config.Settings 是模块级单例）
os.environ.update(
    {
        "MODEL_PROVIDER": "mock",
        "MODEL_NAME": "mock-scripted",
        "MOCK_MODE": "true",
        "MOCK_MODEL_SPEED": "0",
        "APPROVAL_TIMEOUT_SECONDS": "3",
        "DATABASE_URL": f"sqlite:///{TMP / 'app.db'}",
        "UPLOAD_DIR": str(TMP / "uploads"),
        "ARTIFACT_DIR": str(TMP / "artifacts"),
        "OUTBOX_DIR": str(TMP / "outbox"),
        "APPROVAL_RULES": "mail.send",
    }
)

from backend.main import app  # noqa: E402


@pytest.fixture(scope="session")
def data_dir() -> Path:
    return TMP


@pytest.fixture(scope="session")
def base_url():
    import uvicorn

    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started, "uvicorn 未能启动"
    port = server.servers[0].sockets[0].getsockname()[1]
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture()
def client(base_url):
    with httpx.Client(base_url=base_url, timeout=30, trust_env=False) as c:
        yield c


@pytest.fixture()
def thread(client) -> dict:
    resp = client.post("/api/threads", json={"title": "测试会话"})
    assert resp.status_code == 201, resp.text
    return resp.json()
