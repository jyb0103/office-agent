"""启动恢复：挂掉的 worker 留下的「识别中」素材要能被收口为可重试。"""

from __future__ import annotations

import time
from types import SimpleNamespace
from typing import Any

from app.services.artifact_service import ArtifactService


class _Artifacts:
    def __init__(self, rows: list[Any]) -> None:
        self.rows = rows
        self.patches: dict[str, dict[str, Any]] = {}

    def list(self, *, limit: int = 200, offset: int = 0, **_kwargs: Any) -> list[Any]:
        return self.rows[offset : offset + limit]

    def update_extra(self, artifact_id: str, extra: dict[str, Any]) -> None:
        self.patches[artifact_id] = extra
        for row in self.rows:
            if row.id == artifact_id:
                row.extra = extra


def _artifact(artifact_id: str, media: dict[str, Any]) -> Any:
    return SimpleNamespace(
        id=artifact_id,
        created_at="2026-12-20T10:00:00+08:00",
        extra={"media": media, "parsed": False},
    )


def test_recover_stale_recognitions_only_touches_stale_processing_items() -> None:
    stale = _artifact(
        "art_stale", {"kind": "audio", "status": "processing", "processing_started_at": time.time() - 10_000}
    )
    fresh = _artifact(
        "art_fresh", {"kind": "audio", "status": "processing", "processing_started_at": time.time() - 5}
    )
    ready = _artifact(
        "art_ready",
        {"kind": "image", "status": "ready", "processing_started_at": time.time() - 10_000},
    )
    repo = _Artifacts([stale, fresh, ready])
    service = object.__new__(ArtifactService)
    service.artifacts = repo  # type: ignore[assignment]
    service.settings = SimpleNamespace(recognition_stale_seconds=7200)  # type: ignore[assignment]

    assert service.recover_stale_recognitions() == 1
    assert set(repo.patches) == {"art_stale"}
    media = repo.patches["art_stale"]["media"]
    assert media["status"] == "failed" and media["retryable"] is True
    assert "processing_started_at" not in media
    # 阈值内的（可能是别的 worker 正在跑）与已完成的都不动
    assert fresh.extra["media"]["status"] == "processing"
    assert ready.extra["media"]["status"] == "ready"


def test_recover_stale_recognitions_uses_created_at_for_legacy_rows() -> None:
    """老版本没有 processing_started_at 字段：按创建时间兜底判断。"""
    legacy = SimpleNamespace(
        id="art_old",
        created_at="2020-01-01T00:00:00+08:00",
        extra={"media": {"kind": "audio", "status": "processing"}, "parsed": False},
    )
    repo = _Artifacts([legacy])
    service = object.__new__(ArtifactService)
    service.artifacts = repo  # type: ignore[assignment]
    service.settings = SimpleNamespace(recognition_stale_seconds=7200)  # type: ignore[assignment]

    assert service.recover_stale_recognitions() == 1
    assert legacy.extra["media"]["status"] == "failed"