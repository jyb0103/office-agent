"""对话里代码块的「运行」接口：能算出数、跑错给错误、超时能杀、输出能截断、环境不泄密。"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi.testclient import TestClient

from app.api.v1 import code_runner

PREFIX = "/api/v1"


def test_runs_python_and_returns_stdout(api_client: TestClient) -> None:
    code = "def f(n):\n    return sum(range(1, n + 1))\nprint(f(100))"
    response = api_client.post(f"{PREFIX}/code/run", json={"code": code, "language": "python"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is True
    assert body["stdout"].strip() == "5050"
    assert body["stderr"] == ""
    assert body["exit_code"] == 0
    assert body["timed_out"] is False
    assert body["duration_ms"] >= 0
    assert body["interpreter"].startswith("python ")
    assert body["trace_id"]


def test_syntax_error_is_reported_not_500(api_client: TestClient) -> None:
    response = api_client.post(
        f"{PREFIX}/code/run",
        json={"code": "def broken(:\n    pass", "language": "python"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is False
    assert body["timed_out"] is False
    assert body["exit_code"] not in (0, None)
    assert "SyntaxError" in body["stderr"]


def test_timeout_kills_the_process(api_client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(code_runner, "_TIMEOUT_S", 0.4)
    response = api_client.post(
        f"{PREFIX}/code/run",
        json={"code": "import time\ntime.sleep(5)\nprint('不该出现')", "language": "python"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["ok"] is False
    assert body["timed_out"] is True
    assert body["exit_code"] is None
    assert "不该出现" not in body["stdout"]
    assert "已中止" in body["stderr"]


def test_output_is_truncated(api_client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(code_runner, "_MAX_OUTPUT_BYTES", 64)
    response = api_client.post(
        f"{PREFIX}/code/run",
        json={"code": "print('x' * 5000)", "language": "python"},
    )
    body = response.json()
    assert body["ok"] is True
    assert body["truncated"] is True
    # 尾部提示说明截了多少，用户不会以为程序就输出了这么点
    assert "只显示前" in body["stdout"]
    assert len(body["stdout"]) < 5000


def test_runs_in_throwaway_dir_and_hides_env(api_client: TestClient) -> None:
    code = (
        "import os\n"
        "print(os.getcwd())\n"
        "print('|'.join(sorted(os.environ)))\n"
        "open('scratch.txt', 'w').write('x')\n"
    )
    body = api_client.post(f"{PREFIX}/code/run", json={"code": code}).json()
    assert body["ok"] is True, body["stderr"]
    cwd_line, env_line = body["stdout"].strip().splitlines()[:2]
    assert "oa-code-" in cwd_line
    # 跑完就删：不留垃圾，也不会污染仓库目录
    assert not Path(cwd_line).exists()
    keys = env_line.split("|")
    assert "DEEPSEEK_API_KEY" not in keys
    assert all("KEY" not in key and "TOKEN" not in key for key in keys)
    # 只放行解释器自己需要的几个变量，不是把父进程环境整个传下去
    assert len(keys) <= 10


def test_rejects_non_python(api_client: TestClient) -> None:
    response = api_client.post(
        f"{PREFIX}/code/run", json={"code": "console.log(1)", "language": "javascript"}
    )
    assert response.status_code == 400, response.text
    assert "只支持直接运行 Python" in response.text


def test_rejects_empty_and_oversized(api_client: TestClient) -> None:
    empty = api_client.post(f"{PREFIX}/code/run", json={"code": "", "language": "python"})
    assert empty.status_code in (400, 422), empty.text

    huge = api_client.post(
        f"{PREFIX}/code/run", json={"code": "#" * (code_runner._MAX_CODE_CHARS + 1)}
    )
    assert huge.status_code in (400, 422), huge.text
