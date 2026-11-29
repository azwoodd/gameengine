"""Original building and prop archetypes for the synthetic benchmark world (tools/synth).

Every function returns a meshkit.Mesh in the authoring frame relative to the asset origin.
Buildings: origin at the centre of the front (street) facade at ground level; the front faces -y
(south) and the building extends to +y.  Walls continue 2 m below the origin so buildings sit on
gently sloping ground without gaps.  Props: origin at the base centre.
"""
import math

import numpy as np

from meshkit import Mesh, UP

BELOW = 2.0  # metres of wall below the ground-floor origin


# name, width (along street), depth, floors, floor height, wall, trim, roof
BUILDINGS = [
    ("terrace_brick", 8.0, 10.0, 3, 3.1, "brick", "sandstone", "gable"),
    ("terrace_wide_brick", 12.0, 12.0, 3, 3.2, "brick", "sandstone", "gable"),
    ("shop_sandstone", 14.0, 14.0, 4, 3.4, "sandstone", "stone", "flat"),
    ("mill_brick", 24.0, 18.0, 5, 3.6, "brick", "sandstone", "gable"),
    ("office_concrete", 20.0, 16.0, 6, 3.4, "concrete", "metal", "flat"),
    ("slab_concrete", 16.0, 20.0, 8, 3.1, "concrete", "concrete", "flat"),
    ("villa_sandstone", 10.0, 10.0, 2, 3.2, "sandstone", "stone", "gable"),
    ("corner_brick", 18.0, 18.0, 4, 3.3, "brick", "stone", "flat"),
    ("hall_sandstone", 22.0, 14.0, 3, 4.5, "sandstone", "stone", "gable"),
    ("flats_brick", 14.0, 22.0, 7, 3.0, "brick", "concrete", "flat"),
]
LANDMARKS = [
    ("tower_concrete", 28.0, 28.0, 20, 3.4, "concrete", "metal", "flat"),
    ("tower_sandstone", 20.0, 20.0, 14, 3.6, "sandstone", "stone", "flat"),
    ("clock_tower_brick", 10.0, 10.0, 11, 4.0, "brick", "sandstone", "gable"),
]


def _facades(w, d):
    """(centre point on the wall line, outward normal, length) for front, back, left, right."""
    return [((0.0, 0.0), (0.0, -1.0), w), ((0.0, d), (0.0, 1.0), w),
            ((-w / 2, d / 2), (-1.0, 0.0), d), ((w / 2, d / 2), (1.0, 0.0), d)]


def _span_box(o, t, n, u0, u1, out0, out1, z0, z1):
    """AABB of a facade-aligned box: along t from u0..u1, outward from out0..out1, z0..z1."""
    pts = []
    for u in (u0, u1):
        for v in (out0, out1):
            p = o + t * u + n * v
            pts.append(p)
    pts = np.array(pts)
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    return (lo[0], lo[1], z0), (hi[0], hi[1], z1)


