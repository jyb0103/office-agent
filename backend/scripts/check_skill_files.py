"""技能文件体检：围栏是否配对、还有没有跑不通的命令、有没有指向已删小节的死链。

这是 `rewrite_commands` 的回归门禁。改写规则改了，这里必须还是 0。

三类检查：

1. **围栏配对** —— 代码块的 ``` 必须成对。改写时把整块换掉很容易漏掉收尾的 ```。
2. **命令残留** —— 正文和代码块里都不能再有跑不通的命令：
   - remotion 那套：`npx remotion …`；
   - 上游文档技能那套：`python scripts/…`、`qpdf`、`pdftoppm`、`soffice` 等。
3. **死链** —— 正文里 `[某某](#anchor)` 指向的小节必须还在。
   上游小节被裁掉后，指针还在就是死链，agent 会去找一个不存在的章节。
"""

from __future__ import annotations

import pathlib
import re
import sys

#: 成对围栏（与 skill_importer 用的是同一套正则，否则测出来的不是同一件事）。
CODE_BLOCK = re.compile(r"```[a-z]*\n.*?^```", re.S | re.M)

#: remotion 那套跑不通的命令。
BARE_CMD = re.compile(r"(?:npx|bunx|npm|yarn|pnpm)\s+(?:remotion|create-video)")

#: 上游文档技能那套跑不通的命令（与 skill_importer.UPSTREAM_CMD_HINT 同一套）。
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from backend.app.services.skill_importer import UPSTREAM_CMD_HINT  # noqa: E402

SKILL_DIRS = [
    pathlib.Path("backend/app/skills"),
    pathlib.Path("backend/app/skills_catalog"),
]

#: 指向小节的锚点链接。
ANCHOR = re.compile(r"\]\(#([a-z0-9\-]+)\)")


def _slug(text: str) -> str:
    """小节标题 → 锚点 id（与 GitHub 的生成规则一致：留字母数字，其余转连字符）。"""
    lowered = text.strip().lower()
    kept = [c if c.isalnum() else "-" for c in lowered]
    return re.sub(r"-+", "-", "".join(kept)).strip("-")


def check_file(path: pathlib.Path) -> tuple[int, int, int]:
    """返回 (围栏不配对数, 残留命令数, 死链数)。"""
    text = path.read_text(encoding="utf-8")
    bad_fence = bare = dead = 0

    count = text.count("```")
    if count % 2:
        bad_fence += 1
        print(f"围栏不配对：{path}（{count} 个）")

    def scan(line: str, where: str) -> None:
        nonlocal bare
        # 表格行豁免：同步脚本会插一张「上游做法 | 这里怎么做」的对照表，
        # 左栏保留原样命令行是刻意的（让 agent 认得官方文档里的写法），
        # 右栏给的是本项目真正该用的工具。
        if line.lstrip().startswith("|"):
            return
        if BARE_CMD.search(line) or UPSTREAM_CMD_HINT.search(line):
            bare += 1
            print(f"{where}残留命令：{path.parent.name} -> {line.strip()[:70]}")

    for block in CODE_BLOCK.findall(text):
        for line in block.splitlines():
            scan(line, "代码块")
    for line in CODE_BLOCK.sub("", text).splitlines():
        scan(line, "正文")

    heads = {_slug(h) for h in text.splitlines() if h.startswith("#")}
    for match in ANCHOR.finditer(text):
        if match.group(1) not in heads:
            dead += 1
            print(f"死链：{path.parent.name} -> #{match.group(1)}")

    return bad_fence, bare, dead


def main() -> int:
    total = 0
    bad_fence = bare = dead = 0
    for root in SKILL_DIRS:
        if not root.exists():
            continue
        for path in sorted(root.glob("*/SKILL.md")):
            total += 1
            f, b, d = check_file(path)
            bad_fence += f
            bare += b
            dead += d

    print(
        f"检查 {total} 个技能文件：围栏不配对 {bad_fence} 个，"
        f"残留命令 {bare} 处，死链 {dead} 处"
    )
    return 1 if (bad_fence or bare or dead) else 0


if __name__ == "__main__":
    sys.exit(main())
