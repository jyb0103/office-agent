"""审批挂起/恢复：内存等待器 + 仓储落库。

时序（docs/events.md §4）：
1. 管线在 approval.required 前注册 waiter（asyncio.Event）；
2. POST /approvals/{aid} 校验并写入 DB，然后 set() 事件解除挂起；
3. 管线带 180s 超时等待；超时 -> run.failed(APPROVAL_TIMEOUT)，DB 标 timed_out。
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass


@dataclass
class ApprovalWaiter:
    approval_id: str
    thread_id: str
    run_id: str
    tool: str
    event: asyncio.Event
    decision: str | None = None
    comment: str | None = None


# 进程内单例：SSE 请求与审批 POST 在同一个事件循环里（单容器单进程）
PENDING: dict[str, ApprovalWaiter] = {}


def register(approval_id: str, thread_id: str, run_id: str, tool: str) -> ApprovalWaiter:
    waiter = ApprovalWaiter(
        approval_id=approval_id,
        thread_id=thread_id,
        run_id=run_id,
        tool=tool,
        event=asyncio.Event(),
    )
    PENDING[approval_id] = waiter
    return waiter


def resolve(approval_id: str, decision: str, comment: str | None = None) -> ApprovalWaiter | None:
    """解除挂起；返回 waiter，不存在（已超时/已结束/重启）返回 None。"""
    waiter = PENDING.get(approval_id)
    if waiter is None:
        return None
    waiter.decision = decision
    waiter.comment = comment
    waiter.event.set()
    return waiter


def unregister(approval_id: str) -> None:
    PENDING.pop(approval_id, None)
