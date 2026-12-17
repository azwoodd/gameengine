"""Aaron's hoist winch (hoist.fbx, 16 December 2026): one fused Tripo surface cut into the pieces that move.

python winch_split.py VERTS.npy TRIS.npy OUT_DIR

VERTS are the model's vertices in Blender world space (x along the drum, z up, metres of the model, 1.0 long) and
TRIS its triangles, as written from the open Blender scene. OUT_DIR must not exist. Written there:
  frame.npz   fixed: side frames, base rails, pinion bracket, pawl post
  drum.npz    turns on the drum axis: drum, both flanges, axle and collars, crank and handle
  gear.npz    the 18-tooth gear on the crank-end flange, rebuilt square to the axis (turns with the drum)
  pinion.npz  the pinion below it, rebuilt with 7 teeth of the gear's size so the two really mesh
  pawl.npz    the ratchet pawl, which rocks on its pin
  winch.json  pivots, tooth counts and the classification counts

Why the gears are rebuilt: in the model the gear sits 8 mm off the drum axis and 2 deg off square, its teeth run
through the frame upright, and the 10-tooth pinion is too close to it to mesh with it. Spun, the cut teeth would
show. Both are rebuilt from the model's own measurements: gear tip 0.1164, root 0.0903, 18 teeth; pinion the same
tooth size, tip 0.0524. The left flange is 4.3 deg off square; it is turned square, fading out at the drum so the
seam does not open.
"""
import json
from pathlib import Path
import sys

import numpy as np

AXIS = np.array([-0.0011, 0.2062])          # drum axis (y, z), fitted to the drum at 0.1 mm
OLD_GEAR = np.array([0.0070, 0.2082])       # where the model's gear is centred
OLD_PINION = np.array([-0.1129, 0.1303])    # and its pinion
GEAR = dict(teeth=18, tip=0.1164, root=0.0903, x0=0.293, x1=0.328, hole=0.050)
MODULE = GEAR['tip'] / (GEAR['teeth'] / 2 + 1)
PINION = dict(teeth=7, tip=MODULE * (7 / 2 + 1), root=MODULE * (7 / 2 - 1.25), x0=0.281, x1=0.313, hole=0.0)
PITCH_G, PITCH_P = MODULE * 9, MODULE * 3.5
_dir = OLD_PINION - AXIS
PINION_AT = AXIS + _dir / np.linalg.norm(_dir) * (PITCH_G + PITCH_P + 0.0015)   # with a little backlash
PAWL_PIN = np.array([0.126, 0.332])


