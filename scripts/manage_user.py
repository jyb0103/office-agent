#!/usr/bin/env python3
"""管理本机账号（密码只从终端交互读取，不进命令行历史、文件与日志）。

用法：
    python scripts/manage_user.py bootstrap admin          # 首次创建管理员
    python scripts/manage_user.py reset-account admin      # 忘记密码：直接换成新账号与新密码
    python scripts/manage_user.py set-password admin       # 只改密码（账号名不变）
    python scripts/manage_user.py list                     # 只看账号名，不显示哈希

登录页提供首次创建与「忘记密码 → 直接重置账号」入口；这个脚本给不方便点界面
或想自动化的场景用。任何改密/重置都会撤销该账号的全部会话，不产生恢复码之类的
额外凭据。
"""

from __future__ import annotations

import argparse
import getpass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys

sys.path.insert(0, str(ROOT))

from backend.app.core.config import Settings  # noqa: E402
from backend.app.infra.db.repositories import (  # noqa: E402
    SqlAuthSessionRepository,
    SqlUserRepository,
)
from backend.app.infra.db.session import Database, run_migrations  # noqa: E402
from backend.app.services.auth_service import AuthService  # noqa: E402


def build_service() -> tuple[AuthService, SqlUserRepository]:
    settings = Settings()
    settings.ensure_dirs()
    run_migrations(settings)
    database = Database(settings)
    users = SqlUserRepository(database.session_factory)
    auth = AuthService(users, SqlAuthSessionRepository(database.session_factory), settings)
    return auth, users


def read_password() -> str:
    first = getpass.getpass("新密码（至少 12 位，至少两类字符）：")
    second = getpass.getpass("再输入一次：")
    if first != second:
        raise SystemExit("两次输入不一致，未做任何修改")
    return first


def main() -> int:
    parser = argparse.ArgumentParser(description="管理 Office Agent 本机账号")
    parser.add_argument(
        "action", choices=["bootstrap", "reset-account", "set-password", "list"]
    )
    parser.add_argument("username", nargs="?")
    args = parser.parse_args()
    auth, users = build_service()

    if args.action == "list":
        from sqlalchemy import select

        from backend.app.infra.db.models import UserModel

        with users._sf() as session:  # noqa: SLF001 - 脚本内只读列账号名
            for row in session.scalars(select(UserModel.username)):
                print(row)
        return 0

    if not args.username:
        parser.error("需要提供用户名")

    try:
        password = read_password()
        if args.action == "bootstrap":
            user = auth.bootstrap(args.username, password)
            print(f"已创建管理员：{user.username}（密码已用 Argon2id 加盐哈希保存）")
            print("忘记密码时可在登录页直接重置账号与密码。")
        elif args.action == "reset-account":
            user = auth.reset_account(args.username, password)
            print(f"账号与密码已重置：{user.username}（全部会话已撤销，请重新登录）")
        else:
            auth.set_password(args.username, password)
            print(f"已更新密码：{args.username}（全部会话已撤销）")
    except Exception as exc:  # noqa: BLE001 - CLI 只需给出可读原因
        raise SystemExit(f"操作失败：{exc}") from exc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
