"""Pack Aaron's winch (split by winch_split.py, reduced in Blender) as SKM1 meshes in the cabin's wood.

python winch_pack.py PARTS_LO_DIR DEST_DIR

PARTS_LO_DIR holds frame/drum/gear/pinion/pawl.npz (v: positions about each part's pivot, model axes: x along the
drum, y front to back, z up) and parts.json (each part's pivot). DEST_DIR must not exist: the meshes are written fresh.

The winch hangs under the landing cabin's work deck, between the two outrigger arms: each side frame of the model
lines up under an arm (scale 1.396), the crank at the cabin's -x end, the top of the winch 2 cm under the arms.
Each mesh is written in the cabin's axes (x along the drum, y up, z away from the deck's edge is -z) about its own
pivot, so the game turns the drum, pinion and pawl about +x through their pivots. The gear rides on the drum.

No texture: two submeshes, side grain then end grain, take the cabin's joinery wood (the game passes its slots).
Grain runs along each member: the rails and drum along x, the side frames and crank arm upright, the flanges and
gears as boards. Side grain U runs along the grain at 0.595 per metre and V across it at 1.47, end grain 2.3 both
ways, as LogCabin.hpp lays its boards.
"""
import hashlib
import json
from pathlib import Path
import struct
import sys

import numpy as np

S = 1.396                      # model to metres: the side frames' centres 1.11 m apart, as the arms are
AXIS_X, DRUM_Z = .375, -3.477  # Ladder::axisX, Ladder::drumZ: the drum's middle and its axis behind the deck
ARM_BOTTOM, GAP = 1.930, .020  # the outrigger arms' undersides (LogCabin workDeck), and the clearance under them
MX_CENTRE = -.0725             # the model's x halfway between its two side frames
AXIS_YZ = (-.0011, .2062)      # the drum axis in the model
R = np.array([[-1., 0, 0], [0, 0, 1], [0, 1, 0]])  # model (x, y, z) to cabin (-x, z, y): crank to the cabin's -x


def unit(v):
    return v / np.maximum(1e-12, np.linalg.norm(v, axis=-1, keepdims=True))


def corner_normals(v, t, limit_deg=40.):
    """Smooth normals per corner, kept sharp across folds of more than limit_deg."""
    fn = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]])
    area_n = fn.copy()
    fn = unit(fn)
    cos = np.cos(np.radians(limit_deg))
    corners = t.ravel()
    faces = np.repeat(np.arange(len(t)), 3)
    order = np.argsort(corners, kind='stable')
    out = np.zeros((len(corners), 3))
    starts = np.flatnonzero(np.r_[True, corners[order][1:] != corners[order][:-1]])
    ends = np.r_[starts[1:], len(order)]
    for a, b in zip(starts, ends):
        idx = order[a:b]
        f = faces[idx]
        near = fn[f] @ fn[f].T > cos
        out[idx] = near.astype(float) @ area_n[f]
    out = out.reshape(-1, 3, 3)
    bad = np.linalg.norm(out, axis=2) < 1e-12
    out[bad] = np.repeat(fn[:, None, :], 3, 1)[bad]
    return unit(out), fn


def grain_of(name, c):
    """Grain direction per face (model axes) from the face centres c (absolute model coordinates)."""
    x, y, z = c.T
    rd = np.hypot(y - AXIS_YZ[0], z - AXIS_YZ[1])
    g = np.zeros_like(c)
    X, Z = np.array([1., 0, 0]), np.array([0., 0, 1])
    if name == 'frame':
        along = ((z < .075) & (x > -.44) & (x < .285)) | ((rd < .045) & (x < -.44))
        g[:] = Z
        g[along] = X
    elif name == 'drum':
        g[:] = X
        flange = (((x >= -.437) & (x <= -.368)) | ((x >= .232) & (x <= .2785))) & (rd > .088)
        gear = (x > .2785) & (x < .3535) & (rd >= .05)
        arm = (x >= .3535) & (x <= .392)
        g[flange | gear | arm] = Z
    elif name == 'pinion':
        g[:] = Z
    else:  # the pawl: along its length, in the y-z plane
        yz = c[:, 1:] - c[:, 1:].mean(0)
        d = np.linalg.svd(yz, full_matrices=False)[2][0]
        g[:] = [0, d[0], d[1]]
    return g


