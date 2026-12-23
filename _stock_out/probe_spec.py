import json
import sqlite3

c = sqlite3.connect(r"C:\Users\Lenovo\office-agent\data\app.db")
rows = c.execute(
    "select seq, data from run_events where run_id='r_20261222_0f985c' and event='tool.finished' order by seq"
).fetchall()
for seq, data in rows:
    j = json.loads(data) if isinstance(data, str) else data
    if j.get("tool") != "media.create_video":
        continue
    out = j.get("output") or {}
    if not out.get("ok"):
        continue
    spec = (j.get("input") or {}).get("spec")
    if isinstance(spec, str):
        spec = json.loads(spec)
    scenes = (spec or {}).get("scenes") or []
    print("seq", seq, "scenes", len(scenes))
    t = 0.0
    for i, s in enumerate(scenes):
        dur = float(s.get("duration") or 0)
        print(f"  {i+1:>2}  {t:6.2f} -> {t+dur:6.2f}  type={s.get('type')} title={s.get('title') or s.get('quote') or ''} bullets={(s.get('bullets') or s.get('caption') or '')!r:.60}")
        t += dur
    print("audio:", (spec or {}).get("audio"))
    break