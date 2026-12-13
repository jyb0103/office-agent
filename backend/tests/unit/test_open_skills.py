"""开源技能同步与适配的测试。

覆盖三件事：
1. 上游那套「有终端」的命令，在本环境要被改写掉；
2. 工具绑定的小节要被裁掉，裁完不能留下死链；
3. 上游放在 examples/、themes/ 里的实质内容要并进正文。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.app.services.skill_importer import (  # noqa: E402
    UPSTREAM_CMD_HINT,
    rewrite_commands,
)
from backend.scripts.sync_open_skills import (  # noqa: E402
    apply_line_fixes,
    drop_matching_lines,
    drop_sections,
    keep_only_sections,
)


# ---------- 上游命令改写 ----------


@pytest.mark.parametrize(
    "source",
    [
        "python scripts/office/validate.py output.pptx",
        "python scripts/recalc.py output.xlsx",
        "qpdf --empty --pages a.pdf b.pdf -- merged.pdf",
        "pdftoppm -jpeg -r 150 output.pdf slide",
        "pandoc -t markdown file.docx",
        "npm install docx",
        "python3 -c \"import sys,zipfile; zipfile.ZipFile(sys.argv[1]).extractall('unpacked')\" doc.docx",
    ],
)
def test_upstream_commands_are_rewritten(source: str) -> None:
    """上游那套跑不通的命令不能留在正文里。"""
    out = rewrite_commands(source)
    assert "scripts/" not in out
    assert "qpdf" not in out
    assert "pdftoppm" not in out
    assert "pandoc" not in out
    assert "npm install" not in out


def test_upstream_shell_block_is_replaced_whole() -> None:
    """多行续行的 shell 块要整块换掉——逐行换会漏掉参数行。"""
    block = (
        "```bash\n"
        "python scripts/with_server.py \\\n"
        '  --server "cd backend && python server.py" --port 3000 \\\n'
        "  -- python your_automation.py\n"
        "```"
    )
    out = rewrite_commands(block)
    assert "with_server.py" not in out
    assert "python server.py" not in out
    # 围栏要还在，别把 markdown 结构弄坏
    assert out.count("```") == 2


def test_upstream_rewrite_keeps_prose() -> None:
    """普通英文句子不受影响。"""
    text = "Use the document styles to keep headings consistent."
    assert rewrite_commands(text) == text


def test_upstream_hint_detects_command_shapes() -> None:
    assert UPSTREAM_CMD_HINT.search("python scripts/foo.py")
    assert UPSTREAM_CMD_HINT.search("qpdf a.pdf b.pdf")
    assert not UPSTREAM_CMD_HINT.search("Use the document styles to keep headings.")


# ---------- 小节裁剪 ----------


SAMPLE = """## 前言

正文。

## Creating with pptxgenjs — gotchas

- 只对上游有用的细节。

## Design Ideas

配色与版式。

## Dependencies

依赖清单。
"""


def test_drop_sections_removes_whole_section() -> None:
    out = drop_sections(SAMPLE, ["Dependencies"])
    assert "依赖清单" not in out
    assert "配色与版式" in out


def test_keep_only_sections_drops_the_rest() -> None:
    out = keep_only_sections(SAMPLE, ["Design Ideas"])
    assert "配色与版式" in out
    assert "只对上游有用的细节" not in out
    assert "依赖清单" not in out


def test_drop_sections_keeps_fences_paired() -> None:
    out = drop_sections(SAMPLE, ["Creating with pptxgenjs — gotchas"])
    assert out.count("```") % 2 == 0


# ---------- 定点修正与整行删除 ----------


def test_apply_line_fixes() -> None:
    out = apply_line_fixes(
        "Load the file from the `examples/` directory:",
        [(r"Load the file from the `examples/` directory:", "下面就是模板：")],
    )
    assert out == "下面就是模板："


def test_drop_matching_lines() -> None:
    text = "要留的一行\n- **Use bundled scripts** as black boxes\n也要留的一行"
    out = drop_matching_lines(text, [r"^- \*\*Use bundled scripts"])
    assert "Use bundled scripts" not in out
    assert out.count("要留的一行") == 2


# ---------- 落盘产物 ----------


CATALOG = ROOT / "backend" / "app" / "skills_catalog"


def _catalog_skills() -> list[str]:
    return sorted(p.parent.name for p in CATALOG.glob("*/SKILL.md"))


@pytest.mark.skipif(not CATALOG.exists(), reason="技能库未生成")
def test_open_skills_landed_in_catalog() -> None:
    """同步过的开源技能要在技能库里，且带来源标注。

    docx / xlsx / pptx / frontend-design 已下线：它们与本项目自研的
    doc-layout / sheet-layout / ppt-layout 讲同一件事（版式），独有的那几条工具无关
    原则已并进自研技能——技能库里再留一份，界面上的同一件事就有两条规范。
    """
    names = _catalog_skills()
    for expected in ("pdf", "internal-comms", "theme-factory", "doc-coauthoring", "webapp-testing"):
        assert expected in names
    for retired in ("docx", "xlsx", "pptx", "frontend-design"):
        assert retired not in names


@pytest.mark.skipif(not CATALOG.exists(), reason="技能库未生成")
def test_catalog_skills_have_source_and_license() -> None:
    for name in ("pdf", "internal-comms", "theme-factory"):
        text = (CATALOG / name / "SKILL.md").read_text(encoding="utf-8")
        assert "source: anthropics/skills" in text
        assert "license: Apache-2.0" in text
        assert "badge: 开源" in text


@pytest.mark.skipif(not CATALOG.exists(), reason="技能库未生成")
def test_catalog_skills_have_no_dead_anchor() -> None:
    """裁掉小节后，正文里不能留下指向已删章节的锚点。"""
    import re

    for path in CATALOG.glob("*/SKILL.md"):
        text = path.read_text(encoding="utf-8")
        heads = {
            re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "-", h.strip().lower()).strip("-")
            for h in text.splitlines()
            if h.startswith("#")
        }
        for match in re.finditer(r"\]\(#([a-z0-9\-]+)\)", text):
            assert match.group(1) in heads, f"{path.parent.name}: 死链 #{match.group(1)}"
