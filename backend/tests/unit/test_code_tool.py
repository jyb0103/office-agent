"""code.run_python 工具：高风险登记 + 真实执行 + 产物登记 + 环境变量脱敏。

这条链路是「让智能体用 Python 改文档」的基础：脚本在受控目录跑，
向 $OA_OUTPUT_DIR 写文件，执行完自动登记为可下载产物。
"""

from __future__ import annotations

import importlib
import os
import re
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.domain.entities import Artifact
from app.domain.enums import Risk
from app.tools.builtin import code as code_tools
from app.tools.registry import REGISTRY
from app.tools.spec import ToolContext


class FakeArtifactRepo:
    def __init__(self) -> None:
        self.items: list[Artifact] = []

    def add(self, artifact: Artifact) -> Artifact:
        self.items.append(artifact)
        return artifact


class FakeStorage:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def new_artifact_path(self, filename: str) -> Path:
        target = self.root / filename
        index = 1
        while target.exists():
            target = self.root / f"{Path(filename).stem}-{index}{Path(filename).suffix}"
            index += 1
        return target


def _context(tmp_path: Path) -> ToolContext:
    settings = Settings(
        artifact_dir=str(tmp_path / "artifacts"),
        upload_dir=str(tmp_path / "uploads"),
        approval_rules="code.run_python",
    )
    return ToolContext(
        thread_id="th_1",
        run_id="run_1",
        trace_id="tr_1",
        settings=settings,
        artifacts=FakeArtifactRepo(),  # type: ignore[arg-type]
        storage=FakeStorage(tmp_path / "artifacts"),  # type: ignore[arg-type]
    )


def test_registered_as_high_risk() -> None:
    spec = REGISTRY.get("code.run_python")
    assert spec is not None, "code.run_python 未注册"
    assert spec.risk == Risk.HIGH, "脚本执行必须走审批，不能是低风险"
    assert "code.run_python" in Settings().approval_tools


def test_runs_script_and_registers_output(tmp_path: Path) -> None:
    ctx = _context(tmp_path)
    result = code_tools.run_python(
        ctx,
        script=(
            "import os, pathlib\n"
            "out = pathlib.Path(os.environ['OA_OUTPUT_DIR'])\n"
            "(out / 'result.md').write_text('# 改好了\\n', encoding='utf-8')\n"
            "print('done')\n"
        ),
    )

    assert result["ok"] is True, result
    assert result["exit_code"] == 0
    assert "done" in result["stdout"]
    assert [item["filename"] for item in result["outputs"]] == ["result.md"]
    repo = ctx.artifacts
    assert isinstance(repo, FakeArtifactRepo)
    assert len(repo.items) == 1
    assert repo.items[0].filename == "result.md"
    assert repo.items[0].type == "txt"
    assert "1 个文件" in result["_summary"]


def test_child_process_does_not_inherit_secrets(tmp_path: Path) -> None:
    os.environ["DEEPSEEK_API_KEY"] = "sk-should-not-leak"
    try:
        ctx = _context(tmp_path)
        result = code_tools.run_python(
            ctx,
            script="import os; print(os.environ.get('DEEPSEEK_API_KEY', 'missing'))",
        )
    finally:
        os.environ.pop("DEEPSEEK_API_KEY", None)

    assert result["ok"] is True
    assert "sk-should-not-leak" not in result["stdout"]
    assert "missing" in result["stdout"]


def test_failed_script_reports_stderr(tmp_path: Path) -> None:
    ctx = _context(tmp_path)
    result = code_tools.run_python(ctx, script="raise SystemExit('boom')")

    assert result["ok"] is False
    assert result["exit_code"] != 0
    assert "脚本执行失败" in result["_summary"]


def test_failure_summary_is_the_real_exception_not_the_traceback_header(tmp_path: Path) -> None:
    """摘要要写 `AttributeError: ...`，而不是 `Traceback (most recent call last):`。
    前者能让人（和模型）一眼看出哪一步错了，后者只是噪音。"""
    ctx = _context(tmp_path)
    result = code_tools.run_python(ctx, script="print('x'.nosuchmethod())")

    assert result["ok"] is False
    assert "Traceback" not in result["_summary"]
    assert "AttributeError" in result["_summary"]


def test_failure_includes_actionable_hint_for_common_mistakes(tmp_path: Path) -> None:
    """把 $OA_INPUTS 当目录用是最高频的写法错误，失败时要直接告诉模型该用哪个变量。"""
    ctx = _context(tmp_path)
    result = code_tools.run_python(
        ctx,
        script=(
            "import glob, os\nsrc = glob.glob(os.path.join(os.environ['OA_INPUTS'], '*.docx'))[0]\n"
        ),
    )

    assert result["ok"] is False
    assert "OA_INPUT_DIR" in result.get("hint", "")


