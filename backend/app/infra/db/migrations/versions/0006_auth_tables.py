"""0006 账号密码登录：users + auth_sessions。

安全约定（写在这里是因为表结构本身就说明了边界）：

- `users.password_hash` 只存 Argon2 PHC 字符串（`argon2id$...`），随机盐在
  PHC 串里；库里没有、也不允许出现明文密码列。
- `auth_sessions.id` 是 32 字节随机串生成的会话 id，登录成功后**新建**，
  从不复用请求里带来的旧 id（防会话固定）。
- `expires_at` / `revoked_at` 让服务端能独立判活，前端的登录态只是展示。

幂等：`CREATE TABLE IF NOT EXISTS` 不保证跨数据库行为，这里先查表再建。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    existing = _tables()

    if "users" not in existing:
        op.create_table(
            "users",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("username", sa.String(64), nullable=False, unique=True),
            sa.Column("password_hash", sa.String(255), nullable=False),
            sa.Column("display_name", sa.String(64), nullable=False),
            sa.Column("created_at", sa.String(40), nullable=False),
            sa.Column("last_login_at", sa.String(40), nullable=True),
        )

    if "auth_sessions" not in existing:
        op.create_table(
            "auth_sessions",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("user_id", sa.String(64), nullable=False),
            sa.Column("created_at", sa.String(40), nullable=False),
            sa.Column("expires_at", sa.String(40), nullable=False),
            sa.Column("last_seen_at", sa.String(40), nullable=False),
            sa.Column("revoked_at", sa.String(40), nullable=True),
        )
        op.create_index("ix_auth_sessions_user", "auth_sessions", ["user_id"])
        op.create_index("ix_auth_sessions_expires", "auth_sessions", ["expires_at"])


def downgrade() -> None:
    existing = _tables()
    if "auth_sessions" in existing:
        op.drop_index("ix_auth_sessions_expires", table_name="auth_sessions")
        op.drop_index("ix_auth_sessions_user", table_name="auth_sessions")
        op.drop_table("auth_sessions")
    if "users" in existing:
        op.drop_table("users")
