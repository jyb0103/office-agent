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

    def shorten_expiry(self, session_id: str, expires_at: str) -> None:
        if session_id in self.rows:
            self.rows[session_id].expires_at = expires_at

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


def test_rotation_returns_active_session_and_keeps_old_token_in_grace(service: AuthService) -> None:
    service.bootstrap("admin", "Correct-Horse-9")
    session, _ = service.login("admin", "Correct-Horse-9")

    # 未到轮换周期：返回当前会话本身，不能让调用方误以为会话无效。
    same = service.rotate_session(session.id)
    assert same is not None and same.id == session.id

    # 超过轮换周期：换发新令牌，但旧令牌在宽限期内仍可使用（并发请求/多标签页不掉线）。
    service.sessions.rows[session.id].created_at = (
        datetime.now(timezone.utc) - timedelta(days=2)
    ).isoformat()
    rotated = service.rotate_session(session.id)
    assert rotated is not None and rotated.id != session.id
    assert service.sessions.rows[session.id].revoked_at is None
    assert service.authenticate(session.id) is not None
    assert service.authenticate(rotated.id) is not None

    # 宽限期结束后旧令牌自然过期。
    service.sessions.rows[session.id].expires_at = (
        datetime.now(timezone.utc) - timedelta(seconds=1)
    ).isoformat()
    assert service.authenticate(session.id) is None
    assert service.authenticate(rotated.id) is not None


def test_touch_write_failure_does_not_invalidate_a_valid_session(
    service: AuthService, monkeypatch: pytest.MonkeyPatch
) -> None:
    service.bootstrap("admin", "Correct-Horse-9")
    session, user = service.login("admin", "Correct-Horse-9")
    service.sessions.rows[session.id].last_seen_at = (
        datetime.now(timezone.utc) - timedelta(minutes=2)
    ).isoformat()

    def boom(_session_id: str, _last_seen_at: str) -> None:
        raise RuntimeError("database is locked")

    monkeypatch.setattr(service.sessions, "touch", boom)
    authenticated = service.authenticate(session.id)
    assert authenticated is not None and authenticated.id == user.id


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


def test_login_locks_account_after_repeated_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    """按账号防爆破：窗口内连续失败到阈值就锁定，锁定期内连正确密码也不放行。"""
    import app.services.auth_service as auth_module

    settings = Settings(
        auth_required=True,
        https_only=True,
        auth_password_min_length=12,
        auth_login_max_failures=3,
        auth_login_failure_window_seconds=600,
        auth_login_lock_seconds=120,
    )
    service = AuthService(FakeUsers(), FakeSessions(), settings, throttle=_FakeThrottle())
    service.bootstrap("admin", "Correct-Horse-9")

    clock = {"now": 1_000_000.0}
    monkeypatch.setattr(auth_module.time, "time", lambda: clock["now"])

    for _ in range(2):
        with pytest.raises(AppError) as failed:
            service.login("admin", "Wrong-Horse-9")
        assert failed.value.code == ErrorCode.UNAUTHORIZED

    # 第 3 次失败触发锁定：本次直接返回 RATE_LIMITED + retry_after
    with pytest.raises(AppError) as locked:
        service.login("admin", "Wrong-Horse-9")
    assert locked.value.code == ErrorCode.RATE_LIMITED
    assert locked.value.status_code == 429
    assert locked.value.details["retry_after"] == 120

    # 锁定期内即使密码正确也拒绝，且不再做密码校验（不消耗 Argon2）
    with pytest.raises(AppError) as still_locked:
        service.login("admin", "Correct-Horse-9")
    assert still_locked.value.code == ErrorCode.RATE_LIMITED

    # 锁定到期后正确密码可以登录，并清空失败计数
    clock["now"] += 121
    session, user = service.login("admin", "Correct-Horse-9")
    assert user.username == "admin" and session.id
    assert service.throttle.get("admin") is None


def test_login_success_resets_failure_streak(monkeypatch: pytest.MonkeyPatch) -> None:
    """失败一次后成功登录会清零计数，之前的失败不会拖累下一次。"""
    import app.services.auth_service as auth_module

    settings = Settings(
        auth_required=True,
        https_only=True,
        auth_password_min_length=12,
        auth_login_max_failures=3,
        auth_login_failure_window_seconds=600,
        auth_login_lock_seconds=120,
    )
    service = AuthService(FakeUsers(), FakeSessions(), settings, throttle=_FakeThrottle())
    service.bootstrap("admin", "Correct-Horse-9")

    clock = {"now": 2_000_000.0}
    monkeypatch.setattr(auth_module.time, "time", lambda: clock["now"])
    with pytest.raises(AppError):
        service.login("admin", "Wrong-Horse-9")
    service.login("admin", "Correct-Horse-9")
    for _ in range(2):
        with pytest.raises(AppError) as failed:
            service.login("admin", "Wrong-Horse-9")
        assert failed.value.code == ErrorCode.UNAUTHORIZED


class _FakeThrottle:
    """与 SqlLoginThrottleRepository 同语义的内存实现。"""

    def __init__(self) -> None:
        self.rows: dict[str, object] = {}

    def get(self, username: str):
        from app.domain.entities import LoginThrottle

        row = self.rows.get(username)
        return LoginThrottle(**vars(row)) if row is not None else None

    def record_failure(self, username: str, *, now: float, window_seconds: int, max_failures: int, lock_seconds: int):
        from app.domain.entities import LoginThrottle

        row = self.rows.get(username)
        if row is None:
            row = LoginThrottle(username=username, first_failed_ts=now)
            self.rows[username] = row
        lock_expired = row.locked_until_ts is not None and now >= row.locked_until_ts
        window_expired = now - row.first_failed_ts > max(1, window_seconds)
        if lock_expired or window_expired:
            row.failed_count = 0
            row.first_failed_ts = now
            row.locked_until_ts = None
        row.failed_count += 1
        row.last_failed_ts = now
        if row.failed_count >= max(1, max_failures):
            row.locked_until_ts = now + max(1, lock_seconds)
        return LoginThrottle(**vars(row))

    def clear(self, username: str) -> None:
        self.rows.pop(username, None)
