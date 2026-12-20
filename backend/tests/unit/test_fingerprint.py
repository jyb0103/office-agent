"""单测：源码内容指纹（判断「跑起来的那套」是不是当前源码）。

这层是为了根治 2026-12-18 的误报：git 元数据被重写后 sha 变了、内容没变，
用户重新 `npm run build` 过也照样弹「前端和后端都不是这份代码」。
指纹只看文件字节，所以这里锁住三件事：内容变则指纹变、跳过规则稳定、
`dist` 新旧判断能兜住「指纹对不上但 dist 反而更新」的算法漂移。
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from backend.app.core import fingerprint


def _make_repo(root: Path) -> None:
    (root / "frontend" / "src" / "features").mkdir(parents=True)
    (root / "frontend" / "src" / "main.tsx").write_text("export const a = 1;\n", encoding="utf-8")
    (root / "frontend" / "src" / "features" / "x.tsx").write_text("x\n", encoding="utf-8")
    (root / "frontend" / "index.html").write_text("<html></html>\n", encoding="utf-8")
    (root / "frontend" / "vite.config.ts").write_text("export default {};\n", encoding="utf-8")
    (root / "backend" / "app").mkdir(parents=True)
    (root / "backend" / "app" / "main.py").write_text("app = 1\n", encoding="utf-8")


def test_fingerprint_changes_when_content_changes(tmp_path: Path) -> None:
    _make_repo(tmp_path)
    before = fingerprint.compute_fingerprint("frontend", tmp_path)
    (tmp_path / "frontend" / "src" / "main.tsx").write_text("export const a = 2;\n", encoding="utf-8")
    after = fingerprint.compute_fingerprint("frontend", tmp_path)
    assert before and after and before != after


def test_fingerprint_ignores_pycache_and_pyc(tmp_path: Path) -> None:
    """__pycache__ 会在运行中不断生成/更新：算进去会让「后端旧」永远误报。"""
    _make_repo(tmp_path)
    before = fingerprint.compute_fingerprint("backend", tmp_path)
    cache = tmp_path / "backend" / "app" / "__pycache__"
    cache.mkdir()
    (cache / "main.cpython-313.pyc").write_bytes(b"\x00\x01")
    (tmp_path / "backend" / "app" / "stray.pyc").write_bytes(b"\x00\x02")
    assert fingerprint.compute_fingerprint("backend", tmp_path) == before


def test_fingerprint_skips_non_ascii_paths(tmp_path: Path) -> None:
    """非 ASCII 路径两边排序规则不同，混进来指纹就永远对不上，所以直接不收。"""
    _make_repo(tmp_path)
    before = fingerprint.compute_fingerprint("frontend", tmp_path)
    (tmp_path / "frontend" / "src" / "中文.tsx").write_text("x\n", encoding="utf-8")
    assert fingerprint.compute_fingerprint("frontend", tmp_path) == before


def test_fingerprint_is_empty_without_files(tmp_path: Path) -> None:
    """打包版里没有仓库：返回空串，调用方按「拿不到指纹」处理，不做判断。"""
    assert fingerprint.compute_fingerprint("frontend", tmp_path) == ""
    assert fingerprint.compute_fingerprint("backend", tmp_path) == ""


def test_unknown_kind_raises(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        fingerprint.compute_fingerprint("nope", tmp_path)


def test_dist_newer_than_sources(tmp_path: Path) -> None:
    _make_repo(tmp_path)
    dist = tmp_path / "frontend" / "dist"
    dist.mkdir()
    index = dist / "index.html"
    index.write_text("<html></html>\n", encoding="utf-8")
    # dist 比源码新
    future = time.time() + 60
    os.utime(index, (future, future))
    assert fingerprint.dist_newer_than_sources(tmp_path) is True

    # 改一个源码文件，dist 立刻变旧
    source = tmp_path / "frontend" / "src" / "main.tsx"
    later = time.time() + 120
    os.utime(source, (later, later))
    assert fingerprint.dist_newer_than_sources(tmp_path) is False


def test_dist_missing_is_not_newer(tmp_path: Path) -> None:
    _make_repo(tmp_path)
    assert fingerprint.dist_newer_than_sources(tmp_path) is False


def test_live_fingerprint_is_cached(tmp_path: Path) -> None:
    """health 会被反复拉：live 指纹带缓存，同一个窗口内不重复遍历源码树。"""
    _make_repo(tmp_path)
    fingerprint.reset_live_cache()
    first = fingerprint.live_fingerprint("frontend", tmp_path)
    (tmp_path / "frontend" / "src" / "main.tsx").write_text("changed\n", encoding="utf-8")
    assert fingerprint.live_fingerprint("frontend", tmp_path) == first
    fingerprint.reset_live_cache()
    assert fingerprint.live_fingerprint("frontend", tmp_path) != first
