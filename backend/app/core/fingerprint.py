"""源码内容指纹：判断「跑起来的这一套」是不是当前源码构建出来的。

为什么不再只看 git sha（2026-12-18 的真实误报）：

1. 本机 git 常不在 PATH（装在别的盘），后端 `subprocess.run(["git", ...])` 直接失败，
   `git_sha` / `git_sha_live` 双双变成空串——界面连判断依据都没有。
2. git 元数据被重写（`filter-branch` / `amend` / `rebase`）时 commit sha 变了、内容一个
   字节没变。前端构建号与后端进程号于是同时被判成「旧」，用户明明重新 `npm run build`
   过，黄条还是弹。

内容指纹只看文件字节：`路径 + \\0 + 内容 + \\0` 依次喂进 sha256，取前 16 位。文件集合、
排序、跳过规则全部写死在这里——`frontend/vite.config.ts` 里有一份逐字节等价的 Node 实现，
两边必须保持一致，否则会常驻一条假黄条：

- 前端集合：`frontend/src` 下所有文件 + `index.html` / `vite.config.ts` /
  `package.json` / `tsconfig.json`（存在才算）；
- 后端集合：`backend/app` 下所有文件；
- 两侧都跳过 `__pycache__` / `node_modules` / `.git` 目录与 `.pyc` / `.pyo`；
- 只收 ASCII 相对路径：Node 的 sort 是 UTF-16 码元序、Python 是码点序，非 ASCII 混进来
  顺序可能不同，指纹就永远对不上；
- 一个文件都没有时返回空串，调用方按「拿不到指纹」处理，不做判断。
"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

from .config import PROJECT_ROOT

FRONTEND_DIRS: tuple[str, ...] = ("frontend/src",)
FRONTEND_FILES: tuple[str, ...] = (
    "frontend/index.html",
    "frontend/vite.config.ts",
    "frontend/package.json",
    "frontend/tsconfig.json",
)
BACKEND_DIRS: tuple[str, ...] = ("backend/app",)

_SKIP_DIR_NAMES = frozenset({"__pycache__", "node_modules", ".git"})
_SKIP_SUFFIXES = (".pyc", ".pyo")

#: live 指纹的缓存时长：健康检查会被界面反复拉（首屏 + 切回窗口），没必要每次重算。
_CACHE_TTL_SECONDS = 5.0
_live_cache: dict[str, tuple[float, str]] = {}


def _iter_rel_files(root: Path, rel_dirs: tuple[str, ...], rel_files: tuple[str, ...]) -> list[str]:
    """列出参与指纹的相对路径（posix 分隔、已排序、只留 ASCII）。"""
    rels: list[str] = []
    for rel_dir in rel_dirs:
        base = root / rel_dir
        if not base.is_dir():
            continue
        for path in base.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            parts = rel.split("/")
            # 只看仓库内的这一段：仓库本身被放在名叫 node_modules 的目录里也不能全跳。
            if any(part in _SKIP_DIR_NAMES for part in parts[1:]):
                continue
            if path.suffix in _SKIP_SUFFIXES:
                continue
            rels.append(rel)
    for rel_file in rel_files:
        if (root / rel_file).is_file():
            rels.append(rel_file)
    return sorted(rel for rel in rels if rel.isascii())


def compute_fingerprint(kind: str, root: Path | None = None) -> str:
    """算一次内容指纹。kind 只认 ``frontend`` / ``backend``；没有文件时返回空串。"""
    base = root or PROJECT_ROOT
    if kind == "frontend":
        rels = _iter_rel_files(base, FRONTEND_DIRS, FRONTEND_FILES)
    elif kind == "backend":
        rels = _iter_rel_files(base, BACKEND_DIRS, ())
    else:  # pragma: no cover - 调用方写错 kind 属于编程错误
        raise ValueError(f"unknown fingerprint kind: {kind}")
    if not rels:
        return ""
    digest = hashlib.sha256()
    for rel in rels:
        try:
            data = (base / rel).read_bytes()
        except OSError:
            continue
        digest.update(rel.encode("ascii"))
        digest.update(b"\0")
        digest.update(data)
        digest.update(b"\0")
    return digest.hexdigest()[:16]


def _live_cached(key: str, compute):
    """带几秒 TTL 的现读缓存：健康检查会被界面反复拉，没必要每次重算。"""
    now = time.monotonic()
    cached = _live_cache.get(key)
    if cached and now - cached[0] < _CACHE_TTL_SECONDS:
        return cached[1]
    value = compute()
    _live_cache[key] = (now, value)
    return value


def live_fingerprint(kind: str, root: Path | None = None) -> str:
    """现读指纹（带几秒缓存）：源码刚被改过时，下一次健康检查就能看出来。"""
    base = root or PROJECT_ROOT
    return _live_cached(f"{kind}:{base}", lambda: compute_fingerprint(kind, base))


def _newest_frontend_source_mtime(base: Path) -> float:
    newest = 0.0
    for rel in _iter_rel_files(base, FRONTEND_DIRS, FRONTEND_FILES):
        try:
            newest = max(newest, (base / rel).stat().st_mtime)
        except OSError:
            continue
    return newest


def _frontend_freshness(base: Path) -> tuple[float, bool]:
    """一次遍历同时算出「前端源码最新修改时间」与「dist 是否不比源码旧」。

    健康检查两个字段都要用，原来各自 `_iter_rel_files` 把 frontend/src 走两遍；
    合并成一次遍历，再套上 live 缓存。
    """
    newest = _newest_frontend_source_mtime(base)
    try:
        dist_mtime = (base / "frontend" / "dist" / "index.html").stat().st_mtime
    except OSError:
        return newest, False
    return newest, dist_mtime >= newest


def dist_newer_than_sources(root: Path | None = None) -> bool:
    """`frontend/dist/index.html` 是否不比任何前端源码旧。

    这是给「指纹对不上」兜的一层：真旧了，dist 一定比源码老；dist 反而更新却指纹不同，
    说明两边算法漂了或用户刚构建过——宁可不说，也不要常驻一条让人去 `npm run build`
    的假黄条。
    """
    base = root or PROJECT_ROOT
    return _frontend_freshness(base)[1]


def dist_built_at(root: Path | None = None) -> float | None:
    """`frontend/dist/index.html` 的修改时间（epoch 秒）；没有产物时返回 None。

    界面上「你明明 build 过了为什么还弹」这类困惑，只有把两个时间摆出来才说得清：
    构建是几点、源码最后改是几点。2026-12-18 就是这样——用户在 19:09 构建过，
    之后源码又被改了两分钟，黄条于是继续弹；只说「重新 build」等于把责任推给用户。
    """
    base = root or PROJECT_ROOT
    try:
        return (base / "frontend" / "dist" / "index.html").stat().st_mtime
    except OSError:
        return None


def src_last_modified_at(root: Path | None = None) -> float | None:
    """前端源码里最新一个文件的修改时间（epoch 秒）；一个文件都没有时返回 None。"""
    base = root or PROJECT_ROOT
    return _newest_frontend_source_mtime(base) or None


def live_dist_newer_than_sources(root: Path | None = None) -> bool:
    """`dist_newer_than_sources` 的现读版（带几秒缓存），给 /health 用。"""
    base = root or PROJECT_ROOT
    return _live_cached(f"freshness:{base}", lambda: _frontend_freshness(base))[1]


def live_src_last_modified_at(root: Path | None = None) -> float | None:
    """`src_last_modified_at` 的现读版（带几秒缓存），与上者共用同一次遍历。"""
    base = root or PROJECT_ROOT
    return _live_cached(f"freshness:{base}", lambda: _frontend_freshness(base))[0] or None


def reset_live_cache() -> None:
    """测试用：清掉 live 缓存，避免上一个用例的指纹串到下一个。"""
    _live_cache.clear()
