"""知识包内容必须过准入审查——这条测试是门禁的**自动执行**。

``backend/scripts/review_knowledge_packs.py`` 给人跑，输出人话；
这条测试给 CI 跑，任何一个知识包掉出门禁标准，提交就直接红。
没有它，门禁就只是一句约定：谁忘了跑，谁就能把不合格的内容塞进库里。

内容文件在 ``frontend/src/features/knowledge/packs/*.json``——
前端 import 的就是这同一批文件，所以这里审过的，就是页面上显示的。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.services.knowledge_review import ReviewVerdict, review_all  # noqa: E402

PACK_DIR = REPO_ROOT / "frontend" / "src" / "features" / "knowledge" / "packs"


def _pack_files() -> list[Path]:
    files = sorted(PACK_DIR.glob("*.json"))
    assert files, f"知识包目录是空的：{PACK_DIR}"
    return files


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_every_pack_passes_review() -> None:
    """全部知识包一次性过审；有不过的直接把问题列出来。"""
    files = _pack_files()
    packs = [_load(path) for path in files]
    results = review_all(packs)
    failures = [
        f"{path.name}｜{result.summary()}"
        for path, result in zip(files, results)
        if result.verdict is ReviewVerdict.FAIL
    ]
    assert not failures, "以下知识包没有通过准入审查：\n" + "\n".join(failures)


def test_pack_files_are_well_formed() -> None:
    """每个文件都得是完整的知识包：字段齐、id 唯一、章节与资料都在。"""
    files = _pack_files()
    seen: set[str] = set()
    for path in files:
        pack = _load(path)
        for field in ("id", "title", "category", "summary", "audience", "updatedAt"):
            assert pack.get(field), f"{path.name} 缺字段 {field}"
        assert pack["id"] not in seen, f"{path.name} 的 id 重复：{pack['id']}"
        seen.add(pack["id"])
        assert len(pack.get("sections", [])) >= 3, f"{path.name} 章节不足 3 个"
        assert len(pack.get("sources", [])) >= 1, f"{path.name} 没有来源"
        assert len(pack.get("resources", [])) >= 1, f"{path.name} 没有可下载资料"
        for section in pack["sections"]:
            assert section.get("heading"), f"{path.name} 有章节缺标题"
            assert section.get("body"), f"{path.name} 的章节「{section.get('heading')}」没有正文"


def test_pack_id_matches_filename() -> None:
    """文件名带展示顺序前缀，id 要跟文件名对得上。

    对不上通常意味着有人复制了文件改了内容却没改 id——
    那样会出现两个 id 相同、页面只显示一个的幽灵包。
    """
    for path in _pack_files():
        pack = _load(path)
        stem = path.stem.split("-", 1)[1]  # 去掉 "01-" 这样的顺序前缀
        assert pack["id"].lower() == stem, f"{path.name} 的 id 是 {pack['id']}，与文件名对不上"


@pytest.mark.parametrize("path", _pack_files(), ids=lambda item: item.name)
def test_single_pack_passes_review(path: Path) -> None:
    """逐个文件单独审一遍。

    批量审用的是「批内互相查重」，单独审才看得出这一份自身成色如何；
    两者都要过，才谈得上门禁没有漏网之鱼。
    """
    from app.services.knowledge_review import review_pack

    result = review_pack(_load(path))
    assert result.verdict is not ReviewVerdict.FAIL, result.summary()
