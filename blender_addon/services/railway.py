# SPDX-License-Identifier: GPL-3.0-or-later
"""Railway construction geometry (V1.4 brief §18-§19). Pure Python (no bpy): tests/test_railway.py.

A railway is a first-class infrastructure type, not a road variant. Its alignment is an authored 3D centreline
(elevations come from the alignment - never draped onto the DTM). From it:

  tracks      parallel track centrelines at the track-centre spacing (1..4 tracks)
  rails       two rail lines per track at +/-(gauge/2 + head/2) from the track centre, offset exactly
              perpendicular in plan so the gauge holds through curves; cant raises the outer rail
  sleepers    one transform every `spacing` metres of track length (distance-based, never per control point),
              oriented across the track and rolled by the cant - drawn instanced (one mesh, many placements)
  ballast     the profile swept along each track centre
  segments    meshes are cut into pieces of at most `segment_m` and at chunk edges, so they stream and cull

Validation reports horizontal radius, gradient and cant against configurable limits (defaults from the dimension
register; not verified standards). Turnouts are parametric junctions joining three track ends (see turnout()).
"""
import math

DEFAULTS = {"tracks": 1, "track_centres": 3.4, "gauge": 1.435, "rail_head": 0.072, "spacing": 0.65,
            "cant": 0.0, "step": 1.0, "segment_m": 100.0, "min_radius": 150.0, "max_gradient": 0.025,
            "max_cant": 0.150}
CANT_BASE = 1.5                     # metres between rail-head centres used to turn cant into a roll angle


# ---- polylines -------------------------------------------------------------------------------------------
def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _len2(v):
    return math.hypot(v[0], v[1])


def lengths(points):
    out = [0.0]
    for a, b in zip(points, points[1:]):
        out.append(out[-1] + math.dist(a, b))
    return out


def resample(points, step):
    """Points every `step` metres of 3D arc length (ends kept exactly)."""
    if len(points) < 2:
        return list(points)
    s = lengths(points)
    total = s[-1]
    n = max(1, int(math.ceil(total / step - 1e-9)))
    out, k = [], 0
    for i in range(n + 1):
        t = total * i / n
        while k < len(s) - 2 and s[k + 1] < t:
            k += 1
        seg = s[k + 1] - s[k]
        f = 0.0 if seg <= 0 else (t - s[k]) / seg
        a, b = points[k], points[k + 1]
        out.append(tuple(a[j] + (b[j] - a[j]) * f for j in range(3)))
    return out


def plan_tangents(points):
    """Unit plan tangents (x, y) at each point (central differences)."""
    out = []
    n = len(points)
    for i in range(n):
        a = points[max(0, i - 1)]
        b = points[min(n - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy) or 1.0
        out.append((dx / L, dy / L))
    return out


def offset(points, distance):
    """Parallel polyline at a constant plan distance (+ = left of the direction of travel), z unchanged. Uses the
    mitre at each vertex so straight runs stay exactly parallel and curves keep the distance at every point."""
    tans = plan_tangents(points)
    out = []
    for i, p in enumerate(points):
        if 0 < i < len(points) - 1:
            a = _sub(p, points[i - 1])
            b = _sub(points[i + 1], p)
            la, lb = _len2(a) or 1.0, _len2(b) or 1.0
            na = (-a[1] / la, a[0] / la)
            nb = (-b[1] / lb, b[0] / lb)
            m = (na[0] + nb[0], na[1] + nb[1])
            lm = math.hypot(*m)
            if lm < 1e-9:
                n = na
                scale = 1.0
            else:
                n = (m[0] / lm, m[1] / lm)
                cos_half = n[0] * na[0] + n[1] * na[1]
                scale = 1.0 / max(cos_half, 0.2)
            out.append((p[0] + n[0] * distance * scale, p[1] + n[1] * distance * scale, p[2]))
        else:
            t = tans[i]
            out.append((p[0] - t[1] * distance, p[1] + t[0] * distance, p[2]))
    return out


def point_line_distance(p, a, b):
    ax, ay = b[0] - a[0], b[1] - a[1]
    L2 = ax * ax + ay * ay
    if L2 == 0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * ax + (p[1] - a[1]) * ay) / L2))
    return math.hypot(p[0] - a[0] - ax * t, p[1] - a[1] - ay * t)


def plan_distance(p, line):
    return min(point_line_distance(p, a, b) for a, b in zip(line, line[1:]))


