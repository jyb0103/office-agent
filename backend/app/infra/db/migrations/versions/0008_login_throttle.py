"""0008 登录失败锁定：login_throttle（按账号计数 + 锁定截止时间）。

按账号累计连续失败次数，窗口内达到阈值后锁定一段时间；状态落库而不是放进程内存，
多个 worker 共享同一份计数，避免「每个 worker 各错 5 次才锁」。

幂等：先查表再建，重复执行不报错。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels = None
depends_on = None


def _tables() -> set[str]:
    return set(sa.inspect(op.get_bind()).get_table_names())


def upgrade() -> None:
    if "login_throttle" not in _tables():
        op.create_table(
            "login_throttle",
            sa.Column("username", sa.String(64), primary_key=True),
            sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("first_failed_ts", sa.Float(), nullable=False, server_default="0"),
            sa.Column("last_failed_ts", sa.Float(), nullable=False, server_default="0"),
            sa.Column("locked_until_ts", sa.Float(), nullable=True),
        )


def downgrade() -> None:
    if "login_throttle" in _tables():
        op.drop_table("login_throttle")