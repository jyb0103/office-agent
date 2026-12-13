"""往知识库里「加书」：把目录里的文档切成片段，增量写进持久语料库。

可反复运行，按 (来源 + 正文) 的哈希去重；--source DIR 可以反复追加新资料，
--collection 可以给这一批资料指定知识域（制度、项目、个人、表格等），
检索时按域过滤——这就是从「一批示例」长成「多领域图书馆」的入口。默认把项目内已有的跨领域文档
（docs/ 与根目录几份 md）作为第一批真实语料灌进去；新增独立知识域时加 --no-defaults，
避免把项目文档一起带进新域。

后续接更多形态：srt / vtt 已按文本处理；docx / pdf / xlsx / pptx 走
infra.parsing.parse_bytes，保留解析出的段落结构；本脚本只负责「切块 + 去重 + 落盘」。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.core.config import DATA_ROOT  # noqa: E402
from app.domain.rag import split_blocks  # noqa: E402

TEXT_EXTS = {".md", ".markdown", ".txt", ".srt", ".vtt", ".csv", ".json", ".jsonl", ".html", ".htm"}
# Office / PDF 走 infra.parsing 的原生解析，别先转成 PDF 再 OCR。
BINARY_EXTS = {".docx", ".pdf", ".xlsx", ".pptx"}
SUPPORTED_EXTS = TEXT_EXTS | BINARY_EXTS
DEFAULT_SOURCES = [
    REPO_ROOT / "docs",
    # 提示词包本身就是「模板 / 规范」知识：论文格式、翻译规程、周报结构都在里面。
    # 不灌进去，模型问「我们的周报模板长什么样」只能空口编。
    REPO_ROOT / "backend" / "app" / "prompts" / "packs",
] + [
    REPO_ROOT / name
    for name in ("README.md", "CHANGELOG.md", "KNOWN_ISSUES.md", "PROJECT_ANALYSIS.md")
]


def kind_of(ext: str) -> str:
    if ext in {".csv", ".jsonl", ".xlsx"}:
        return "spreadsheet"
    if ext in {".srt", ".vtt"}:
        return "transcript"
    if ext in {".json"}:
        return "structured"
    if ext in {".html", ".htm"}:
        return "webpage"
    return "document"


def tags_of(relative: Path) -> list[str]:
    parts = [part for part in relative.parts[:-1] if part not in {".", ".."}]
    return parts[:2] or ["通用"]


def collect(paths: list[Path]) -> list[dict[str, Any]]:
    """目录递归 / 单文件，统一成 [{filename, text, kind, tags, date, sha}]。"""
    files: list[Path] = []
    for path in paths:
        if path.is_dir():
            files.extend(sorted(p for p in path.rglob("*") if p.suffix.lower() in SUPPORTED_EXTS))
        elif path.is_file() and path.suffix.lower() in SUPPORTED_EXTS:
            files.append(path)
    sources: list[dict[str, Any]] = []
    for path in files:
        ext = path.suffix.lower()
        try:
            if ext in BINARY_EXTS:
                from app.infra.parsing import ParseFailure, parse_bytes

                try:
                    text = parse_bytes(path.read_bytes(), ext)
                except ParseFailure as exc:
                    print(f"跳过 {path}：{exc}", file=sys.stderr)
                    continue
            else:
                text = path.read_text(encoding="utf-8", errors="replace")
            # 提示词包 / 文章头部的 `<!-- id: ... -->` 是元数据，不是正文。
            # 不剥掉会被切成一条「没有信息量」的片段，检索时白占名额。
            text = re.sub(r"^\s*<!--.*?-->\s*", "", text, count=1, flags=re.S)
        except OSError as exc:
            print(f"跳过 {path}：{exc}", file=sys.stderr)
            continue
        if not text.strip():
            continue
        try:
            relative = path.relative_to(REPO_ROOT)
        except ValueError:
            # 外部资料（比如 E:\knowledge\制度\报销.md）用「父目录/文件名」
            # 作为来源，避免不同目录下同名的制度.md 在引用里撞车。
            parent = path.parent.name
            relative = Path(parent) / path.name if parent else Path(path.name)
        stat = path.stat()
        sources.append(
            {
                "filename": relative.as_posix(),
                "text": text,
                "kind": kind_of(ext),
                "tags": tags_of(relative),
                "date": datetime.fromtimestamp(stat.st_mtime).date().isoformat(),
                "doc_id": f"D{hashlib.sha256(relative.as_posix().encode('utf-8')).hexdigest()[:12]}",
                "version": hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
            }
        )
    return sources


def load_existing(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    seen: set[str] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            seen.add(str(json.loads(line).get("sha") or ""))
        except ValueError:
            continue
    seen.discard("")
    return seen


def main() -> None:
    parser = argparse.ArgumentParser(description="增量灌入知识库语料")
    parser.add_argument("--source", action="append", default=[], help="额外资料目录/文件，可重复")
    parser.add_argument(
        "--no-defaults",
        action="store_true",
        help="只灌 --source 指定的资料，不把项目 docs 一起带进当前知识域",
    )
    parser.add_argument(
        "--collection",
        default="project",
        help="知识域名称（如 policy / project / personal / tables），默认 project",
    )
    parser.add_argument("--doc-type", default="", help="这批资料的文档类型（论文 / 周报 / 合同…）")
    parser.add_argument("--lang", default="", help="这批资料的主要语言（zh-CN / en / ja…）")
    parser.add_argument("--template", default="", help="这批资料对应的模板名（thesis / weekly…）")
    parser.add_argument(
        "--metadata",
        default="",
        help='JSON 对象，写入每个片段的 metadata（如 {"authority":"公司制度"}）',
    )
    parser.add_argument(
        "--out", default=None, help="语料文件（默认 DATA_ROOT/data/knowledge/corpus.jsonl）"
    )
    parser.add_argument("--reset", action="store_true", help="清空后重灌（默认增量追加）")
    args = parser.parse_args()

    metadata: dict[str, Any] = {}
    if args.metadata.strip():
        try:
            parsed = json.loads(args.metadata)
            if isinstance(parsed, dict):
                metadata = parsed
            else:
                print("--metadata 必须是 JSON 对象，已忽略。", file=sys.stderr)
        except ValueError as exc:
            print(f"--metadata 不是合法 JSON，已忽略：{exc}", file=sys.stderr)

    out = Path(args.out) if args.out else DATA_ROOT / "data" / "knowledge" / "corpus.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.reset:
        out.write_text("", encoding="utf-8")

    sources = collect(
        [Path(item) for item in args.source]
        if args.no_defaults
        else DEFAULT_SOURCES + [Path(item) for item in args.source]
    )
    if not sources:
        print("没有可灌入的资料：检查 --source 路径或支持的文件类型。", file=sys.stderr)
        return
    meta = {item["filename"]: item for item in sources}
    blocks = split_blocks(sources)
    seen = load_existing(out)
    added = 0
    with out.open("a", encoding="utf-8") as handle:
        for block in blocks:
            digest = hashlib.sha256(f"{block.file}\n{block.text}".encode()).hexdigest()[:16]
            if digest in seen:
                continue
            seen.add(digest)
            info = meta.get(block.file, {})
            handle.write(
                json.dumps(
                    {
                        "id": f"K{digest[:12]}",
                        "sha": digest,
                        "doc_id": info.get("doc_id") or "",
                        "version": info.get("version") or digest,
                        "source": block.file,
                        "section": block.heading,
                        "text": block.text,
                        "kind": info.get("kind") or "document",
                        "collection": args.collection,
                        "doc_type": args.doc_type,
                        "lang": args.lang,
                        "template": args.template,
                        "metadata": metadata,
                        "tags": info.get("tags") or [],
                        "updated_at": info.get("date") or "",
                        "start": block.start,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            added += 1

    total = sum(1 for line in out.read_text(encoding="utf-8").splitlines() if line.strip())
    print(f"新增片段 {added} · 语料总量 {total} · 来源文档 {len(sources)} · 文件 {out}")


if __name__ == "__main__":
    main()
