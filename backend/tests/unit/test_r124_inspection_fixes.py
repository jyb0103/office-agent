"""R124 巡检修复的回归测试：回收站恢复冲突保护、会话批量计数与自动标题保护。"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.domain.entities import Artifact
from app.infra.storage import LocalFileStorage
from app.services.artifact_service import ArtifactService
from app.services.thread_service import ThreadService


def _settings(tmp_path: Any) -> Settings:
    return Settings(
        engine="mock",
        model_provider="mock",
        mock_mode=True,
        database_url="sqlite://",
        upload_dir=str(tmp_path / "uploads"),
        artifact_dir=str(tmp_path / "artifacts"),
        trash_dir=str(tmp_path / "trash"),
    )


class _ArtifactRepo:
    def __init__(self, artifact: Artifact):
        self.artifact = artifact
        self.soft_deleted = False
        self.restored_extra: dict[str, Any] | None = None

    def get(self, artifact_id: str, include_deleted: bool = False) -> Artifact | None:
        if artifact_id != self.artifact.id:
            return None
        if self.artifact.deleted_at and not include_deleted:
            return None
        return self.artifact

    def soft_delete(
        self, artifact_id: str, deleted_at: str, extra: dict[str, Any] | None = None
    ) -> None:
        self.soft_deleted = True
        self.artifact.deleted_at = deleted_at
        if extra is not None:
            self.artifact.extra = dict(extra)

    def restore(self, artifact_id: str, extra: dict[str, Any] | None = None) -> None:
        self.restored_extra = dict(extra or {})
        self.artifact.deleted_at = None
        if extra is not None:
            self.artifact.extra = dict(extra)


def _service(tmp_path: Any, repo: _ArtifactRepo, storage: Any) -> ArtifactService:
    settings = _settings(tmp_path)
    return ArtifactService(
        artifacts=repo,  # type: ignore[arg-type]
        threads=SimpleNamespace(),  # type: ignore[arg-type]
        storage=storage,
        parser=None,  # type: ignore[arg-type]
        settings=settings,
        media=object(),  # type: ignore[arg-type]
    )


def _artifact(tmp_path: Any, content: str = "旧内容") -> tuple[Artifact, Any]:
    settings = _settings(tmp_path)
    storage = LocalFileStorage(settings)
    path = settings.artifacts_path / "报告.txt"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    artifact = Artifact(
        id="art_restore",
        thread_id="th_1",
        type="txt",
        filename="报告.txt",
        path=str(path),
        size=len(content.encode("utf-8")),
        sha256="0" * 64,
        created_at="2026-12-22T10:00:00+08:00",
    )
    return artifact, storage


def test_delete_keeps_record_when_main_file_cannot_move(tmp_path: Any) -> None:
    artifact, _ = _artifact(tmp_path)
    repo = _ArtifactRepo(artifact)

    class _BlockedStorage:
        def trash(self, path: str) -> str:
            return ""

    service = _service(tmp_path, repo, _BlockedStorage())
    with pytest.raises(AppError) as exc:
        service.delete(artifact.id)
    assert exc.value.code == ErrorCode.CONFLICT
    assert repo.soft_deleted is False
    assert artifact.deleted_at is None


def test_restore_refuses_to_overwrite_new_file_and_keeps_trash(tmp_path: Any) -> None:
    artifact, storage = _artifact(tmp_path, "旧内容")
    repo = _ArtifactRepo(artifact)
    service = _service(tmp_path, repo, storage)

    service.delete(artifact.id)
    original_path = artifact.path
    assert not (tmp_path / "artifacts" / "报告.txt").exists()
    trash_moves = list(artifact.extra["trash"])
    assert trash_moves

    # 用户后来在原位置又生成了一份同名文件：恢复不能静默覆盖它。
    new_path = tmp_path / "artifacts" / "报告.txt"
    new_path.write_text("新文件", encoding="utf-8")
    with pytest.raises(AppError) as exc:
        service.restore(artifact.id)
    assert exc.value.code == ErrorCode.CONFLICT
    assert new_path.read_text(encoding="utf-8") == "新文件"
    assert artifact.deleted_at is not None
    assert artifact.extra.get("trash") == trash_moves

    # 移走冲突文件后可以正常恢复，回收站记录随之清空。
    new_path.unlink()
    result = service.restore(artifact.id)
    assert result["restored"] is True
    assert new_path.read_text(encoding="utf-8") == "旧内容"
    assert artifact.deleted_at is None
    assert "trash" not in artifact.extra
    assert original_path == str(new_path)


class _ThreadsFake:
    def __init__(self) -> None:
        self.rows = {
            "t1": SimpleNamespace(
                id="t1",
                title="新会话",
                created_at="2026-12-22T10:00:00+08:00",
                updated_at="2026-12-22T10:00:00+08:00",
                pinned=False,
            ),
            "t2": SimpleNamespace(
                id="t2",
                title="新会话",
                created_at="2026-12-22T10:01:00+08:00",
                updated_at="2026-12-22T10:01:00+08:00",
                pinned=False,
            ),
        }

    def count(self, q: str = "") -> int:
        return len(self.rows)

    def list(self, limit: int = 200, offset: int = 0, q: str = "") -> list[Any]:
        return list(self.rows.values())[offset : offset + limit]

    def get(self, thread_id: str, include_deleted: bool = False) -> Any:
        return self.rows.get(thread_id)

    def update(self, thread: Any) -> Any:
        self.rows[thread.id] = thread
        return thread


class _MessagesFake:
    def __init__(self) -> None:
        self.single_calls = 0
        self.batch_calls = 0

    def count_by_thread(self, thread_id: str) -> int:
        self.single_calls += 1
        return 7

    def count_by_threads(self, thread_ids: list[str]) -> dict[str, int]:
        self.batch_calls += 1
        return {thread_id: index + 1 for index, thread_id in enumerate(thread_ids)}


class _ArtifactsFake:
    def __init__(self) -> None:
        self.single_calls = 0
        self.batch_calls = 0

    def count_by_thread(self, thread_id: str) -> int:
        self.single_calls += 1
        return 9

    def count_by_threads(self, thread_ids: list[str]) -> dict[str, int]:
        self.batch_calls += 1
        return {thread_id: 0 for thread_id in thread_ids}


def test_thread_list_uses_batch_counts_instead_of_n_plus_1() -> None:
    threads = _ThreadsFake()
    messages = _MessagesFake()
    artifacts = _ArtifactsFake()
    service = ThreadService(threads, messages, artifacts)  # type: ignore[arg-type]

    result = service.list(include_all=True)
    assert messages.batch_calls == 1
    assert artifacts.batch_calls == 1
    assert messages.single_calls == 0
    assert artifacts.single_calls == 0
    assert [item["message_count"] for item in result["threads"]] == [1, 2]


def test_manual_rename_during_run_is_not_overwritten_by_auto_title() -> None:
    threads = _ThreadsFake()
    service = ThreadService(threads, _MessagesFake(), _ArtifactsFake())  # type: ignore[arg-type]

    assert service.ensure_title("t1", "请帮我写一份年度工作总结") is True
    service.update("t1", title="我的自定义标题")
    assert service.apply_auto_title("t1", "年度工作总结") == "我的自定义标题"
    assert threads.rows["t1"].title == "我的自定义标题"

    # 没被用户改过名的会话，跑完后仍可被更贴题的自动标题替换。
    assert service.ensure_title("t2", "请帮我做一份活动策划") is True
    assert service.apply_auto_title("t2", "活动策划方案") == "活动策划方案"
    assert threads.rows["t2"].title == "活动策划方案"