def uv_faces(name, p, c, fn, g, rng):
    """Per-corner UV, tangent and end-grain flag. p: corners (F,3,3) in metres about the pivot, model axes."""
    F = len(fn)
    uv = np.zeros((F, 3, 2))
    tang = np.zeros((F, 3, 3))
    end = np.abs(np.sum(fn * g, 1)) > .75
    u0, v0 = rng.uniform(0, 1, 2)
    axes = np.eye(3)
    # Two fixed directions across the grain: the model axes for axis-aligned grain, else x and the third.
    gi = np.argmax(np.abs(g), 1)
    aligned = np.abs(g).max(1) > .999
    e1 = np.where(aligned[:, None], axes[(gi + 1) % 3], axes[0])
    e2 = np.where(aligned[:, None], axes[(gi + 2) % 3], unit(np.cross(g, axes[0])))
    # End grain: square on the two fixed directions.
    # The end-grain picture is one round log end on black: fold every cut face into its clean middle, mirrored
    # back and forth so neighbouring faces still meet, and never out to the bark rim or the black corners.
    fold = lambda x: .25 + .5 * np.abs(np.mod(x, 2.) - 1.)
    uv[end, :, 0] = fold(np.einsum('fkc,fc->fk', p[end], e1[end]) * 2.3 + u0)
    uv[end, :, 1] = fold(np.einsum('fkc,fc->fk', p[end], e2[end]) * 2.3 + v0)
    tang[end] = e1[end][:, None, :]
    side = ~end
    u = np.einsum('fkc,fc->fk', p, g) * .595 + u0
    across_e2 = np.abs(np.sum(fn * e1, 1)) > np.abs(np.sum(fn * e2, 1))
    v = np.where(across_e2[:, None], np.einsum('fkc,fc->fk', p, e2), np.einsum('fkc,fc->fk', p, e1))
    if name == 'drum':
        # The barrel, axle and hub round the drum axis: V around the circumference, no seams but one.
        x, y, z = c.T
        rd = np.hypot(y - AXIS_YZ[0], z - AXIS_YZ[1])
        round_ = side & (gi == 0) & (np.abs(fn[:, 0]) < .7) & (rd < .1) & (x < .3535)
        ang = np.arctan2(p[..., 2], p[..., 1])
        span = ang.max(1) - ang.min(1)
        ang = np.where((span > np.pi)[:, None] & (ang < 0), ang + 2 * np.pi, ang)
        radius = np.hypot(p[..., 1], p[..., 2]).mean(1, keepdims=True)
        v = np.where(round_[:, None], ang * radius, v)
    uv[side, :, 0] = u[side]
    uv[side, :, 1] = v[side] * 1.47 + v0
    t = g[:, None, :] - fn[:, None, :] * np.sum(fn * g, 1)[:, None, None]
    tang[side] = np.repeat(t, 3, 1)[side]
    return uv, unit(tang), end


def write_skm(path, groups):
    """groups: [(p, n, t, uv)] per submesh, each (F,3,3)/(F,3,2); one joint, rigid."""
    rows, counts = [], []
    for p, n, t, uv in groups:
        if not len(p):
            continue
        rows.append(np.concatenate([p, n, t, np.ones_like(uv[..., :1]), uv], 2).reshape(-1, 12))
        counts.append(len(p) * 3)
    allrows = np.concatenate(rows).astype('<f4')
    vertices, indices = np.unique(allrows, axis=0, return_inverse=True)
    indices = indices.ravel()
    assert np.isfinite(vertices).all() and len(vertices) <= 262144
    buf = np.zeros((len(vertices), 18), '<f4')
    buf[:, :12] = vertices
    buf[:, 14] = 1
    head = struct.pack('<4s7I', b'SKM1', 1, len(vertices), indices.size, len(counts), 1, 0, 0)
    head += struct.pack('<32s', b'root')
    first = 0
    for k in counts:
        head += struct.pack('<II6f', first, k, 1, 1, 1, 1, 0, .87)
        first += k
    with path.open('xb') as f:
        f.write(head)
        f.write(buf.tobytes())
        f.write(indices.astype('<u4').tobytes())
    return len(vertices), indices.size // 3, counts


