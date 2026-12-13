"""知识包准入门禁：把 packs/*.json 逐个过一遍标准，不合格的不许留在库里。

为什么要有这道门：知识库一旦开始从公开来源批量灌资料，最容易出的不是技术问题，
而是**内容质量**——来源打不开、章节凑数、跟已有资料重复、留着没写完的占位符。
这些东西一旦留在库里，检索时会被当成可信结论召回，比没有更糟。

所以判定发生在内容入库之前，不通过就不许留，而不是留着再修。
规则本体在 ``app/services/knowledge_review.py``，这里只负责把 JSON 读进来、
跑一遍规则、把结论讲清楚——**判定逻辑只有一份**，接口、脚本、测试共用。

用法：
    # 审查当前全部知识包
    .\\.venv\\Scripts\\python.exe backend\\scripts\\review_knowledge_packs.py

    # 只审一个文件（新增知识包时先过这一关）
    .\\.venv\\Scripts\\python.exe backend\\scripts\\review_knowledge_packs.py --file <路径>

    # 输出机器可读的结果（CI 用）
    .\\.venv\\Scripts\\python.exe backend\\scripts\\review_knowledge_packs.py --json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services.knowledge_review import ReviewVerdict, review_all  # noqa: E402

# 知识包内容目录：前端从这里 import，后端门禁也读这里——两边同一份文件。
DEFAULT_PACK_DIR = REPO_ROOT / "frontend" / "src" / "features" / "knowledge" / "packs"


def load_pack(path: Path) -> dict[str, Any]:
    """读一个知识包文件。

    读不出来就直接失败：**不许跳过**。跳过一个坏文件，等于让它绕过门禁进库，
    这正是这道门要防的事。
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path.name} 不是合法 JSON：{exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} 顶层必须是对象")
    return data


def collect(dir_path: Path) -> tuple[list[dict[str, Any]], list[Path]]:
    """收集目录下全部知识包，并保持文件名顺序（= 页面上的展示顺序）。"""
    packs: list[dict[str, Any]] = []
    files: list[Path] = []
    for path in sorted(dir_path.glob("*.json")):
        packs.append(load_pack(path))
        files.append(path)
    return packs, files


def main() -> int:
    parser = argparse.ArgumentParser(description="知识包准入审查")
    parser.add_argument("--source", default=str(DEFAULT_PACK_DIR), help="知识包目录")
    parser.add_argument("--file", default="", help="只审这一个文件")
    parser.add_argument("--json", action="store_true", help="输出 JSON 结果")
    args = parser.parse_args()

    broken: list[str] = []
    if args.file:
        path = Path(args.file)
        try:
            packs = [load_pack(path)]
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        files = [path]
    else:
        source = Path(args.source)
        if not source.is_dir():
            print(f"目录不存在：{source}", file=sys.stderr)
            return 1
        files = []
        packs = []
        for path in sorted(source.glob("*.json")):
            try:
                packs.append(load_pack(path))
            except ValueError as exc:
                broken.append(str(exc))
                continue
            files.append(path)

    if broken:
        for message in broken:
            print(message, file=sys.stderr)
        return 1

    if not packs:
        print("没有可审查的知识包。", file=sys.stderr)
        return 1

    results = review_all(packs)
    failed = sum(1 for item in results if item.verdict is ReviewVerdict.FAIL)
    warned = sum(1 for item in results if item.verdict is ReviewVerdict.WARN)

    if args.json:
        print(
            json.dumps(
                {
                    "total": len(results),
                    "passed": len(results) - failed,
                    "warned": warned,
                    "failed": failed,
                    "items": [item.to_dict() for item in results],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1 if failed else 0

    print(f"待审 {len(packs)} 个知识包")
    print("-" * 72)
    for path, result in zip(files, results):
        print(f"{path.name}｜{result.summary()}")
    print("-" * 72)
    print(f"通过 {len(packs) - failed} 个（其中带提醒 {warned} 个），不通过 {failed} 个")
    if failed:
        print("不通过的知识包不许留在库里。", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
