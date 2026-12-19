"""账号密码认证与服务端会话。

安全边界全部落在这里，前端校验只是体验优化：

- 密码用 Argon2id + 每次随机盐（PHC 串自带 salt），库里只有哈希；
- 用户名/密码长度与形状由后端重新校验，错误统一成「账号或密码不正确」，
  不向调用方泄露账号是否存在；
- 登录成功**生成新的随机会话 id**，并撤销请求带来的旧会话（防会话固定）；
- 忘记密码可在本机直接重置账号与密码：不引入邮箱/手机验证码/恢复码，
  API 层会确认请求来自本机，重置后撤销该账号全部会话且不自动登录；
- 会话同时有绝对超时与空闲超时，过期在服务端判活；退出时服务端撤销会话；
- 登录失败按「来源 + 账号」与「来源」两级限流，短时锁定，抵御在线爆破；
  R94 起限流计数落库持久化（重启/多进程仍生效），未注入仓储时退回内存级实现；
- 活跃会话定期轮换令牌（/auth/me 检查时），旧令牌立即作废；
- 单一账号最多保留固定数量的活跃会话（默认 10），超出淘汰最久未用的；
- 密码策略拒绝常见弱口令、连续/重复字符以及包含账号名的密码；
- 会话 id 落库前做 SHA-256 摘要（由仓储层负责），数据库被拷走也不能直接冒充登录。

本模块不写日志：任何日志语句都不允许带上密码、哈希或会话 id。
"""

from __future__ import annotations

import re
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from ..core.config import Settings
from ..core.errors import AppError, ErrorCode
from ..core.utils import new_id, now_iso
from ..domain.entities import AuthSession, UserAccount
from ..domain.ports import AuthSessionRepository, UserRepository

_USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,62}[a-z0-9]$")
_HASHER = PasswordHasher(
    time_cost=3,
    memory_cost=65_536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
)
# 未知账号也做一次同成本校验，避免「用户不存在」与「密码错误」的响应时间差。
_DUMMY_HASH = _HASHER.hash("oa-dummy-password-for-timing-equalization")


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class AuthService:
    def __init__(
        self,
        users: UserRepository,
        sessions: AuthSessionRepository,
        settings: Settings,
        throttles: object | None = None,
    ) -> None:
        self.users = users
        self.sessions = sessions
        self.settings = settings
        # 可选：落库的登录限流仓储（SqlAuthThrottleRepository）。单测只传三个参数时退回内存级。
        self.throttles = throttles
        self._throttle_lock = threading.Lock()
        # 会话换发/登录时旧会话撤销与新会话写入串行，避免并发 /auth/me 各换发一张令牌。
        self._session_lock = threading.Lock()
        # key -> (失败次数, 窗口起点单调时钟, 锁定截止单调时钟)
        self._login_failures: dict[str, tuple[int, float, float]] = {}

    # ---------- 登录失败限流（内存级） ----------
    @staticmethod
    def _throttle_key(client_key: str, username: str) -> str:
        return f"{(client_key or 'local').strip().lower()}::{username}"

    def _assert_not_locked(self, key: str) -> None:
        lock_window = max(30, int(self.settings.auth_login_lock_seconds))
        now = time.monotonic()
        if self.throttles is not None:
            try:
                minutes = int(
                    self.throttles.locked_minutes(  # type: ignore[attr-defined]
                        key, datetime.now(timezone.utc).isoformat(), lock_window
                    )
                )
            except Exception:  # pragma: no cover - 限流表异常不阻断正常登录
                minutes = 0
            if minutes > 0:
                raise AppError(
                    ErrorCode.AUTH_RATE_LIMITED,
                    f"登录失败次数过多，请约 {minutes} 分钟后再试",
                )
            return
        with self._throttle_lock:
            entry = self._login_failures.get(key)
            if entry is None:
                return
            _count, window_start, locked_until = entry
            if locked_until > now:
                minutes = max(1, int((locked_until - now + 59) // 60))
                raise AppError(
                    ErrorCode.AUTH_RATE_LIMITED,
                    f"登录失败次数过多，请约 {minutes} 分钟后再试",
                )
            if locked_until or now - window_start > lock_window:
                self._login_failures.pop(key, None)

    def _record_login_failure(self, key: str, max_failures_override: int | None = None) -> None:
        max_failures = max(1, int(max_failures_override or self.settings.auth_login_max_failures))
        lock_window = max(30, int(self.settings.auth_login_lock_seconds))
        now = time.monotonic()
        if self.throttles is not None:
            try:
                self.throttles.record_failure(  # type: ignore[attr-defined]
                    key,
                    datetime.now(timezone.utc).isoformat(),
                    lock_window,
                    max_failures,
                    lock_window,
                )
            except Exception:  # pragma: no cover - 落库失败退回内存级兜底
                pass
            else:
                return
        with self._throttle_lock:
            if len(self._login_failures) > 1024:
                stale = [
                    existing_key
                    for existing_key, (_c, started, locked) in self._login_failures.items()
                    if locked <= now and now - started > lock_window
                ]
                for existing_key in stale:
                    self._login_failures.pop(existing_key, None)
            entry = self._login_failures.get(key)
            if entry is None or now - entry[1] > lock_window or (entry[2] and entry[2] <= now):
                count, window_start = 0, now
            else:
                count, window_start = entry[0], entry[1]
            count += 1
            locked_until = now + lock_window if count >= max_failures else 0.0
            self._login_failures[key] = (count, window_start, locked_until)

    def _clear_login_failure(self, key: str) -> None:
        if self.throttles is not None:
            try:
                self.throttles.clear(key)  # type: ignore[attr-defined]
            except Exception:  # pragma: no cover
                pass
        with self._throttle_lock:
            self._login_failures.pop(key, None)

    # ---------- 输入校验（后端权威） ----------
    def normalize_username(self, username: object) -> str:
        value = str(username or "").strip().lower()
        minimum = max(3, int(self.settings.auth_username_min_length))
        if len(value) < minimum or len(value) > 64 or not _USERNAME_RE.fullmatch(value):
            raise AppError(
                ErrorCode.BAD_REQUEST,
                f"账号需 {minimum}–64 位，只能包含小写字母、数字、点、下划线和短横线",
            )
        return value

    def validate_password(self, password: object, username: object = "") -> str:
        value = str(password or "")
        minimum = max(8, int(self.settings.auth_password_min_length))
        if len(value) < minimum or len(value) > 128:
            raise AppError(ErrorCode.BAD_REQUEST, f"密码需 {minimum}–128 位")
        lowered = value.lower()
        common = {
            "password1234", "password123!", "passw0rd1234", "123456789012",
            "qwertyuiop12", "abcdefghijkl", "woaini1314520", "admin1234567",
            "letmein12345", "iloveyou1234", "1q2w3e4r5t6y",
        }
        weak_parts = ("password", "123456", "qwerty", "abcdef", "000000", "111111", "letmein")
        if lowered in common or any(part in lowered for part in weak_parts):
            raise AppError(ErrorCode.BAD_REQUEST, "密码过于常见，请换一个没有连续字符或常见词的密码")
        account_name = str(username or "").strip().lower()
        if len(account_name) >= 3 and account_name in lowered:
            raise AppError(ErrorCode.BAD_REQUEST, "密码不能包含账号名")
        if re.search(r"(.)\1{3,}", value):
            raise AppError(ErrorCode.BAD_REQUEST, "密码不能包含连续 4 个相同字符")
        classes = sum(
            bool(pattern.search(value))
            for pattern in (
                re.compile(r"[a-z]"),
                re.compile(r"[A-Z]"),
                re.compile(r"[0-9]"),
                re.compile(r"[^A-Za-z0-9]"),
            )
        )
        if classes < 2 or len(set(lowered)) < 5:
            raise AppError(ErrorCode.BAD_REQUEST, "密码至少包含两类字符（大小写字母/数字/符号），且不能过于单一")
        return value

    @staticmethod
    def _login_secret(password: object) -> str:
        """登录时不套用最新密码策略：老账号的密码仍要能登录；只挡空值与超长输入。"""
        value = str(password or "")
        if not value or len(value) > 128:
            raise AppError(ErrorCode.BAD_REQUEST, "密码需 1–128 位")
        return value

    # ---------- 密码哈希 ----------
    @staticmethod
    def hash_password(password: str) -> str:
        return _HASHER.hash(password)

    @staticmethod
    def verify_password(password_hash: str, password: str) -> bool:
        try:
            return _HASHER.verify(password_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    # ---------- 首次创建管理员 ----------
    def has_users(self) -> bool:
        """给登录页判断「是否首次使用」，不泄露任何账号信息。"""
        return self.users.count() > 0

    def bootstrap(
        self, username: object, password: object, display_name: object = ""
    ) -> UserAccount:
        """创建唯一管理员；密码只以 Argon2 哈希落库，不产生任何额外凭据。"""
        if self.users.count() > 0:
            raise AppError(ErrorCode.CONFLICT, "管理员账号已存在，不能重复创建")
        name = self.normalize_username(username)
        secret = self.validate_password(password, name)
        now = now_iso()
        user = UserAccount(
            id=new_id("usr"),
            username=name,
            password_hash=self.hash_password(secret),
            display_name=str(display_name or name).strip()[:64] or name,
            created_at=now,
        )
        self.users.add(user)
        return user

    def set_password(self, username: object, password: object) -> None:
        """命令行改密（兜底通道）；同时撤销全部会话。"""
        name = self.normalize_username(username)
        secret = self.validate_password(password, name)
        user = self.users.get_by_username(name)
        if user is None:
            raise AppError(ErrorCode.NOT_FOUND, "账号不存在")
        self.users.update_password(user.id, self.hash_password(secret))
        self.sessions.revoke_all_for_user(user.id)

    def reset_account(
        self, username: object, password: object, display_name: object = ""
    ) -> UserAccount:
        """忘记密码时的自助重置：直接覆盖现有账号的账号名与密码。

        面向本机个人使用：不要求旧密码、验证码或恢复码，由 API 层保证
        「只有本机请求能进来」。先由后端重新校验新账号与新密码，再整行替换凭据，
        最后撤销该账号的全部会话；调用方必须重新登录。
        """
        existing = self.users.first()
        if existing is None:
            raise AppError(ErrorCode.CONFLICT, "还没有账号，请先创建管理员账号")
        name = self.normalize_username(username)
        secret = self.validate_password(password, name)
        display = str(display_name or name).strip()[:64] or name
        self.users.update_credentials(
            existing.id, name, self.hash_password(secret), display
        )
        self.sessions.revoke_all_for_user(existing.id)
        updated = self.users.get(existing.id)
        if updated is None:  # pragma: no cover - 仓储刚写过同一行
            raise AppError(ErrorCode.INTERNAL, "账号重置后未能读回")
        return updated

    # ---------- 登录 ----------
    def _build_session(self, user_id: str, now_dt: datetime) -> AuthSession:
        ttl = max(60, int(self.settings.session_ttl_seconds))
        return AuthSession(
            id=secrets.token_urlsafe(32),
            user_id=user_id,
            created_at=now_dt.isoformat(),
            expires_at=(now_dt + timedelta(seconds=ttl)).isoformat(),
            last_seen_at=now_dt.isoformat(),
        )

    def _is_expired(self, session: AuthSession, now_dt: datetime) -> bool:
        absolute = _parse(session.expires_at)
        idle_limit = max(60, int(self.settings.session_idle_timeout_seconds))
        idle = _parse(session.last_seen_at) + timedelta(seconds=idle_limit)
        return now_dt >= min(absolute, idle)

    def login(
        self,
        username: object,
        password: object,
        old_session_id: str = "",
        client_key: str = "",
    ) -> tuple[AuthSession, UserAccount]:
        name = self.normalize_username(username)
        secret = self._login_secret(password)
        throttle_key = self._throttle_key(client_key, name)
        source_key = self._throttle_key(client_key, "__source__")
        self._assert_not_locked(source_key)
        self._assert_not_locked(throttle_key)
        user = self.users.get_by_username(name)
        matched = self.verify_password(user.password_hash, secret) if user else self.verify_password(_DUMMY_HASH, secret)
        if user is None or not matched:
            self._record_login_failure(throttle_key)
            # 来源级限流：同一来源换着用户名试探也会累计，上限是单账号阈值的 4 倍。
            self._record_login_failure(
                source_key,
                max_failures_override=max(1, int(self.settings.auth_login_max_failures)) * 4,
            )
            raise AppError(ErrorCode.UNAUTHORIZED, "账号或密码不正确")
        self._clear_login_failure(throttle_key)

        now_dt = datetime.now(timezone.utc)
        with self._session_lock:
            # 防会话固定：旧 cookie 指向的服务端会话先撤销，再发一个全新的随机 id。
            if old_session_id:
                self.sessions.revoke(old_session_id)
            session = self._build_session(user.id, now_dt)
            self.sessions.add(session)
            # 单账号活跃会话封顶：超出后淘汰最久未使用的旧会话。
            prune = getattr(self.sessions, "prune_for_user", None)
            if callable(prune):
                keep = max(1, int(self.settings.auth_max_sessions_per_user))
                prune(user.id, keep)
            # 登录时顺手清掉过期/已撤销的历史会话行，避免表无限增长。
            self.sessions.delete_expired(now_dt.isoformat())
        self.users.touch_login(user.id, now_dt.isoformat())
        return session, user

    # ---------- 会话校验 ----------
    def authenticate(self, session_id: str) -> UserAccount | None:
        if not session_id:
            return None
        session = self.sessions.get_active(session_id)
        if session is None:
            return None
        now_dt = datetime.now(timezone.utc)
        if self._is_expired(session, now_dt):
            self.sessions.revoke(session.id)
            return None
        # 每个请求都写库太重：距上次记录超过 touch 间隔才更新 last_seen_at。
        touch_interval = max(1, int(self.settings.session_touch_interval_seconds))
        try:
            last_seen = _parse(session.last_seen_at)
        except ValueError:
            last_seen = now_dt
        if (now_dt - last_seen).total_seconds() >= touch_interval:
            self.sessions.touch(session.id, now_dt.isoformat())
        return self.users.get(session.user_id)

    def rotate_session(self, session_id: str) -> AuthSession | None:
        """活跃会话超过轮换周期后换发新令牌；未到周期/会话无效返回 None。

        调用方（/auth/me）负责把返回的新 id 写回 Cookie。旧令牌在服务端立即撤销，
        即便此前泄露，轮换后也无法继续使用。
        """
        if not session_id:
            return None
        with self._session_lock:
            session = self.sessions.get_active(session_id)
            if session is None:
                return None
            now_dt = datetime.now(timezone.utc)
            if self._is_expired(session, now_dt):
                self.sessions.revoke(session.id)
                return None
            rotate_after = max(60, int(self.settings.session_rotate_seconds))
            try:
                age = (now_dt - _parse(session.created_at)).total_seconds()
            except ValueError:
                return None
            if age < rotate_after:
                return None
            user = self.users.get(session.user_id)
            if user is None:
                return None
            self.sessions.revoke(session.id)
            replacement = self._build_session(user.id, now_dt)
            self.sessions.add(replacement)
            self.sessions.delete_expired(now_dt.isoformat())
            return replacement

    def logout(self, session_id: str) -> None:
        if session_id:
            self.sessions.revoke(session_id)

    def logout_all(self, user_id: str) -> None:
        if user_id:
            self.sessions.revoke_all_for_user(user_id)


__all__ = ["AuthService"]
