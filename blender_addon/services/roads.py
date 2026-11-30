# SPDX-License-Identifier: GPL-3.0-or-later
"""Road tools (V1.2): editable road geometry from a centreline, and terrain conformed to roads.

Pure Python (no bpy): tests/test_roads.py. Authoring frame: +X east, +Y north, +Z up, metres. The road is
generated as ordinary meshes (carriageway, kerbed pavements) that the user can edit; the terrain is graded to
the road (cut/fill with embankment slopes) instead of the road being laid over conflicting ground.

Cross-section (UK-style defaults, DMRB/Manual for Streets order of magnitude):
  carriageway 7.3 m, crowned with 2.5 % crossfall to each side, kerb upstand 0.125 m, pavement 2.0 m with
  2.5 % fall towards the road.
"""
import math

DEFAULTS = {"width": 7.3, "crossfall": 0.025, "kerb": 0.125, "pavement": 2.0, "pavement_fall": 0.025,
            "step": 2.0, "thickness": 0.3}
LIMITS = {"gradient_warn": 0.10, "gradient_max": 0.20, "radius_warn": 15.0}


def resample(points, step):
    """Polyline (x, y, z) resampled at ~`step` metres along its plan length; ends kept."""
    if len(points) < 2:
        raise ValueError("a road needs a centreline with at least 2 points")
    out = [tuple(points[0])]
    for a, b in zip(points, points[1:]):
        d = math.dist(a[:2], b[:2])
        n = max(1, int(math.ceil(d / step)))
        for k in range(1, n + 1):
            t = k / n
            out.append(tuple(a[i] + (b[i] - a[i]) * t for i in range(3)))
    # drop coincident points
    clean = [out[0]]
    for p in out[1:]:
        if math.dist(p[:2], clean[-1][:2]) > 1e-4:
            clean.append(p)
    if len(clean) < 2:
        raise ValueError("road centreline has no length")
    return clean


def frames(points):
    """Per point: (position, unit tangent (plan), unit left normal (plan))."""
    out = []
    n = len(points)
    for i, p in enumerate(points):
        a = points[max(0, i - 1)]
        b = points[min(n - 1, i + 1)]
        tx, ty = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(tx, ty) or 1.0
        tx, ty = tx / ln, ty / ln
        out.append((p, (tx, ty), (-ty, tx)))
    return out


def profile(params):
    """Cross-section offsets from the centreline (positive = left) with heights relative to the crown:
    [(offset, dz, part)], left to right; parts: 'road', 'kerb', 'pavement'."""
    w = params["width"] / 2
    fall = params["crossfall"] * w
    k = params["kerb"]
    pw = params["pavement"]
    pf = params["pavement_fall"] * pw
    edge = -fall
    return {"road": [(w, edge), (0.0, 0.0), (-w, edge)],
            "pavement_left": [(w + pw, edge + k + pf), (w, edge + k)],
            "pavement_right": [(-w, edge + k), (-w - pw, edge + k + pf)]}


def analyse(points):
    """Max gradient (rise/run) and min plan radius (m, from consecutive triples) of a centreline."""
    grad = 0.0
    for a, b in zip(points, points[1:]):
        run = math.dist(a[:2], b[:2])
        if run > 1e-6:
            grad = max(grad, abs(b[2] - a[2]) / run)
    radius = math.inf
    for a, b, c in zip(points, points[1:], points[2:]):
        ab, bc, ca = math.dist(a[:2], b[:2]), math.dist(b[:2], c[:2]), math.dist(c[:2], a[:2])
        area2 = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
        if area2 > 1e-9:
            radius = min(radius, ab * bc * ca / (2 * area2))
    return {"max_gradient": grad, "min_radius": radius}


def problems(points, params):
    out = []
    a = analyse(points)
    if a["max_gradient"] > LIMITS["gradient_max"]:
        out.append(f"gradient {a['max_gradient'] * 100:.1f} % exceeds {LIMITS['gradient_max'] * 100:.0f} % (cars cannot climb it)")
    if a["min_radius"] < params["width"] / 2 + params["pavement"]:
        out.append(f"bend radius {a['min_radius']:.1f} m is tighter than the road's half width: the edges fold over")
    return out


