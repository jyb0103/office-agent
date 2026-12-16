"""带进程树清理的子进程执行工具。

`subprocess.run(timeout=...)` 超时只杀直接子进程：在 Windows 上 ffmpeg / node /
python 自己再拉起的编码器或子脚本会变成孤儿继续吃 CPU；POSIX 上同样不会
回收子进程组。这里用 `Popen` + 超时后按进程树终止，再收集残余输出并抛出与
`subprocess.TimeoutExpired` 兼容的异常，调用方现有 `except subprocess.TimeoutExpired`
无需改动。
"""

from __future__ import annotations

import os
import signal
import subprocess
from typing import Any

_WINDOWS = os.name == "nt"


def _windows_creation_flags() -> int:
    if not _WINDOWS:
        return 0
    return int(
        getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    )


def kill_process_tree(proc: subprocess.Popen[Any], *, wait_seconds: float = 5.0) -> None:
    """终止进程及其所有后代；进程已退出时安全返回。"""
    if proc.poll() is not None:
        return
    if _WINDOWS:
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.SubprocessError):
            pass
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            pass
    try:
        if proc.poll() is None:
            proc.kill()
    except OSError:
        pass
    try:
        proc.wait(timeout=wait_seconds)
    except (subprocess.TimeoutExpired, OSError):
        pass


def run_with_tree_kill(
    args: Any,
    *,
    input: Any = None,  # noqa: A002 - 对齐 subprocess.run 参数名
    capture_output: bool = False,
    stdout: Any = None,
    stderr: Any = None,
    text: bool = False,
    encoding: str | None = None,
    errors: str | None = None,
    cwd: str | os.PathLike[str] | None = None,
    env: dict[str, str] | None = None,
    timeout: float | None = None,
    check: bool = False,
) -> subprocess.CompletedProcess[Any]:
    """替代 `subprocess.run`，超时后清理整棵进程树。"""
    if capture_output:
        if stdout is not None or stderr is not None:
            raise ValueError("capture_output 与 stdout/stderr 不能同时指定")
        stdout = subprocess.PIPE
        stderr = subprocess.PIPE

    kwargs: dict[str, Any] = {
        "stdout": stdout,
        "stderr": stderr,
        "stdin": subprocess.PIPE if input is not None else None,
        "cwd": cwd,
        "env": env,
        "text": text,
        "encoding": encoding,
        "errors": errors,
    }
    if _WINDOWS:
        kwargs["creationflags"] = _windows_creation_flags()
    else:
        kwargs["start_new_session"] = True

    process = subprocess.Popen(args, **kwargs)
    try:
        out, err = process.communicate(input=input, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        kill_process_tree(process)
        try:
            out, err = process.communicate(timeout=5)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            out, err = exc.stdout, exc.stderr
        raise subprocess.TimeoutExpired(
            args,
            timeout if timeout is not None else 0,
            output=out if out is not None else exc.stdout,
            stderr=err if err is not None else exc.stderr,
        ) from None

    returncode = process.returncode if process.returncode is not None else process.wait()
    completed = subprocess.CompletedProcess(args, returncode, out, err)
    if check and returncode:
        raise subprocess.CalledProcessError(returncode, args, output=out, stderr=err)
    return completed


__all__ = ["kill_process_tree", "run_with_tree_kill"]