# ---- track layout ----------------------------------------------------------------------------------------
def track_offsets(n, centres):
    """Plan offsets of n parallel tracks around the alignment (symmetric)."""
    return [(k - (n - 1) / 2.0) * centres for k in range(n)]


def rail_offset(gauge, head):
    """Plan distance from the track centre to each rail's centre line."""
    return gauge / 2.0 + head / 2.0


def layout(alignment, params=None):
    """{"tracks": [{"centre": [...], "rails": [left, right]}]} with points every params['step'] metres. Cant (m)
    lifts the outer rail of curves by `cant`, the inner stays at the track level."""
    p = dict(DEFAULTS, **(params or {}))
    centre = resample(alignment, p["step"])
    tracks = []
    for off in track_offsets(int(p["tracks"]), p["track_centres"]):
        c = offset(centre, off) if off else centre
        r = rail_offset(p["gauge"], p["rail_head"])
        left, right = offset(c, r), offset(c, -r)
        if p["cant"]:
            curv = signed_curvature(c)
            # the outer rail is raised: the right rail on left-hand curves (k > 0), the left rail on right-hand ones
            left = [(x, y, z + (p["cant"] if k < 0 else 0.0)) for (x, y, z), k in zip(left, curv)]
            right = [(x, y, z + (p["cant"] if k > 0 else 0.0)) for (x, y, z), k in zip(right, curv)]
        tracks.append({"offset": off, "centre": c, "rails": [left, right]})
    return tracks


def signed_curvature(points):
    """Plan curvature (1/m) at each point, + turning left."""
    out = []
    for i in range(len(points)):
        if i == 0 or i == len(points) - 1:
            out.append(0.0)
            continue
        a, b, c = points[i - 1], points[i], points[i + 1]
        ab, bc, ca = math.dist(a[:2], b[:2]), math.dist(b[:2], c[:2]), math.dist(c[:2], a[:2])
        cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        den = ab * bc * ca
        out.append(0.0 if den < 1e-12 else 2.0 * cross / den)
    # smooth the per-point estimate over neighbours (a polyline arc has curvature only at its vertices)
    return [sum(out[max(0, i - 1):i + 2]) / len(out[max(0, i - 1):i + 2]) if 0 < i < len(out) - 1 else out[i]
            for i in range(len(out))]


def sleeper_frames(centre, spacing, start=None):
    """[(position, yaw_radians, along_m)] every `spacing` metres along the track centre (plan distance)."""
    s = [0.0]
    for a, b in zip(centre, centre[1:]):
        s.append(s[-1] + math.dist(a[:2], b[:2]))
    total = s[-1]
    out = []
    d = spacing / 2.0 if start is None else start
    k = 0
    while d <= total + 1e-9:
        while k < len(s) - 2 and s[k + 1] < d:
            k += 1
        seg = s[k + 1] - s[k]
        f = 0.0 if seg <= 0 else (d - s[k]) / seg
        a, b = centre[k], centre[k + 1]
        pos = tuple(a[j] + (b[j] - a[j]) * f for j in range(3))
        yaw = math.atan2(-(b[0] - a[0]), b[1] - a[1])         # Blender: +Y forward -> rotation about Z
        out.append((pos, yaw, d))
        d += spacing
    return out


def insert_grid_points(points, cell):
    """The polyline with a vertex added wherever it crosses a multiple of `cell` in x or y, so meshes can be cut
    exactly on chunk edges (neighbouring chunks then share those vertices)."""
    out = [points[0]]
    for a, b in zip(points, points[1:]):
        ts = []
        for axis in (0, 1):
            lo, hi = sorted((a[axis], b[axis]))
            k = math.floor(lo / cell) + 1
            while k * cell < hi:
                if abs(b[axis] - a[axis]) > 1e-12:
                    ts.append((k * cell - a[axis]) / (b[axis] - a[axis]))
                k += 1
        for t in sorted(ts):
            if 1e-9 < t < 1 - 1e-9:
                out.append(tuple(a[j] + (b[j] - a[j]) * t for j in range(3)))
        out.append(b)
    return out


def _on_grid(p, cell, eps=1e-6):
    return any(abs(p[k] / cell - round(p[k] / cell)) * cell < eps for k in (0, 1))


