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


def build_strip(points, section, thickness, uv_scale=4.0, keep=None):
    """Extruded strip: section = [(offset, dz)] left->right. Returns (vertices, quads, uvs per quad corner).
    Top surface, the two side faces and the bottom are generated (closed for collision). keep[i] False drops
    segment i (between points i and i+1), e.g. inside a junction; every remaining run is capped."""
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
    keep = keep if keep is not None else [True] * (len(rows) - 1)
    ring = 2 * m
    for i, ((ra, va), (rb, vb)) in enumerate(zip(rows, rows[1:])):
        if not keep[i]:
            continue
        for k in range(ring):  # top (k < m-1), right wall, bottom, left wall: a closed strip for collision
            a, b = ra[k], ra[(k + 1) % ring]
            c, d = rb[(k + 1) % ring], rb[k]
            faces.append((a, d, c, b))
            ua = k / max(1, m - 1)
            ub = (k + 1) / max(1, m - 1)
            uvs.append(((ua, va / uv_scale), (ua, vb / uv_scale), (ub, vb / uv_scale), (ub, va / uv_scale)))
    # caps at the start and end of every kept run
    for i in range(len(rows)):
        before = i > 0 and keep[i - 1]
        after = i < len(rows) - 1 and keep[i]
        if after and not before:
            faces.append(tuple(reversed(rows[i][0])))
            uvs.append(tuple((0.0, 0.0) for _ in rows[i][0]))
        if before and not after:
            faces.append(tuple(rows[i][0]))
            uvs.append(tuple((0.0, 0.0) for _ in rows[i][0]))
    used = sorted({v for f in faces for v in f})
    remap = {v: k for k, v in enumerate(used)}
    return [verts[v] for v in used], [tuple(remap[v] for v in f) for f in faces], uvs


def segment_keep(points, exclusions):
    """Per segment: False when its midpoint lies inside an exclusion circle (x, y, r)."""
    keep = []
    for a, b in zip(points, points[1:]):
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        keep.append(not any(math.hypot(mx - x, my - y) < r for x, y, r in exclusions))
    return keep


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


def road_points(centreline, params=None):
    p = dict(DEFAULTS, **(params or {}))
    return resample(fillet(centreline, p["width"] / 2 + p["pavement"] + 1.0), p["step"])


def road_geometry(centreline, params=None, exclusions=()):
    """{part: (verts, faces, uvs)} for the carriageway and both pavements (kerb faces are the pavement edges).
    Sharp corners are rounded first (radius = half the road width + pavement + 1 m). Segments inside the
    exclusion circles (junctions) are left out."""
    p = dict(DEFAULTS, **(params or {}))
    pts = road_points(centreline, p)
    prof = profile(p)
    keep = segment_keep(pts, exclusions)
    return {name: build_strip(pts, section, p["thickness"], keep=keep) for name, section in prof.items()}, pts


# ---- junctions ----------------------------------------------------------------------------------------------
def _seg_intersect(a, b, c, d):
    """Plan intersection of segments ab and cd: (t along ab, u along cd) or None."""
    r = (b[0] - a[0], b[1] - a[1])
    q = (d[0] - c[0], d[1] - c[1])
    den = r[0] * q[1] - r[1] * q[0]
    if abs(den) < 1e-12:
        return None
    t = ((c[0] - a[0]) * q[1] - (c[1] - a[1]) * q[0]) / den
    u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den
    if 0 <= t <= 1 and 0 <= u <= 1:
        return t, u
    return None


