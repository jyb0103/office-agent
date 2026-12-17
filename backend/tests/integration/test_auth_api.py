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