def segments(points, segment_m, chunk_m=None):
    """Index ranges [i0, i1] (inclusive, sharing their end point) cutting a polyline every segment_m metres of plan
    length and at every vertex on a chunk edge (insert them with insert_grid_points first), so generated meshes
    stay spatially bounded and each lies in one chunk."""
    if len(points) < 2:
        return []
    out, start, acc = [], 0, 0.0
    for i in range(1, len(points)):
        acc += math.dist(points[i - 1][:2], points[i][:2])
        if i < len(points) - 1 and (acc >= segment_m - 1e-9 or (chunk_m and _on_grid(points[i], chunk_m))):
            out.append((start, i))
            start, acc = i, 0.0
    out.append((start, len(points) - 1))
    return out


# ---- sweep ------------------------------------------------------------------------------------------------
def sweep(line, section, closed, roll=None, uv_repeat=1.0):
    """(verts, faces, uvs-per-face-corner) sweeping a cross-section (x across, z up) along a 3D line. The section's
    +X follows the right-hand normal of the travel direction in plan; z stays vertical (rails and walls stand
    upright on grades); `roll` (radians per point) rotates the section about the line (cant)."""
    tans = plan_tangents(line)
    verts = []
    m = len(section)
    for i, p in enumerate(line):
        tx, ty = tans[i]
        nx, ny = ty, -tx                       # right-hand normal (section +X)
        r = roll[i] if roll else 0.0
        cr, sr = math.cos(r), math.sin(r)
        for x, z in section:
            xr, zr = x * cr - z * sr, x * sr + z * cr
            verts.append((p[0] + nx * xr, p[1] + ny * xr, p[2] + zr))
    s = lengths(line)
    per = [0.0]
    for a, b in zip(section, section[1:] + ([section[0]] if closed else [])):
        per.append(per[-1] + math.dist(a, b))
    faces, uvs = [], []
    segs = m if closed else m - 1
    for i in range(len(line) - 1):
        for k in range(segs):
            a, b = i * m + k, i * m + (k + 1) % m
            c, d = b + m, a + m
            faces.append((a, b, c, d))
            uvs.append(((per[k] / uv_repeat, s[i] / uv_repeat), (per[k + 1] / uv_repeat, s[i] / uv_repeat),
                        (per[k + 1] / uv_repeat, s[i + 1] / uv_repeat), (per[k] / uv_repeat, s[i + 1] / uv_repeat)))
    return verts, faces, uvs


# ---- validation -----------------------------------------------------------------------------------------
def radius_profile(points, window=10.0):
    """Plan radius (m) along a polyline from the circle through the points `window` metres before and after each
    sample (robust to coarse polylines whose curvature sits at their vertices). inf on straights."""
    longest = max((math.dist(a[:2], b[:2]) for a, b in zip(points, points[1:])), default=0.0)
    window = max(window, 1.5 * longest)        # a coarse polyline needs a baseline wider than its chords
    pts = resample(points, 1.0)
    w = max(1, int(round(window)))
    out = []
    for i in range(w, len(pts) - w):
        a, b, c = pts[i - w], pts[i], pts[i + w]
        ab, bc, ca = math.dist(a[:2], b[:2]), math.dist(b[:2], c[:2]), math.dist(c[:2], a[:2])
        cross = abs((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]))
        out.append(math.inf if cross < 1e-9 else ab * bc * ca / (2.0 * cross))
    return out


def validate(alignment, params=None):
    """{"min_radius_m", "max_gradient", "length_m", "problems": [...]} for an alignment."""
    p = dict(DEFAULTS, **(params or {}))
    rmin = min(radius_profile(alignment), default=math.inf)
    pts = resample(alignment, max(p["step"], 2.0))
    grad = 0.0
    for a, b in zip(pts, pts[1:]):
        h = math.dist(a[:2], b[:2])
        if h > 1e-6:
            grad = max(grad, abs(b[2] - a[2]) / h)
    problems = []
    if rmin < p["min_radius"]:
        problems.append(f"horizontal radius {rmin:.0f} m is below the {p['min_radius']:.0f} m limit")
    if grad > p["max_gradient"]:
        problems.append(f"gradient 1 in {1 / grad:.0f} ({grad * 100:.2f} %) is steeper than the "
                        f"{p['max_gradient'] * 100:.2f} % limit")
    if abs(p["cant"]) > p["max_cant"]:
        problems.append(f"cant {p['cant'] * 1000:.0f} mm exceeds {p['max_cant'] * 1000:.0f} mm")
    return {"min_radius_m": rmin, "max_gradient": grad, "length_m": lengths(alignment)[-1], "problems": problems}