def warnings(points, params):
    out = []
    a = analyse(points)
    if LIMITS["gradient_warn"] < a["max_gradient"] <= LIMITS["gradient_max"]:
        out.append(f"steep: {a['max_gradient'] * 100:.1f} % gradient")
    if params["width"] / 2 + params["pavement"] <= a["min_radius"] < LIMITS["radius_warn"]:
        out.append(f"tight bend: {a['min_radius']:.1f} m radius")
    return out


def build_strip(points, section, thickness, uv_scale=4.0):
    """Extruded strip: section = [(offset, dz)] left->right. Returns (vertices, quads, uvs per quad corner).
    Top surface, the two side faces and the bottom are generated (closed for collision)."""
    fr = frames(points)
    verts, faces, uvs = [], [], []
    m = len(section)
    along = 0.0
    rows = []
    for i, (p, t, n) in enumerate(fr):
        if i:
            along += math.dist(fr[i - 1][0][:2], p[:2])
        row = []
        for off, dz in section:
            row.append(len(verts))
            verts.append((p[0] + n[0] * off, p[1] + n[1] * off, p[2] + dz))
        for off, dz in reversed(section):
            row.append(len(verts))
            verts.append((p[0] + n[0] * off, p[1] + n[1] * off, p[2] + dz - thickness))
        rows.append((row, along))
    ring = 2 * m
    for (ra, va), (rb, vb) in zip(rows, rows[1:]):
        for k in range(ring):  # top (k < m-1), right wall, bottom, left wall: a closed strip for collision
            a, b = ra[k], ra[(k + 1) % ring]
            c, d = rb[(k + 1) % ring], rb[k]
            faces.append((a, d, c, b))
            ua = k / max(1, m - 1)
            ub = (k + 1) / max(1, m - 1)
            uvs.append(((ua, va / uv_scale), (ua, vb / uv_scale), (ub, vb / uv_scale), (ub, va / uv_scale)))
    # end caps
    for (row, _), flip in ((rows[0], False), (rows[-1], True)):
        cap = list(row)
        faces.append(tuple(cap if flip else reversed(cap)))
        uvs.append(tuple((0.0, 0.0) for _ in cap))
    return verts, faces, uvs


def fillet(points, radius, segments_per_90=6):
    """Round the polyline's corners with circular arcs of `radius` (reduced where the neighbouring segments
    are too short). OSM ways and poly curves have sharp vertices; a road cannot follow a zero-radius corner."""
    if len(points) < 3 or radius <= 0:
        return [tuple(p) for p in points]
    out = [tuple(points[0])]
    for i in range(1, len(points) - 1):
        a, b, c = points[i - 1], points[i], points[i + 1]
        u = (a[0] - b[0], a[1] - b[1])
        v = (c[0] - b[0], c[1] - b[1])
        lu, lv = math.hypot(*u), math.hypot(*v)
        if lu < 1e-6 or lv < 1e-6:
            continue
        cosang = max(-1.0, min(1.0, (u[0] * v[0] + u[1] * v[1]) / (lu * lv)))
        inner = math.acos(cosang)          # angle between the two legs at the corner
        turn = math.pi - inner             # heading change
        if turn < math.radians(2):
            out.append(tuple(b))
            continue
        t = radius / math.tan(inner / 2)   # tangent length from the corner
        t = min(t, 0.5 * lu, 0.5 * lv)
        r = t * math.tan(inner / 2)
        p1 = (b[0] + u[0] / lu * t, b[1] + u[1] / lu * t)
        p2 = (b[0] + v[0] / lv * t, b[1] + v[1] / lv * t)
        bis = (u[0] / lu + v[0] / lv, u[1] / lu + v[1] / lv)
        lb = math.hypot(*bis)
        d = r / math.sin(inner / 2)
        cx, cy = b[0] + bis[0] / lb * d, b[1] + bis[1] / lb * d
        a1, a2 = math.atan2(p1[1] - cy, p1[0] - cx), math.atan2(p2[1] - cy, p2[0] - cx)
        da = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
        n = max(2, int(math.ceil(abs(da) / (math.pi / 2) * segments_per_90)))
        za = b[2] + (a[2] - b[2]) * t / lu
        zc = b[2] + (c[2] - b[2]) * t / lv
        for k in range(n + 1):
            f = k / n
            ang = a1 + da * f
            out.append((cx + r * math.cos(ang), cy + r * math.sin(ang), za + (zc - za) * f))
    out.append(tuple(points[-1]))
    return out


