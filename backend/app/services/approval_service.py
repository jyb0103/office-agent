"""审批服务：实现 ApprovalGate 端口 + 审批决议落库/幂等校验。

时序：引擎 create() 落库并注册 asyncio.Event -> 事件 approval.required -> 引擎 wait()
-> POST /approvals/{aid} 调 decide() 写库 + set() 事件 -> wait 返回 Decision。
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any

from ..core.config import Settings
from ..core.errors import AppError, ErrorCode
from ..core.logging import get_logger
from ..core.utils import new_id, now_iso
from ..domain.entities import Approval
from ..domain.enums import Decision
from ..domain.ports import ApprovalRepository

POLICY_VERSION = "v1"
logger = get_logger(__name__)


class ApprovalService:
    def __init__(
        self,
        approvals: ApprovalRepository,
        settings: Settings,
        *,
        poll_interval: float = 0.25,
    ):
        self.approvals = approvals
        self.settings = settings
        # 同进程快速唤醒用；跨 worker 的决议靠 wait() 轮询数据库拿到，
        # 不能假设「点批准的那个请求一定落在创建审批的同一个 worker 上」。
        self._events: dict[str, asyncio.Event] = {}
        self._decisions: dict[str, Decision] = {}
        self._poll_interval = max(0.01, float(poll_interval))

    # ---------- ApprovalGate 端口 ----------
    async def create(
        self,
        thread_id: str,
        run_id: str,
        tool: str,
        payload: dict[str, Any],
        extra: dict[str, Any] | None = None,
    ) -> Approval:
        approval = Approval(
            id=new_id("a"),
            thread_id=thread_id,
            run_id=run_id,
            tool=tool,
            payload=dict(payload),
            created_at=now_iso(),
            policy_version=POLICY_VERSION,
            extra=dict(extra or {}),
        )
        self.approvals.add(approval)
        self._events[approval.id] = asyncio.Event()
        return approval

    async def wait(self, approval_id: str, timeout_seconds: float) -> Decision | None:
        """等决议；超时返回 None。

        ## 跨 worker 的等待模型

        创建审批的 worker 持有进程内 `asyncio.Event`，但用户点「批准」的请求
        可能被负载均衡打到另一个 worker：

        - 同 worker：`decide()` 写库 + 填 `_decisions` + `set()` 事件，立刻唤醒；
        - 跨 worker：别的 worker 只会改数据库，本地事件永远不会被 set。所以这里
          在等事件的同时按 `_poll_interval` 轮询落库记录，看到 decision 就返回，
          看到 timed_out / cancelled 就按无决议返回。`broker` 本地广播也一样，
          只负责「同 worker 的低延迟路径」，事实来源始终是数据库。

        ## 这里的每一行都可能炸，而它不该炸

        `wait()` 是引擎那条等待链的最后一环（`_wait_for_approval` → 本函数 →
        审批仓储）。它抛出去，用户看到的就是「服务内部错误」加一整轮运行丢失。
        两处以前会抛：

        - 回查落库结果：库忙/连接断 → 异常；
        - 超时分支里写 `timed_out` 标记：**写在 except 里**，一失败就把真正的
          超时结局盖掉，变成一次莫名其妙的运行失败。

        现在两处都降级：查不到就当"没有决议"继续等，写不上就只记一条日志——超时
        这个事实本身已经成立，标记是给审计看的，不是给流程用的。
        """
        timeout = max(1.0, float(timeout_seconds))
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        event = self._events.get(approval_id)
        while True:
            # 1) 同 worker 的快速路径：decide() 已经把决议放进内存
            local = self._decisions.pop(approval_id, None)
            if local is not None:
                self._events.pop(approval_id, None)
                return local
            # 2) 权威路径：每次都回查数据库（覆盖跨 worker / 服务重启的情况）
            done, decision = self._poll_approval(approval_id)
            if done:
                self._events.pop(approval_id, None)
                return decision
            remaining = deadline - loop.time()
            if remaining <= 0:
                with contextlib.suppress(Exception):
                    self.approvals.update_extra(approval_id, {"timed_out": True})
                self._events.pop(approval_id, None)
                return None
            wait_for = min(self._poll_interval, max(0.01, remaining))
            if event is not None:
                # 本地有事件就 wait_for 事件，超时后自然进入下一轮查库
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(event.wait(), timeout=wait_for)
            else:
                await asyncio.sleep(wait_for)

    def _poll_approval(self, approval_id: str) -> tuple[bool, Decision | None]:
        """查一次落库状态：返回 (是否已有结论, 决议)。"""
        try:
            approval = self.approvals.get(approval_id)
        except Exception:  # 库不可用：按"还没有决议"处理，继续等到超时，别把异常抛进引擎
            logger.warning("回查审批失败 approval=%s", approval_id, exc_info=True)
            return False, None
        if approval is None:
            return True, None
        extra = approval.extra or {}
        if approval.decision:
            try:
                return True, Decision(approval.decision)
            except ValueError:
                logger.warning(
                    "审批决议值无法识别 approval=%s decision=%s",
                    approval_id,
                    approval.decision,
                )
                return True, None
        if extra.get("timed_out") or extra.get("cancelled"):
            return True, None
        return False, None

    # ---------- 审批决议 ----------
    def decide(
        self,
        thread_id: str,
        approval_id: str,
        decision: str,
        comment: str | None = None,
    ) -> tuple[Approval, bool]:
        if decision not in (Decision.APPROVED.value, Decision.REJECTED.value):
            raise AppError(ErrorCode.BAD_REQUEST, "decision 只能是 approved 或 rejected")
        approval = self.approvals.get(approval_id)
        if approval is None or approval.thread_id != thread_id:
            raise AppError(ErrorCode.NOT_FOUND, f"审批不存在：{approval_id}")
        extra = approval.extra or {}
        if approval.decision is not None or extra.get("timed_out") or extra.get("cancelled"):
            raise AppError(ErrorCode.APPROVAL_ALREADY_DECIDED, "该审批已处理，不能重复提交")
        decided_at = now_iso()
        updated = self.approvals.decide(approval_id, decision, comment, decided_at)
        if not updated:
            raise AppError(ErrorCode.APPROVAL_ALREADY_DECIDED, "该审批已处理，不能重复提交")
        event = self._events.get(approval_id)
        resumed = event is not None
        if event is not None:
            self._decisions[approval_id] = Decision(decision)
            event.set()
        approval.decision = decision
        approval.comment = comment
        approval.decided_at = decided_at
        return approval, resumed

    def list_by_thread(self, thread_id: str, run_id: str | None = None) -> list[Approval]:
        return self.approvals.list_by_thread(thread_id, run_id)

    def public(self, approval: Approval) -> dict[str, Any]:
        return {
            "approval_id": approval.id,
            "thread_id": approval.thread_id,
            "run_id": approval.run_id,
            "tool": approval.tool,
            "risk": "high",
            "payload": approval.payload,
            "decision": approval.decision,
            "comment": approval.comment,
            "created_at": approval.created_at,
            "decided_at": approval.decided_at,
            "policy_version": approval.policy_version,
            "extra": approval.extra,
        }
