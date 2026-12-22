"""R94 账号与会话安全加固：持久化限流、全部下线、会话封顶、密码策略、响应头。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

STRONG_PASSWORD = "Office-Agent-9"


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


def _setup(client: TestClient, username: str = "admin", password: str = STRONG_PASSWORD):
    return client.post(
        "/api/v1/auth/setup",
        json={"username": username, "password": password, "display_name": "管理员"},
    )


def test_login_throttle_survives_process_restart(tmp_path: Path) -> None:
    app1 = make_app(tmp_path)
    with TestClient(app1, base_url="https://testserver") as client:
        assert _setup(client).status_code == 200
        client.post("/api/v1/account/logout")
        for _ in range(4):
            bad = client.post(
                "/api/v1/auth/login",
                json={"username": "admin", "password": "Wrong-Password-9"},
            )
            assert bad.status_code in (400, 401)
        locked = client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "Wrong-Password-9"},
        )
        assert locked.status_code == 429

    # 重启（新进程/新容器）后仍处于锁定期：限流不因进程退出而清零。
    app2 = make_app(tmp_path, auth_login_max_failures=99)
    with TestClient(app2, base_url="https://testserver") as restarted:
        still_locked = restarted.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "Wrong-Password-9"},
        )
        assert still_locked.status_code == 429


def test_password_policy_rejects_common_and_username_embedded(tmp_path: Path) -> None:
    app = make_app(tmp_path)
    with TestClient(app, base_url="https://testserver") as client:
        weak = _setup(client, username="admin", password="Password1234!")
        assert weak.status_code == 400
        named = _setup(client, username="alice", password="Alice-Pass-2026")
        assert named.status_code == 400
        ok = _setup(client, username="alice", password="Saffron-River-27")
        assert ok.status_code == 200


def test_logout_all_revokes_every_device(tmp_path: Path) -> None:
    app = make_app(tmp_path)
    with TestClient(app, base_url="https://testserver") as first:
        assert _setup(first).status_code == 200
        with TestClient(app, base_url="https://testserver") as second:
            login = second.post(
                "/api/v1/auth/login",
                json={"username": "admin", "password": STRONG_PASSWORD},
            )
            assert login.status_code == 200
            assert first.get("/api/v1/threads").status_code == 200
            assert second.get("/api/v1/threads").status_code == 200

            kicked = second.post("/api/v1/account/logout-all")
            assert kicked.status_code == 200
            assert kicked.json()["signed_in"] is False
            assert first.get("/api/v1/threads").status_code == 401
            assert second.get("/api/v1/threads").status_code == 401


def test_active_sessions_are_capped_per_user(tmp_path: Path) -> None:
    app = make_app(tmp_path, auth_max_sessions_per_user=2)
    with TestClient(app, base_url="https://testserver") as oldest:
        assert _setup(oldest).status_code == 200
        with TestClient(app, base_url="https://testserver") as middle:
            assert middle.post(
                "/api/v1/auth/login",
                json={"username": "admin", "password": STRONG_PASSWORD},
            ).status_code == 200
            with TestClient(app, base_url="https://testserver") as newest:
                assert newest.post(
                    "/api/v1/auth/login",
                    json={"username": "admin", "password": STRONG_PASSWORD},
                ).status_code == 200
                assert oldest.get("/api/v1/threads").status_code == 401
                assert middle.get("/api/v1/threads").status_code == 200
                assert newest.get("/api/v1/threads").status_code == 200


def test_security_headers_hardened(tmp_path: Path) -> None:
    app = make_app(tmp_path)
    with TestClient(app, base_url="https://testserver") as client:
        response = client.get("/api/v1/auth/me")
        assert response.headers.get("cross-origin-resource-policy") == "same-origin"
        assert response.headers.get("x-permitted-cross-domain-policies") == "none"
        assert response.headers.get("cache-control") == "no-store"