"""用量服务：按时间范围 / 会话 / 供应商 / 模型聚合 run 的 token、成本与耗时。"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Any

from ..core.utils import TZ, now_dt
from ..domain.entities import Run
from ..domain.ports import RunRepository

_RANGE_DAYS: dict[str, int | None] = {
    "7d": 7,
    "30d": 30,
    "today": 1,
    "all": None,
}


class UsageService:
    def __init__(self, runs: RunRepository):
        self.runs = runs

    @staticmethod
    def parse_range(value: str | None) -> tuple[int | None, str]:
        key = (value or "7d").strip().lower()
        if key not in _RANGE_DAYS:
            key = "7d"
        return _RANGE_DAYS[key], key

    def summary(
        self,
        thread_id: str | None = None,
        range_key: str | None = "7d",
        limit: int = 500,
    ) -> dict[str, Any]:
        days, normalized_range = self.parse_range(range_key)
        runs = (
            self.runs.list_by_thread(thread_id, limit=limit)
            if thread_id
            else self.runs.list_recent(limit=limit)
        )
        if days is not None:
            cutoff = (now_dt() - timedelta(days=days)).isoformat(timespec="seconds")
            runs = [run for run in runs if (run.started_at or "") >= cutoff]

        totals: dict[str, float] = defaultdict(float)
        by_status: dict[str, int] = defaultdict(int)
        by_provider: dict[str, dict[str, float]] = defaultdict(
            lambda: {"runs": 0, "tokens": 0, "cost_cny": 0.0}
        )
        by_model: dict[str, dict[str, float]] = defaultdict(
            lambda: {"runs": 0, "tokens": 0, "cost_cny": 0.0}
        )
        by_day: dict[str, dict[str, float]] = defaultdict(
            lambda: {"runs": 0, "tokens": 0, "cost_cny": 0.0, "elapsed_ms": 0}
        )
        for run in runs:
            elapsed_ms = int((run.extra or {}).get("elapsed_ms", 0))
            totals["runs"] += 1
            totals["tokens"] += run.tokens
            totals["cost_cny"] += run.cost_cny
            totals["elapsed_ms"] += elapsed_ms
            by_status[run.status] += 1
            for bucket, key in ((by_provider, run.provider), (by_model, run.model)):
                bucket[key]["runs"] += 1
                bucket[key]["tokens"] += run.tokens
                bucket[key]["cost_cny"] = round(bucket[key]["cost_cny"] + run.cost_cny, 6)
            day = (run.started_at or "")[:10] or "unknown"
            by_day[day]["runs"] += 1
            by_day[day]["tokens"] += run.tokens
            by_day[day]["cost_cny"] = round(by_day[day]["cost_cny"] + run.cost_cny, 6)
            by_day[day]["elapsed_ms"] += elapsed_ms
        run_count = int(totals["runs"])
        return {
            "thread_id": thread_id,
            "range": normalized_range,
            "since": (now_dt() - timedelta(days=days)).isoformat(timespec="seconds")
            if days
            else None,
            "runs": run_count,
            "tokens": int(totals["tokens"]),
            "cost_cny": round(totals["cost_cny"], 6),
            "elapsed_ms": int(totals["elapsed_ms"]),
            "avg_elapsed_ms": int(totals["elapsed_ms"] / run_count) if run_count else 0,
            "by_status": dict(by_status),
            "by_provider": [
                {"provider": key, **values} for key, values in sorted(by_provider.items())
            ],
            "by_model": [{"model": key, **values} for key, values in sorted(by_model.items())],
            "by_day": [
                {"date": day, **values} for day, values in sorted(by_day.items(), reverse=True)
            ],
        }

    @staticmethod
    def run_public(run: Run) -> dict[str, Any]:
        return {
            "run_id": run.id,
            "thread_id": run.thread_id,
            "status": run.status,
            "mode": run.mode,
            "engine": run.engine,
            "provider": run.provider,
            "model": run.model,
            "tokens": run.tokens,
            "cost_cny": run.cost_cny,
            "started_at": run.started_at,
            "finished_at": run.finished_at,
            "error_code": run.error_code,
            "extra": run.extra,
        }

    @staticmethod
    def day_label(offset_days: int = 0) -> str:
        return (now_dt() - timedelta(days=offset_days)).astimezone(TZ).date().isoformat()
