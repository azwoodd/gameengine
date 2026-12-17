"""Write converted props (from prop_import.py) as textured SKM1 meshes in a new asset folder.

python prop_pack.py WORK_DIR DEST_DIR

The torch: its long axis on +Y with the resin head (the thicker end) up, 0.60 m long, and its origin on the shaft at
the grip 0.18 m above the foot, like the hand tools in field-v1 (shaft on +Y, origin at the grip). The texture is the
Tripo base colour at 512 square with its mip chain, as camp_pack writes them. DEST_DIR must not exist: converted
assets are written fresh beside the originals, never over them.

The torch holder (Aaron's forged wall bracket) stays as modelled, upright: its back plate goes flat on what it is
fixed to. It is scaled to 0.40 m tall, with the origin on the back of the plate halfway up, +X out from the wall.
Its two rings hold the torch leaning a little out; holder.json says where, for the game to stand the torch in them.
"""
import hashlib
import json
from pathlib import Path
import struct
import sys

import numpy as np
from PIL import Image

PROPS = {'torch': {'length': .60, 'grip': .18, 'texture': 512}}


def unit(v):
    return v / np.maximum(1e-7, np.linalg.norm(v, axis=-1, keepdims=True))


def upright(p, n):
    """Long axis to +Y, thicker end up."""
    flat = p.reshape(-1, 3)
    centre = flat.mean(0)
    _, _, axes = np.linalg.svd(flat - centre, full_matrices=False)
    long = axes[0]
    if abs(long[1]) < .5:
        raise ValueError('expected an upright model, long axis %s' % long.round(3))
    rot = np.eye(3)
    rot[:, 1] = long if long[1] > 0 else -long          # new Y
    rot[:, 0] = unit(np.cross(rot[:, 1], [0, 0, 1.]))  # new X
    rot[:, 2] = np.cross(rot[:, 0], rot[:, 1])           # new Z
    p, n = (p - centre) @ rot, n @ rot
    y = p[..., 1]
    lo, hi = y.min(), y.max()
    radius = np.linalg.norm(p[..., [0, 2]], axis=-1)
    top = radius[y > hi - .15 * (hi - lo)].mean()
    foot = radius[y < lo + .15 * (hi - lo)].mean()
    if foot > top:  # the head is at the bottom: turn it over about Z
        p, n = p * [-1, -1, 1], n * [-1, -1, 1]
    print('  head radius %.3f, foot radius %.3f (model units)' % (max(top, foot), min(top, foot)), flush=True)
    return p, n


def write_skm(path, p, n, uv):
    face = unit(np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]))
    face[np.linalg.norm(face, axis=1) < .9] = [0, 1, 0]
    n = unit(n)
    n = np.where(np.linalg.norm(n, axis=2, keepdims=True) < .9, face[:, None, :], n)
    t = unit(np.cross(np.eye(3)[np.abs(n).argmin(2)], n))
    vertices, indices = np.unique(np.concatenate([p, n, t, np.ones_like(uv[:, :, :1]), uv], 2).reshape(-1, 12).astype('<f4'),
                                  axis=0, return_inverse=True)
    assert np.isfinite(vertices).all() and np.linalg.norm(n, axis=2).min() > .99
    buf = np.zeros((len(vertices), 18), '<f4')
    buf[:, :12] = vertices
    buf[:, 14] = 1
    with path.open('xb') as f:
        f.write(struct.pack('<4s7I32sII6f', b'SKM1', 1, len(vertices), indices.size, 1, 1, 0, 0,
                            path.stem.encode(), 0, indices.size, 1, 1, 1, 1, 0, .79))
        f.write(buf.tobytes())
        f.write(indices.astype('<u4').tobytes())


def write_rgba(src, dest, size):
    with Image.open(src) as im, dest.open('xb') as out:
        im = im.convert('RGBA').resize((size, size), Image.Resampling.LANCZOS)
        while True:
            out.write(im.tobytes())
            if im.width == 1:
                break
            im = im.resize((im.width // 2,) * 2, Image.Resampling.BOX)


def pack(work, dest):
    dest.mkdir(parents=True, exist_ok=False)
    for name, spec in PROPS.items():
        data = np.load(work / (name + '.npz'))
        p, n, uv = data['p'].astype(np.float64), data['n'].astype(np.float64), data['uv']
        p, n = upright(p, n)
        y = p[..., 1]
        scale = spec['length'] / (y.max() - y.min())
        p = p * scale
        y = p[..., 1]
        grip = y.min() + spec['grip']
        near = np.abs(y - grip) < .03
        axis = p[near][:, [0, 2]].mean(0)
        p = p - [axis[0], grip, axis[1]]
        print(name, len(p), 'triangles, bounds', p.reshape(-1, 3).min(0).round(3), p.reshape(-1, 3).max(0).round(3), flush=True)
        write_skm(dest / (name + '.skm'), p.astype(np.float32), n.astype(np.float32), uv)
        write_rgba(work / (name + '.texture'), dest / (name + '.rgba'), spec['texture'])
    if (work / 'holder.npz').exists():
        holder(work, dest)
    digest = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(dest.iterdir())}
    (dest / 'index.json').write_text(json.dumps(digest, indent=2))


def holder(work, dest, height=.40):
    data = np.load(work / 'holder.npz')
    p, n, uv = data['p'].astype(np.float64), data['n'].astype(np.float64), data['uv']
    flat = p.reshape(-1, 3)
    lo, hi = flat.min(0), flat.max(0)
    scale = height / (hi[1] - lo[1])
    p = (p - [lo[0], (lo[1] + hi[1]) / 2, 0]) * scale  # back of the plate at x 0, halfway up at y 0
    flat = p.reshape(-1, 3)
    # The rings: the parts standing out from the plate, at the top and the bottom.
    out = flat[flat[:, 0] > .45 * flat[:, 0].max()]
    rings = []
    for part in (out[out[:, 1] > 0], out[out[:, 1] < 0]):
        top, bottom = part[:, 1].max(), part[:, 1].min()
        band = part[part[:, 1] > (bottom + .5 * (top - bottom) if part is out else bottom)]
        centre = [(part[:, 0].min() + part[:, 0].max()) / 2, (top + bottom) / 2, (part[:, 2].min() + part[:, 2].max()) / 2]
        rings.append([round(float(c), 4) for c in centre])
    upper, lower = rings
    axis = unit(np.array(upper) - np.array(lower))
    foot = np.array(lower) - axis * .05  # the butt of the torch just below the lower ring
    info = {'height': height, 'upper_ring': upper, 'lower_ring': lower, 'torch_axis': axis.round(4).tolist(),
            'torch_foot': foot.round(4).tolist(), 'bounds': [flat.min(0).round(3).tolist(), flat.max(0).round(3).tolist()]}
    print('holder', len(p), 'triangles', json.dumps(info), flush=True)
    write_skm(dest / 'holder.skm', p.astype(np.float32), n.astype(np.float32), uv)
    write_rgba(work / 'holder.texture', dest / 'holder.rgba', 512)
    (dest / 'holder.json').write_text(json.dumps(info, indent=1))


if __name__ == '__main__':
    pack(*map(Path, sys.argv[1:3]))
