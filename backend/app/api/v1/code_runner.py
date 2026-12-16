"""对话里代码块的「运行」按钮：用户点一下才执行。

和 `code.run_python` 工具的分工要分清：
- `code.run_python` 是**模型自主调用**，按出厂默认是关闭的（一次调用就能跑任意代码，
  不该由模型替用户决定）；
- 这里的 `POST /code/run` 是**用户手动点按钮**触发的，请求体里的代码就是页面上的那一段，
  执行前用户在界面上看得见全文。所以它可以默认可用，但仍然要做边界：
  独立临时工作目录、硬超时、输出截断、精简环境变量。

限制的是「别把进程拖死」，不是「防住用户」——用户本来就有这台机器的权限。
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from ...core.errors import AppError, ErrorCode

router = APIRouter(tags=["code"])

#: 前端只给 Python 代码块显示运行按钮；其他语言一律 400，别让用户点出个假结果。
_SUPPORTED = {"python", "py", "python3"}

#: 单段代码上限。超过这个长度的多半不是「随手算个数」，而是整份脚本，
#: 那种该走工具/项目目录，不该从对话里点一下就跑。
_MAX_CODE_CHARS = 20_000

#: 输出上限（stdout / stderr 各自）。死循环打印是真实会发生的，
#: 不设上限能把内存吃干净——所以写文件、只读回头部。
_MAX_OUTPUT_BYTES = 16_384

#: 硬超时。10 秒足够算完常见的小脚本；再长就该进项目目录跑了。
_TIMEOUT_S = 10.0


class RunCodeIn(BaseModel):
    code: str = Field(min_length=1, max_length=_MAX_CODE_CHARS)
    language: str = Field(default="python", max_length=24)


class RunCodeOut(BaseModel):
    trace_id: str
    ok: bool
    stdout: str
    stderr: str
    exit_code: int | None
    duration_ms: int
    timed_out: bool
    truncated: bool
    interpreter: str


def _kill_process_tree(proc: subprocess.Popen[bytes]) -> None:
    """超时后连同子进程一起收掉：只 kill 父进程会留下后台子进程继续占资源。"""
    try:
        if os.name == "nt":
            subprocess.run(  # noqa: S603 - 固定系统命令 + 数字 PID，无 shell
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                capture_output=True,
                timeout=5,
            )
        else:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=5)
    except (OSError, subprocess.SubprocessError):
        try:
            proc.kill()
        except OSError:
            pass


def _read_head(path: Path) -> tuple[str, bool]:
    """只读输出文件的前 N 字节；超了就标 truncated。"""
    try:
        size = path.stat().st_size
        with path.open("rb") as fh:
            head = fh.read(_MAX_OUTPUT_BYTES)
        text = head.decode("utf-8", errors="replace")
        if size > _MAX_OUTPUT_BYTES:
            text += f"\n…（输出共 {size / 1024:.0f} KB，只显示前 {_MAX_OUTPUT_BYTES // 1024} KB）"
            return text, True
        return text, False
    except FileNotFoundError:
        return "", False


@router.post("/code/run", response_model=RunCodeOut, summary="运行对话里的一段 Python 代码")
def run_code(payload: RunCodeIn, request: Request) -> RunCodeOut:
    language = (payload.language or "python").strip().lower()
    if language not in _SUPPORTED:
        raise AppError(
            ErrorCode.BAD_REQUEST,
            f"这里只支持直接运行 Python，收到的是「{language or '未知'}」",
        )

    if "\x00" in payload.code:
        raise AppError(ErrorCode.BAD_REQUEST, "代码内容包含非法空字符，无法运行")
    python = sys.executable
    if not python:
        raise AppError(ErrorCode.INTERNAL, "找不到 Python 解释器，没法运行这段代码")

    # 临时工作目录：代码里写文件只会落在这一层，跑完就删，不污染仓库。
    with tempfile.TemporaryDirectory(prefix="oa-code-") as workdir:
        work = Path(workdir)
        out_path = work / "stdout.txt"
        err_path = work / "stderr.txt"
        # 只给解释器需要的几个变量：继承整个环境会把 API Key 一并交给这段代码。
        env = {
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUNBUFFERED": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PATH": os.environ.get("PATH", ""),
            "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
            "TEMP": workdir,
            "TMP": workdir,
        }
        started = time.monotonic()
        timed_out = False
        exit_code: int | None = None
        try:
            with out_path.open("wb") as out_file, err_path.open("wb") as err_file:
                popen_kwargs: dict[str, object] = {}
                if os.name == "nt":
                    popen_kwargs["creationflags"] = getattr(
                        subprocess, "CREATE_NEW_PROCESS_GROUP", 0
                    )
                else:
                    popen_kwargs["start_new_session"] = True
                proc = subprocess.Popen(  # noqa: S603 - 用户自己点运行的那段代码
                    [python, "-X", "utf8", "-c", payload.code],
                    cwd=workdir,
                    env=env,
                    stdout=out_file,
                    stderr=err_file,
                    stdin=subprocess.DEVNULL,
                    **popen_kwargs,
                )
                try:
                    exit_code = proc.wait(timeout=_TIMEOUT_S)
                except subprocess.TimeoutExpired:
                    _kill_process_tree(proc)
                    # 超时被中止：对外统一返回 exit_code=None，不把平台相关的 -9/-15 暴露给前端
                    exit_code = None
                    timed_out = True
        except (OSError, ValueError) as exc:
            raise AppError(ErrorCode.INTERNAL, f"启动解释器失败：{exc}") from exc

        duration_ms = int((time.monotonic() - started) * 1000)
        stdout, out_truncated = _read_head(out_path)
        stderr, err_truncated = _read_head(err_path)

    if timed_out:
        stderr = (stderr + f"\n运行超过 {_TIMEOUT_S:.0f} 秒，已中止。").strip()

    return RunCodeOut(
        trace_id=str(request.state.trace_id),
        ok=(exit_code == 0 and not timed_out),
        stdout=stdout,
        stderr=stderr,
        exit_code=exit_code,
        duration_ms=duration_ms,
        timed_out=timed_out,
        truncated=out_truncated or err_truncated,
        interpreter=f"python {sys.version_info.major}.{sys.version_info.minor}",
    )
