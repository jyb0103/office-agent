"""RunService 的零碎逻辑：这一轮要告诉模型「本会话已交付哪些文件」。

只测纯逻辑（不装配整个服务），因为它依赖的东西很少：一个能按页取产物的仓储。
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

from app.core.events import MESSAGE_DELTA, RUN_FAILED
from app.services.run_service import RunChunk, RunService


class _Repo:
    def __init__(self, rows: list[Any], *, boom: bool = False) -> None:
        self.rows = rows
        self.boom = boom
        self.calls: list[dict[str, Any]] = []

    def count(self, **_kwargs: Any) -> int:
        if self.boom:
            raise RuntimeError("db down")
        return len(self.rows)

    def list(self, **kwargs: Any) -> list[Any]:
        self.calls.append(kwargs)
        offset = int(kwargs.get("offset", 0))
        limit = int(kwargs.get("limit", 200))
        return self.rows[offset : offset + limit]


def _artifact(index: int) -> SimpleNamespace:
    return SimpleNamespace(
        filename=f"第{index}份.txt", type="txt", created_at=f"2026-11-09T2{index % 10}:00:00+08:00"
    )


def test_delivered_files_returns_the_latest_ones() -> None:
    """会话里攒了几十份文件：只要最近几条，全塞进提示词会把它淹了。"""
    rows = [_artifact(index) for index in range(20)]
    repo = _Repo(rows)
    service = SimpleNamespace(artifacts=repo)

    delivered = RunService._delivered_files(service, "th_1", limit=5)  # type: ignore[arg-type]

    assert [item["filename"] for item in delivered] == [
        "第15份.txt",
        "第16份.txt",
        "第17份.txt",
        "第18份.txt",
        "第19份.txt",
    ]
    # 只查产物、不掺上传素材
    assert repo.calls[-1]["exclude_type"] == "upload"


def test_delivered_files_is_empty_when_storage_fails() -> None:
    """读不到历史就当没有：一份清单取不到，不该让整轮请求起不来。"""
    service = SimpleNamespace(artifacts=_Repo([], boom=True))

    assert RunService._delivered_files(service, "th_1") == []  # type: ignore[arg-type]


def test_bounded_queue_drops_droppable_delta_when_full() -> None:
    """有界队列满时增量帧直接丢，不再靠永远不会触发的 QueueFull 保护。"""

    async def scenario() -> None:
        queue: asyncio.Queue[RunChunk | None] = asyncio.Queue(maxsize=2)
        first = RunChunk(1, MESSAGE_DELTA, {"delta": "a"})
        second = RunChunk(2, MESSAGE_DELTA, {"delta": "b"})
        third = RunChunk(3, MESSAGE_DELTA, {"delta": "c"})
        assert RunService._enqueue(queue, first, droppable=True)
        assert RunService._enqueue(queue, second, droppable=True)
        assert RunService._enqueue(queue, third, droppable=True) is False
        assert [queue.get_nowait().seq for _ in range(2)] == [1, 2]  # type: ignore[union-attr]

    asyncio.run(scenario())


def test_bounded_queue_keeps_critical_event_by_evicting_oldest() -> None:
    """关键帧不能让慢消费者挤丢：满了就挤掉最旧一帧，终态帧仍在队尾。"""

    async def scenario() -> None:
        queue: asyncio.Queue[RunChunk | None] = asyncio.Queue(maxsize=2)
        first = RunChunk(1, RUN_FAILED, {"error": {"code": "A"}})
        second = RunChunk(2, RUN_FAILED, {"error": {"code": "B"}})
        third = RunChunk(3, RUN_FAILED, {"error": {"code": "C"}})
        assert RunService._enqueue(queue, first)
        assert RunService._enqueue(queue, second)
        assert RunService._enqueue(queue, third)
        assert [queue.get_nowait().seq for _ in range(2)] == [2, 3]  # type: ignore[union-attr]

    asyncio.run(scenario())


def test_recover_orphaned_runs_marks_interrupted_and_persists_event() -> None:
    """服务重启后残留的 RUNNING 不能永远转圈：补 run.failed 并标为可重试。"""
    run = SimpleNamespace(
        id="run_1",
        thread_id="th_1",
        status="running",
        mode="mock",
        engine="mock",
        provider="mock",
        model="mock",
        tokens=0,
        cost_cny=0.0,
        started_at="2026-12-17T10:00:00+08:00",
        finished_at=None,
        error_code=None,
        extra={},
    )

    class Runs:
        def __init__(self) -> None:
            self.updated: list[Any] = []

        def list_recent(self, limit: int = 100, offset: int = 0, status: str | None = None) -> list[Any]:
            return [run] if status == "running" else []

        def update(self, target: Any) -> Any:
            self.updated.append(target)
            return target

    class Events:
        def __init__(self) -> None:
            self.appended: list[Any] = []

        def max_seq(self, run_id: str) -> int:
            return 3

        def append(self, event: Any) -> Any:
            self.appended.append(event)
            return event

    class Approvals:
        def list_by_thread(self, thread_id: str, run_id: str) -> list[Any]:
            return []

    service = object.__new__(RunService)
    service._active = {}
    service.runs = Runs()  # type: ignore[assignment]
    service.events = Events()  # type: ignore[assignment]
    service.approvals = Approvals()  # type: ignore[assignment]

    assert service.recover_orphaned_runs() == 1
    assert run.status == "failed"
    assert run.error_code == "INTERRUPTED"
    assert service.events.appended[0].seq == 4  # type: ignore[attr-defined]
    assert service.events.appended[0].event == RUN_FAILED  # type: ignore[attr-defined]
    assert service.events.appended[0].data["error"]["retryable"] is True  # type: ignore[attr-defined]
    assert len(service.runs.updated) == 1  # type: ignore[attr-defined]


def test_resume_polls_database_when_event_came_from_another_worker() -> None:
    """本地 broker 里没有广播（跨 worker）时，续传靠轮询 run_events 补齐事件并结束。"""
    service = object.__new__(RunService)
    service._broker = {}
    service.RESUME_POLL_INTERVAL = 0.01
    service.RESUME_PING_INTERVAL = 5.0

    class Runs:
        def __init__(self) -> None:
            self.calls = 0

        def get(self, run_id: str) -> Any:
            self.calls += 1
            return SimpleNamespace(
                id=run_id, status="running" if self.calls == 1 else "completed"
            )

    class Events:
        def __init__(self) -> None:
            self.calls = 0

        def list_after(self, run_id: str, after_seq: int = 0) -> list[Any]:
            self.calls += 1
            if after_seq < 2 and self.calls >= 2:
                return [SimpleNamespace(seq=2, event="message.completed", data={"ok": True})]
            return []

    service.runs = Runs()  # type: ignore[assignment]
    service.events = Events()  # type: ignore[assignment]

    async def collect() -> list[RunChunk]:
        return [chunk async for chunk in service.resume("run_1", 0)]

    chunks = asyncio.run(collect())
    assert [(chunk.seq, chunk.event) for chunk in chunks] == [(2, "message.completed")]
    # 订阅没有残留（finally 里 _unsubscribe 会顺手清掉空集合）
    assert service._broker == {}