def pack(src, dest):
    info = json.loads((src / 'parts.json').read_text())
    parts = {k: np.load(src / f'{k}.npz') for k in ('frame', 'drum', 'gear', 'pinion', 'pawl')}
    zmax = max((parts[k]['v'] + info[k]['pivot']).max(0)[2] for k in parts)
    y_base = ARM_BOTTOM - GAP - S * zmax

    def deck(m):
        m = np.asarray(m, float)
        return [round(AXIS_X - S * (m[0] - MX_CENTRE), 5), round(y_base + S * m[2], 5),
                round(DRUM_Z + S * (m[1] - AXIS_YZ[0]), 5)]

    out = {'drum': ('drum', 'gear'), 'frame': ('frame',), 'pinion': ('pinion',), 'pawl': ('pawl',)}
    rng = np.random.default_rng(1612)
    dest.mkdir(parents=True, exist_ok=False)
    report = {'scale': S, 'y_base': round(y_base, 5), 'pieces': {}}
    for name, sources in out.items():
        groups_side, groups_end = [], []
        pivot = info[sources[0]]['pivot']
        for part in sources:
            d = parts[part]
            v = d['v'].astype(np.float64) + np.subtract(info[part]['pivot'], pivot)
            t = d['t'].astype(np.int64)
            cn, fn = corner_normals(v, t)
            p = v[t]
            c = p.mean(1) + pivot
            g = grain_of(name if part != 'gear' else 'drum', c)
            uv, tang, end = uv_faces(name if part != 'gear' else 'drum', p * S, c, fn, g, rng)
            # To the cabin's axes and metres.
            pc, nc, tc = (p * S) @ R.T, cn @ R.T, tang @ R.T
            groups_side.append((pc[~end], nc[~end], tc[~end], uv[~end]))
            groups_end.append((pc[end], nc[end], tc[end], uv[end]))
        cat = lambda gs: tuple(np.concatenate([g[i] for g in gs]) for i in range(4))
        nv, nt, counts = write_skm(dest / f'winch-{name}.skm', [cat(groups_side), cat(groups_end)])
        report['pieces'][name] = {'pivot_deck': deck(pivot), 'vertices': nv, 'triangles': nt, 'submeshes': counts}
        print(name, nv, 'vertices', nt, 'triangles, pivot', deck(pivot), flush=True)
    axle = deck([0, *AXIS_YZ])
    report['axle_y'] = axle[1]
    report['barrel_radius'] = round(S * .0813, 4)
    report['flange_radius'] = round(S * .148, 4)
    report['rail_lip'] = {'z_from_axis': round(S * (-.129 - AXIS_YZ[0]), 4), 'y': round(y_base + S * .067, 4)}
    report['hanger_faces_x'] = {'left_outer': round(AXIS_X - S * (-.4837 - MX_CENTRE), 4),
                                'right_upright_outer': round(AXIS_X - S * (.348 - MX_CENTRE), 4)}
    (dest / 'winch.json').write_text(json.dumps(report, indent=1))
    digest = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(dest.iterdir())}
    (dest / 'index.json').write_text(json.dumps(digest, indent=2))
    print(json.dumps({k: v for k, v in report.items() if k != 'pieces'}, indent=1))


if __name__ == '__main__':
    pack(*map(Path, sys.argv[1:3]))
