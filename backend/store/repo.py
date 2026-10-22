"""仓储接口 + SQLite 实现（预留 PG：SQL 保持通用，换库只改连接与迁移脚本）。

- 使用标准库 sqlite3，不引入 ORM/迁移框架（两周项目，零运维优先）。
- 每次操作短连接，避免多线程共享连接；开启 WAL 与 busy_timeout 防止锁冲突。
- 所有方法返回 dataclass，接口层再转 JSON。
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from ..config import Settings
from ..utils import new_id, now_iso
from .models import Approval, Artifact, Message, Thread, _loads


class Repo:
    """最小仓储。SQL 只用标准语法，PG 迁移见 deploy/migrations/0001_init.sql。"""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.path: Path | None = settings.sqlite_path
        if self.path is None:
            raise RuntimeError("当前仅实现 SQLite；PostgreSQL 请接入 repo 实现与迁移脚本")
        if self.path.name != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)

    # ---------- 连接与建表 ----------
    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(
            str(self.path),
            timeout=15,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=5000")
            yield conn
            conn.commit()
        finally:
            conn.close()

    def init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS threads (
                    id          TEXT PRIMARY KEY,
                    title       TEXT NOT NULL,
                    created_at  TEXT NOT NULL,
                    updated_at  TEXT NOT NULL,
                    extra       TEXT DEFAULT '{}'
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id          TEXT PRIMARY KEY,
                    thread_id   TEXT NOT NULL,
                    role        TEXT NOT NULL,
                    content     TEXT NOT NULL,
                    run_id      TEXT,
                    created_at  TEXT NOT NULL,
                    extra       TEXT DEFAULT '{}'
                );
                CREATE INDEX IF NOT EXISTS idx_messages_thread ON messages(thread_id, created_at);

                CREATE TABLE IF NOT EXISTS approvals (
                    id          TEXT PRIMARY KEY,
                    thread_id   TEXT NOT NULL,
                    run_id      TEXT,
                    tool        TEXT NOT NULL,
                    payload     TEXT DEFAULT '{}',
                    decision    TEXT,
                    comment     TEXT,
                    created_at  TEXT NOT NULL,
                    decided_at  TEXT,
                    extra       TEXT DEFAULT '{}'
                );
                CREATE INDEX IF NOT EXISTS idx_approvals_thread ON approvals(thread_id, run_id);

                CREATE TABLE IF NOT EXISTS artifacts (
                    id           TEXT PRIMARY KEY,
                    thread_id    TEXT NOT NULL,
                    run_id       TEXT,
                    type         TEXT NOT NULL,
                    filename     TEXT NOT NULL,
                    path         TEXT NOT NULL,
                    size         INTEGER DEFAULT 0,
                    sha256       TEXT DEFAULT '',
                    content_type TEXT DEFAULT '',
                    created_at   TEXT NOT NULL,
                    extra        TEXT DEFAULT '{}'
                );
                CREATE INDEX IF NOT EXISTS idx_artifacts_thread ON artifacts(thread_id, run_id);
                """
            )

    # ---------- threads ----------
    def create_thread(self, title: str = "") -> Thread:
        ts = now_iso()
        thread = Thread(
            id=new_id("th"),
            title=(title or "新会话").strip()[:100],
            created_at=ts,
            updated_at=ts,
        )
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO threads (id, title, created_at, updated_at, extra) VALUES (?,?,?,?,?)",
                (thread.id, thread.title, thread.created_at, thread.updated_at, "{}"),
            )
        return thread

    def get_thread(self, thread_id: str) -> Thread | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM threads WHERE id=?", (thread_id,)).fetchone()
        return self._row_to_thread(row) if row else None

    def list_threads(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM threads ORDER BY updated_at DESC, created_at DESC"
            ).fetchall()
            counts = {
                r["thread_id"]: r["n"]
                for r in conn.execute(
                    "SELECT thread_id, COUNT(*) AS n FROM messages WHERE role <> 'run_summary' "
                    "GROUP BY thread_id"
                ).fetchall()
            }
            art_counts = {
                r["thread_id"]: r["n"]
                for r in conn.execute(
                    "SELECT thread_id, COUNT(*) AS n FROM artifacts GROUP BY thread_id"
                ).fetchall()
            }
        out = []
        for row in rows:
            t = self._row_to_thread(row)
            out.append(t.to_dict(counts.get(t.id, 0), art_counts.get(t.id, 0)))
        return out

    def touch_thread(self, thread_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE threads SET updated_at=? WHERE id=?", (now_iso(), thread_id)
            )

    def rename_thread(self, thread_id: str, title: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE threads SET title=?, updated_at=? WHERE id=?",
                (title[:100], now_iso(), thread_id),
            )

    # ---------- messages ----------
    def add_message(
        self,
        thread_id: str,
        role: str,
        content: str,
        run_id: str | None = None,
        extra: dict | None = None,
    ) -> Message:
        msg = Message(
            id=new_id("m"),
            thread_id=thread_id,
            role=role,
            content=content,
            run_id=run_id,
            created_at=now_iso(),
            extra=extra or {},
        )
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO messages (id, thread_id, role, content, run_id, created_at, extra) "
                "VALUES (?,?,?,?,?,?,?)",
                (
                    msg.id,
                    msg.thread_id,
                    msg.role,
                    msg.content,
                    msg.run_id,
                    msg.created_at,
                    json.dumps(msg.extra, ensure_ascii=False),
                ),
            )
        self.touch_thread(thread_id)
        return msg

    def list_messages(self, thread_id: str, include_run_summary: bool = True) -> list[Message]:
        sql = "SELECT * FROM messages WHERE thread_id=?"
        if not include_run_summary:
            sql += " AND role <> 'run_summary'"
        sql += " ORDER BY created_at ASC, rowid ASC"
        with self._connect() as conn:
            rows = conn.execute(sql, (thread_id,)).fetchall()
        return [self._row_to_message(r) for r in rows]

    # ---------- approvals ----------
    def create_approval(
        self,
        thread_id: str,
        run_id: str | None,
        tool: str,
        payload: dict,
        extra: dict | None = None,
    ) -> Approval:
        approval = Approval(
            id=new_id("a"),
            thread_id=thread_id,
            run_id=run_id,
            tool=tool,
            payload=payload,
            decision=None,
            comment=None,
            created_at=now_iso(),
            decided_at=None,
            extra=extra or {},
        )
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO approvals (id, thread_id, run_id, tool, payload, decision, comment, "
                "created_at, decided_at, extra) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    approval.id,
                    approval.thread_id,
                    approval.run_id,
                    approval.tool,
                    json.dumps(approval.payload, ensure_ascii=False),
                    None,
                    None,
                    approval.created_at,
                    None,
                    json.dumps(approval.extra, ensure_ascii=False),
                ),
            )
        return approval

    def get_approval(self, approval_id: str) -> Approval | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
        return self._row_to_approval(row) if row else None

    def decide_approval(
        self, approval_id: str, decision: str, comment: str | None = None
    ) -> bool:
        """仅当 decision 为空时写入，返回是否写入成功（并发/重复提交安全）。"""
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE approvals SET decision=?, comment=?, decided_at=? "
                "WHERE id=? AND decision IS NULL",
                (decision, comment, now_iso(), approval_id),
            )
            return cur.rowcount == 1

    def mark_approval_extra(self, approval_id: str, patch: dict) -> None:
        approval = self.get_approval(approval_id)
        if not approval:
            return
        extra = {**approval.extra, **patch}
        with self._connect() as conn:
            conn.execute(
                "UPDATE approvals SET extra=? WHERE id=?",
                (json.dumps(extra, ensure_ascii=False), approval_id),
            )

    def list_approvals(self, thread_id: str, run_id: str | None = None) -> list[Approval]:
        sql = "SELECT * FROM approvals WHERE thread_id=?"
        args: list = [thread_id]
        if run_id:
            sql += " AND run_id=?"
            args.append(run_id)
        sql += " ORDER BY created_at ASC, rowid ASC"
        with self._connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [self._row_to_approval(r) for r in rows]

    # ---------- artifacts ----------
    def create_artifact(
        self,
        thread_id: str,
        run_id: str | None,
        type: str,
        filename: str,
        path: str,
        size: int,
        sha256: str,
        content_type: str = "",
        extra: dict | None = None,
    ) -> Artifact:
        artifact = Artifact(
            id=new_id("art"),
            thread_id=thread_id,
            run_id=run_id,
            type=type,
            filename=filename,
            path=path,
            size=size,
            sha256=sha256,
            content_type=content_type,
            created_at=now_iso(),
            extra=extra or {},
        )
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO artifacts (id, thread_id, run_id, type, filename, path, size, sha256, "
                "content_type, created_at, extra) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    artifact.id,
                    artifact.thread_id,
                    artifact.run_id,
                    artifact.type,
                    artifact.filename,
                    artifact.path,
                    artifact.size,
                    artifact.sha256,
                    artifact.content_type,
                    artifact.created_at,
                    json.dumps(artifact.extra, ensure_ascii=False),
                ),
            )
        return artifact

    def get_artifact(self, artifact_id: str) -> Artifact | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM artifacts WHERE id=?", (artifact_id,)).fetchone()
        return self._row_to_artifact(row) if row else None

    def list_artifacts(
        self, thread_id: str, run_id: str | None = None, type: str | None = None
    ) -> list[Artifact]:
        sql = "SELECT * FROM artifacts WHERE thread_id=?"
        args: list = [thread_id]
        if run_id:
            sql += " AND run_id=?"
            args.append(run_id)
        if type:
            sql += " AND type=?"
            args.append(type)
        sql += " ORDER BY created_at ASC, rowid ASC"
        with self._connect() as conn:
            rows = conn.execute(sql, args).fetchall()
        return [self._row_to_artifact(r) for r in rows]

    # ---------- 审计 ----------
    def list_run_summaries(self, thread_id: str) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM messages WHERE thread_id=? AND role='run_summary' "
                "ORDER BY created_at ASC, rowid ASC",
                (thread_id,),
            ).fetchall()
        runs = []
        for row in rows:
            msg = self._row_to_message(row)
            summary = dict(msg.extra)
            summary.setdefault("run_id", msg.run_id)
            summary.setdefault("finished_at", msg.created_at)
            runs.append(summary)
        return runs

    def table_counts(self) -> dict[str, int]:
        """自检/测试用：四张表行数。"""
        with self._connect() as conn:
            return {
                t: conn.execute(f"SELECT COUNT(*) AS n FROM {t}").fetchone()["n"]
                for t in ("threads", "messages", "approvals", "artifacts")
            }

    # ---------- row -> dataclass ----------
    @staticmethod
    def _row_to_thread(row: sqlite3.Row) -> Thread:
        return Thread(
            id=row["id"],
            title=row["title"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            extra=_loads(row["extra"]),
        )

    @staticmethod
    def _row_to_message(row: sqlite3.Row) -> Message:
        return Message(
            id=row["id"],
            thread_id=row["thread_id"],
            role=row["role"],
            content=row["content"],
            run_id=row["run_id"],
            created_at=row["created_at"],
            extra=_loads(row["extra"]),
        )

    @staticmethod
    def _row_to_approval(row: sqlite3.Row) -> Approval:
        return Approval(
            id=row["id"],
            thread_id=row["thread_id"],
            run_id=row["run_id"],
            tool=row["tool"],
            payload=_loads(row["payload"]),
            decision=row["decision"],
            comment=row["comment"],
            created_at=row["created_at"],
            decided_at=row["decided_at"],
            extra=_loads(row["extra"]),
        )

    @staticmethod
    def _row_to_artifact(row: sqlite3.Row) -> Artifact:
        return Artifact(
            id=row["id"],
            thread_id=row["thread_id"],
            run_id=row["run_id"],
            type=row["type"],
            filename=row["filename"],
            path=row["path"],
            size=row["size"],
            sha256=row["sha256"],
            content_type=row["content_type"],
            created_at=row["created_at"],
            extra=_loads(row["extra"]),
        )