def classify(w, t):
    p = w[t]
    c = p.mean(1)
    n = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    n /= np.maximum(1e-15, np.linalg.norm(n, axis=1, keepdims=True))
    x, y, z = c.T
    nx, ny, nz = n.T
    rd = np.hypot(y - AXIS[0], z - AXIS[1])
    rg = np.hypot(y - OLD_GEAR[0], z - OLD_GEAR[1])
    rp = np.hypot(y - OLD_PINION[0], z - OLD_PINION[1])
    label = np.full(len(t), 'frame', dtype=object)
    # Inside the old gear and pinion, keep only the frame's own flat faces (measured from the model) and the
    # flange face; everything else there is old tooth and goes. The holes are capped afterwards.
    on = lambda value, at, tol=0.0016: np.abs(value - at) < tol
    frame_face = ((ny < -0.9) & on(y, 0.093) & (x > 0.285)) | ((nx < -0.9) & on(x, 0.2885) & (y > 0.0945)) | \
                 ((nz > 0.9) & (y > 0.0945)) | ((nx < -0.9) & (x > 0.3205) & (x < 0.3295) & (z < 0.125)) | \
                 ((nz > 0.9) & (z > 0.114) & (z < 0.125) & (x > 0.32)) | ((nx > 0.9) & (x > 0.345)) | \
                 (z < 0.0795) & (((nz > 0.9) & (y < -0.084)) | ((nx < -0.9) & on(x, 0.3055, 0.002) & (y < -0.084)) |
                                 ((ny > 0.9) & on(y, -0.087, 0.002)) | ((ny < -0.9) & (y < -0.15)))
    flange_face = (nx > 0.9) & (x > 0.272) & (x < 0.2785)
    crank = ((x > 0.3525) & (np.abs(y - AXIS[0]) < 0.04) & (z > 0.085)) | \
            ((x > 0.37) & (rd > 0.04) & (rd < 0.14) & (np.abs(y - AXIS[0]) < 0.05))
    pawl = (x >= 0.289) & (x <= 0.339) & (z >= 0.272) & (y >= -0.03) & (y <= 0.165) & \
           ((y >= 0.075) | (rg >= 0.1195))
    old_gear = (rg < 0.1195) & (x >= 0.2745) & (x <= 0.345) & ~frame_face & ~flange_face & (rd >= GEAR['hole'])
    old_pinion = (rp < 0.057) & (x >= 0.262) & (x <= 0.32) & ~frame_face & ~flange_face
    # The drum's own radius along its length; the flanges only where they are, and never the rail under them.
    flanges = ((x >= -0.437) & (x <= -0.368)) | ((x >= 0.232) & (x <= 0.2785))
    drum = ((x >= -0.437) & (x <= 0.2785) & (rd <= 0.09)) | (flanges & (rd <= 0.1535) & (z > 0.0625)) | \
           ((rd < 0.019) & (x >= -0.50) & (x <= 0.36)) | \
           ((rd < 0.03) & (x >= -0.437) & (x <= 0.36)) | \
           ((rd < GEAR['hole']) & (x >= 0.27) & (x <= 0.3205)) | ((rd < 0.045) & (x >= 0.3205) & (x <= 0.3525))
    # Between the flange and the crank the hub, spacer, collar and axle are rebuilt with the gear.
    hub = (rd < 0.05) & (x > 0.2785) & (x < 0.3525)
    # At the other end a shelf off the side panel runs into the flange (Aaron: a pointless bump, messy where the
    # drum spins in it), and the axle, thread, nut and bearing boss are rough: both go, and a clean axle with a
    # washer and an end cap is added to the drum (left_axle).
    shelf = ((x > -0.4505) & (x < -0.4255) & (z > 0.095) & (z < 0.156) & (y > -0.128) & (y < 0.112) &
             ~((nx < -0.9) & (x > -0.431))) | \
            ((x > -0.49) & (x < -0.445) & (z > 0.1085) & (z < 0.152) & (y > 0.027))  # its tab past the panel edge
    left_axle = (rd < 0.032) & (x < -0.4255)
    label[drum] = 'drum'
    label[old_pinion] = 'gone'
    label[old_gear | hub | shelf | left_axle] = 'gone'
    label[pawl & ~(frame_face & (y > 0.09) & (z < 0.272))] = 'pawl'
    label[crank] = 'drum'
    return label