def building(spec):
    name, w, d, floors, fh, wall, trim, roof = spec
    m = Mesh(order=(wall, trim, "glass", "slate" if roof == "gable" else "concrete", "wood", "metal"))
    top = floors * fh + 0.4
    roof_mat = "slate" if roof == "gable" else "concrete"
    # roof deck only; the four walls are relief facades (below)
    m.box("concrete" if roof == "flat" else wall, (-w / 2, 0.0, -BELOW), (w / 2, d, top),
          skip=("-z", "-x", "+x", "-y", "+y"))
    # plinth and string courses (closed boxes slightly proud of the wall)
    m.box(trim, (-w / 2 - 0.06, -0.06, -BELOW), (w / 2 + 0.06, d + 0.06, 0.7), skip=("-z",))
    for f in range(1, floors):
        z = f * fh + 0.4
        m.box(trim, (-w / 2 - 0.05, -0.05, z - 0.09), (w / 2 + 0.05, d + 0.05, z + 0.09))
    if roof == "flat":
        m.box(trim, (-w / 2 - 0.2, -0.2, top - 0.35), (w / 2 + 0.2, d + 0.2, top + 0.05), mats={"+z": "concrete"})
        t = 0.3
        for lo, hi in (((-w / 2, 0), (w / 2, t)), ((-w / 2, d - t), (w / 2, d)),
                       ((-w / 2, t), (-w / 2 + t, d - t)), ((w / 2 - t, t), (w / 2, d - t))):
            m.box(trim, (lo[0], lo[1], top), (hi[0], hi[1], top + 0.9), skip=("-z",))
        pw, pd = min(4.0, w * 0.3), min(3.0, d * 0.25)
        m.box("metal", (-pw / 2, d * 0.5 - pd / 2, top), (pw / 2, d * 0.5 + pd / 2, top + 2.2), skip=("-z",))
        m.cylinder("metal", (w * 0.25, d * 0.7), 0.45, 0.45, top, top + 1.6, segments=12, caps=(False, True))
    else:
        rise = 0.36 * d
        ov = 0.35
        ridge = top + rise
        yr = d / 2
        e0 = top - ov * rise / (d / 2)
        # slate slopes (top) and soffit undersides
        m.quad(roof_mat, (-w / 2 - ov, -ov, e0), (w / 2 + ov, -ov, e0), (w / 2 + ov, yr, ridge), (-w / 2 - ov, yr, ridge))
        m.quad(roof_mat, (w / 2 + ov, d + ov, e0), (-w / 2 - ov, d + ov, e0), (-w / 2 - ov, yr, ridge), (w / 2 + ov, yr, ridge))
        th = 0.18
        m.quad(roof_mat, (w / 2 + ov, -ov, e0 - th), (-w / 2 - ov, -ov, e0 - th), (-w / 2 - ov, yr, ridge - th),
               (w / 2 + ov, yr, ridge - th))
        m.quad(roof_mat, (-w / 2 - ov, d + ov, e0 - th), (w / 2 + ov, d + ov, e0 - th), (w / 2 + ov, yr, ridge - th),
               (-w / 2 - ov, yr, ridge - th))
        for x, sgn in ((-w / 2, -1), (w / 2, 1)):
            tri = [(x, 0.0, top), (x, d, top), (x, yr, ridge - th)] if sgn > 0 else \
                [(x, d, top), (x, 0.0, top), (x, yr, ridge - th)]
            m.poly(wall, tri)
        for cx in (-w / 2 + 1.0, w / 2 - 1.0):
            m.box(wall, (cx - 0.45, yr - 0.6, ridge - 1.0), (cx + 0.45, yr + 0.6, ridge + 1.1), skip=("-z",))
            m.box(trim, (cx - 0.55, yr - 0.7, ridge + 1.1), (cx + 0.55, yr + 0.7, ridge + 1.3))
    # walls: one connected relief surface per facade with recessed window openings (the simplifier
    # can flatten the recesses for distant LODs); glass panes 2 cm proud of the wall plane; a wooden
    # door with a canopy on the front
    for (cx, cy), (nx, ny), length in _facades(w, d):
        n = np.array([nx, ny, 0.0])
        t = np.cross(UP, n)
        o = np.array([cx, cy, 0.0]) - t * length / 2
        bays = max(1, int(length // 3.0))
        bw = length / bays
        front = ny < 0
        openings = []
        for f in range(floors):
            z0 = f * fh + 0.4 + (0.9 if f else 0.5)
            z1 = f * fh + 0.4 + fh - 0.5
            for b in range(bays):
                uc = (b + 0.5) * bw
                if f == 0 and front and b == bays // 2:
                    hw = 0.65
                    a = o + t * (uc - hw) + n * 0.08
                    c = o + t * (uc + hw) + n * 0.08
                    m.quad("wood", a, c, c + UP * 2.5, a + UP * 2.5)
                    lo, hi = _span_box(o, t, n, uc - hw - 0.15, uc + hw + 0.15, 0.0, 0.5, 2.5, 2.62)
                    m.box(trim, lo, hi)
                    continue
                hw = min(0.75, bw / 2 - 0.4) if not (f == 0 and front) else min(1.2, bw / 2 - 0.25)
                if hw <= 0.2:
                    continue
                openings.append((uc - hw, uc + hw, z0, z1))
                a = o + t * (uc - hw) + n * 0.02
                c = o + t * (uc + hw) + n * 0.02
                m.quad("glass", a + UP * z0, c + UP * z0, c + UP * z1, a + UP * z1)
        relief_facade(m, wall, o, t, n, length, -BELOW, top, openings)
    return m


def relief_facade(m, mat, o, t, n, length, z_lo, z_hi, openings, depth=0.15, ring=0.04):
    """Facade grid from u = 0..length, z = z_lo..z_hi. Vertices strictly inside an opening's inner
    rectangle are pushed back by `depth`; a `ring` wide slanted reveal joins them to the wall."""
    cols = {0.0, float(length)}
    rows = {float(z_lo), float(z_hi)}
    inner = []
    for u0, u1, z0, z1 in openings:
        cols.update((u0, u0 + ring, u1 - ring, u1))
        rows.update((z0, z0 + ring, z1 - ring, z1))
        inner.append((u0 + ring - 1e-9, u1 - ring + 1e-9, z0 + ring - 1e-9, z1 - ring + 1e-9))
    cols = sorted(round(c, 6) for c in cols)
    rows = sorted(round(r, 6) for r in rows)

    def dep(u, z):
        for a, b, c, d in inner:
            if a <= u <= b and c <= z <= d:
                return -depth
        return 0.0
    P = {}
    for u in cols:
        for z in rows:
            P[u, z] = o + t * u + UP * z + n * dep(u, z)
    for i in range(len(cols) - 1):
        for j in range(len(rows) - 1):
            u0, u1, z0, z1 = cols[i], cols[i + 1], rows[j], rows[j + 1]
            m.quad(mat, P[u0, z0], P[u1, z0], P[u1, z1], P[u0, z1])


# ---- props ---------------------------------------------------------------------------------------------

def streetlight():
    m = Mesh(order=("metal", "glass"))
    m.cylinder("metal", (0, 0), 0.16, 0.13, 0.0, 0.7, segments=12, caps=(False, True))
    m.cylinder("metal", (0, 0), 0.085, 0.065, 0.7, 5.0, segments=12, caps=(False, False))
    m.cylinder("metal", (0, 0), 0.16, 0.16, 5.0, 5.08, segments=12)
    m.box("glass", (-0.17, -0.17, 5.08), (0.17, 0.17, 5.5), skip=("-z", "+z"))
    for sx in (-1, 1):
        for sy in (-1, 1):
            m.box("metal", (sx * 0.17 - 0.015, sy * 0.17 - 0.015, 5.08), (sx * 0.17 + 0.015, sy * 0.17 + 0.015, 5.5))
    m.cylinder("metal", (0, 0), 0.28, 0.02, 5.5, 5.82, segments=12)
    return m


def bench():
    m = Mesh(order=("wood", "metal"))
    for k in range(3):
        y = -0.2 + k * 0.15
        m.box("wood", (-0.9, y - 0.06, 0.42), (0.9, y + 0.06, 0.46))
    for k in range(2):
        z = 0.6 + k * 0.17
        m.box("wood", (-0.9, 0.2, z - 0.06), (0.9, 0.24, z + 0.06))
    for x in (-0.75, 0.75):
        m.cylinder("metal", (x, -0.21), 0.035, 0.03, 0.0, 0.42, segments=14)
        m.cylinder("metal", (x, 0.2), 0.035, 0.03, 0.0, 0.9, segments=14)
        m.box("metal", (x - 0.03, -0.24, 0.36), (x + 0.03, 0.23, 0.42))
        m.blob("metal", (x, -0.05, 0.62), (0.04, 0.22, 0.04), rings=6, segments=12)
    return m


def bollard():
    m = Mesh(order=("metal",))
    m.cylinder("metal", (0, 0), 0.11, 0.1, 0.0, 0.9, segments=14, caps=(False, False))
    m.blob("metal", (0, 0, 0.9), (0.1, 0.1, 0.08), rings=6, segments=14)
    m.cylinder("metal", (0, 0), 0.13, 0.13, 0.6, 0.66, segments=14)
    return m


def litter_bin():
    m = Mesh(order=("metal",))
    m.cylinder("metal", (0, 0), 0.26, 0.3, 0.0, 0.85, segments=16, caps=(False, False))
    m.cylinder("metal", (0, 0), 0.32, 0.32, 0.85, 0.92, segments=16)
    m.blob("metal", (0, 0, 0.92), (0.3, 0.3, 0.1), rings=6, segments=16)
    return m


def bus_shelter():
    m = Mesh(order=("metal", "glass", "wood"))
    w, d, h = 4.0, 1.5, 2.6
    for x in (-w / 2, w / 2):
        for y in (0.0, d):
            m.cylinder("metal", (x, y), 0.06, 0.06, 0.0, h, segments=16)
    m.box("metal", (-w / 2 - 0.15, -0.2, h), (w / 2 + 0.15, d + 0.15, h + 0.12))
    m.box("glass", (-w / 2 + 0.05, d - 0.015, 0.15), (w / 2 - 0.05, d + 0.015, h - 0.1))
    for x in (-w / 2, w / 2):
        m.box("glass", (x - 0.015, 0.4, 0.15), (x + 0.015, d - 0.05, h - 0.1))
    m.box("wood", (-1.4, d - 0.5, 0.45), (1.4, d - 0.1, 0.5))
    for x in (-1.2, 1.2):
        m.cylinder("metal", (x, d - 0.3), 0.04, 0.04, 0.0, 0.45, segments=14)
    return m


def tree(variant=0):
    """Original low-poly broadleaf: tapered trunk + three wobbled canopy lobes (about 9 m)."""
    m = Mesh(order=("wood", "grass"))
    m.cylinder("wood", (0, 0), 0.28, 0.16, -0.3, 4.2, segments=10, caps=(False, True))
    lobes = [((0.0, 0.0, 6.0), (2.8, 2.8, 2.4)), ((0.9, 0.6, 7.6), (1.9, 1.9, 1.7)),
             ((-0.8, -0.5, 7.2), (1.8, 1.8, 1.6))]
    for k, (c, r) in enumerate(lobes):
        m.blob("grass", c, r, rings=8, segments=14, wobble=0.12, seed=variant * 7 + k)
    return m


PROPS = {"streetlight": (streetlight, "convex"), "bench": (bench, "box"), "bollard": (bollard, "convex"),
         "litter_bin": (litter_bin, "convex"), "bus_shelter": (bus_shelter, "mesh"), "tree": (tree, "none")}
