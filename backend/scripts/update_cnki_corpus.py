"""从用户授权的知网论文样本更新「知网学位论文风格画像」。

只做聚合统计，不保存全文：
- 统计章节编号、关键词数量、摘要字数、参考文献数量与文献类型分布；
- 统计常见学术句式出现次数；
- 每个样本只留文件名、页数、哈希和上述计数，原文仍在用户自己的目录里。

用法：
  .\\.venv\\Scripts\\python.exe backend\\scripts\\update_cnki_corpus.py --input E:\\cnki_pdfs
  .\\.venv\\Scripts\\python.exe backend\\scripts\\update_cnki_corpus.py --input E:\\cnki_pdfs --dry-run
  .\\.venv\\Scripts\\python.exe backend\\scripts\\update_cnki_corpus.py --input E:\\cnki_pdfs --force

版权边界：脚本不联网、不抓知网、不绕过订阅；只读取用户明确提供的本地文件。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.core.config import DATA_ROOT  # noqa: E402
from app.infra.parsing import ParseFailure, parse_bytes  # noqa: E402
from app.services.cnki_thesis import (  # noqa: E402
    SEED_PROFILE_PATH,
    build_update_entry,
    load_profile,
    profile_path,
    save_profile,
)

SUPPORTED = {".pdf", ".docx"}
HEADING_RE = re.compile(
    r"^\s*(?:#{1,6}\s*)?(\d+(?:\.\d+){0,3})\s+(\S.{0,100})$", re.MULTILINE
)
CHAPTER_RE = re.compile(r"^\s*第[一二三四五六七八九十百]+章\s+\S", re.MULTILINE)
KEYWORD_RE = re.compile(r"(?:关\s*键\s*词|KEY\s*WORDS?|Keywords?)\s*[:：]\s*(.+)", re.IGNORECASE)
ABSTRACT_RE = re.compile(r"摘\s*要\s*[:：]?\s*(.*?)(?=关\s*键\s*词|KEY\s*WORDS?|Keywords?)", re.IGNORECASE | re.DOTALL)
REF_TYPE_RE = re.compile(r"\[([A-Z]{1,2})(?:/[A-Z]{2})?\]")
REF_LINE_RE = re.compile(r"^\s*\[\d+\]\s*\S", re.MULTILINE)
ACADEMIC_PHRASES = (
    "本文",
    "本研究",
    "结果表明",
    "研究表明",
    "数据显示",
    "综上所述",
    "然而",
    "因此",
    "主要贡献",
    "受限于",
)


def _text_of(path: Path) -> str:
    return parse_bytes(path.read_bytes(), path.suffix.lower())


def _page_count(path: Path, text: str) -> int:
    if path.suffix.lower() != ".pdf":
        return 0
    try:
        import fitz  # type: ignore

        with fitz.open(str(path)) as doc:
            return int(doc.page_count)
    except Exception:
        return max(1, len(text) // 2500)


def analyze_text(text: str, *, page_count: int = 0) -> dict[str, Any]:
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    headings = [match.group(2).strip() for match in HEADING_RE.finditer(text)]
    chapter_headings = [line for line in lines if CHAPTER_RE.match(line)]
    keyword_match = KEYWORD_RE.search(text)
    keyword_count = 0
    keywords: list[str] = []
    if keyword_match:
        raw = keyword_match.group(1).splitlines()[0]
        keywords = [item.strip() for item in re.split(r"[;；,，、]", raw) if item.strip()]
        keyword_count = len(keywords)
    abstract_match = ABSTRACT_RE.search(text)
    abstract_chars = 0
    if abstract_match:
        abstract = re.sub(r"\s+", "", abstract_match.group(1))
        abstract_chars = sum(1 for char in abstract if "\u4e00" <= char <= "\u9fff")
    ref_section = text.split("参考文献", 1)[-1] if "参考文献" in text else ""
    ref_types = Counter(REF_TYPE_RE.findall(ref_section))
    ref_lines = len(REF_LINE_RE.findall(ref_section))
    phrases = Counter({phrase: text.count(phrase) for phrase in ACADEMIC_PHRASES if text.count(phrase)})
    return {
        "pages": int(page_count or 0),
        "headings": len(headings) + len(chapter_headings),
        "heading_levels": sorted(
            {
                len(match.group(1).split("."))
                for match in HEADING_RE.finditer(text)
            }
        ),
        "keywords": keywords,
        "keyword_count": keyword_count,
        "abstract_chars": abstract_chars,
        "references": max(ref_lines, sum(ref_types.values())),
        "citation_types": dict(ref_types),
        "phrase_hits": dict(phrases),
    }


def _merge_counter(target: dict[str, Any], incoming: dict[str, Any]) -> dict[str, int]:
    merged = Counter({str(key): int(value) for key, value in (target or {}).items()})
    merged.update({str(key): int(value) for key, value in (incoming or {}).items()})
    return dict(sorted(merged.items(), key=lambda item: (-item[1], item[0])))


def _load_or_seed(path: Path) -> dict[str, Any]:
    if path.is_file():
        return load_profile(path)
    if SEED_PROFILE_PATH.is_file():
        profile = load_profile(SEED_PROFILE_PATH)
        profile["_path"] = str(path)
        return profile
    return load_profile(path)


def _all_files(input_dir: Path) -> list[Path]:
    if not input_dir.is_dir():
        raise SystemExit(f"输入目录不存在：{input_dir}")
    return sorted(
        path
        for path in input_dir.rglob("*")
        if path.suffix.lower() in SUPPORTED and path.is_file()
    )


def update_profile(
    input_dir: Path,
    *,
    dry_run: bool = False,
    force: bool = False,
    max_files: int = 200,
) -> dict[str, Any]:
    target = profile_path()
    profile = _load_or_seed(target)
    stats = dict(profile.get("corpus_stats") or {})
    samples = list(stats.get("samples") or [])
    known = {str(item.get("sha256", "")) for item in samples if isinstance(item, dict)}
    files = _all_files(input_dir)[: max(1, max_files)]
    added: list[dict[str, Any]] = []
    skipped = 0
    for path in files:
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        if sha in known and not force:
            skipped += 1
            continue
        try:
            text = _text_of(path)
        except (ParseFailure, OSError, ValueError) as exc:
            print(f"跳过无法解析的文件：{path.name}（{exc}）", file=sys.stderr)
            continue
        analysis = analyze_text(text, page_count=_page_count(path, text))
        added.append(
            {
                "name": path.name,
                "sha256": sha,
                "pages": analysis["pages"],
                "headings": analysis["headings"],
                "heading_levels": analysis["heading_levels"],
                "keyword_count": analysis["keyword_count"],
                "abstract_chars": analysis["abstract_chars"],
                "references": analysis["references"],
                "citation_types": analysis["citation_types"],
                "phrase_hits": analysis["phrase_hits"],
            }
        )
        known.add(sha)

    if not added:
        return {
            "ok": True,
            "updated": False,
            "dry_run": dry_run,
            "documents": 0,
            "skipped": skipped,
            "profile_path": str(target),
            "message": "没有新增样本；画像保持不变。",
        }

    total_pages = sum(item["pages"] for item in added)
    total_headings = sum(item["headings"] for item in added)
    total_refs = sum(item["references"] for item in added)
    citation_types: Counter[str] = Counter()
    phrase_hits: Counter[str] = Counter()
    keyword_counts: list[int] = list(stats.get("keyword_counts") or [])
    abstract_chars: list[int] = list(stats.get("abstract_chars") or [])
    for item in added:
        citation_types.update(item["citation_types"])
        phrase_hits.update(item["phrase_hits"])
        keyword_counts.append(int(item["keyword_count"]))
        abstract_chars.append(int(item["abstract_chars"]))

    stats["documents"] = int(stats.get("documents", 0)) + len(added)
    stats["pages"] = int(stats.get("pages", 0)) + total_pages
    stats["headings"] = int(stats.get("headings", 0)) + total_headings
    stats["references"] = int(stats.get("references", 0)) + total_refs
    stats["citation_types"] = _merge_counter(stats.get("citation_types") or {}, dict(citation_types))
    stats["phrase_hits"] = _merge_counter(stats.get("phrase_hits") or {}, dict(phrase_hits))
    stats["keyword_counts"] = keyword_counts[-200:]
    stats["abstract_chars"] = abstract_chars[-200:]
    stats["samples"] = (samples + added)[-200:]
    stats["last_sample_at"] = datetime.now().astimezone().isoformat(timespec="seconds")

    now = datetime.now().astimezone()
    profile["version"] = now.strftime("%Y.%m.%d.%H%M")
    profile["updated_at"] = now.isoformat(timespec="seconds")
    profile["corpus_stats"] = stats
    profile["updates"] = list(profile.get("updates") or []) + [
        build_update_entry(
            kind="authorized_samples",
            note=f"从授权样本目录聚合：新增 {len(added)} 份，跳过重复/无法解析 {skipped} 份；未保存全文。",
            documents=int(stats["documents"]),
        )
    ]
    if not dry_run:
        save_profile(profile, target)
    return {
        "ok": True,
        "updated": not dry_run,
        "dry_run": dry_run,
        "documents": len(added),
        "skipped": skipped,
        "profile_path": str(target),
        "version": profile["version"],
        "stats": {
            key: stats.get(key)
            for key in ("documents", "pages", "headings", "references", "citation_types", "phrase_hits")
        },
        "message": "画像已更新。" if not dry_run else "预览完成，未写入。",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="聚合用户授权的知网论文样本，更新论文风格画像")
    parser.add_argument("--input", required=True, type=Path, help="包含 PDF/DOCX 的授权样本目录")
    parser.add_argument("--dry-run", action="store_true", help="只分析，不写画像")
    parser.add_argument("--force", action="store_true", help="忽略哈希去重，重新统计已导入样本")
    parser.add_argument("--max-files", type=int, default=200, help="单次最多处理的文件数")
    args = parser.parse_args(argv)
    result = update_profile(
        args.input,
        dry_run=args.dry_run,
        force=args.force,
        max_files=args.max_files,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