def test_input_dir_env_points_at_copied_material(tmp_path: Path) -> None:
    """$OA_INPUT_DIR 必须是「就是目录」的变量，脚本才能直接 glob。"""
    source = tmp_path / "素材.txt"
    source.write_text("原始内容", encoding="utf-8")
    ctx = _context(tmp_path)
    ctx.uploads = [
        type(
            "Upload",
            (),
            {
                "artifact_id": "up_1",
                "filename": "素材.txt",
                "path": str(source),
                "ext": "txt",
                "chars": 4,
                "text_path": "",
                "parsed": True,
            },
        )()
    ]

    result = code_tools.run_python(
        ctx,
        files=["素材.txt"],
        script=(
            "import glob, os, pathlib\n"
            "root = os.environ['OA_INPUT_DIR']\n"
            "print(sorted(p.name for p in pathlib.Path(root).iterdir()))\n"
            "print(glob.glob(os.path.join(root, '*.txt'))[0].endswith('素材.txt'))\n"
        ),
    )

    assert result["ok"] is True, result
    assert "['素材.txt']" in result["stdout"]
    assert "True" in result["stdout"]


def test_rejects_empty_or_oversized_script(tmp_path: Path) -> None:
    ctx = _context(tmp_path)
    empty = code_tools.run_python(ctx, script="   ")
    assert empty["ok"] is False
    assert "不能为空" in empty["error"]

    huge = code_tools.run_python(ctx, script="#" * (code_tools.MAX_SCRIPT_CHARS + 1))
    assert huge["ok"] is False
    assert "过长" in huge["error"]


def test_inputs_are_copied_into_workspace(tmp_path: Path) -> None:
    source = tmp_path / "素材.txt"
    source.write_text("原始内容", encoding="utf-8")
    ctx = _context(tmp_path)
    ctx.uploads = [
        type(
            "Upload",
            (),
            {
                "artifact_id": "up_1",
                "filename": "素材.txt",
                "path": str(source),
                "ext": "txt",
                "chars": 4,
                "text_path": "",
                "parsed": True,
            },
        )()
    ]

    result: dict[str, Any] = code_tools.run_python(
        ctx,
        files=["素材.txt"],
        script=(
            "import json, os, pathlib\n"
            "items = json.loads(os.environ['OA_INPUTS'])\n"
            "data = pathlib.Path(items[0]['path']).read_text(encoding='utf-8')\n"
            "print(len(items), data)\n"
        ),
    )

    assert result["ok"] is True
    assert "1 原始内容" in result["stdout"]


def test_failure_hint_points_at_real_function_names(tmp_path: Path) -> None:
    """函数名写错（历史上描述里写过一个不存在的 open_doc）时，不能只丢一句 NameError。

    这类错误看起来像「不支持这种格式」，实际只是名字不对；提示必须把模型引到
    `__all__` 这份真实名单上，下一轮才不会继续猜。
    """
    ctx = _context(tmp_path)
    result = code_tools.run_python(ctx, script="doc = open_doc('a.docx')")

    assert result["ok"] is False
    assert "NameError" in result["_summary"]
    assert "__all__" in result.get("hint", "")


def test_description_only_names_functions_that_exist() -> None:
    """工具描述是模型唯一的 API 文档：描述里写一个不存在的函数，模型就会照着调用。

    所以描述里每个 `xxx_utils（a/b/c）` 的名字都必须真的在对应模块的导出里。
    这条用例把「描述漂移」挡在提交前，而不是等用户看到 NameError。
    """
    spec = REGISTRY.get("code.run_python")
    assert spec is not None
    groups = re.findall(
        r"(docx_utils|xlsx_utils|pdf_utils|text_utils)（([^）]*)）", spec.description
    )
    assert groups, "描述里应当按模块列出可用函数"

    checked = 0
    for module_name, body in groups:
        module = importlib.import_module(f"app.services.{module_name}")
        exported = set(getattr(module, "__all__", ()) or ())
        if not exported:
            exported = {name for name in dir(module) if not name.startswith("_")}
        for part in re.split(r"[、/]", body):
            name = part.strip().split("(")[0].strip()
            if not name.isidentifier() or name.isupper():
                continue
            checked += 1
            assert name in exported, f"{module_name} 没有 {name}：描述写错了，模型会照着调用"
    assert checked >= 10, "描述里的函数名太少，可能正则没匹配上"
