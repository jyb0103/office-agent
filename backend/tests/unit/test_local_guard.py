"""本机访问守卫：Host 与跨站来源。

直接构造 ASGI scope 调中间件，不经过 TestClient——它的默认 Host 是 `testserver`，
而这几个用例要验的正是「Host 不对会怎样」。
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from app.api.local_guard import LocalGuardMiddleware, allowed_hostnames, hostname_of
from app.core.config import Settings


async def _ok_app(scope: Any, receive: Any, send: Any) -> None:
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


def make_settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {"engine": "mock", "env_path": "", "local_guard": True}
    base.update(overrides)
    return Settings(**base)


def scope_for(
    method: str = "GET",
    host: str = "127.0.0.1:8000",
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    raw: list[tuple[bytes, bytes]] = [(b"host", host.encode())]
    for key, value in (headers or {}).items():
        raw.append((key.lower().encode(), value.encode()))
    return {
        "type": "http",
        "method": method,
        "path": "/api/v1/threads",
        "headers": raw,
        "state": {},
    }


def run(settings: Settings, scope: dict[str, Any]) -> list[dict[str, Any]]:
    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    asyncio.run(LocalGuardMiddleware(_ok_app, settings)(scope, receive, send))
    return sent


def status_of(sent: list[dict[str, Any]]) -> int:
    return next(m["status"] for m in sent if m["type"] == "http.response.start")


def body_of(sent: list[dict[str, Any]]) -> bytes:
    return b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")


class TestHostnameOf:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("127.0.0.1:8000", "127.0.0.1"),
            ("localhost:5173", "localhost"),
            ("[::1]:8000", "::1"),
            ("http://localhost:5173", "localhost"),
            ("https://evil.example/attack", "evil.example"),
            ("EVIL.EXAMPLE:80", "evil.example"),
            ("", ""),
        ],
    )
    def test_parses(self, value: str, expected: str) -> None:
        assert hostname_of(value) == expected


class TestHostGuard:
    def test_loopback_passes(self) -> None:
        sent = run(make_settings(), scope_for())
        assert status_of(sent) == 200

    def test_ipv6_and_localhost_pass(self) -> None:
        for host in ("localhost:8000", "[::1]:8000"):
            assert status_of(run(make_settings(), scope_for(host=host))) == 200

    def test_foreign_host_is_rejected(self) -> None:
        """DNS rebinding：攻击者域名解析到 127.0.0.1，Host 仍然是它自己。"""
        sent = run(make_settings(), scope_for(host="evil.example:8000"))
        assert status_of(sent) == 403
        assert b"FORBIDDEN" in body_of(sent)

    def test_missing_host_is_rejected(self) -> None:
        scope = scope_for()
        scope["headers"] = []
        assert status_of(run(make_settings(), scope)) == 403


class TestCrossSiteWrites:
    def test_same_origin_post_passes(self) -> None:
        """本机页面自己发的 POST：Origin 与 Host 同源。"""
        sent = run(
            make_settings(),
            scope_for(method="POST", headers={"origin": "http://127.0.0.1:8000"}),
        )
        assert status_of(sent) == 200

    def test_cross_site_origin_is_rejected(self) -> None:
        """multipart 上传是简单请求，不触发预检，只能靠 Origin 挡。"""
        sent = run(
            make_settings(),
            scope_for(method="POST", headers={"origin": "https://evil.example"}),
        )
        assert status_of(sent) == 403

    def test_cross_site_fetch_metadata_is_rejected(self) -> None:
        """没有 Origin 但浏览器标了 cross-site（部分场景 Origin 会被省略）。"""
        sent = run(
            make_settings(),
            scope_for(method="POST", headers={"sec-fetch-site": "cross-site"}),
        )
        assert status_of(sent) == 403

    def test_curl_without_origin_passes(self) -> None:
        """命令行、桌面客户端不发 Origin / Sec-Fetch-Site，不该被误伤。"""
        sent = run(make_settings(), scope_for(method="POST"))
        assert status_of(sent) == 200

    def test_cross_site_get_is_allowed(self) -> None:
        """GET 不改状态：读不到响应（CORS 拦），Host 那道闸已经挡住 rebinding。"""
        sent = run(
            make_settings(),
            scope_for(method="GET", headers={"origin": "https://evil.example"}),
        )
        assert status_of(sent) == 200


class TestAllowedHosts:
    """局域网预览：只扩白名单，不关闭守卫。"""

    def test_extra_host_is_allowed_for_read_and_write(self) -> None:
        settings = make_settings(allowed_hosts="10.15.1.218")
        assert "10.15.1.218" in allowed_hostnames(settings)
        assert status_of(run(settings, scope_for(host="10.15.1.218:8000"))) == 200
        assert (
            status_of(
                run(
                    settings,
                    scope_for(
                        method="POST",
                        host="10.15.1.218:8000",
                        headers={"origin": "https://10.15.1.218:8000"},
                    ),
                )
            )
            == 200
        )

    def test_foreign_host_still_rejected(self) -> None:
        settings = make_settings(allowed_hosts="10.15.1.218")
        assert status_of(run(settings, scope_for(host="evil.example:8000"))) == 403

    def test_cross_site_write_still_rejected_on_extra_host(self) -> None:
        settings = make_settings(allowed_hosts="10.15.1.218")
        sent = run(
            settings,
            scope_for(
                method="POST",
                host="10.15.1.218:8000",
                headers={"origin": "https://evil.example"},
            ),
        )
        assert status_of(sent) == 403

    def test_blank_entries_are_ignored(self) -> None:
        assert allowed_hostnames(make_settings(allowed_hosts=" , ,")) == allowed_hostnames(
            make_settings()
        )


class TestSwitches:
    def test_can_be_disabled(self) -> None:
        """局域网共用时关掉守卫，此时应该同时配 API_TOKEN。"""
        sent = run(make_settings(local_guard=False), scope_for(host="192.168.1.9:8000"))
        assert status_of(sent) == 200

    def test_testserver_only_in_non_prod(self) -> None:
        dev = allowed_hostnames(make_settings())
        prod = allowed_hostnames(make_settings(environment="prod"))
        assert "testserver" in dev
        assert "testserver" not in prod

    def test_prod_keeps_loopback(self) -> None:
        assert {"127.0.0.1", "localhost", "::1"} <= allowed_hostnames(
            make_settings(environment="prod")
        )
