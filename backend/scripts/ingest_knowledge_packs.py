"""把整理好的知识包灌进知识库——过不了审查门禁就不许入库。

与 ``ingest_knowledge.py`` 的分工：
    - ``ingest_knowledge.py`` 灌**原始文档**（切块成片段），给检索链用；
    - 本脚本灌**知识包**（带章节、来源、可下载资料的完整专题），给页面用。

为什么必须先过门禁：知识包是**给人读**的，也是**给 Agent 引用**的。
一条「来源打不开」「章节凑数」「跟已有包重复」的内容进了库，
检索时会被当成可信结论召回，比没有更糟。所以判定发生在写入之前。

用法：
  # 审查但不写入
  .\\.venv\\Scripts\\python.exe backend\\scripts\\ingest_knowledge_packs.py --dry-run

  # 审查通过后写入
  .\\.venv\\Scripts\\python.exe backend\\scripts\\ingest_knowledge_packs.py

  # 只审某一个文件
  .\\.venv\\Scripts\\python.exe backend\\scripts\\ingest_knowledge_packs.py --file docs/knowledge/resume.md

审查标准见 ``app/services/knowledge_review.py``。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services.knowledge_review import ReviewVerdict, review_all  # noqa: E402

# 知识包来源目录：这里放的是「专题知识包」本身，不是原始文档。
DEFAULT_PACK_DIR = REPO_ROOT / "docs" / "knowledge"
OUT_PATH = REPO_ROOT / "data" / "knowledge" / "packs.jsonl"


def _parse_pack(raw: str, path: Path) -> dict[str, Any]:
    """解析一个知识包文件。

    接受两种写法：
      - JSON：直接是 KnowledgePack 的同形对象；
      - Markdown：带 YAML 风格的 front-matter，正文按「## 标题」分章。
        Markdown 才是人写起来舒服的形式，所以默认推荐它。
    """
    text = raw.lstrip()
    if text.startswith("{"):
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("JSON 顶层必须是对象")
        return data

    # ── Markdown + front-matter ──────────────────────────────────
    if not text.startswith("---"):
        raise ValueError("缺少 front-matter（文件应以 --- 开头）")
    parts = text.split("---", 2)
    if len(parts) < 3:
        raise ValueError("front-matter 没有闭合")
    front = _parse_front_matter(parts[1])
    body = parts[2].strip()

    sections: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    buffer: list[str] = []
    bullets: list[str] = []

    def flush() -> None:
        nonlocal current, buffer, bullets
        if current is None:
            return
        current["body"] = [item for item in buffer if item.strip()]
        if bullets:
            current["bullets"] = bullets
        sections.append(current)
        current = None
        buffer = []
        bullets = []

    for line in body.split("\n"):
        heading = re.match(r"^##\s+(.*)$", line)
        if heading:
            flush()
            title = heading.group(1).strip()
            sid = re.sub(r"^\d+[.、]\s*", "", title)
            current = {"id": _slug(sid), "heading": title, "body": []}
            continue
        if current is None:
            continue
        bullet = re.match(r"^[-*]\s+(.*)$", line)
        if bullet:
            bullets.append(bullet.group(1).strip())
            continue
        if not line.strip():
            if bullets:
                buffer.append("")
            continue
        buffer.append(line.strip())
    flush()

    pack: dict[str, Any] = {
        "id": front.get("id") or _slug(front.get("title", path.stem)),
        "title": front.get("title", ""),
        "category": front.get("category", ""),
        "summary": front.get("summary", ""),
        "audience": front.get("audience", ""),
        "updatedAt": front.get("updatedAt") or front.get("updated_at") or "",
        "readMinutes": int(front.get("readMinutes") or front.get("read_minutes") or 5),
        "tags": _as_list(front.get("tags")),
        "sections": sections,
        "sources": _as_list(front.get("sources")),
        "resources": _as_list(front.get("resources")),
    }
    return pack


def _parse_front_matter(block: str) -> dict[str, Any]:
    """极简 front-matter 解析：只认 ``key: value``、``key: [a, b]`` 和 ``- item`` 列表。

    不引入 yaml 依赖：这里的取值都是标量或短列表，自己解析更可控，
    也避免「装了 PyYAML 但打包时忘了带」这类问题。
    """
    result: dict[str, Any] = {}
    current_key: str | None = None
    for raw in block.split("\n"):
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        item = re.match(r"^\s*-\s+(.*)$", raw)
        if item and current_key:
            result.setdefault(current_key, [])
            if isinstance(result[current_key], list):
                result[current_key].append(_scalar(item.group(1).strip()))
            continue
        pair = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*:\s*(.*)$", raw)
        if not pair:
            continue
        key, value = pair.group(1), pair.group(2).strip()
        current_key = key
        if not value:
            result[key] = []
        elif value.startswith("[") and value.endswith("]"):
            inner = value[1:-1].strip()
            result[key] = [_scalar(part.strip()) for part in inner.split(",") if part.strip()] if inner else []
        else:
            result[key] = _scalar(value)
    return result


def _scalar(value: str) -> Any:
    text = value.strip().strip('"').strip("'")
    if text.lower() in {"true", "yes"}:
        return True
    if text.lower() in {"false", "no"}:
        return False
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return text


def _as_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if value in (None, ""):
        return []
    return [value]


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return slug or "pack"


def _collect(dir_path: Path) -> list[dict[str, Any]]:
    packs: list[dict[str, Any]] = []
    for path in sorted(dir_path.glob("*.md")) + sorted(dir_path.glob("*.json")):
        try:
            packs.append(_parse_pack(path.read_text(encoding="utf-8"), path))
        except Exception as exc:  # noqa: BLE001 — 单个文件坏掉不该让整批停下
            print(f"跳过 {path.name}：{exc}", file=sys.stderr)
    return packs


def main() -> None:
    parser = argparse.ArgumentParser(description="审查并灌入知识包")
    parser.add_argument("--source", default=str(DEFAULT_PACK_DIR), help="知识包目录")
    parser.add_argument("--file", default="", help="只处理这一个文件")
    parser.add_argument("--out", default=str(OUT_PATH), help="输出文件")
    parser.add_argument("--dry-run", action="store_true", help="只审查，不写入")
    args = parser.parse_args()

    if args.file:
        path = Path(args.file)
        try:
            packs = [_parse_pack(path.read_text(encoding="utf-8"), path)]
        except Exception as exc:  # noqa: BLE001
            print(f"解析失败：{exc}", file=sys.stderr)
            raise SystemExit(1) from exc
    else:
        source = Path(args.source)
        if not source.is_dir():
            print(f"目录不存在：{source}", file=sys.stderr)
            raise SystemExit(1)
        packs = _collect(source)

    if not packs:
        print("没有可审查的知识包。", file=sys.stderr)
        raise SystemExit(1)

    print(f"待审 {len(packs)} 个知识包")
    print("-" * 72)
    results = review_all(packs)
    failed = 0
    warned = 0
    for result in results:
        if result.verdict is ReviewVerdict.FAIL:
            failed += 1
        elif result.verdict is ReviewVerdict.WARN:
            warned += 1
        print(result.summary())
    print("-" * 72)
    print(f"通过 {len(packs) - failed} 个（其中带提醒 {warned} 个），不通过 {failed} 个")

    if failed:
        print("不通过的知识包不会入库。", file=sys.stderr)
        raise SystemExit(1)

    if args.dry_run:
        print("（--dry-run：未写入）")
        return

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("a", encoding="utf-8") as handle:
        for pack in packs:
            handle.write(json.dumps(pack, ensure_ascii=False) + "\n")
    print(f"已写入 {len(packs)} 个知识包 → {out}")


if __name__ == "__main__":
    main()
