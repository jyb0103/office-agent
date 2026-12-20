"""按指定时间点抽帧拼表: python dump_at.py <video> <out.jpg> t1,t2,... [tw] [cols]"""
import sys
import av
from PIL import Image, ImageDraw

src, out = sys.argv[1], sys.argv[2]
times = sorted(float(x) for x in sys.argv[3].split(","))
tw = int(sys.argv[4]) if len(sys.argv) > 4 else 426
cols = int(sys.argv[5]) if len(sys.argv) > 5 else 3

picks = []
c = av.open(src)
v = c.streams.video[0]
fps = float(v.average_rate or 25)
k = 0
ti = 0
cur = None
for i, f in enumerate(c.decode(video=0)):
    t = f.time if f.time is not None else i / fps
    if ti < len(times) and t >= times[ti] - 1e-6:
        if cur is not None:
            picks.append((times[ti] if ti > 0 else 0, cur))
        cur = f.to_image().convert("RGB")
        ti += 1
if cur is not None and ti >= len(times):
    picks.append((times[-1], cur))
c.close()
# 以上按“到达时刻帧”取；若帧率低可能错位，回退为最近帧策略
if len(picks) < len(times):
    picks = []
    c = av.open(src)
    v = c.streams.video[0]
    frames = []
    for i, f in enumerate(c.decode(video=0)):
        t = f.time if f.time is not None else i / fps
        frames.append((t, f))
    c.close()
    for tt in times:
        tbest, fbest = min(frames, key=lambda p: abs(p[0] - tt))
        picks.append((tbest, fbest.to_image().convert("RGB")))
    picks.sort(key=lambda p: p[0])

picks = [(t, im.resize((tw, round(tw * im.height / im.width)))) for t, im in picks]
th = picks[0][1].height
rows = (len(picks) + cols - 1) // cols
sheet = Image.new("RGB", (cols * tw, rows * th), (12, 12, 12))
d = ImageDraw.Draw(sheet)
for k2, (t, im) in enumerate(picks):
    x, y = (k2 % cols) * tw, (k2 // cols) * th
    sheet.paste(im, (x, y))
    d.rectangle([x, y, x + 54, y + 15], fill=(0, 0, 0))
    d.text((x + 3, y + 2), "%.2fs" % t, fill=(255, 255, 0))
sheet.save(out, quality=82)
print("picks", len(picks), "->", out)