def road_geometry(centreline, params=None):
    """{part: (verts, faces, uvs)} for the carriageway and both pavements (kerb faces are the pavement edges).
    Sharp corners are rounded first (radius = half the road width + pavement + 1 m)."""
    p = dict(DEFAULTS, **(params or {}))
    pts = resample(fillet(centreline, p["width"] / 2 + p["pavement"] + 1.0), p["step"])
    prof = profile(p)
    return {name: build_strip(pts, section, p["thickness"]) for name, section in prof.items()}, pts


def nearest_on_polyline(points, x, y):
    """(distance in plan, road z at the nearest point, signed lateral offset (+ left))."""
    best = (math.inf, 0.0, 0.0)
    for a, b in zip(points, points[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        l2 = dx * dx + dy * dy
        t = 0.0 if l2 < 1e-12 else max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / l2))
        px, py = a[0] + dx * t, a[1] + dy * t
        d = math.hypot(x - px, y - py)
        if d < best[0]:
            ln = math.sqrt(l2) or 1.0
            side = ((x - a[0]) * (-dy) + (y - a[1]) * dx) / ln  # + = left of travel
            best = (d, a[2] + (b[2] - a[2]) * t, side)
    return best


def conform(vertices, roads, params=None, embankment=0.5, margin=0.05):
    """Terrain vertices (x, y, z) graded to the roads: under the road and pavements the ground sits `margin`
    below the finished surface; beyond, it blends back to the original ground along an embankment of slope
    `embankment` (rise/run) - cut or fill as needed. roads: list of resampled centrelines. Returns new z list
    and the largest change."""
    p = dict(DEFAULTS, **(params or {}))
    half = p["width"] / 2 + p["pavement"]
    out = []
    worst = 0.0
    for x, y, z in vertices:
        target = z
        for pts in roads:
            d, rz, side = nearest_on_polyline(pts, x, y)
            if d <= half:
                lateral = abs(side)
                surface = rz - p["crossfall"] * min(lateral, p["width"] / 2)
                if lateral > p["width"] / 2:
                    surface += p["kerb"]
                target = surface - margin
                break
            extra = d - half
            edge = rz - p["crossfall"] * p["width"] / 2 + p["kerb"] - margin
            # embankment band: |z - edge| may grow by `embankment` per metre away from the formation
            reach = abs(z - edge) / embankment if embankment > 0 else 0.0
            if extra < reach:
                bound = embankment * extra
                target = min(max(z, edge - bound), edge + bound)
        worst = max(worst, abs(target - z))
        out.append(target)
    return out, worst


def markings(points, params=None, dash=4.0, gap=8.0, line_width=0.1, lift=0.006, edge_inset=0.3):
    """Road markings as thin quads lying on the carriageway (lift above the surface): a dashed centre line
    (UK-style 4 m / 8 m) and solid edge lines `edge_inset` in from each kerb. Returns (vertices, quads)."""
    p = dict(DEFAULTS, **(params or {}))
    fr = frames(points)
    verts, faces = [], []
    half = p["width"] / 2

    def surface_dz(off):
        return -p["crossfall"] * min(abs(off), half) + lift

    def strip(off, ranges):
        for s0, s1 in ranges:
            # sample the run between arc lengths s0..s1 at the centreline frames inside it
            pts_in = []
            along = 0.0
            for i, (q, t, n) in enumerate(fr):
                if i:
                    along += math.dist(fr[i - 1][0][:2], q[:2])
                if s0 - 1e-9 <= along <= s1 + 1e-9:
                    pts_in.append((q, n))
            if len(pts_in) < 2:
                continue
            base = len(verts)
            for q, n in pts_in:
                for side in (-0.5, 0.5):
                    o = off + side * line_width
                    verts.append((q[0] + n[0] * o, q[1] + n[1] * o, q[2] + surface_dz(o)))
            for k in range(len(pts_in) - 1):
                a = base + 2 * k
                faces.append((a, a + 2, a + 3, a + 1))

    length = sum(math.dist(a[:2], b[:2]) for a, b in zip(points, points[1:]))
    dashes, s = [], 0.0
    while s < length:
        dashes.append((s, min(length, s + dash)))
        s += dash + gap
    strip(0.0, dashes)
    strip(half - edge_inset, [(0.0, length)])
    strip(-(half - edge_inset), [(0.0, length)])
    return verts, faces
