"""R59 安全加固回归：连接期 DNS 钉住、进程树清理、高权限路由兜底。"""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import httpcore
import pytest

from app.api.local_guard import LocalGuardMiddleware, is_sensitive_path
from app.core import net_guard
from app.core.config import Settings
from app.core.subprocess_utils import run_with_tree_kill
from app.infra import http as http_infra


def _addr(ip: str, port: int = 443) -> tuple:
    return (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))


class TestConnectionGuard:
    def test_resolve_public_ips_accepts_global(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(net_guard.socket, "getaddrinfo", lambda *a, **k: [_addr("93.184.216.34")])
        assert net_guard.resolve_public_ips("example.com", 443) == ["93.184.216.34"]

    def test_resolve_public_ips_rejects_mixed_private(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            net_guard.socket,
            "getaddrinfo",
            lambda *a, **k: [_addr("93.184.216.34"), _addr("127.0.0.1")],
        )
        with pytest.raises(net_guard.UnsafeUrlError):
            net_guard.resolve_public_ips("rebind.example", 443)

    def test_resolve_public_ips_rejects_localhost(self) -> None:
        with pytest.raises(net_guard.UnsafeUrlError):
            net_guard.resolve_public_ips("localhost", 8000)

    def test_validate_rejects_invalid_port(self) -> None:
        with pytest.raises(net_guard.UnsafeUrlError):
            net_guard.validate_outbound_url("http://example.com:99999/x")

    def test_guarded_sync_backend_blocks_localhost(self) -> None:
        backend = http_infra._GuardedSyncBackend()
        with pytest.raises(httpcore.ConnectError):
            backend.connect_tcp("localhost", 80, timeout=1.0)

    def test_guarded_async_backend_blocks_localhost(self) -> None:
        backend = http_infra._GuardedAsyncBackend()
        with pytest.raises(httpcore.ConnectError):
            asyncio.run(backend.connect_tcp("127.0.0.1", 80, timeout=1.0))

    def test_build_http_client_installs_guarded_backend(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
            monkeypatch.delenv(key, raising=False)
        settings = SimpleNamespace(
            https_proxy="",
            http_proxy="",
            model_timeout_seconds=5.0,
        )
        client = http_infra.build_http_client(settings)  # type: ignore[arg-type]
        try:
            pool = client._transport._pool  # type: ignore[attr-defined]
            assert isinstance(pool._network_backend, http_infra._GuardedAsyncBackend)
        finally:
            asyncio.run(client.aclose())

    def test_build_sync_client_installs_guarded_backend(self) -> None:
        with http_infra.build_sync_client(timeout=3.0) as client:
            pool = client._transport._pool  # type: ignore[attr-defined]
            assert isinstance(pool._network_backend, http_infra._GuardedSyncBackend)


def _pid_alive(pid: int) -> bool:
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.OpenProcess(0x1000, False, int(pid))
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return bool(ok) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class TestRunWithTreeKill:
    def test_captures_normal_output(self) -> None:
        completed = run_with_tree_kill(
            [sys.executable, "-c", "print('hello-r59')"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=15,
        )
        assert completed.returncode == 0
        assert "hello-r59" in completed.stdout

    def test_timeout_reports_partial_output(self) -> None:
        script = "import time; print('started-r59', flush=True); time.sleep(30)"
        with pytest.raises(subprocess.TimeoutExpired) as excinfo:
            run_with_tree_kill(
                [sys.executable, "-c", script],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=1.5,
            )
        assert "started-r59" in (excinfo.value.output or "")

    def test_timeout_kills_child_process_tree(self, tmp_path: Path) -> None:
        pid_file = tmp_path / "child.pid"
        script = (
            "import pathlib, subprocess, sys, time\n"
            "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
            "pathlib.Path(sys.argv[1]).write_text(str(child.pid), encoding='utf-8')\n"
            "print('ready', flush=True)\n"
            "time.sleep(60)\n"
        )
        with pytest.raises(subprocess.TimeoutExpired):
            run_with_tree_kill(
                [sys.executable, "-c", script, str(pid_file)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=2.5,
            )
        child_pid = int(pid_file.read_text(encoding="utf-8").strip())
        deadline = time.time() + 6
        while time.time() < deadline and _pid_alive(child_pid):
            time.sleep(0.1)
        assert not _pid_alive(child_pid)


def _run_guard(settings: Settings, path: str, method: str = "GET") -> int:
    sent: list[dict] = []

    async def ok_app(scope, receive, send):  # type: ignore[no-untyped-def]
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    async def send(message: dict) -> None:
        sent.append(message)

    async def receive() -> dict:
        return {"type": "http.request", "body": b"", "more_body": False}

    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "headers": [(b"host", b"192.168.1.9:8000")],
        "state": {},
    }
    asyncio.run(LocalGuardMiddleware(ok_app, settings)(scope, receive, send))
    return next(m["status"] for m in sent if m["type"] == "http.response.start")


class TestLocalGuardFallback:
    @pytest.mark.parametrize(
        "path",
        [
            "/api/v1/code/run",
            "/api/v1/storage/browse",
            "/api/v1/storage/paths",
            "/api/v1/desktop/package",
            "/api/v1/desktop/package/download",
        ],
    )
    def test_sensitive_paths_blocked_without_guard_or_token(self, path: str) -> None:
        settings = Settings(engine="mock", env_path="", local_guard=False, api_token="")
        assert _run_guard(settings, path) == 403

    def test_normal_path_still_passes_when_guard_disabled(self) -> None:
        settings = Settings(engine="mock", env_path="", local_guard=False, api_token="")
        assert _run_guard(settings, "/api/v1/threads") == 200

    def test_token_configured_defers_to_api_token_middleware(self) -> None:
        settings = Settings(engine="mock", env_path="", local_guard=False, api_token="secret")
        assert _run_guard(settings, "/api/v1/code/run", method="POST") == 200

    def test_is_sensitive_path(self) -> None:
        assert is_sensitive_path("/api/v1/code/run")
        assert is_sensitive_path("/api/storage/browse")
        assert is_sensitive_path("/api/v1/desktop/package/open")
        assert not is_sensitive_path("/api/v1/storagex")
        assert not is_sensitive_path("/api/v1/threads")