"""代码工具：code.run_python（高风险，需人工审批）。

为什么需要它：真实的文档加工经常是「拿 python-docx / pandas 改一遍」，
纯文本模板渲染覆盖不了。这里把一段 Python 脚本放进受控工作目录执行，
脚本可以向 `OA_OUTPUT_DIR` 写文件，执行完自动登记为产物。

安全边界（本地单用户 MVP 的取舍）：
- 必须命中审批规则才会执行（risk=high，默认在 APPROVAL_RULES 里）；
- 子进程环境变量白名单化：不带任何 API Key / token，避免脚本读到后端密钥；
- 固定工作目录 + 超时（默认 30s，上限 120s）+ 输出截断；
- 这不是内核级沙箱：脚本仍能访问本机文件系统，所以默认必须人工确认。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from ...core.security import safe_filename
from ...core.utils import new_id, now_iso, sha256_file
from ...domain.entities import Artifact
from ...domain.enums import ArtifactType
from ..spec import ToolContext, tool

DEFAULT_TIMEOUT = 30
MAX_TIMEOUT = 120
MAX_SCRIPT_CHARS = 20_000
MAX_OUTPUT_CHARS = 8_000
MAX_ARTIFACT_BYTES = 30 * 1024 * 1024

# 产物后缀 -> (产物类型, content-type)
_OUTPUT_TYPES: dict[str, tuple[ArtifactType, str]] = {
    ".docx": (
        ArtifactType.DOCX,
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    ".pdf": (ArtifactType.PDF, "application/pdf"),
    ".xlsx": (
        ArtifactType.XLSX,
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ),
    ".md": (ArtifactType.TXT, "text/markdown; charset=utf-8"),
    ".txt": (ArtifactType.TXT, "text/plain; charset=utf-8"),
}

# 子进程可继承的环境变量：只留跑 Python 必需的，不含任何密钥/令牌
_ENV_ALLOWLIST = (
    "PATH",
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "WINDIR",
    "COMSPEC",
    "TEMP",
    "TMP",
    "HOME",
    "USERPROFILE",
    "APPDATA",
    "LOCALAPPDATA",
    "LANG",
    "LC_ALL",
)


def _clip(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n…（已截断，原始 {len(text)} 字符）"


def _workspace(ctx: ToolContext) -> Path:
    """每次运行独立目录：<artifact_dir>/../workspace/<run_id>/{main.py,in,out}。"""
    root = ctx.settings.artifacts_path.parent / "workspace" / ctx.run_id
    (root / "in").mkdir(parents=True, exist_ok=True)
    (root / "out").mkdir(parents=True, exist_ok=True)
    return root


def _prepare_inputs(ctx: ToolContext, root: Path, files: list[str] | None) -> list[dict[str, Any]]:
    """把选中的素材复制到 in/，并返回清单（脚本按文件名读取即可）。"""
    prepared: list[dict[str, Any]] = []
    for upload in ctx.find_uploads(files):
        source = Path(upload.path)
        target = root / "in" / safe_filename(upload.filename)
        if source.exists():
            try:
                shutil.copy2(source, target)
            except OSError:
                target = source
        prepared.append(
            {
                "filename": upload.filename,
                "path": str(target),
                "ext": upload.ext,
                "chars": upload.chars,
            }
        )
    return prepared


def _child_env(
    root: Path, outputs: Path, inputs: list[dict[str, Any]], ctx: ToolContext
) -> dict[str, str]:
    env = {key: os.environ[key] for key in _ENV_ALLOWLIST if key in os.environ}
    env.update(
        {
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUTF8": "1",
            "OA_RUN_DIR": str(root),
            "OA_OUTPUT_DIR": str(outputs),
            "OA_ARTIFACT_DIR": str(ctx.settings.artifacts_path),
            "OA_UPLOAD_DIR": str(ctx.settings.uploads_path),
            "OA_INPUTS": json.dumps(inputs, ensure_ascii=False),
        }
    )
    return env


def _register_outputs(
    ctx: ToolContext, outputs: Path, known: set[str]
) -> tuple[list[dict[str, Any]], list[str]]:
    """把 out/ 里新生成的文件登记为产物（同名覆盖视为一次更新）。"""
    registered: list[dict[str, Any]] = []
    skipped: list[str] = []
    for item in sorted(outputs.iterdir()):
        if not item.is_file() or item.name in known:
            continue
        ext = item.suffix.lower()
        if ext not in _OUTPUT_TYPES:
            skipped.append(item.name)
            continue
        if item.stat().st_size > MAX_ARTIFACT_BYTES:
            skipped.append(f"{item.name}（超过 30MB）")
            continue
        artifact_type, content_type = _OUTPUT_TYPES[ext]
        target = ctx.storage.new_artifact_path(item.name)
        try:
            shutil.copy2(item, target)
        except OSError:
            skipped.append(item.name)
            continue
        artifact = Artifact(
            id=new_id("art"),
            thread_id=ctx.thread_id,
            run_id=ctx.run_id,
            type=artifact_type.value,
            filename=target.name,
            path=str(target),
            size=target.stat().st_size,
            sha256=sha256_file(target),
            content_type=content_type,
            created_at=now_iso(),
            extra={"source": "code.run_python"},
        )
        ctx.artifacts.add(artifact)
        ctx.register_artifact(artifact)
        registered.append(
            {
                "artifact_id": artifact.id,
                "filename": artifact.filename,
                "size": artifact.size,
                "format": artifact_type.value,
            }
        )
    return registered, skipped


@tool(
    "code.run_python",
    "在本机受控目录执行 Python 脚本，用于复杂的文档加工（如用 python-docx 改写段落、"
    "用 pandas 汇总表格）。脚本可读 $OA_INPUTS 指向的素材，把结果写入 $OA_OUTPUT_DIR，"
    "执行后自动登记为产物。高风险：执行前需用户确认",
    risk="high",
)
def run_python(
    ctx: ToolContext,
    script: str,
    files: list[str] | None = None,
    timeout_seconds: int = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    code = (script or "").strip()
    if not code:
        return {"ok": False, "error": "script 不能为空", "_summary": "没有可执行的 Python 脚本"}
    if len(code) > MAX_SCRIPT_CHARS:
        return {
            "ok": False,
            "error": f"脚本过长（{len(code)} 字符，上限 {MAX_SCRIPT_CHARS}）",
            "_summary": "脚本超过长度上限，未执行",
        }

    timeout = max(5, min(MAX_TIMEOUT, int(timeout_seconds or DEFAULT_TIMEOUT)))
    root = _workspace(ctx)
    inputs = _prepare_inputs(ctx, root, files)
    outputs = root / "out"
    known = {item.name for item in outputs.iterdir()} if outputs.exists() else set()

    script_path = root / "main.py"
    script_path.write_text(code, encoding="utf-8")

    started = time.perf_counter()
    try:
        completed = subprocess.run(  # noqa: S603 - 脚本执行是本工具的目的，且必须经审批
            [sys.executable, str(script_path)],
            cwd=str(root),
            env=_child_env(root, outputs, inputs, ctx),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        exit_code = completed.returncode
        stdout = completed.stdout or ""
        stderr = completed.stderr or ""
    except subprocess.TimeoutExpired as exc:
        exit_code = -1
        stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        stderr = f"执行超时（>{timeout}s），已终止子进程"
    except OSError as exc:  # 解释器不可用等
        return {
            "ok": False,
            "exit_code": -1,
            "stdout": "",
            "stderr": str(exc),
            "_summary": f"无法启动 Python 解释器：{exc}",
        }

    duration_ms = int((time.perf_counter() - started) * 1000)
    registered, skipped = _register_outputs(ctx, outputs, known)
    ok = exit_code == 0

    if registered:
        summary = f"脚本执行完成，产出 {len(registered)} 个文件：" + "、".join(
            item["filename"] for item in registered[:3]
        )
    elif ok:
        summary = "脚本执行完成，没有新增文件（如需落盘请写入 $OA_OUTPUT_DIR）"
    else:
        summary = f"脚本执行失败（exit={exit_code}）：{_clip(stderr, 200).strip() or '无错误输出'}"

    return {
        "ok": ok,
        "exit_code": exit_code,
        "duration_ms": duration_ms,
        "stdout": _clip(stdout),
        "stderr": _clip(stderr),
        "outputs": registered,
        "skipped": skipped,
        "workspace": str(root),
        "_summary": summary,
    }
