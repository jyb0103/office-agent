"""单测：打包态也能报出「这是哪一版」，且不再依赖 PATH 里的 git。

打包版里没有 .git，`detect_git_sha()` 原来直接返回空串，于是「设置 → 关于」只剩
`0.2.0 ·`，出了「本地界面和代码不一致」的问题时没法自证是哪一版。
现在打包时写一份 build_info.json 带进 exe；源码态直接读 .git（2026-12-18 起，
本机 git 常不在 PATH，fork git 会失败并让 health 的两个 sha 全变空串）。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from backend.app.core import utils


@pytest.fixture()
def frozen_bundle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(utils, "RESOURCE_ROOT", tmp_path)
    return tmp_path


def test_frozen_reads_sha_from_build_info(frozen_bundle: Path) -> None:
    (frozen_bundle / "build_info.json").write_text(
        json.dumps({"git_sha": "5bc46b8", "built_at": "2026-10-29T22:32"}),
        encoding="utf-8",
    )
    assert utils.detect_git_sha() == "5bc46b8"


def test_missing_build_info_degrades_to_empty(frozen_bundle: Path) -> None:
    """没有这个文件（老 exe / 手工拷贝）不能报错，只是版本号少一段。"""
    assert utils.detect_git_sha() == ""


def test_broken_build_info_degrades_to_empty(frozen_bundle: Path) -> None:
    (frozen_bundle / "build_info.json").write_text("{ not json", encoding="utf-8")
    assert utils.detect_git_sha() == ""


def test_non_dict_payload_degrades_to_empty(frozen_bundle: Path) -> None:
    (frozen_bundle / "build_info.json").write_text("[]", encoding="utf-8")
    assert utils.read_build_info() == {}


def _write_ref(git_dir: Path, ref: str, sha: str) -> None:
    target = git_dir / ref
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(sha + "\n", encoding="utf-8")


def test_source_mode_reads_git_dir_without_git_binary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """源码态直接读 .git：PATH 里没有 git 也能报出短 sha。"""
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    (git_dir / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    _write_ref(git_dir, "refs/heads/main", "795f6b8c0d1e2f3a4b5c6d7e8f90a1b2c3d4e5f6")
    monkeypatch.setattr(utils, "PROJECT_ROOT", tmp_path)

    def _boom(*args: object, **kwargs: object) -> object:  # pragma: no cover - 不该被调到
        raise AssertionError("不该再 fork git")

    monkeypatch.setattr(utils.subprocess, "run", _boom)
    assert utils.detect_git_sha() == "795f6b8"


def test_worktree_git_file_and_commondir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """worktree 的 .git 是文件、refs 在主仓库 commondir 里：这是本仓库的常态。"""
    main_git = tmp_path / "main" / ".git"
    main_git.mkdir(parents=True)
    _write_ref(main_git, "refs/heads/work", "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d")
    worktree_git = tmp_path / "main" / ".git" / "worktrees" / "wt"
    worktree_git.mkdir(parents=True)
    (worktree_git / "HEAD").write_text("ref: refs/heads/work\n", encoding="utf-8")
    (worktree_git / "commondir").write_text("../..\n", encoding="utf-8")

    worktree = tmp_path / "wt"
    worktree.mkdir()
    (worktree / ".git").write_text(
        f"gitdir: {worktree_git.as_posix()}\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(utils, "PROJECT_ROOT", worktree)
    assert utils.detect_git_sha() == "1a2b3c4"


def test_packed_refs_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """refs 被 gc 进 packed-refs 时也要读得到。"""
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    (git_dir / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (git_dir / "packed-refs").write_text(
        "# pack-refs with: peeled fully-peeled sorted\n"
        "9f8e7d6c5b4a39281706f5e4d3c2b1a09f8e7d6c refs/heads/main\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(utils, "PROJECT_ROOT", tmp_path)
    assert utils.detect_git_sha() == "9f8e7d6"


def test_detached_head_reads_raw_sha(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    (git_dir / "HEAD").write_text("abcdef1234567890abcdef1234567890abcdef12\n", encoding="utf-8")
    monkeypatch.setattr(utils, "PROJECT_ROOT", tmp_path)
    assert utils.detect_git_sha() == "abcdef1"


def test_no_git_dir_falls_back_to_subprocess(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """没有 .git（结构不标准的仓库）才退回 fork git，保持旧行为。"""
    monkeypatch.setattr(utils, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(
        utils.subprocess,
        "run",
        lambda *args, **kwargs: type("R", (), {"returncode": 0, "stdout": "abc1234\n"})(),
    )
    assert utils.detect_git_sha() == "abc1234"


def test_broken_head_degrades_to_empty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    (git_dir / "HEAD").write_text("ref: refs/heads/missing\n", encoding="utf-8")
    monkeypatch.setattr(utils, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(
        utils.subprocess,
        "run",
        lambda *args, **kwargs: type("R", (), {"returncode": 1, "stdout": ""})(),
    )
    assert utils.detect_git_sha() == ""
