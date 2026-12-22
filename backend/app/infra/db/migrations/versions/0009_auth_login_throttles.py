"""0009 登录失败限流落库：auth_login_throttles。

R93 的登录限流只在进程内存里，服务重启即清零、多 worker 不共享；这里把
「来源 + 账号」与「来源」两级的失败计数固化到库里。key 存 SHA-256 摘要，
不存用户名/IP 明文；只留计数、窗口起点与锁定截止时间。

幂等：先查表再建，重复执行不报错。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if "auth_login_throttles" in set(sa.inspect(bind).get_table_names()):
        return
    op.create_table(
        "auth_login_throttles",
        sa.Column("key", sa.String(80), primary_key=True),
        sa.Column("failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("window_started_at", sa.String(40), nullable=False),
        sa.Column("locked_until", sa.String(40), nullable=True),
    )
    op.create_index("ix_auth_login_throttles_locked", "auth_login_throttles", ["locked_until"])


def downgrade() -> None:
    bind = op.get_bind()
    if "auth_login_throttles" in set(sa.inspect(bind).get_table_names()):
        op.drop_index("ix_auth_login_throttles_locked", table_name="auth_login_throttles")
        op.drop_table("auth_login_throttles")