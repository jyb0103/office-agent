"""把一段视频按固定间隔抽帧拼成带时间戳的接触表，方便挑剪辑点。
用法: python sheet.py <video> <out.jpg> [step_sec] [cols] [thumb_w]
"""
import sys
import av
from PIL import Image, ImageDraw

src = sys.argv[1]
out = sys.argv[2]
step = float(sys.argv[3]) if len(sys.argv) > 3 else 1.5
cols = int(sys.argv[4]) if len(sys.argv) > 4 else 6
tw = int(sys.argv[5]) if len(sys.argv) > 5 else 213

c = av.open(src)
v = c.streams.video[0]
fps = float(v.average_rate or 25)
picks = []
ti = 0.0
last_t = 0.0
for i, f in enumerate(c.decode(video=0)):
    t = f.time if f.time is not None else i / fps
    last_t = max(last_t, t)
    if t >= ti - 1e-6:
        picks.append((t, f.to_image().convert("RGB").resize((tw, round(tw * v.height / v.width)))))
        ti += step
c.close()
th = picks[0][1].height if picks else 1
rows = (len(picks) + cols - 1) // cols
sheet = Image.new("RGB", (cols * tw, rows * th), (12, 12, 12))
d = ImageDraw.Draw(sheet)
for k, (t, im) in enumerate(picks):
    x, y = (k % cols) * tw, (k // cols) * th
    sheet.paste(im, (x, y))
    d.rectangle([x, y, x + 50, y + 15], fill=(0, 0, 0))
    d.text((x + 3, y + 2), "%.2fs" % t, fill=(255, 255, 0))
sheet.save(out, quality=78)
print("last_t %.2fs picks %d -> %s" % (last_t, len(picks), out))