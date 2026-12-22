"""账号密码认证与服务端会话。

安全边界全部落在这里，前端校验只是体验优化：

- 密码用 Argon2id + 每次随机盐（PHC 串自带 salt），库里只有哈希；
- 用户名/密码长度与形状由后端重新校验，错误统一成「账号或密码不正确」，
  不向调用方泄露账号是否存在；
- 登录成功**生成新的随机会话 id**，并撤销请求带来的旧会话（防会话固定）；
- 忘记密码可在本机直接重置账号与密码：不引入邮箱/手机验证码/恢复码，
  API 层会确认请求来自本机，重置后撤销该账号全部会话且不自动登录；
- 会话同时有绝对超时与空闲超时，过期在服务端判活；退出时服务端撤销会话。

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
from ..domain.entities import AuthSession, LoginThrottle, UserAccount
from ..domain.ports import AuthSessionRepository, LoginThrottleRepository, UserRepository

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


class _MemoryLoginThrottle:
    """进程内兜底实现（单测 / 无库脚本用）；生产装配走 SqlLoginThrottleRepository。"""

    def __init__(self) -> None:
        self._rows: dict[str, LoginThrottle] = {}
        self._lock = threading.Lock()

    def get(self, username: str) -> LoginThrottle | None:
        with self._lock:
            row = self._rows.get(username)
            return LoginThrottle(**vars(row)) if row is not None else None

    def record_failure(
        self,
        username: str,
        *,
        now: float,
        window_seconds: int,
        max_failures: int,
        lock_seconds: int,
    ) -> LoginThrottle:
        with self._lock:
            row = self._rows.get(username)
            if row is None:
                row = LoginThrottle(username=username, first_failed_ts=now)
                self._rows[username] = row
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
        with self._lock:
            self._rows.pop(username, None)


class AuthService:
    def __init__(
        self,
        users: UserRepository,
        sessions: AuthSessionRepository,
        settings: Settings,
        throttle: LoginThrottleRepository | None = None,
    ) -> None:
        self.users = users
        self.sessions = sessions
        self.settings = settings
        # 按账号的失败次数锁定：注入落库实现则多 worker 共享；不传时退回进程内实现（测试）。
        self.throttle: LoginThrottleRepository = throttle or _MemoryLoginThrottle()
        self._session_lock = threading.Lock()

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
        self.throttle.clear(name)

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
        # 改账号/改密码后，旧账号名上的失败计数与锁定不应把新凭据一起锁在门外
        self.throttle.clear(existing.username)
        self.throttle.clear(name)
        updated = self.users.get(existing.id)
        if updated is None:  # pragma: no cover - 仓储刚写过同一行
            raise AppError(ErrorCode.INTERNAL, "账号重置后未能读回")
        return updated

    # ---------- 登录 ----------
    def _lock_retry_after(self, name: str, now: float) -> int:
        """账号锁定时返回还需等待的秒数；未锁定返回 0。"""
        state = self.throttle.get(name)
        if state is None or state.locked_until_ts is None:
            return 0
        remaining = state.locked_until_ts - now
        return max(1, int(remaining + 0.999)) if remaining > 0 else 0

    def _record_failure(self, name: str, now: float) -> int:
        """记一次失败；若本次触发锁定返回需等待的秒数（未锁定返回 0）。"""
        state = self.throttle.record_failure(
            name,
            now=now,
            window_seconds=int(getattr(self.settings, "auth_login_failure_window_seconds", 900)),
            max_failures=int(getattr(self.settings, "auth_login_max_failures", 5)),
            lock_seconds=int(getattr(self.settings, "auth_login_lock_seconds", 900)),
        )
        if state.locked_until_ts is not None and state.locked_until_ts > now:
            return max(1, int(state.locked_until_ts - now + 0.999))
        return 0

    def login(self, username: object, password: object, old_session_id: str = "") -> tuple[AuthSession, UserAccount]:
        name = self.normalize_username(username)
        secret = self._login_secret(password)
        now_ts = time.time()
        # 按账号防爆破：锁定期内直接拒绝，连密码校验都不做（不给离线/在线暴力试错的机会）。
        retry_after = self._lock_retry_after(name, now_ts)
        if retry_after:
            raise AppError(
                ErrorCode.RATE_LIMITED,
                f"登录失败次数过多，请 {retry_after} 秒后再试",
                details={"retry_after": retry_after},
            )
        user = self.users.get_by_username(name)
        matched = self.verify_password(user.password_hash, secret) if user else self.verify_password(_DUMMY_HASH, secret)
        if user is None or not matched:
            locked_for = self._record_failure(name, now_ts)
            if locked_for:
                raise AppError(
                    ErrorCode.RATE_LIMITED,
                    f"账号或密码不正确；连续失败次数过多，请 {locked_for} 秒后再试",
                    details={"retry_after": locked_for},
                )
            raise AppError(ErrorCode.UNAUTHORIZED, "账号或密码不正确")
        # 登录成功即清空该账号的失败计数，避免历史失败影响下一次登录
        self.throttle.clear(name)

        now_dt = datetime.now(timezone.utc)
        with self._session_lock:
            # 防会话固定：旧 cookie 指向的服务端会话先撤销，再发一个全新的随机 id。
            if old_session_id:
                self.sessions.revoke(old_session_id)
            # 先清掉已过期/已撤销的历史行：它们不该继续占用会话上限名额。
            self.sessions.delete_expired(now_dt.isoformat())
            session = self._build_session(user.id, now_dt)
            self.sessions.add(session)
            # 单账号活跃会话封顶：超出后淘汰最久未使用的旧会话（空闲过期的直接不算活跃）。
            prune = getattr(self.sessions, "prune_for_user", None)
            if callable(prune):
                keep = max(1, int(self.settings.auth_max_sessions_per_user))
                idle_before = (
                    now_dt
                    - timedelta(seconds=max(60, int(self.settings.session_idle_timeout_seconds)))
                ).isoformat()
                prune(user.id, keep, idle_before_iso=idle_before)
                # 被 prune 标记为空闲过期/已撤销的行一并清理，避免表无限增长。
                self.sessions.delete_expired(now_dt.isoformat())
        self.users.touch_login(user.id, now_dt.isoformat())
        return session, user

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
            # touch 只是滑动续期记录，属于尽力而为的写操作：
            # SQLite 瞬时锁/磁盘抖动绝不能把已确认有效的会话判成未登录。
            try:
                self.sessions.touch(session.id, now_dt.isoformat())
            except Exception:  # noqa: BLE001 - 续期写失败不影响本次鉴权结果
                pass
        return self.users.get(session.user_id)

    def rotate_session(self, session_id: str) -> AuthSession | None:
        """校验会话并在超过轮换周期后换发新令牌。

        返回值语义（模块唯一调用方是 `/auth/me`）：
        - 会话无效/已过期：返回 None，调用方应清 Cookie 并按未登录处理；
        - 会话有效但未到轮换周期：返回当前会话；
        - 已到轮换周期：返回新会话，并把旧令牌的过期时间缩短到一个很短的宽限期，
          而不是立即撤销。这样并发请求/多标签页在换票瞬间仍拿着旧 Cookie 也不会被误踢下线。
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
                return session
            user = self.users.get(session.user_id)
            if user is None:
                return None
            grace = max(0, int(getattr(self.settings, "session_rotate_grace_seconds", 120)))
            grace_until = (now_dt + timedelta(seconds=grace)).isoformat()
            shorten = getattr(self.sessions, "shorten_expiry", None)
            if callable(shorten):
                shorten(session.id, grace_until)
            else:
                # 兼容只实现旧接口的测试替身/自定义仓储。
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
