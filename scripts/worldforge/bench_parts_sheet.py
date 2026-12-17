"""Draw the saw bench's parts (bench.npz from bench_import.py) in flat colours with their numbers, front and side, so
the moving ones can be named. python bench_parts_sheet.py WORK_DIR OUT.png"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

work, out = Path(sys.argv[1]), sys.argv[2]
d = np.load(work / 'bench.npz')
names = list(d['names'])
W = 900
sheet = Image.new('RGB', (2 * W, W), (40, 40, 44))
pen = ImageDraw.Draw(sheet)
everything = np.concatenate([d[f'part_{i}_p'].reshape(-1, 3) for i in range(len(names)) if d[f'part_{i}_p'].size])
lo, hi = everything.min(0), everything.max(0)
span = (hi - lo).max() * 1.08
centre = (hi + lo) / 2
rng = np.random.default_rng(7)
colours = [tuple(int(c) for c in rng.integers(60, 255, 3)) for _ in names]
for view, (ax, sx, depth) in enumerate((((2, 1), -1, 0), ((0, 1), 1, 2))):  # side: along the bed; end-on
    tris, keys, zs = [], [], []
    for i in range(len(names)):
        p = d[f'part_{i}_p']
        if not p.size:
            continue
        tris.append(p); keys.append(np.full(len(p), i)); zs.append(p[..., depth].mean(1) * (1 if view else -1))
    tris, keys, zs = np.concatenate(tris), np.concatenate(keys), np.concatenate(zs)
    order = np.argsort(zs)
    off = view * W
    for t in order:
        q = tris[t]
        xy = [(off + (sx * (v[ax[0]] - centre[ax[0]]) / span + .5) * W, (.5 - (v[1] - centre[1]) / span) * W) for v in q]
        pen.polygon(xy, fill=colours[keys[t]])
    for i in range(len(names)):
        c = d['centres'][i]
        x, y = off + (sx * (c[ax[0]] - centre[ax[0]]) / span + .5) * W, (.5 - (c[1] - centre[1]) / span) * W
        pen.text((x - 6, y - 6), str(i), fill=(255, 255, 255))
        pen.text((x - 5, y - 5), str(i), fill=(0, 0, 0))
sheet.save(out)
print('sheet', out, len(names), 'parts')
