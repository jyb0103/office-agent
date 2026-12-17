"""0007 一次性恢复码：users.recovery_code_hash。

忘记密码时可在登录页用首次创建时抄下的恢复码自助重置；库里只存 Argon2
PHC 哈希，明文恢复码只在创建接口返回一次，用掉后立即置空（一次性）。

幂等：先查列再添加，重复执行不报错。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels = None
depends_on = None

_COLUMN = "recovery_code_hash"


def _has_column() -> bool:
    bind = op.get_bind()
    if "users" not in set(sa.inspect(bind).get_table_names()):
        return False
    return _COLUMN in {column["name"] for column in sa.inspect(bind).get_columns("users")}


def upgrade() -> None:
    if not _has_column():
        op.add_column("users", sa.Column(_COLUMN, sa.String(255), nullable=True))


def downgrade() -> None:
    if _has_column():
        with op.batch_alter_table("users") as batch:
            batch.drop_column(_COLUMN)
