"""账号密码与会话安全的核心不变量（不依赖 HTTP）。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.domain.entities import AuthSession, UserAccount
from app.services.auth_service import AuthService


class FakeUsers:
    def __init__(self) -> None:
        self.rows: dict[str, UserAccount] = {}

    def get_by_username(self, username: str) -> UserAccount | None:
        return next((u for u in self.rows.values() if u.username == username), None)

    def get(self, user_id: str) -> UserAccount | None:
        return self.rows.get(user_id)

    def add(self, user: UserAccount) -> UserAccount:
        self.rows[user.id] = user
        return user

    def count(self) -> int:
        return len(self.rows)

    def first(self) -> UserAccount | None:
        return next(iter(self.rows.values()), None)

    def touch_login(self, user_id: str, last_login_at: str) -> None:
        self.rows[user_id].last_login_at = last_login_at

    def update_password(self, user_id: str, password_hash: str) -> None:
        self.rows[user_id].password_hash = password_hash

    def update_credentials(
        self, user_id: str, username: str, password_hash: str, display_name: str
    ) -> None:
        row = self.rows[user_id]
        row.username = username
        row.password_hash = password_hash
        row.display_name = display_name
        row.recovery_code_hash = None


class FakeSessions:
    def __init__(self) -> None:
        self.rows: dict[str, AuthSession] = {}

    def add(self, session: AuthSession) -> AuthSession:
        self.rows[session.id] = session
        return session

    def get_active(self, session_id: str) -> AuthSession | None:
        row = self.rows.get(session_id)
        return row if row is not None and row.revoked_at is None else None

    def revoke(self, session_id: str) -> None:
        if session_id in self.rows:
            self.rows[session_id].revoked_at = datetime.now(timezone.utc).isoformat()

    def revoke_all_for_user(self, user_id: str) -> None:
        for row in self.rows.values():
            if row.user_id == user_id:
                self.revoke(row.id)

    def touch(self, session_id: str, last_seen_at: str) -> None:
        self.rows[session_id].last_seen_at = last_seen_at

    def delete_expired(self, now_iso: str) -> int:
        return 0


@pytest.fixture()
def service() -> AuthService:
    settings = Settings(
        auth_required=True,
        https_only=True,
        session_ttl_seconds=3600,
        session_idle_timeout_seconds=600,
        auth_password_min_length=12,
    )
    return AuthService(FakeUsers(), FakeSessions(), settings)


def test_password_is_argon2_with_random_salt_and_never_plaintext(service: AuthService) -> None:
    first = service.hash_password("Correct-Horse-9")
    second = service.hash_password("Correct-Horse-9")
    assert first != second  # 每次随机盐
    assert first.startswith("$argon2") and "Correct-Horse-9" not in first
    assert service.verify_password(first, "Correct-Horse-9")
    assert not service.verify_password(first, "wrong-password")


def test_bootstrap_only_once_and_login_checks_password_again(service: AuthService) -> None:
    service.bootstrap("admin", "Correct-Horse-9")
    with pytest.raises(AppError) as duplicate:
        service.bootstrap("other", "Correct-Horse-9")
    assert duplicate.value.code == ErrorCode.CONFLICT

    with pytest.raises(AppError) as wrong:
        service.login("admin", "Wrong-Horse-9")
    assert wrong.value.code == ErrorCode.UNAUTHORIZED

    session, user = service.login("admin", "Correct-Horse-9")
    assert user.username == "admin"
    assert session.id and len(session.id) >= 32


def test_bootstrap_stores_only_hash_and_no_extra_credential(service: AuthService) -> None:
    user = service.bootstrap("admin", "Correct-Horse-9")
    stored = service.users.get(user.id)
    assert stored is not None
    assert stored.password_hash.startswith("$argon2")
    assert "Correct-Horse-9" not in repr(stored)
    # 不再生成恢复码之类的第二套凭据。
    assert stored.recovery_code_hash is None


def test_login_rotates_session_id_and_revokes_the_old_one(service: AuthService) -> None:
    service.bootstrap("admin", "Correct-Horse-9")
    first, _ = service.login("admin", "Correct-Horse-9")
    second, _ = service.login("admin", "Correct-Horse-9", first.id)

    assert second.id != first.id
    assert service.sessions.get_active(first.id) is None
    assert service.authenticate(first.id) is None
    assert service.authenticate(second.id) is not None


def test_timeout_and_logout_are_enforced_on_server(service: AuthService) -> None:
    service.bootstrap("admin", "Correct-Horse-9")
    session, _ = service.login("admin", "Correct-Horse-9")

    service.sessions.rows[session.id].expires_at = (
        datetime.now(timezone.utc) - timedelta(seconds=1)
    ).isoformat()
    assert service.authenticate(session.id) is None
    assert service.sessions.get_active(session.id) is None

    fresh, _ = service.login("admin", "Correct-Horse-9")
    assert service.authenticate(fresh.id) is not None
    service.logout(fresh.id)
    assert service.authenticate(fresh.id) is None


def test_backend_rejects_weak_password_even_if_frontend_allowed_it(service: AuthService) -> None:
    with pytest.raises(AppError) as weak:
        service.bootstrap("admin", "aaaaaaaaaaaa")
    assert weak.value.code == ErrorCode.BAD_REQUEST
    assert service.users.count() == 0


# ---------- 忘记密码：本机直接重置账号与密码 ----------
NEW_PASSWORD = "Brand-New-Pass-2026"
NEW_USERNAME = "owner"


def test_reset_account_replaces_both_username_and_password(service: AuthService) -> None:
    service.bootstrap("admin", "Correct-Horse-9")
    user = service.reset_account(NEW_USERNAME, NEW_PASSWORD)
    assert user.username == NEW_USERNAME
    assert user.password_hash.startswith("$argon2")
    assert NEW_PASSWORD not in repr(user)

    with pytest.raises(AppError) as old_name:
        service.login("admin", NEW_PASSWORD)
    assert old_name.value.code == ErrorCode.UNAUTHORIZED
    with pytest.raises(AppError) as old_password:
        service.login(NEW_USERNAME, "Correct-Horse-9")
    assert old_password.value.code == ErrorCode.UNAUTHORIZED

    session, logged = service.login(NEW_USERNAME, NEW_PASSWORD)
    assert logged.username == NEW_USERNAME
    assert service.authenticate(session.id) is not None
    assert service.users.count() == 1  # 覆盖而非新增


def test_reset_revokes_all_existing_sessions(service: AuthService) -> None:
    service.bootstrap("admin", "Correct-Horse-9")
    first, _ = service.login("admin", "Correct-Horse-9")
    second, _ = service.login("admin", "Correct-Horse-9")
    service.reset_account(NEW_USERNAME, NEW_PASSWORD)
    assert service.authenticate(first.id) is None
    assert service.authenticate(second.id) is None


def test_reset_revalidates_username_and_password_on_backend(service: AuthService) -> None:
    service.bootstrap("admin", "Correct-Horse-9")
    for name, secret in (
        ("ab", NEW_PASSWORD),
        ("BAD NAME", NEW_PASSWORD),
        ("owner", "aaaaaaaaaaaa"),
        ("owner", "short"),
    ):
        with pytest.raises(AppError) as invalid:
            service.reset_account(name, secret)
        assert invalid.value.code == ErrorCode.BAD_REQUEST
        assert secret not in invalid.value.message
    # 校验失败不改动原账号。
    service.login("admin", "Correct-Horse-9")


def test_reset_requires_an_existing_account(service: AuthService) -> None:
    with pytest.raises(AppError) as missing:
        service.reset_account(NEW_USERNAME, NEW_PASSWORD)
    assert missing.value.code == ErrorCode.CONFLICT
    assert service.users.count() == 0


def test_reset_can_keep_username_and_change_display_name(service: AuthService) -> None:
    service.bootstrap("admin", "Correct-Horse-9")
    user = service.reset_account("admin", NEW_PASSWORD, "小张")
    assert user.username == "admin"
    assert user.display_name == "小张"
    service.login("admin", NEW_PASSWORD)


def test_cli_set_password_keeps_username_but_revokes_sessions(service: AuthService) -> None:
    service.bootstrap("admin", "Correct-Horse-9")
    session, _ = service.login("admin", "Correct-Horse-9")
    service.set_password("admin", NEW_PASSWORD)
    assert service.authenticate(session.id) is None
    assert service.users.get_by_username("admin") is not None
    service.login("admin", NEW_PASSWORD)


# ---------- R93：登录限流、touch 节流、会话轮换 ----------


def test_login_failures_are_rate_limited_per_client_and_username(service: AuthService) -> None:
    service.bootstrap("admin", "Correct-Horse-9")
    for _ in range(service.settings.auth_login_max_failures):
        with pytest.raises(AppError) as wrong:
            service.login("admin", "Wrong-Horse-9", client_key="10.0.0.9")
        assert wrong.value.code == ErrorCode.UNAUTHORIZED

    with pytest.raises(AppError) as locked:
        service.login("admin", "Correct-Horse-9", client_key="10.0.0.9")
    assert locked.value.code == ErrorCode.AUTH_RATE_LIMITED

    # 其他来源不受同一 (client, username) 桶影响；一次成功登录会清零该桶。
    fresh, _ = service.login("admin", "Correct-Horse-9", client_key="10.0.0.10")
    assert service.authenticate(fresh.id) is not None
    for _ in range(service.settings.auth_login_max_failures - 1):
        with pytest.raises(AppError):
            service.login("admin", "Wrong-Horse-9", client_key="10.0.0.11")
    service.login("admin", "Correct-Horse-9", client_key="10.0.0.11")
    assert service.login("admin", "Correct-Horse-9", client_key="10.0.0.11")[0].id


def test_authenticate_throttles_last_seen_writes(service: AuthService) -> None:
    service.bootstrap("admin", "Correct-Horse-9")
    session, _ = service.login("admin", "Correct-Horse-9")
    now = datetime.now(timezone.utc)
    service.sessions.rows[session.id].last_seen_at = (
        now - timedelta(seconds=5)
    ).isoformat()
    before = service.sessions.rows[session.id].last_seen_at
    assert service.authenticate(session.id) is not None
    assert service.sessions.rows[session.id].last_seen_at == before

    service.sessions.rows[session.id].last_seen_at = (
        now - timedelta(seconds=120)
    ).isoformat()
    assert service.authenticate(session.id) is not None
    assert service.sessions.rows[session.id].last_seen_at != before


def test_rotate_session_issues_new_token_and_revokes_old_after_period(
    service: AuthService,
) -> None:
    service.bootstrap("admin", "Correct-Horse-9")
    session, _ = service.login("admin", "Correct-Horse-9")
    assert service.rotate_session(session.id) is None

    service.sessions.rows[session.id].created_at = (
        datetime.now(timezone.utc) - timedelta(days=2)
    ).isoformat()
    replacement = service.rotate_session(session.id)
    assert replacement is not None
    assert replacement.id != session.id
    assert service.authenticate(session.id) is None
    assert service.authenticate(replacement.id) is not None
    assert service.rotate_session("") is None
