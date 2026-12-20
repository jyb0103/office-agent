"""MCP（Model Context Protocol）客户端：stdio + Streamable HTTP 两种传输。

- `stdio`：本地短进程，每次调用起进程 → `initialize` 握手 → 执行 → 退出。
  只允许 `MCP_ALLOWED_COMMANDS` 白名单里的解释器，参数禁止 shell 元字符。
- `http`（Streamable HTTP）：直接 `POST` JSON-RPC 到远端 `/mcp` 端点，
  兼容 `application/json` 与 `text/event-stream` 两种响应，自动携带
  `Mcp-Session-Id`。出站地址过 `validate_outbound_url`（禁止内网/本机），
  不跟随重定向。

配置 JSON 数组，每项形如：
- stdio：`{"name","transport":"stdio","command","args","cwd","env","timeout"}`
- http ：`{"name","transport":"http","url","headers":{"Authorization":"Bearer ${TOKEN}"},"timeout"}`
  `env` / `headers` 的值支持 `${VAR}` 从环境变量展开，避免把密钥写进配置文件。

协议按 2024-11-05 实现：`initialize` / `notifications/initialized`、
`tools/list`、`tools/call`，并补充 `resources/list` / `resources/read`、
`prompts/list` / `prompts/get` 读取。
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
from urllib.parse import urlparse, urlunparse

import httpx

from ..core.net_guard import UnsafeUrlError, validate_outbound_url
from ..infra.http import build_sync_client

__all__ = ["McpClient", "McpError", "McpServerConfig", "load_server_configs"]

PROTOCOL_VERSION = "2024-11-05"
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
_ENV_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_HTTP_TRANSPORTS = frozenset({"http", "streamable-http", "streamable_http", "streamablehttp"})
_HTTP_MAX_BODY = 8 * 1024 * 1024


class McpError(RuntimeError):
    pass


class _McpSessionExpired(McpError):
    """HTTP 404 + 已有会话 ID：按 Streamable HTTP 规范表示服务端会话已过期。"""


def _redact_url(url: str) -> str:
    """对外展示时去掉 query/fragment，避免把带在 URL 里的 token 回传给模型或前端。"""
    try:
        parsed = urlparse(url)
    except ValueError:
        return ""
    query = "***" if parsed.query else ""
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", query, ""))


def _static_http_url_ok(url: str) -> bool:
    """配置加载阶段只做静态形态检查；DNS 解析与公网校验放到真正连接时做。

    避免每轮读配置时对每个 HTTP MCP 域名做一次同步 DNS（离线或域名慢时会拖住
    工具清单构建），也避免因为临时 DNS 失败把配置静默丢掉。
    """
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme.lower() in ("http", "https") and bool(parsed.hostname)


def _expand_env(value: str) -> str:
    return _ENV_RE.sub(lambda match: os.environ.get(match.group(1), ""), str(value))


@dataclass
class McpServerConfig:
    name: str
    command: str = ""
    args: list[str] = field(default_factory=list)
    cwd: str = ""
    env: dict[str, str] = field(default_factory=dict)
    timeout: float = 20.0
    transport: str = "stdio"
    url: str = ""
    headers: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "name": self.name,
            "transport": self.transport,
            "timeout": self.timeout,
        }
        if self.transport == "http":
            data["url"] = _redact_url(self.url)
        else:
            data["command"] = self.command
            data["args"] = list(self.args)
            data["cwd"] = self.cwd
        return data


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
        if not _NAME_RE.match(name):
            continue
        raw_transport = str(item.get("transport") or item.get("type") or "").strip().lower()
        url = str(item.get("url") or "").strip()
        command = str(item.get("command") or "").strip()
        if raw_transport in _HTTP_TRANSPORTS or (not raw_transport and url and not command):
            transport = "http"
        elif raw_transport in ("", "stdio"):
            transport = "stdio"
        else:
            continue
        try:
            timeout = float(item.get("timeout") or default_timeout)
        except (TypeError, ValueError):
            timeout = default_timeout
        env = {
            str(k): _expand_env(str(v))
            for k, v in (item.get("env") or {}).items()
        } if isinstance(item.get("env") or {}, dict) else {}

        if transport == "http":
            if not url or not _static_http_url_ok(url):
                continue
            raw_headers = item.get("headers") if isinstance(item.get("headers"), dict) else {}
            headers = {
                str(k).strip(): _expand_env(str(v))
                for k, v in raw_headers.items()
                if str(k).strip()
            }
            configs.append(
                McpServerConfig(
                    name=name,
                    transport="http",
                    url=url,
                    headers=headers,
                    timeout=timeout,
                )
            )
            continue

        if not command:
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
                transport="stdio",
                command=command,
                args=args,
                cwd=str(item.get("cwd") or ""),
                env=env,
                timeout=timeout,
            )
        )
    return configs


def _parse_sse_messages(body: str) -> list[dict[str, Any]]:
    """从 text/event-stream 里拆出所有 JSON-RPC 消息（忽略其他事件类型）。"""
    messages: list[dict[str, Any]] = []
    data_lines: list[str] = []

    def flush() -> None:
        if not data_lines:
            return
        payload = "\n".join(data_lines).strip()
        data_lines.clear()
        if not payload or payload == "[DONE]":
            return
        try:
            parsed = json.loads(payload)
        except json.JSONDecodeError:
            return
        if isinstance(parsed, dict):
            messages.append(parsed)
        elif isinstance(parsed, list):
            messages.extend(item for item in parsed if isinstance(item, dict))

    for line in body.splitlines():
        if not line.strip():
            flush()
            continue
        if line.startswith(":"):
            continue
        if line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
    flush()
    return messages


class McpClient:
    """一次会话的客户端（stdio 短进程或 Streamable HTTP）；用 with 保证资源释放。"""

    def __init__(self, config: McpServerConfig) -> None:
        self.config = config
        self._process: subprocess.Popen[str] | None = None
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._stderr: list[str] = []
        self._next_id = 1
        self._http: httpx.Client | None = None
        self._http_session_id = ""

    def __enter__(self) -> McpClient:
        self.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    # ---------- 生命周期 ----------
    def start(self) -> None:
        if self.config.transport == "http":
            self._start_http()
        else:
            self._start_stdio()
        self.initialize()

    def _start_stdio(self) -> None:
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

    def _start_http(self) -> None:
        try:
            url = validate_outbound_url(self.config.url)
        except UnsafeUrlError as exc:
            raise McpError(f"MCP HTTP 地址不允许访问：{exc}") from exc
        self.config.url = url
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            "MCP-Protocol-Version": PROTOCOL_VERSION,
        }
        headers.update(self.config.headers)
        timeout = max(1.0, float(self.config.timeout or 20.0))
        # 走统一同步客户端：无代理时在连接阶段重新解析并钉住公网 IP，消除
        # validate_outbound_url 与真正 connect 之间的 DNS rebinding 窗口。
        self._http = build_sync_client(
            timeout=httpx.Timeout(timeout, connect=min(10.0, timeout)),
            headers=headers,
            follow_redirects=False,
        )

    # ---------- stdio ----------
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

    def _stderr_detail(self) -> str:
        return ("；stderr：" + " | ".join(self._stderr[-3:])) if self._stderr else ""

    def _send_stdio(self, payload: dict[str, Any]) -> None:
        if self._process is None or self._process.stdin is None:
            raise McpError("MCP 进程未启动")
        try:
            self._process.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
            self._process.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            raise McpError(f"MCP 进程已退出：{exc}") from exc

    def _request_stdio(self, request_id: int, method: str, params: dict[str, Any]) -> Any:
        self._send_stdio({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        while True:
            try:
                line = self._queue.get(timeout=self.config.timeout)
            except queue.Empty as exc:
                raise McpError(f"MCP 请求超时：{method}{self._stderr_detail()}") from exc
            if line is None:
                raise McpError(f"MCP 进程提前退出：{method}{self._stderr_detail()}")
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

    # ---------- Streamable HTTP ----------
    def _http_post(self, payload: dict[str, Any], *, expect_response: bool) -> dict[str, Any] | None:
        client = self._http
        if client is None:
            raise McpError("MCP HTTP 客户端未启动")
        try:
            url = validate_outbound_url(self.config.url)
        except UnsafeUrlError as exc:
            raise McpError(f"MCP HTTP 地址不允许访问：{exc}") from exc
        headers: dict[str, str] = {}
        if self._http_session_id:
            headers["Mcp-Session-Id"] = self._http_session_id
        status_code = 0
        response_headers: httpx.Headers = httpx.Headers()
        chunks: list[bytes] = []
        total = 0
        try:
            # 流式读取并限长，避免恶意/异常服务端用超大响应打爆内存
            with client.stream("POST", url, json=payload, headers=headers) as response:
                status_code = response.status_code
                response_headers = response.headers
                for chunk in response.iter_bytes():
                    if not chunk:
                        continue
                    total += len(chunk)
                    if total > _HTTP_MAX_BODY:
                        raise McpError("MCP HTTP 响应过大（超过 8MB）")
                    chunks.append(chunk)
        except McpError:
            raise
        except httpx.HTTPError as exc:
            raise McpError(f"MCP HTTP 请求失败：{type(exc).__name__}") from exc
        body_bytes = b"".join(chunks)
        text = body_bytes.decode("utf-8", "replace")
        if status_code == 404 and self._http_session_id and payload.get("method") != "initialize":
            raise _McpSessionExpired("MCP HTTP 会话已过期（404）")
        if status_code >= 400:
            detail = text[:600]
            raise McpError(f"MCP HTTP {status_code}：{detail}")
        session_id = response_headers.get("mcp-session-id") or ""
        if session_id:
            self._http_session_id = session_id
        if not expect_response or status_code in (202, 204):
            return None
        if len(body_bytes) > _HTTP_MAX_BODY:
            raise McpError("MCP HTTP 响应过大（超过 8MB）")
        content_type = (response_headers.get("content-type") or "").lower()
        if "text/event-stream" in content_type:
            messages = _parse_sse_messages(text)
        else:
            try:
                parsed = json.loads(text) if text.strip() else None
            except ValueError as exc:
                raise McpError("MCP HTTP 返回的不是 JSON") from exc
            messages = [parsed] if isinstance(parsed, dict) else [item for item in parsed if isinstance(item, dict)] if isinstance(parsed, list) else []
        if not messages:
            raise McpError("MCP HTTP 响应里没有 JSON-RPC 消息")
        request_id = payload.get("id")
        for message in messages:
            if message.get("id") == request_id:
                if "error" in message:
                    error = message.get("error") or {}
                    raise McpError(f"MCP 错误：{error.get('message') if isinstance(error, dict) else error}")
                result = message.get("result")
                return result if isinstance(result, dict) else {"value": result}
        # 服务器没回同 id（有的实现直接回结果对象）
        first = messages[0]
        if "error" in first:
            error = first.get("error") or {}
            raise McpError(f"MCP 错误：{error.get('message') if isinstance(error, dict) else error}")
        result = first.get("result")
        return result if isinstance(result, dict) else {"value": result}

    # ---------- JSON-RPC ----------
    def _send(self, payload: dict[str, Any]) -> None:
        if self.config.transport == "http":
            self._http_post(payload, expect_response=False)
            return
        self._send_stdio(payload)

    def _request(self, method: str, params: dict[str, Any] | None = None) -> Any:
        request_id = self._next_id
        self._next_id += 1
        body = params or {}
        if self.config.transport == "http":
            for attempt in range(2):
                payload = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": body}
                try:
                    return self._http_post(payload, expect_response=True)
                except _McpSessionExpired:
                    if attempt:
                        raise
                    # 会话过期：清掉旧会话并重新 initialize，再重放本次请求一次
                    self._http_session_id = ""
                    if method == "initialize":
                        raise
                    self.initialize()
            raise McpError("MCP HTTP 会话重连失败")
        return self._request_stdio(request_id, method, body)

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

    def list_resources(self) -> dict[str, Any]:
        """返回 `{"resources": [...], "resourceTemplates": [...]}`（服务器不支持时为空）。"""
        result = self._request("resources/list")
        resources = result.get("resources") if isinstance(result, dict) else None
        templates: list[Any] = []
        try:
            template_result = self._request("resources/templates/list")
            if isinstance(template_result, dict) and isinstance(template_result.get("resourceTemplates"), list):
                templates = template_result["resourceTemplates"]
        except McpError:
            templates = []
        return {
            "resources": list(resources or []) if isinstance(resources, list) else [],
            "resourceTemplates": templates,
        }

    def read_resource(self, uri: str) -> dict[str, Any]:
        result = self._request("resources/read", {"uri": uri})
        return result if isinstance(result, dict) else {"contents": result}

    def list_prompts(self) -> list[dict[str, Any]]:
        result = self._request("prompts/list")
        prompts = result.get("prompts") if isinstance(result, dict) else None
        return list(prompts or []) if isinstance(prompts, list) else []

    def get_prompt(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        params: dict[str, Any] = {"name": name}
        if arguments:
            params["arguments"] = arguments
        result = self._request("prompts/get", params)
        return result if isinstance(result, dict) else {"messages": result}

    def close(self) -> None:
        http_client = self._http
        self._http = None
        self._http_session_id = ""
        if http_client is not None:
            try:
                http_client.close()
            except Exception:
                pass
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