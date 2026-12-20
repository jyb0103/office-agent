"""给演示录像脚本新建一个本机临时登录会话（不改账号密码），把会话 id 写到 _stock_out/.demo_session。"""
import datetime as dt
import secrets
import sys

sys.path.insert(0, r"C:\Users\Lenovo\office-agent")

from backend.app.core.config import get_settings
from backend.app.domain.entities import AuthSession
from backend.app.infra.db.session import Database
from backend.app.main import build_container

settings = get_settings()
db = Database(settings)
c = build_container(settings, db)
user = c.auth.users.get_by_username("sunzipeng666")
if user is None:
    raise SystemExit("no user sunzipeng666")

now = dt.datetime.now(dt.timezone.utc)
sid = secrets.token_urlsafe(32)
ttl = max(60, int(settings.session_ttl_seconds))
c.auth.sessions.add(
    AuthSession(
        id=sid,
        user_id=user.id,
        created_at=now.isoformat(),
        expires_at=(now + dt.timedelta(seconds=ttl)).isoformat(),
        last_seen_at=now.isoformat(),
    )
)
open(r"C:\Users\Lenovo\office-agent\_stock_out\.demo_session", "w").write(sid)
print("session ok, user:", user.username, "cookie:", settings.auth_cookie_name, "ttl:", ttl)
db.dispose()