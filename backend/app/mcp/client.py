"""MCP（Model Context Protocol）客户端：stdio 传输的最小实现。

只支持本地 stdio 服务器，理由很实际：这个项目是单机办公助手，MCP 的用途是
把本机的工具（文件系统、数据库、内部 CLI）接进来；HTTP/SSE 传输会多出一套
鉴权与网络暴露面，收益不成比例。

协议按 2024-11-05 版本实现三件事：
1. `initialize` 握手 + `notifications/initialized`；
2. `tools/list`；
3. `tools/call`。

每次调用起一个短进程、握手、执行、退出。代价是几十毫秒启动时间，换来的是
「服务器崩了不会把常驻进程带脏」——对办公场景更划算。
"""

from __future__ import annotations

import json
import os
import queue
import re
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

__all__ = ["McpClient", "McpError", "McpServerConfig", "load_server_configs"]

PROTOCOL_VERSION = "2024-11-05"
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")


class McpError(RuntimeError):
    pass


@dataclass
class McpServerConfig:
    name: str
    command: str
    args: list[str] = field(default_factory=list)
    cwd: str = ""
    env: dict[str, str] = field(default_factory=dict)
    timeout: float = 20.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "command": self.command,
            "args": list(self.args),
            "cwd": self.cwd,
            "timeout": self.timeout,
        }


def load_server_configs(settings: Any) -> list[McpServerConfig]:
    """从 Settings 读配置并做静态校验；非法项直接丢弃（不让一个坏配置拖垮启动）。"""
    raw = getattr(settings, "mcp_server_configs", None)
    if raw is None:
        raw = []
        try:
            value = json.loads(str(getattr(settings, "mcp_servers", "") or "{}"))
            raw = value if isinstance(value, list) else [value]
        except json.JSONDecodeError:
            raw = []
    allowed = {
        item.strip().lower()
        for item in str(getattr(settings, "mcp_allowed_commands", "python,python3,node") or "").split(",")
        if item.strip()
    }
    default_timeout = float(getattr(settings, "mcp_timeout_seconds", 20.0) or 20.0)
    configs: list[McpServerConfig] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip().lower()
        command = str(item.get("command") or "").strip()
        if not _NAME_RE.match(name) or not command:
            continue
        executable = Path(command).name.lower()
        stem = Path(command).stem.lower()
        # 只允许白名单里的解释器（python / python3 / node）。写全路径可以，
        # 但文件名必须仍是白名单里的名字——不能靠改个路径把任意 exe 塞进来。
        if allowed and stem not in allowed and executable not in allowed:
            continue
        args = [str(arg) for arg in item.get("args") or [] if str(arg)]
        if any(sep in " ".join(args) for sep in ("|", "&&", ";")):
            continue
        configs.append(
            McpServerConfig(
                name=name,
                command=command,
                args=args,
                cwd=str(item.get("cwd") or ""),
                env={str(k): str(v) for k, v in (item.get("env") or {}).items()},
                timeout=float(item.get("timeout") or default_timeout),
            )
        )
    return configs


class McpClient:
    """一次会话的 stdio 客户端；用 with 保证进程一定被收掉。"""

    def __init__(self, config: McpServerConfig) -> None:
        self.config = config
        self._process: subprocess.Popen[str] | None = None
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._stderr: list[str] = []
        self._next_id = 1

    def __enter__(self) -> McpClient:
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def start(self) -> None:
        env = {
            key: os.environ[key]
            for key in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "HOME", "USERPROFILE")
            if key in os.environ
        }
        env.update(self.config.env)
        env.setdefault("PYTHONIOENCODING", "utf-8")
        env.setdefault("PYTHONUNBUFFERED", "1")
        cwd = self.config.cwd or None
        if cwd and not Path(cwd).is_dir():
            raise McpError(f"MCP 服务器 {self.config.name} 的 cwd 不存在：{cwd}")
        try:
            self._process = subprocess.Popen(  # noqa: S603 - 命令名/参数已过白名单与 shell 元字符过滤
                [self.config.command, *self.config.args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=cwd,
                env=env,
                bufsize=1,
                shell=False,
            )
        except OSError as exc:
            raise McpError(f"启动 MCP 服务器失败：{exc}") from exc
        threading.Thread(target=self._read_stdout, daemon=True).start()
        threading.Thread(target=self._read_stderr, daemon=True).start()
        self.initialize()

    def _read_stdout(self) -> None:
        process = self._process
        if process is None or process.stdout is None:
            return
        for line in process.stdout:
            self._queue.put(line)
        self._queue.put(None)

    def _read_stderr(self) -> None:
        process = self._process
        if process is None or process.stderr is None:
            return
        for line in process.stderr:
            if len(self._stderr) < 20:
                self._stderr.append(line.strip())

    def _send(self, payload: dict[str, Any]) -> None:
        if self._process is None or self._process.stdin is None:
            raise McpError("MCP 进程未启动")
        try:
            self._process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self._process.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            raise McpError(f"MCP 进程已退出：{exc}") from exc

    def _request(self, method: str, params: dict[str, Any] | None = None) -> Any:
        request_id = self._next_id
        self._next_id += 1
        self._send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}})
        while True:
            try:
                line = self._queue.get(timeout=self.config.timeout)
            except queue.Empty as exc:
                detail = ("；stderr：" + " | ".join(self._stderr[-3:])) if self._stderr else ""
                raise McpError(f"MCP 请求超时：{method}{detail}") from exc
            if line is None:
                detail = ("；stderr：" + " | ".join(self._stderr[-3:])) if self._stderr else ""
                raise McpError(f"MCP 进程提前退出：{method}{detail}")
            try:
                message = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(message, dict):
                continue
            if message.get("id") != request_id:
                # 服务器主动发的通知（日志、进度）跳过
                continue
            if "error" in message:
                error = message.get("error") or {}
                raise McpError(f"MCP 错误：{error.get('message') or error}")
            return message.get("result")

    def initialize(self) -> dict[str, Any]:
        result = self._request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "office-agent", "version": "0.3.0"},
            },
        )
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        return result if isinstance(result, dict) else {}

    def list_tools(self) -> list[dict[str, Any]]:
        result = self._request("tools/list")
        tools = (result or {}).get("tools") if isinstance(result, dict) else None
        return list(tools or []) if isinstance(tools, list) else []

    def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        result = self._request(
            "tools/call",
            {"name": name, "arguments": arguments or {}},
        )
        return result if isinstance(result, dict) else {"content": result}

    def close(self) -> None:
        process = self._process
        self._process = None
        if process is None:
            return
        try:
            if process.stdin:
                process.stdin.close()
        except OSError:
            pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                process.kill()
