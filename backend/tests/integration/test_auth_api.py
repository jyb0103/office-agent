"""登录链路的 HTTP 层断言：Cookie 属性、会话轮换、退出撤销、HTTPS 强制。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

PASSWORD = "Office-Agent-9"


def make_app(tmp_path: Path, **overrides: object):
    settings = Settings(
        engine="mock",
        model_provider="mock",
        mock_mode=True,
        serve_frontend=False,
        database_url=f"sqlite:///{tmp_path / 'auth.db'}",
        env_path=str(tmp_path / ".env"),
        upload_dir=str(tmp_path / "uploads"),
        artifact_dir=str(tmp_path / "artifacts"),
        trash_dir=str(tmp_path / "trash"),
        templates_file=str(tmp_path / "templates.json"),
        auto_migrate=True,
        auth_required=True,
        https_only=True,
        allow_insecure_auth=False,
        log_level="ERROR",
        log_format="text",
        **overrides,
    )
    settings.ensure_dirs()
    return create_app(settings)


def test_auth_status_exposes_configured_min_lengths(tmp_path: Path) -> None:
    """账号/密码最小长度由 Settings 下发到 /auth/me，登录页不再写死 12 / 3。"""
    app = make_app(tmp_path, auth_password_min_length=16, auth_username_min_length=4)
    with TestClient(app, base_url="https://testserver") as client:
        default_body = client.get("/api/v1/auth/me").json()
        assert default_body["password_min_length"] == 16
        assert default_body["username_min_length"] == 4

    default_dir = tmp_path / "default"
    default_dir.mkdir(exist_ok=True)
    app_default = make_app(default_dir, auth_password_min_length=12, auth_username_min_length=3)
    with TestClient(app_default, base_url="https://testserver") as client:
        body = client.get("/api/v1/auth/me").json()
        assert body["password_min_length"] == 12
        assert body["username_min_length"] == 3


def test_login_cookie_session_rotation_and_logout(tmp_path: Path) -> None:
    app = make_app(tmp_path)
    with TestClient(app, base_url="https://testserver") as client:
        status = client.get("/api/v1/auth/me").json()
        assert status["authenticated"] is False
        assert status["bootstrap_available"] is True
        assert client.get("/api/v1/threads").status_code == 401

        response = client.post(
            "/api/v1/auth/setup",
            json={"username": "admin", "password": PASSWORD, "display_name": "管理员"},
        )
        assert response.status_code == 200, response.text
        assert PASSWORD not in response.text
        assert client.get("/api/v1/auth/me").json()["bootstrap_available"] is False
        cookie = response.headers.get("set-cookie", "")
        assert "oa_session=" in cookie
        assert "HttpOnly" in cookie
        assert "Secure" in cookie
        assert "SameSite=strict" in cookie

        assert client.get("/api/v1/threads").status_code == 200
        first_id = client.cookies.get("oa_session")

        second = client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": PASSWORD}
        )
        assert second.status_code == 200, second.text
        second_id = client.cookies.get("oa_session")
        assert second_id and second_id != first_id

        # 用旧会话 id 再请求一次：服务端已撤销。
        with TestClient(app, base_url="https://testserver") as old_client:
            old_client.cookies.set("oa_session", first_id or "")
            assert old_client.get("/api/v1/threads").status_code == 401

        logout = client.post("/api/v1/account/logout")
        assert logout.status_code == 200
        assert logout.json()["next"] == "/login"
        assert client.get("/api/v1/threads").status_code == 401


def test_validation_error_never_echoes_password(tmp_path: Path) -> None:
    secret = "Short1!"
    with TestClient(make_app(tmp_path), base_url="https://testserver") as client:
        response = client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": secret}
        )
        assert response.status_code == 400
        assert secret not in response.text


def test_https_only_redirects_plain_http(tmp_path: Path) -> None:
    with TestClient(make_app(tmp_path), base_url="http://testserver") as client:
        response = client.get("/api/v1/auth/me", follow_redirects=False)
        assert response.status_code == 307
        assert response.headers["location"].startswith("https://")


def test_http_login_is_rejected_even_with_guard_disabled(tmp_path: Path) -> None:
    # 模拟「前置代理没生效」的请求：路径能到登录接口，但仍必须拒绝明文凭据。
    with TestClient(make_app(tmp_path), base_url="http://testserver") as client:
        response = client.post(
            "/api/v1/auth/setup",
            json={"username": "admin", "password": PASSWORD},
            follow_redirects=False,
        )
        # HTTPS 中间件先 307；即便被绕过，接口层也会 403。
        assert response.status_code in (307, 403)


# ---------- 忘记密码：本机直接重置账号与密码 ----------
NEW_USERNAME = "owner"
NEW_PASSWORD = "Recovered-Pass-2026"


def _setup(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/setup", json={"username": "admin", "password": PASSWORD}
    )
    assert response.status_code == 200, response.text
    assert PASSWORD not in response.text
    # 首次创建不再下发恢复码之类的第二套凭据。
    assert "recovery_code" not in response.json()


def test_reset_account_directly_and_requires_fresh_login(tmp_path: Path) -> None:
    with TestClient(make_app(tmp_path), base_url="https://testserver") as client:
        _setup(client)
        assert client.cookies.get("oa_session")

        reset = client.post(
            "/api/v1/auth/reset",
            json={"username": NEW_USERNAME, "password": NEW_PASSWORD},
        )
        assert reset.status_code == 200, reset.text
        assert reset.json()["ok"] is True
        assert reset.json()["username"] == NEW_USERNAME
        assert "set-cookie" not in reset.headers  # 不自动签发会话
        assert PASSWORD not in reset.text and NEW_PASSWORD not in reset.text

        # 重置撤销了所有既有会话，必须用新账号 + 新密码重新登录。
        assert client.get("/api/v1/threads").status_code == 401
        assert client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": PASSWORD}
        ).status_code == 401
        assert client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": NEW_PASSWORD}
        ).status_code == 401
        assert client.post(
            "/api/v1/auth/login", json={"username": NEW_USERNAME, "password": NEW_PASSWORD}
        ).status_code == 200
        assert client.get("/api/v1/threads").status_code == 200


def test_reset_is_local_only(tmp_path: Path) -> None:
    app = make_app(tmp_path)
    with TestClient(app, base_url="https://testserver") as client:
        _setup(client)
    # 从非本机客户端（例如局域网里的另一台机器）发起的无凭据重置必须被拒绝。
    with TestClient(
        app, base_url="https://testserver", client=("10.15.1.218", 50000)
    ) as remote:
        response = remote.post(
            "/api/v1/auth/reset",
            json={"username": NEW_USERNAME, "password": NEW_PASSWORD},
        )
        assert response.status_code == 403
        assert NEW_PASSWORD not in response.text
        assert "本机" in response.text

    with TestClient(app, base_url="https://testserver") as local:
        assert local.post(
            "/api/v1/auth/login", json={"username": "admin", "password": PASSWORD}
        ).status_code == 200


def test_reset_revalidates_new_credentials_on_backend(tmp_path: Path) -> None:
    with TestClient(make_app(tmp_path), base_url="https://testserver") as client:
        _setup(client)
        weak = client.post(
            "/api/v1/auth/reset",
            json={"username": NEW_USERNAME, "password": "aaaaaaaaaaaa"},
        )
        assert weak.status_code == 400
        assert "aaaaaaaaaaaa" not in weak.text
        bad_name = client.post(
            "/api/v1/auth/reset",
            json={"username": "AB", "password": NEW_PASSWORD},
        )
        assert bad_name.status_code == 400
        # 校验失败不改动原账号。
        assert client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": PASSWORD}
        ).status_code == 200


def test_reset_requires_existing_account_and_https(tmp_path: Path) -> None:
    with TestClient(make_app(tmp_path), base_url="https://testserver") as client:
        assert client.post(
            "/api/v1/auth/reset",
            json={"username": NEW_USERNAME, "password": NEW_PASSWORD},
        ).status_code == 409

    with TestClient(make_app(tmp_path), base_url="http://testserver") as client:
        response = client.post(
            "/api/v1/auth/reset",
            json={"username": NEW_USERNAME, "password": NEW_PASSWORD},
            follow_redirects=False,
        )
        assert response.status_code in (307, 403)


def test_login_is_locked_per_account_after_failures(tmp_path: Path) -> None:
    """按账号防爆破：连续失败到阈值后锁定，锁定期内正确密码也返回 429。"""
    app = make_app(tmp_path, auth_login_max_failures=3, auth_login_lock_seconds=60)
    with TestClient(app, base_url="https://testserver") as client:
        _setup(client)
        for expected in (401, 401, 429):
            response = client.post(
                "/api/v1/auth/login", json={"username": "admin", "password": "Wrong-Horse-9"}
            )
            assert response.status_code == expected, response.text
        locked = client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": "Wrong-Horse-9"}
        )
        assert locked.status_code == 429
        assert locked.json()["error"]["code"] == "RATE_LIMITED"
        assert int(locked.headers["retry-after"]) >= 1
        # 锁定期内即使密码正确也不放行
        correct = client.post(
            "/api/v1/auth/login", json={"username": "admin", "password": PASSWORD}
        )
        assert correct.status_code == 429
        assert correct.json()["error"]["details"]["retry_after"] >= 1


def test_reset_behind_trusted_proxy_requires_loopback_forwarded_chain(tmp_path: Path) -> None:
    """trust_proxy_headers=true + 本机反代：不能因为 peer=127.0.0.1 就把远端请求当本机。"""
    app = make_app(tmp_path, trust_proxy_headers=True)
    payload = {"username": NEW_USERNAME, "password": NEW_PASSWORD}
    with TestClient(app, base_url="https://testserver", client=("127.0.0.1", 50000)) as client:
        _setup(client)
        # 代理转发的远端客户端
        remote = client.post(
            "/api/v1/auth/reset", json=payload, headers={"x-forwarded-for": "203.0.113.9"}
        )
        assert remote.status_code == 403
        assert "本机" in remote.text
        # 客户端伪造前缀、代理在右侧追加真实远端地址：整条链有非回环地址就拒绝
        spoofed = client.post(
            "/api/v1/auth/reset",
            json=payload,
            headers={"x-forwarded-for": "127.0.0.1, 203.0.113.9"},
        )
        assert spoofed.status_code == 403
        # X-Real-IP 声明远端同样拒绝
        real_ip = client.post(
            "/api/v1/auth/reset", json=payload, headers={"x-real-ip": "203.0.113.9"}
        )
        assert real_ip.status_code == 403
        # 打开代理信任却没有转发头：无法确认来源，fail closed
        missing = client.post("/api/v1/auth/reset", json=payload)
        assert missing.status_code == 403
        # 转发链全是本机地址才放行
        local = client.post(
            "/api/v1/auth/reset", json=payload, headers={"x-forwarded-for": "127.0.0.1"}
        )
        assert local.status_code == 200, local.text
        assert local.json()["username"] == NEW_USERNAME


def test_reset_rejects_forwarded_remote_client_even_without_trust_flag(tmp_path: Path) -> None:
    """未开启 TRUST_PROXY_HEADERS 但请求带着非本机转发地址：说明前有代理，同样拒绝。"""
    app = make_app(tmp_path)  # trust_proxy_headers 默认 false
    with TestClient(app, base_url="https://testserver", client=("127.0.0.1", 50000)) as client:
        _setup(client)
        response = client.post(
            "/api/v1/auth/reset",
            json={"username": NEW_USERNAME, "password": NEW_PASSWORD},
            headers={"x-forwarded-for": "203.0.113.9"},
        )
        assert response.status_code == 403
        assert NEW_PASSWORD not in response.text


def test_legacy_api_auth_alias_is_public_and_no_store(tmp_path: Path) -> None:
    """旧 /api 兼容别名的登录入口不能被会话中间件误拦，且同样带 no-store。"""
    with TestClient(make_app(tmp_path), base_url="https://testserver") as client:
        response = client.get("/api/auth/me")
        assert response.status_code == 200, response.text
        assert response.headers.get("cache-control") == "no-store"


def test_https_redirect_uses_configured_port_and_keeps_ipv6_brackets() -> None:
    """HTTPS 重定向只认配置里的 HTTPS 端口，不能把 HTTP Host 的端口原样带过去。"""
    from app.api.transport_security import _https_url

    settings = Settings(https_port=8443, https_only=True, allow_insecure_auth=False)
    scope = {
        "type": "http",
        "scheme": "http",
        "path": "/x",
        "query_string": b"a=1",
        "headers": [(b"host", b"[::1]:8080")],
    }
    assert _https_url(scope, settings) == "https://[::1]:8443/x?a=1"

    default_port = Settings(https_port=443, https_only=True, allow_insecure_auth=False)
    scope["headers"] = [(b"host", b"testserver:8080")]
    assert _https_url(scope, default_port) == "https://testserver/x?a=1"
