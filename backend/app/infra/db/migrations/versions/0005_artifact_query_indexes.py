"""0005 artifacts 补两条查询索引。

## 为什么现在补

右栏「产物仓库」与产物页的主查询是：

    WHERE thread_id = ? AND deleted_at IS NULL ORDER BY created_at DESC

回收站是：

    WHERE deleted_at IS NOT NULL ORDER BY deleted_at DESC

此前 `artifacts` 只有 `(thread_id, run_id)` 这一条复合索引——它服务的是
「按 run 取产物」，对上面两条查询帮不上忙：前者要按 thread 过滤再排序，
后者根本没有 thread 条件。SQLite 数据量小时看不出差别，但这是两条每次
开面板都会跑的查询，先把索引补上比等它变慢再补便宜。

## 为什么分成两条而不是一条三列

`(thread_id, created_at)` 已经能覆盖「本会话按时间倒序」；
回收站不带 thread 条件，塞进同一条会退化成全表扫。`deleted_at` 单列另建。

## 幂等

`CREATE INDEX` 在 SQLite 里没有 `IF NOT EXISTS` 之外的保护，这里先查
`get_indexes` 再建：迁移在开发机上被重复执行、或库里已手工建过同名索引时，
不会因为一句 `index already exists` 整个启动失败。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels = None
depends_on = None


def _indexes(table: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    if table not in inspector.get_table_names():
        return set()
    return {item["name"] for item in inspector.get_indexes(table)}


def upgrade() -> None:
    existing = _indexes("artifacts")
    if "artifacts" not in sa.inspect(op.get_bind()).get_table_names():
        return
    if "ix_artifacts_thread_created" not in existing:
        op.create_index("ix_artifacts_thread_created", "artifacts", ["thread_id", "created_at"])
    if "ix_artifacts_deleted_at" not in existing:
        op.create_index("ix_artifacts_deleted_at", "artifacts", ["deleted_at"])


def downgrade() -> None:
    existing = _indexes("artifacts")
    if "ix_artifacts_deleted_at" in existing:
        op.drop_index("ix_artifacts_deleted_at", table_name="artifacts")
    if "ix_artifacts_thread_created" in existing:
        op.drop_index("ix_artifacts_thread_created", table_name="artifacts")