def junctions(roads, merge=3.0):
    """roads: {name: (resampled points, params)}. Crossings and T-junctions between different roads (an end
    within the other road's half width also counts). Returns [{"x", "y", "z", "roads": set, "radius"}]."""
    found = []
    names = sorted(roads)

    def add(x, y, z, a, b):
        pa, pb = roads[a][1], roads[b][1]
        radius = max(dict(DEFAULTS, **pa)["width"] / 2 + dict(DEFAULTS, **pa)["pavement"],
                     dict(DEFAULTS, **pb)["width"] / 2 + dict(DEFAULTS, **pb)["pavement"]) + 1.5
        for j in found:
            if math.hypot(j["x"] - x, j["y"] - y) < merge:
                j["roads"] |= {a, b}
                j["radius"] = max(j["radius"], radius)
                return
        found.append({"x": x, "y": y, "z": z, "roads": {a, b}, "radius": radius})

    for i, a in enumerate(names):
        pa = roads[a][0]
        for b in names[i + 1:]:
            pb = roads[b][0]
            box_a = (min(p[0] for p in pa), min(p[1] for p in pa), max(p[0] for p in pa), max(p[1] for p in pa))
            box_b = (min(p[0] for p in pb), min(p[1] for p in pb), max(p[0] for p in pb), max(p[1] for p in pb))
            pad = 20.0
            if box_a[0] > box_b[2] + pad or box_b[0] > box_a[2] + pad or box_a[1] > box_b[3] + pad or box_b[1] > box_a[3] + pad:
                continue
            for s0, s1 in zip(pa, pa[1:]):
                for t0, t1 in zip(pb, pb[1:]):
                    hit = _seg_intersect(s0, s1, t0, t1)
                    if hit:
                        t, u = hit
                        x, y = s0[0] + (s1[0] - s0[0]) * t, s0[1] + (s1[1] - s0[1]) * t
                        za = s0[2] + (s1[2] - s0[2]) * t
                        zb = t0[2] + (t1[2] - t0[2]) * u
                        add(x, y, (za + zb) / 2, a, b)
            # T-junctions: an end of one road close to the other road's centreline
            for end_pts, other, me, them in ((pa, pb, a, b), (pb, pa, b, a)):
                for e in (end_pts[0], end_pts[-1]):
                    d, z, _ = nearest_on_polyline(other, e[0], e[1])
                    if d < dict(DEFAULTS, **roads[them][1])["width"] / 2 + 0.5:
                        add(e[0], e[1], (e[2] + z) / 2, me, them)
    return found


def junction_patch(junction, cut_edges, thickness=0.3):
    """Asphalt patch closing a junction: the convex hull (plan) of the carriageway edge points where the
    roads were cut, at their heights. cut_edges: [(x, y, z)]. Returns (vertices, faces) - a closed slab."""
    pts = sorted({(round(x, 4), round(y, 4)): (x, y, z) for x, y, z in cut_edges}.values())
    if len(pts) < 3:
        return [], []

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    hull = lower[:-1] + upper[:-1]  # counter-clockwise
    if len(hull) < 3:
        return [], []
    n = len(hull)
    verts = [tuple(p) for p in hull] + [(x, y, z - thickness) for x, y, z in hull]
    faces = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))]
    for k in range(n):
        a, b = k, (k + 1) % n
        faces.append((a, n + a, n + b, b))
    return verts, faces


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


def markings(points, params=None, dash=4.0, gap=8.0, line_width=0.1, lift=0.006, edge_inset=0.3, exclusions=()):
    """Road markings as thin quads lying on the carriageway (lift above the surface): a dashed centre line
    (UK-style 4 m / 8 m) and solid edge lines `edge_inset` in from each kerb. Returns (vertices, quads)."""
    p = dict(DEFAULTS, **(params or {}))
    fr = frames(points)
    verts, faces = [], []
    half = p["width"] / 2

    def surface_dz(off):
        return -p["crossfall"] * min(abs(off), half) + lift

    def strip(off, ranges):
        runs = []
        for s0, s1 in ranges:
            # sample the run between arc lengths s0..s1 at the centreline frames inside it
            pts_in = []
            along = 0.0
            for i, (q, t, n) in enumerate(fr):
                if i:
                    along += math.dist(fr[i - 1][0][:2], q[:2])
                inside = any(math.hypot(q[0] - x, q[1] - y) < r for x, y, r in exclusions)
                if s0 - 1e-9 <= along <= s1 + 1e-9 and not inside:
                    pts_in.append((q, n))
                elif pts_in and inside:  # a junction splits the run
                    if len(pts_in) >= 2:
                        runs.append(pts_in)
                    pts_in = []
            if len(pts_in) >= 2:
                runs.append(pts_in)
        for pts_in in runs:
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
