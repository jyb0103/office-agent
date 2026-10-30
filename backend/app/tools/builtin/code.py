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

import contextlib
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


def _last_error_line(stderr: str) -> str:
    """取 traceback 的最后一句异常，而不是 `Traceback (most recent call last):`。

    摘要栏只放一行：`脚本执行失败（exit=1）：Traceback (most recent call last):`
    对用户和对模型都是废话——真正有用的是 `AttributeError: 'str' object has no attribute ...`。
    """
    for line in reversed((stderr or "").strip().splitlines()):
        text = line.strip()
        if not text:
            continue
        if text.startswith(("Traceback ", "During handling", "The above exception")):
            continue
        return text
    return ""


# 常见踩坑 -> 一句能照着改的提示。模型看得到这段，下一轮就不会再撞同一面墙。
_HINTS: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        ("NameError", "is not defined"),
        "函数名不存在（不是格式不支持）：工具库只导出 __all__ 里的函数，先 "
        "`import docx_utils as u; print(u.__all__)` 拿到真实名单再写调用，不要凭印象拼函数名。",
    ),
    (
        ("has no attribute 'paragraphs'",),
        "docx_utils 的函数可以直接收文件路径（read_report(src)）；如果对象是 None，"
        "先确认路径来自 $OA_INPUT_DIR，而不是把 $OA_INPUTS 的 JSON 当路径。",
    ),
    (
        ("list index out of range",),
        "glob 没匹配到文件：素材目录是 $OA_INPUT_DIR（已把你指定的文件复制进去），"
        "$OA_INPUTS 是 JSON 清单、不是目录。",
    ),
    (
        ("No such file or directory", "FileNotFoundError"),
        "路径不存在：素材在 $OA_INPUT_DIR，产物写到 $OA_OUTPUT_DIR，不要用原始上传目录。",
    ),
    (
        ("ModuleNotFoundError", "ImportError"),
        "依赖不可用：本机只保证 docx / openpyxl / pypdf / reportlab 与标准库，其余库请改用标准库实现。",
    ),
    (
        ("unexpected keyword argument", "positional argument"),
        "函数签名不符：不要猜参数名，docx_utils/xlsx_utils/pdf_utils/text_utils 里的函数"
        "可用 `import inspect; print(inspect.signature(函数名))` 先看一眼。",
    ),
    (
        ("PermissionError",),
        "文件被占用：用户可能正在 Word/WPS 里打开它，产物请写到 $OA_OUTPUT_DIR 换个文件名。",
    ),
    (
        ("UnicodeDecodeError",),
        "编码问题：读文本先用 text_utils.read_text(path)，它会自动探测编码。",
    ),
)


def _hint_for(stderr: str) -> str:
    body = stderr or ""
    for needles, hint in _HINTS:
        if any(needle in body for needle in needles):
            return hint
    return ""


UTIL_MODULES = ("docx_utils", "pdf_utils", "xlsx_utils", "text_utils")
"""工作目录预置的工具库：覆盖 docx / pdf / xlsx / md+txt 四类加工。"""


def _install_utils(root: Path) -> None:
    """把 *_utils.py 复制进工作目录，脚本可以直接 `from docx_utils import *`。

    以前模型每写一次脚本都要现场拼 `w:eastAsia`、边框 XML、openpyxl 样式对象，
    中文容易掉字体、格式容易写错；现在共用的预设与常用操作只有一份
    （app/services/*_utils.py），每次运行复制进工作目录即可，脚本不用关心路径。
    """
    base = Path(__file__).resolve().parents[2] / "services"
    for name in UTIL_MODULES:
        source = base / f"{name}.py"
        if not source.is_file():
            continue
        # 复制失败不影响脚本执行，脚本里自己 import 第三方库也能跑
        with contextlib.suppress(OSError):
            shutil.copy2(source, root / f"{name}.py")


def _workspace(ctx: ToolContext) -> Path:
    """每次运行独立目录：<artifact_dir>/../workspace/<run_id>/{main.py,in,out}。"""
    root = ctx.settings.artifacts_path.parent / "workspace" / ctx.run_id
    (root / "in").mkdir(parents=True, exist_ok=True)
    (root / "out").mkdir(parents=True, exist_ok=True)
    _install_utils(root)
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
            # 素材目录单独给一个「就是路径」的变量：
            # OA_INPUTS 是 JSON 清单，模型常把它当目录丢进 os.path.join/glob，
            # 于是 glob 拿到一串 JSON 字符、什么也匹配不到，报 IndexError。
            "OA_INPUT_DIR": str(root / "in"),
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
    "用 openpyxl 汇总表格、用 pypdf 合并拆分 PDF）。"
    "素材已被复制到 $OA_INPUT_DIR（目录，`glob.glob($OA_INPUT_DIR + '/*.docx')` 即可）；"
    "$OA_INPUTS 是 JSON 清单（含 filename/path/ext/chars），不是目录，别拿它做路径拼接。"
    "产物写入 $OA_OUTPUT_DIR，执行后自动登记。工作目录已预置四个工具库，"
    "函数都接受「Document/Workbook/PdfReader 对象或文件路径」，可直接传路径："
    "docx_utils（read_report(src)/ensure_doc(src) 可直接收路径、"
    "set_page(doc, PAGE_DEFAULT 或 preset='gongwen')、"
    "apply_body(doc)、apply_headings(doc)、add_table_simple(doc, header, rows)、replace_text(doc, old, new)、backup(src, out_dir)）、"
    "xlsx_utils（read_report/sheet_records/write_table/append_records/group_sum/add_total_row）、"
    "pdf_utils（read_report/extract_pages/make_pdf/merge_pdfs/split_pdf/watermark）、"
    "text_utils（read_text/normalize_markdown/heading_tree/md_table/md_to_docx）。"
    "按扩展名优先 `from <格式>_utils import *`，不要现场拼 XML 或样式对象；"
    "不确定函数名或签名，先 `import docx_utils; print(docx_utils.__all__)` / "
    "`inspect.signature(read_report)` 查一眼，别猜。高风险：执行前需用户确认",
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
    hint = "" if ok else _hint_for(stderr)

    if registered:
        summary = f"脚本执行完成，产出 {len(registered)} 个文件：" + "、".join(
            item["filename"] for item in registered[:3]
        )
    elif ok:
        summary = "脚本执行完成，没有新增文件（如需落盘请写入 $OA_OUTPUT_DIR）"
    else:
        reason = _last_error_line(stderr) or "无错误输出"
        timeout_note = "（执行超时）" if exit_code == -1 else ""
        summary = f"脚本执行失败{timeout_note}（exit={exit_code}）：{_clip(reason, 160).strip()}"

    result: dict[str, Any] = {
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
    if hint:
        # 放在非 _ 字段里：模型能直接读到，下一轮就不用靠猜
        result["hint"] = hint
    return result
