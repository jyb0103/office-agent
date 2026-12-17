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
    ) -> None:
        self.users = users
        self.sessions = sessions
        self.settings = settings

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

    def validate_password(self, password: object) -> str:
        value = str(password or "")
        minimum = max(8, int(self.settings.auth_password_min_length))
        if len(value) < minimum or len(value) > 128:
            raise AppError(ErrorCode.BAD_REQUEST, f"密码需 {minimum}–128 位")
        classes = sum(
            bool(pattern.search(value))
            for pattern in (
                re.compile(r"[a-z]"),
                re.compile(r"[A-Z]"),
                re.compile(r"[0-9]"),
                re.compile(r"[^A-Za-z0-9]"),
            )
        )
        if classes < 2 or len(set(value)) < 4:
            raise AppError(ErrorCode.BAD_REQUEST, "密码至少包含两类字符（大小写字母/数字/符号）")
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
        secret = self.validate_password(password)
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
        secret = self.validate_password(password)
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
        secret = self.validate_password(password)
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
    def login(self, username: object, password: object, old_session_id: str = "") -> tuple[AuthSession, UserAccount]:
        name = self.normalize_username(username)
        secret = self.validate_password(password)
        user = self.users.get_by_username(name)
        matched = self.verify_password(user.password_hash, secret) if user else self.verify_password(_DUMMY_HASH, secret)
        if user is None or not matched:
            raise AppError(ErrorCode.UNAUTHORIZED, "账号或密码不正确")

        # 防会话固定：旧 cookie 指向的服务端会话先撤销，再发一个全新的随机 id。
        if old_session_id:
            self.sessions.revoke(old_session_id)

        now_dt = datetime.now(timezone.utc)
        ttl = max(60, int(self.settings.session_ttl_seconds))
        session = AuthSession(
            id=secrets.token_urlsafe(32),
            user_id=user.id,
            created_at=now_dt.isoformat(),
            expires_at=(now_dt + timedelta(seconds=ttl)).isoformat(),
            last_seen_at=now_dt.isoformat(),
        )
        self.sessions.add(session)
        self.users.touch_login(user.id, now_iso())
        return session, user

    # ---------- 会话校验 ----------
    def authenticate(self, session_id: str) -> UserAccount | None:
        if not session_id:
            return None
        session = self.sessions.get_active(session_id)
        if session is None:
            return None
        now_dt = datetime.now(timezone.utc)
        absolute = _parse(session.expires_at)
        idle_limit = max(60, int(self.settings.session_idle_timeout_seconds))
        idle = _parse(session.last_seen_at) + timedelta(seconds=idle_limit)
        if now_dt >= min(absolute, idle):
            self.sessions.revoke(session.id)
            return None
        self.sessions.touch(session.id, now_dt.isoformat())
        return self.users.get(session.user_id)

    def logout(self, session_id: str) -> None:
        if session_id:
            self.sessions.revoke(session_id)


__all__ = ["AuthService"]
