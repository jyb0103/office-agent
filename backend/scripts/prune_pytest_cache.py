"""清理 pytest 的 lastfailed 缓存里已经失效的条目。

为什么需要这个：
pytest 把「上次失败的测试」记在 `.pytest_cache/v/cache/lastfailed`。
这份缓存只会**移出本次执行过且通过的用例**，所以下面两类条目会永远赖着不走：

1. **目录结构变了**：仓库早期测试放在 `tests/`，后来挪到 `backend/tests/`。
   同一个测试，nodeid 前缀从 `tests/` 变成 `backend/tests/`，老前缀永远匹配不上。
2. **用例改名或删掉了**：nodeid 里带用例名，改名后老名字就失配。

残留条目不是 bug，但会误导人：`pytest --lf` 会照着这些失效条目跑，
看着像「有一堆测试坏了」，实际是历史遗留。本脚本按当前真实收集到的
nodeid 集合做一次求交，把失效条目清掉。

用法：
    python backend/scripts/prune_pytest_cache.py [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
CACHE_FILE = BACKEND_DIR / ".pytest_cache" / "v" / "cache" / "lastfailed"


def current_nodeids() -> set[str]:
    """收集当前测试的 nodeid 集合。

    收集失败就返回空集合——这种情况下宁可不删，也不要把
    「暂时收集不到」当成「全部失效」而清空整个缓存。
    """
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "--collect-only", "-q"],
            cwd=BACKEND_DIR,
            capture_output=True,
            text=True,
            timeout=300,
        )
    except (OSError, subprocess.SubprocessError):
        return set()
    if proc.returncode != 0:
        return set()
    nodeids: set[str] = set()
    for line in proc.stdout.splitlines():
        line = line.strip()
        # `-q` 收集输出每行一个 nodeid；统计行和空行跳过。
        if not line or "::" not in line:
            continue
        if line.startswith(("=", "-")) or " test" == line[-5:]:
            continue
        nodeids.add(line)
    return nodeids


def prune(dry_run: bool = False) -> int:
    if not CACHE_FILE.is_file():
        print("没有 lastfailed 缓存，无需清理。")
        return 0
    try:
        cached = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        print("lastfailed 缓存读不出来，跳过。")
        return 0
    if not isinstance(cached, dict) or not cached:
        print("lastfailed 缓存是空的，无需清理。")
        return 0

    valid = current_nodeids()
    if not valid:
        print("没能收集到当前测试清单，跳过清理（避免误删）。")
        return 0

    stale = sorted(key for key in cached if key not in valid)
    if not stale:
        print(f"lastfailed 缓存 {len(cached)} 条，全部有效，无需清理。")
        return 0
    if not dry_run:
        kept = {key: value for key, value in cached.items() if key in valid}
        CACHE_FILE.write_text(json.dumps(kept, indent=2, sort_keys=True), encoding="utf-8")
    print(f"清理失效条目 {len(stale)} 条（保留 {len(cached) - len(stale)} 条）：")
    for key in stale:
        print(f"  - {key}")
    return len(stale)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="清理 pytest lastfailed 缓存里的失效条目")
    parser.add_argument("--dry-run", action="store_true", help="只看会删哪些，不落盘")
    args = parser.parse_args()
    prune(dry_run=args.dry_run)
