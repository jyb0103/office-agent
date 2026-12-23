"""断开 SSE 连接不应终止后台运行。

回归场景：用户在工作台发任务后切到别的页面（工作台卸载、SSE 断开），
后端之前会在 start() 的 finally 里取消生产者并把 run 记成 cancelled，
回来就看到「已中断 · 这一轮没有跑完」。断流只是少了一个订阅者，
生产者必须继续跑完并落库，用户回来时再用 resume 续上。
"""

from __future__ import annotations

import json
import time

from tests.api.matrix import MATRIX_PREFIX

RUNS = f"{MATRIX_PREFIX}/runs"
THREADS = f"{MATRIX_PREFIX}/threads"


def test_disconnect_keeps_run_alive(api_client):
    thread = api_client.post(THREADS, json={"title": "断流不取消"}).json()
    thread_id = thread["thread_id"]

    run_id = ""
    with api_client.stream(
        "POST",
        f"{THREADS}/{thread_id}/runs/stream",
        json={"message": "整理成周报", "mode": "mock"},
    ) as response:
        assert response.status_code == 200, response.text
        event, data = "", ""
        for line in response.iter_lines():
            if line.startswith("event:"):
                event = line[len("event:") :].strip()
            elif line.startswith("data:"):
                data = line[len("data:") :].strip()
            elif line == "" and event:
                if event == "run.started":
                    run_id = json.loads(data).get("run_id", "")
                    break
                event, data = "", ""
    assert run_id, "没收到 run.started"

    # 连接已经关掉：运行应该继续跑完，而不是被记成 cancelled
    deadline = time.time() + 20
    status = ""
    while time.time() < deadline:
        status = api_client.get(f"{RUNS}/{run_id}").json().get("status", "")
        if status != "running":
            break
        time.sleep(0.1)
    assert status == "completed", f"断流后运行没有继续跑完：status={status}"