def measured_gauge(left, right, head):
    """(min, max) gauge between inner running faces along two rail centre lines."""
    vals = []
    for p in left[1:-1]:
        vals.append(plan_distance(p, right) - head)
    return min(vals), max(vals)


# ---- turnouts ---------------------------------------------------------------------------------------------
def turnout(n, radius, hand="left", step=0.5, straight_m=None):
    """Simplified turnout geometry in the turnout's frame (toe at the origin, straight road along +Y): the diverging
    track centre follows a circular lead of `radius` from the toe until it reaches the crossing angle atan(1/n),
    then continues straight. Returns {"angle", "lead_m", "straight": [...], "diverging": [...], "connectors"}.
    This is visual/connectivity geometry for authoring, not a certified switch & crossing design."""
    theta = math.atan(1.0 / n)
    lead = radius * theta
    side = 1.0 if hand == "left" else -1.0
    pts, k = [], 0
    count = max(2, int(math.ceil(lead / step)))
    for i in range(count + 1):
        a = theta * i / count
        pts.append((-side * radius * (1 - math.cos(a)), radius * math.sin(a), 0.0))
    tail = straight_m if straight_m is not None else 6.0
    end = pts[-1]
    direction = (-side * math.sin(theta), math.cos(theta))
    pts.append((end[0] + direction[0] * tail, end[1] + direction[1] * tail, 0.0))
    total_y = pts[-1][1]
    straight = [(0.0, 0.0, 0.0), (0.0, total_y, 0.0)]
    return {"angle": theta, "lead_m": lead, "straight": straight, "diverging": pts,
            "connectors": {"toe": {"position": [0.0, 0.0, 0.0], "forward": [0.0, -1.0, 0.0]},
                           "straight_heel": {"position": [0.0, total_y, 0.0], "forward": [0.0, 1.0, 0.0]},
                           "diverging_heel": {"position": list(pts[-1]), "forward": [direction[0], direction[1], 0.0]}}}


def crossover(n, radius, centres, step=0.5):
    """Two turnouts joined across parallel tracks `centres` apart (left track at x = -centres/2, right at
    +centres/2, travel +Y). Returns {"link": centreline from the right track to the left track, "toe_y", "length"}."""
    t = turnout(n, radius, "left", step, straight_m=0.0)
    theta, lead = t["angle"], t["lead_m"]
    lateral_lead = radius * (1 - math.cos(theta))
    rest = centres - 2 * lateral_lead
    if rest < 0:
        raise ValueError(f"track centres {centres} m are too close for 1 in {n} turnouts of radius {radius} m")
    straight_len = rest / math.sin(theta)
    a = t["diverging"]                                  # leaves the right track turning left
    x0 = centres / 2.0
    link = [(x0 + x, y, z) for x, y, z in a]
    end = link[-1]
    dx, dy = -math.sin(theta), math.cos(theta)
    mid_end = (end[0] + dx * straight_len, end[1] + dy * straight_len, 0.0)
    # second lead mirrored: turns right back to parallel on the left track
    pts2 = []
    for x, y, z in reversed(a):     # the first lead reflected through its end point: back to parallel
        pts2.append((mid_end[0] + (a[-1][0] - x), mid_end[1] + (a[-1][1] - y), 0.0))
    link += [mid_end] + pts2[1:]
    return {"link": link, "length": link[-1][1] - link[0][1], "angle": theta}


def graph(tracks_by_id, connections):
    """Railway graph: {"nodes": [{"id", "position"}], "edges": [{"id", "from", "to", "length_m"}]} from tracks
    {id: centreline} and connections [(track_a, end_a, track_b, end_b)] where end is 0 (start) or 1 (end).
    Coincident ends become one node."""
    nodes, edges = [], []
    node_of = {}

    def node(pt):
        for n in nodes:
            if math.dist(n["position"], pt) < 0.05:
                return n["id"]
        nid = f"n{len(nodes)}"
        nodes.append({"id": nid, "position": [round(v, 3) for v in pt]})
        return nid
    for tid, line in sorted(tracks_by_id.items()):
        a, b = node(line[0]), node(line[-1])
        node_of[(tid, 0)], node_of[(tid, 1)] = a, b
        edges.append({"id": tid, "from": a, "to": b, "length_m": round(lengths(line)[-1], 3)})
    for ta, ea, tb, eb in connections:
        if node_of[(ta, ea)] != node_of[(tb, eb)]:
            raise ValueError(f"{ta}:{ea} and {tb}:{eb} are not at the same point")
    return {"version": 1, "nodes": nodes, "edges": edges}