def straighten_left_flange(v):
    """Turn the left flange square to the axis: fit its drum-side face, which is free of the frame."""
    y, z = v[:, 1] - AXIS[0], v[:, 2] - AXIS[1]
    r, a = np.hypot(y, z), np.arctan2(z, y)
    face = (v[:, 0] > -0.40) & (v[:, 0] < -0.37) & (r > 0.10) & (r < 0.14)
    bins = np.floor((a[face] + np.pi) / (np.pi / 36)).astype(int)
    pts = []
    for b in np.unique(bins):  # the drum-side face is the largest x in each 5 deg bin
        k = np.where(face)[0][bins == b]
        top = k[np.argsort(v[k, 0])[-max(3, len(k) // 50):]]
        pts.append([v[top, 0].mean(), y[top].mean(), z[top].mean()])
    p = np.array(pts)
    A = np.c_[np.ones(len(p)), p[:, 1], p[:, 2]]
    coef, *_ = np.linalg.lstsq(A, p[:, 0], rcond=None)
    fade = np.clip((r - 0.085) / 0.015, 0, 1) * ((v[:, 0] > -0.445) & (v[:, 0] < -0.36))
    out = v.copy()
    out[:, 0] -= (coef[1] * y + coef[2] * z) * fade
    tilt = np.degrees(np.arctan(np.hypot(coef[1], coef[2])))
    return out, {'tilt_deg': round(float(tilt), 2), 'dx_dy': round(float(coef[1]), 4), 'dx_dz': round(float(coef[2]), 4)}


def toothed(teeth, tip, root, x0, x1, hole, centre, phase, tip_frac, root_gap_frac):
    """A spur gear about an axis along x through `centre` (y, z): straight-sided trapezoid teeth, flat faces."""
    period = 2 * np.pi / teeth
    flank = (1 - tip_frac - root_gap_frac) / 2
    outline = []  # (angle, radius), increasing angle
    for k in range(teeth):
        a = phase + k * period - period / 2
        steps = [(0, root), (root_gap_frac / 2, root), (root_gap_frac / 2 + flank, tip),
                 (root_gap_frac / 2 + flank + tip_frac, tip), (1 - root_gap_frac / 2, root)]
        for f, r in steps:
            outline.append((a + f * period, r))
    outline = np.array(outline)
    # fill each arc with intermediate points so straight chords stay close to the circle
    dense = []
    for i in range(len(outline)):
        a0, r0 = outline[i]
        a1, r1 = outline[(i + 1) % len(outline)]
        if i == len(outline) - 1: a1 += 2 * np.pi
        n = max(1, int(np.ceil((a1 - a0) / np.radians(2.5)))) if r0 == r1 else 1
        for j in range(n):
            dense.append((a0 + (a1 - a0) * j / n, r0 + (r1 - r0) * j / n))
    dense = np.array(dense)
    ang, rad = dense[:, 0], dense[:, 1]
    m = len(dense)
    cy, cz = centre
    oy, oz = cy + rad * np.cos(ang), cz + rad * np.sin(ang)
    verts, tris = [], []

    def add(x, y, z):
        verts.append((x, y, z))
        return len(verts) - 1
    for side, x in ((0, x0), (1, x1)):
        ring = [add(x, oy[i], oz[i]) for i in range(m)]
        if hole > 0:
            inner = [add(x, cy + hole * np.cos(ang[i]), cz + hole * np.sin(ang[i])) for i in range(m)]
            for i in range(m):
                j = (i + 1) % m
                q = (inner[i], inner[j], ring[j], ring[i])
                tris += [(q[0], q[1], q[2]), (q[0], q[2], q[3])] if side else [(q[0], q[2], q[1]), (q[0], q[3], q[2])]
        else:
            mid = add(x, cy, cz)
            for i in range(m):
                j = (i + 1) % m
                tris.append((mid, ring[i], ring[j]) if side else (mid, ring[j], ring[i]))
    # the toothed rim, and the bore
    for i in range(m):
        j = (i + 1) % m
        a, b = add(x0, oy[i], oz[i]), add(x0, oy[j], oz[j])
        c, d = add(x1, oy[j], oz[j]), add(x1, oy[i], oz[i])
        tris += [(a, b, c), (a, c, d)]
        if hole > 0:
            a, b = add(x0, cy + hole * np.cos(ang[i]), cz + hole * np.sin(ang[i])), add(x0, cy + hole * np.cos(ang[j]), cz + hole * np.sin(ang[j]))
            c, d = add(x1, cy + hole * np.cos(ang[j]), cz + hole * np.sin(ang[j])), add(x1, cy + hole * np.cos(ang[i]), cz + hole * np.sin(ang[i]))
            tris += [(a, c, b), (a, d, c)]
    return np.array(verts, np.float64), np.array(tris, np.int64)


def cylinder(centre, radius, x0, x1, sides=40):
    """A closed round piece along x."""
    a = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    ring = np.c_[np.cos(a), np.sin(a)] * radius + centre
    v = np.r_[np.c_[np.full(sides, x0), ring], np.c_[np.full(sides, x1), ring], [[x0, *centre], [x1, *centre]]]
    t = []
    for i in range(sides):
        j = (i + 1) % sides
        t += [(i, j, sides + j), (i, sides + j, sides + i), (2 * sides, j, i), (2 * sides + 1, sides + i, sides + j)]
    return v, np.array(t)


def joined(*pieces):
    vs, ts, base = [], [], 0
    for v, t in pieces:
        vs.append(v); ts.append(t + base); base += len(v)
    return np.concatenate(vs), np.concatenate(ts)


def part(w, t, keep):
    used = np.unique(t[keep])
    remap = np.full(len(w), -1, np.int64)
    remap[used] = np.arange(len(used))
    return w[used].copy(), remap[t[keep]]


def main(verts, tris, out):
    w = np.load(verts).astype(np.float64)
    t = np.load(tris).astype(np.int64)
    out.mkdir(parents=True, exist_ok=False)
    label = classify(w, t)
    report = {'faces': {k: int((label == k).sum()) for k in ('frame', 'drum', 'pawl', 'gone')}}
    for name in ('frame', 'drum', 'pawl'):
        v, f = part(w, t, label == name)
        if name == 'drum':
            v, report['left_flange'] = straighten_left_flange(v)
            # A clean axle through the frame's bearing: a washer against the flange, a hex nut outside.
            v, f = joined((v, f), cylinder(AXIS, 0.018, -0.4985, -0.4245, 32),
                          cylinder(AXIS, 0.028, -0.4465, -0.4365, 32), cylinder(AXIS, 0.027, -0.4985, -0.4877, 6))
        if name == 'frame':
            # The bearing the axle turns in: a round bush through the side panel, proud of both faces.
            v, f = joined((v, f), cylinder(AXIS, 0.040, -0.4875, -0.4467, 40))
        np.savez(out / f'{name}.npz', v=v.astype(np.float32), t=f.astype(np.int32))
    # Gear: a tooth on the line to the pinion. Pinion: a gap facing the gear there.
    toward = np.arctan2(*(PINION_AT - AXIS)[::-1])
    # The gear with its hub: a spacer off the flange, a raised boss on its face and the collar up to the crank.
    gv, gt = joined(toothed(18, GEAR['tip'], GEAR['root'], GEAR['x0'], GEAR['x1'], 0.0, AXIS, toward,
                            tip_frac=0.35, root_gap_frac=0.42),
                    cylinder(AXIS, 0.030, 0.2780, GEAR['x0'] + 0.0005),
                    cylinder(AXIS, 0.045, GEAR['x1'] - 0.0005, 0.341),
                    cylinder(AXIS, 0.031, 0.3405, 0.3535))
    np.savez(out / 'gear.npz', v=gv.astype(np.float32), t=gt.astype(np.int32))
    period_p = 2 * np.pi / 7
    pv, pt = toothed(7, PINION['tip'], PINION['root'], PINION['x0'], PINION['x1'], 0.0, PINION_AT,
                     toward + np.pi + period_p / 2, tip_frac=0.35, root_gap_frac=0.42)
    np.savez(out / 'pinion.npz', v=pv.astype(np.float32), t=pt.astype(np.int32))
    report.update({
        'axis_yz': AXIS.tolist(), 'module': MODULE, 'gear': GEAR, 'pinion': {**PINION, 'centre_yz': PINION_AT.tolist()},
        'ratio': 18 / 7, 'pawl_pin_yz': PAWL_PIN.tolist(), 'mesh_angle_rad': float(toward),
    })
    (out / 'winch.json').write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))


if __name__ == '__main__':
    main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
