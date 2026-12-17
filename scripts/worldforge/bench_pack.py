"""Aaron's saw bench (bench.npz from bench_import.py) into the field mesh format, as two pieces: the fixed frame and the
sash that carries the blade up and down. python bench_pack.py WORK_DIR DEST_DIR (DEST_DIR must not exist).

Part numbers come from the parts sheet (D:/WorldForge/logs/opus-1412a/bench214/parts-sheet.png). 23 is the H-frame
sash and 10 the blade; everything else is fixed, including the upright frame (1) and the screw it carries. The bed runs
along local Z, the saw end at -Z. The model is 1.0 long, scaled to 2.6 m, so it stands 1.9 m tall with its bed at
about 0.82 m. The origin is the middle of the footprint, on the ground.
"""
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from prop_pack import write_skm, write_rgba  # noqa: E402

LENGTH_M = 2.6
SASH = (23, 10)


def pack(work, dest):
    d = np.load(work / 'bench.npz')
    count = len(d['names'])
    every = np.concatenate([d[f'part_{i}_p'].reshape(-1, 3) for i in range(count) if d[f'part_{i}_p'].size])
    lo, hi = every.min(0), every.max(0)
    scale = LENGTH_M / (hi[2] - lo[2])
    origin = np.array([(lo[0] + hi[0]) / 2, lo[1], (lo[2] + hi[2]) / 2])
    groups = {'bench': [i for i in range(count) if i not in SASH], 'bench-sash': list(SASH)}
    # Decode the 8192 square JPEG at a quarter scale (the guard stopped a full-size decode for memory).
    from PIL import Image
    small = work / 'bench-2048.png'
    if not small.exists():
        with Image.open(work / 'bench.texture') as im:
            im.draft('RGB', (2048, 2048))
            im.convert('RGB').resize((2048, 2048), Image.Resampling.LANCZOS).save(small)
    dest.mkdir(parents=True, exist_ok=False)
    report = {'length_m': LENGTH_M, 'scale': scale}
    for name, parts in groups.items():
        p = np.concatenate([d[f'part_{i}_p'] for i in parts if d[f'part_{i}_p'].size]).astype(np.float64)
        n = np.concatenate([d[f'part_{i}_n'] for i in parts if d[f'part_{i}_n'].size]).astype(np.float64)
        uv = np.concatenate([d[f'part_{i}_uv'] for i in parts if d[f'part_{i}_uv'].size])
        p = (p - origin) * scale
        flat = p.reshape(-1, 3)
        report[name] = {'triangles': len(p), 'min': flat.min(0).round(3).tolist(), 'max': flat.max(0).round(3).tolist()}
        print(name, report[name], flush=True)
        write_skm(dest / (name + '.skm'), p.astype(np.float32), n.astype(np.float32), uv)
        write_rgba(small, dest / (name + '.rgba'), 2048 if name == 'bench' else 1024)
    digest = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(dest.iterdir())}
    (dest / 'index.json').write_text(json.dumps(digest, indent=2))
    (dest.parent / (dest.name + '-report.json')).write_text(json.dumps(report, indent=2))


if __name__ == '__main__':
    pack(*map(Path, sys.argv[1:3]))
