import sqlite3
c = sqlite3.connect(r"C:\Users\Lenovo\office-agent\data\app.db")
c.row_factory = sqlite3.Row
for r in c.execute("select id, title, created_at, updated_at from threads order by created_at desc limit 3"):
    print(dict(r))
tid = c.execute("select id from threads order by created_at desc limit 1").fetchone()["id"]
for r in c.execute("select role, substr(content,1,300) c, created_at from messages where thread_id=? order by created_at", (tid,)):
    print(dict(r))
for r in c.execute("select id, status, started_at, finished_at, tokens, cost_cny from runs where thread_id=? order by started_at", (tid,)):
    print(dict(r))
