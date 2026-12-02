# SPDX-License-Identifier: GPL-3.0-or-later
"""Road network planning (V1.3, ADR-023). Pure Python (no bpy): tests/test_road_network.py.

V1.2 treated every road end within half a width of another road as a T-junction and removed every road segment
whose midpoint fell inside a junction circle. With OpenStreetMap data - one street split into several ways at
shared nodes - each split became a "junction" between two nearly parallel roads; the crossing angle was clamped
to 20 degrees and the circle grew to ~32 m, deleting tens of metres of both roads (reproduced in
tests/test_road_network.py). Closely spaced junctions overlapped and removed the road between them.

This module plans the whole network first and builds nothing:
  * meetings: end-to-end continuations of one street are JOINTS (mitred, no junction); an end shared by three or
    more roads, a sharp end-to-end corner, a T and a crossing are JUNCTION nodes; crossings more than
    `grade_separation` apart in height are GRADE-SEPARATED (bridge/underpass) and left alone;
  * radii: from the smallest angle between neighbouring arms, capped, then shrunk so that junctions along a road
    never overlap; junctions too close for that are merged into one complex junction;
  * spans: every road is cut at exact arc lengths (no whole-segment removal), so a junction trims exactly what it
    replaces and the arm of the junction is the span end;
  * problems: anything the builder could not do correctly is reported - the caller keeps the previous geometry
    (transactional rebuild, brief §5.4).

Ideas follow the editable-graph / derived-geometry model of CityEngine street graphs and the "trimmed spans"
approach (research notes: docs/v1.3/RESEARCH_TERRAINFLOW_ASSETFORGE.md); the code is original.
"""
import math

DEFAULTS = {"width": 7.3, "crossfall": 0.025, "kerb": 0.125, "pavement": 2.0, "pavement_fall": 0.025,
            "step": 2.0, "thickness": 0.3, "corner_radius": 6.0}
MERGE_M = 1.0                 # road ends closer than this are one node
JOINT_MAX_TURN_DEG = 50.0     # end-to-end meetings turning less than this are a continuation (joint)
GRADE_SEPARATION_M = 2.0      # crossings further apart in height than this are a bridge / underpass
MIN_SPAN_M = 0.5              # shortest road piece kept between two junctions
RADIUS_CAP_FACTOR = 2.5       # junction radius at most this x the widest half footprint (and >= 12 m)


def p_of(params):
    """Parameters for network planning. A road whose cross-section changes along it (V1.4 `sections`) is planned
    with its widest section (junction footprints and radii are conservative); the geometry itself follows the
    section at each station."""
    p = dict(DEFAULTS, **(params or {}))
    secs = p.get("sections") or []
    if secs:
        for k in ("width", "pavement"):
            p[k] = max([float(p[k])] + [float(x[k]) for x in secs if k in x])
        p["pavement"] = max([p["pavement"]] + [float(x[k]) for x in secs for k in ("pavement_left", "pavement_right")
                                               if k in x] + [float(p.get(k, 0.0)) for k in ("pavement_left", "pavement_right")])
    return p


def half_footprint(params):
    p = p_of(params)
    return p["width"] / 2 + p["pavement"]


# ---- polyline helpers -------------------------------------------------------------------------------------
def arclengths(points):
    s = [0.0]
    for a, b in zip(points, points[1:]):
        s.append(s[-1] + math.dist(a[:2], b[:2]))
    return s


def point_at(points, s_list, s):
    """(x, y, z) and unit plan tangent at arc length s (clamped)."""
    s = min(max(s, 0.0), s_list[-1])
    lo, hi = 0, len(s_list) - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if s_list[mid] <= s:
            lo = mid
        else:
            hi = mid
    a, b = points[lo], points[hi]
    seg = s_list[hi] - s_list[lo]
    t = 0.0 if seg < 1e-12 else (s - s_list[lo]) / seg
    p = tuple(a[k] + (b[k] - a[k]) * t for k in range(3))
    dx, dy = b[0] - a[0], b[1] - a[1]
    ln = math.hypot(dx, dy) or 1.0
    return p, (dx / ln, dy / ln)


def slice_points(points, s_list, s0, s1):
    """The polyline between arc lengths s0 < s1 with interpolated end points. Original points closer than 0.3 m
    (or a quarter of the piece) to a cut are left out: a near-zero first or last segment makes a strip's offset
    edges fold back on a tight curve (V1.4: roundabout ring pieces between entries)."""
    margin = min(0.3, (s1 - s0) / 4)
    out = [point_at(points, s_list, s0)[0]]
    for p, s in zip(points, s_list):
        if s0 + margin < s < s1 - margin:
            out.append(tuple(p))
    out.append(point_at(points, s_list, s1)[0])
    return out


def smooth_normal(points, s_list, s, reach=1.0):
    """Left plan normal of the road at station s from a central difference over +-reach metres (the piece of a road
    cut out at s gets the road's own direction there, not its first segment's)."""
    a = point_at(points, s_list, max(0.0, s - reach))[0]
    b = point_at(points, s_list, min(s_list[-1], s + reach))[0]
    tx, ty = b[0] - a[0], b[1] - a[1]
    ln = math.hypot(tx, ty) or 1.0
    return (-ty / ln, tx / ln)


def nearest(points, s_list, x, y):
    """(distance, arc length, (px, py, pz)) of the plan point nearest to (x, y)."""
    best = (math.inf, 0.0, None)
    for i, (a, b) in enumerate(zip(points, points[1:])):
        dx, dy = b[0] - a[0], b[1] - a[1]
        l2 = dx * dx + dy * dy
        t = 0.0 if l2 < 1e-12 else max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / l2))
        px, py = a[0] + dx * t, a[1] + dy * t
        d = math.hypot(x - px, y - py)
        if d < best[0]:
            best = (d, s_list[i] + t * (s_list[i + 1] - s_list[i]), (px, py, a[2] + (b[2] - a[2]) * t))
    return best


def _seg_hit(a, b, c, d):
    r = (b[0] - a[0], b[1] - a[1])
    q = (d[0] - c[0], d[1] - c[1])
    den = r[0] * q[1] - r[1] * q[0]
    if abs(den) < 1e-12:
        return None
    t = ((c[0] - a[0]) * q[1] - (c[1] - a[1]) * q[0]) / den
    u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den
    if -1e-9 <= t <= 1 + 1e-9 and -1e-9 <= u <= 1 + 1e-9:
        return t, u
    return None


def _angle_between(u, v):
    return math.acos(max(-1.0, min(1.0, u[0] * v[0] + u[1] * v[1])))


# ---- meetings -----------------------------------------------------------------------------------------------
def find_meetings(roads, merge=MERGE_M, grade_separation=GRADE_SEPARATION_M):
    """roads: {name: (points (x, y, z), params)}. Returns {"junctions": [{"x", "y", "z", "members": [(road, s)]}],
    "joints": [{"x", "y", "z", "ends": [(road, "start"|"end"), ...]}], "separated": [{"x", "y", "roads", "dz"}]}."""
    info = {n: (pts, arclengths(pts), p_of(prm)) for n, (pts, prm) in roads.items() if len(pts) >= 2}
    names = sorted(info)
    # 1. road ends clustered into nodes
    ends = []
    for n in names:
        pts, s, _ = info[n]
        if s[-1] < 1e-6:
            continue
        closed = math.dist(pts[0][:2], pts[-1][:2]) < merge
        if closed:
            continue  # a closed ring has no free ends (roundabout drawn as one curve)
        ends.append((n, "start", pts[0], 0.0, point_at(pts, s, 0.0)[1]))
        ends.append((n, "end", pts[-1], s[-1], point_at(pts, s, s[-1])[1]))
    nodes = []
    for e in ends:
        for node in nodes:
            if math.dist(node["p"][:2], e[2][:2]) < merge and abs(node["p"][2] - e[2][2]) < grade_separation:
                node["ends"].append(e)
                break
        else:
            nodes.append({"p": e[2], "ends": [e]})
    junctions, joints, separated = [], [], []
    used_ends = set()
    for node in nodes:
        es = node["ends"]
        if len(es) < 2:
            continue
        xs = sum(e[2][0] for e in es) / len(es)
        ys = sum(e[2][1] for e in es) / len(es)
        zs = sum(e[2][2] for e in es) / len(es)
        if len(es) == 2 and es[0][0] != es[1][0]:
            # outward directions at the node; a continuation has them roughly opposite
            out = [(t if kind == "start" else (-t[0], -t[1])) for _, kind, _, _, t in es]
            turn = math.degrees(math.pi - _angle_between(out[0], out[1]))
            if turn < JOINT_MAX_TURN_DEG:
                joints.append({"x": xs, "y": ys, "z": zs, "ends": [(e[0], e[1]) for e in es], "turn_deg": turn})
                used_ends |= {(e[0], e[1]) for e in es}
                continue
        junctions.append({"x": xs, "y": ys, "z": zs, "members": [(e[0], e[3]) for e in es]})
        used_ends |= {(e[0], e[1]) for e in es}
    # 2. T: a free end on another road's interior
    for n, kind, p, s_end, t in ends:
        if (n, kind) in used_ends:
            continue
        best = None
        for m in names:
            if m == n:
                continue
            pts, s, prm = info[m]
            d, sm, q = nearest(pts, s, p[0], p[1])
            if d > prm["width"] / 2 + 0.5 or sm < merge or sm > s[-1] - merge:
                continue
            if abs(q[2] - p[2]) > grade_separation:
                continue
            if best is None or d < best[0]:
                best = (d, m, sm, q)
        if best is not None:
            _, m, sm, q = best
            junctions.append({"x": q[0], "y": q[1], "z": (q[2] + p[2]) / 2, "members": [(n, s_end), (m, sm)]})
            used_ends.add((n, kind))
    # 3. crossings (interior / interior), including a road crossing itself
    for i, a in enumerate(names):
        pa, sa, _ = info[a]
        for b in names[i:]:
            pb, sb, _ = info[b]
            if not _boxes_near(pa, pb, 1.0):
                continue
            for k, (s0, s1) in enumerate(zip(pa, pa[1:])):
                for l, (t0, t1) in enumerate(zip(pb, pb[1:])):
                    if a == b and abs(k - l) <= 1:
                        continue
                    hit = _seg_hit(s0, s1, t0, t1)
                    if not hit:
                        continue
                    t, u = hit
                    x, y = s0[0] + (s1[0] - s0[0]) * t, s0[1] + (s1[1] - s0[1]) * t
                    za = s0[2] + (s1[2] - s0[2]) * t
                    zb = t0[2] + (t1[2] - t0[2]) * u
                    ka = sa[k] + t * (sa[k + 1] - sa[k])
                    kb = sb[l] + u * (sb[l + 1] - sb[l])
                    if (ka < merge or ka > sa[-1] - merge) or (kb < merge or kb > sb[-1] - merge):
                        continue  # an end meeting: handled as a node or a T above
                    if abs(za - zb) > grade_separation:
                        if not any(math.hypot(o["x"] - x, o["y"] - y) < merge * 3 for o in separated):
                            separated.append({"x": x, "y": y, "roads": sorted({a, b}), "dz": abs(za - zb)})
                        continue
                    junctions.append({"x": x, "y": y, "z": (za + zb) / 2, "members": [(a, ka), (b, kb)]})
    return {"junctions": _merge_junctions(junctions, merge * 3), "joints": joints, "separated": separated}


def _boxes_near(pa, pb, pad):
    return not (max(p[0] for p in pa) + pad < min(p[0] for p in pb) or max(p[0] for p in pb) + pad < min(p[0] for p in pa)
                or max(p[1] for p in pa) + pad < min(p[1] for p in pb) or max(p[1] for p in pb) + pad < min(p[1] for p in pa))


def _merge_junctions(found, distance):
    out = []
    for j in found:
        for o in out:
            if math.hypot(o["x"] - j["x"], o["y"] - j["y"]) < distance:
                _absorb(o, j)
                break
        else:
            out.append({"x": j["x"], "y": j["y"], "z": j["z"], "members": list(j["members"])})
    return out


def _absorb(o, j):
    n = len(o["members"])
    m = len(j["members"])
    o["x"] = (o["x"] * n + j["x"] * m) / (n + m)
    o["y"] = (o["y"] * n + j["y"] * m) / (n + m)
    o["z"] = (o["z"] * n + j["z"] * m) / (n + m)
    for mem in j["members"]:
        if not any(mem[0] == e[0] and abs(mem[1] - e[1]) < 1.5 for e in o["members"]):
            o["members"].append(mem)


# ---- radii, spans and arms ------------------------------------------------------------------------------------
def _arm_directions(junction, info):
    """[(heading rad, road, side)] outward arm directions: side -1 = towards the start, +1 = towards the end."""
    arms = []
    for road, s in junction["members"]:
        pts, sl, prm = info[road]
        _, t = point_at(pts, sl, s)
        if s > MERGE_M:
            arms.append((math.atan2(-t[1], -t[0]), road, -1))
        if s < sl[-1] - MERGE_M:
            arms.append((math.atan2(t[1], t[0]), road, +1))
    arms.sort()
    return arms


def junction_radius(junction, info):
    """Distance from the junction node to where the arms are cut. Two neighbouring arms at angle theta have kerb
    lines (half carriageway w) that need a tangent length (w + r_c) / tan(theta / 2) for a kerb return of radius
    r_c, and the pavement backs (half footprint h) h / tan(theta / 2). At least h + 1 m; capped at
    max(12, RADIUS_CAP_FACTOR * h) so an acute crossing cannot swallow the roads (V1.2: up to ~32 m)."""
    arms = _arm_directions(junction, info)
    widths = [info[r][2]["width"] / 2 for r, _ in junction["members"]]
    h = max(half_footprint(info[r][2]) for r, _ in junction["members"])
    w = max(widths)
    corner = max(info[r][2]["corner_radius"] for r, _ in junction["members"])
    need = h + 1.0
    for k in range(len(arms)):
        a, b = arms[k][0], arms[(k + 1) % len(arms)][0]
        theta = (b - a) % (2 * math.pi) if len(arms) > 1 else math.pi
        if theta < 1e-3 or theta >= math.pi - 1e-3:
            continue  # straight on: no kerb return between these two
        need = max(need, max(h, w + corner) / math.tan(theta / 2))
    cap = max(12.0, RADIUS_CAP_FACTOR * h)
    return min(need, cap), cap


def plan(roads, merge=MERGE_M):
    """Plan the network. roads: {name: (points, params)} (points resampled, metres). Returns
    {"junctions": [...with "radius", "key", "members", "arms"], "spans": {road: [(s0, s1)]}, "joints": [...],
    "separated": [...], "problems": [str], "warnings": [str], "lengths": {road: m}}.
    Each junction arm: {"road", "s" (cut arc length), "p" (x, y, z), "d" outward plan direction, "params"}."""
    info = {n: (pts, arclengths(pts), p_of(prm)) for n, (pts, prm) in roads.items() if len(pts) >= 2}
    meet = find_meetings(roads, merge)
    js = meet["junctions"]
    problems, warnings = [], []
    for j in js:
        j["radius"], j["cap"] = junction_radius(j, info)
    # Close junctions along one road: shrink both radii to fit; merge when even the minimum does not fit.
    changed = True
    rounds = 0
    while changed and rounds < 20:
        changed = False
        rounds += 1
        for road in sorted(info):
            stations = sorted(((s, j) for j in js for r, s in j["members"] if r == road), key=lambda x: x[0])
            for (s1, j1), (s2, j2) in zip(stations, stations[1:]):
                if j1 is j2:
                    continue
                gap = s2 - s1
                if j1["radius"] + j2["radius"] + MIN_SPAN_M <= gap:
                    continue
                floor1 = half_footprint_max(j1, info) + 0.5
                floor2 = half_footprint_max(j2, info) + 0.5
                if floor1 + floor2 + MIN_SPAN_M <= gap:
                    room = gap - MIN_SPAN_M
                    total = j1["radius"] + j2["radius"]
                    j1["radius"] = max(floor1, j1["radius"] * room / total)
                    j2["radius"] = max(floor2, j2["radius"] * room / total)
                    warnings.append(f"junctions {j1['x']:.0f},{j1['y']:.0f} and {j2['x']:.0f},{j2['y']:.0f} are {gap:.1f} m apart "
                                    f"on {road}: kerb returns reduced to fit")
                else:
                    _absorb(j1, j2)
                    j1["radius"] = max(j1["radius"], j2["radius"]) + gap / 2
                    js.remove(j2)
                    warnings.append(f"junctions on {road} only {gap:.1f} m apart: built as one junction")
                changed = True
                break
            if changed:
                break
    spans, arms_by_j = {}, {id(j): [] for j in js}
    lengths = {}
    for road, (pts, sl, prm) in info.items():
        L = sl[-1]
        lengths[road] = L
        cuts = []
        for j in js:
            for r, s in j["members"]:
                if r == road:
                    cuts.append((s - j["radius"], s + j["radius"], j, s))
        cuts.sort(key=lambda c: c[0])
        pieces, cursor = [], 0.0
        for lo, hi, j, s in cuts:
            if lo >= cursor + MIN_SPAN_M - 1e-6:
                pieces.append((cursor, lo))
            cursor = max(cursor, hi)
        if L >= cursor + MIN_SPAN_M - 1e-6:
            pieces.append((cursor, L))
        spans[road] = pieces
        for lo, hi, j, s in cuts:
            for cut, side in ((lo, -1), (hi, +1)):
                if not any(abs(a - cut) < 1e-6 or abs(b - cut) < 1e-6 for a, b in pieces):
                    continue  # this side of the junction has no road (a road ending inside it)
                p, t = point_at(pts, sl, cut)
                d = t if side > 0 else (-t[0], -t[1])
                # "raw"/"forward" (V1.4): the road's own parameters, so the layout can use the cross-section in
                # force at the cut (roads.junction_layout) rather than the road's widest section
                arms_by_j[id(j)].append({"road": road, "s": cut, "p": p, "d": d, "params": prm,
                                         "raw": roads[road][1], "forward": side > 0, "pts": pts, "sl": sl})
        kept = sum(b - a for a, b in pieces)
        if L > 20 and kept < 0.3 * L:
            warnings.append(f"{road}: junctions cover {100 - 100 * kept / L:.0f} % of its {L:.0f} m")
    for j in js:
        arms = arms_by_j[id(j)]
        arms.sort(key=lambda a: math.atan2(a["d"][1], a["d"][0]))
        j["arms"] = arms
        j["roads"] = sorted({r for r, _ in j["members"]})
        j["key"] = "+".join(j["roads"]) + f"@{round(j['x'])},{round(j['y'])}"
        if len(arms) < 2:
            warnings.append(f"junction {j['key']}: fewer than two road arms leave it (dead end inside the junction)")
    for sep in meet["separated"]:
        warnings.append(f"{' and '.join(sep['roads'])} cross {sep['dz']:.1f} m apart in height at "
                        f"{sep['x']:.0f},{sep['y']:.0f}: left as a bridge/underpass (no junction)")
    return {"junctions": js, "spans": spans, "joints": meet["joints"], "separated": meet["separated"],
            "problems": problems, "warnings": warnings, "lengths": lengths}


def half_footprint_max(j, info):
    return max(half_footprint(info[r][2]) for r, _ in j["members"])


def joint_normals(network_plan, roads):
    """{(road, "start"|"end"): (nx, ny)} mitred left normals at joints so two continuing roads share one
    cross-section line (no wedge gap or overlap where an OSM way is split)."""
    out = {}
    for jt in network_plan["joints"]:
        tangents = []
        for road, kind in jt["ends"]:
            pts = roads[road][0]
            sl = arclengths(pts)
            _, t = point_at(pts, sl, 0.0 if kind == "start" else sl[-1])
            tangents.append((road, kind, t))
        (ra, ka, ta), (rb, kb, tb) = tangents
        # travel direction through the joint: into the node along a, out along b
        ta_in = ta if ka == "end" else (-ta[0], -ta[1])
        tb_out = tb if kb == "start" else (-tb[0], -tb[1])
        bx, by = ta_in[0] + tb_out[0], ta_in[1] + tb_out[1]
        ln = math.hypot(bx, by)
        if ln < 1e-6:
            continue
        bx, by = bx / ln, by / ln
        n = (-by, bx)  # left of the travel direction
        # each road's own left normal must point the same way as its own tangent's left
        for road, kind, t in tangents:
            own_left = (-t[1], t[0])
            dot = own_left[0] * n[0] + own_left[1] * n[1]
            sign = 1.0 if dot >= 0 else -1.0
            scale = 1.0 / max(abs(dot), 0.5)  # mitre: keep the perpendicular width
            out[(road, kind)] = (n[0] * sign * scale, n[1] * sign * scale)
    return out


# ---- alignment repair (brief §5.3: tools, not just error messages) ------------------------------------------
def min_radius(points, spacing=2.0):
    """Smallest circumradius of point triples about `spacing` apart along the plan polyline."""
    s = arclengths(points)
    if s[-1] < 2 * spacing:
        return math.inf
    samples = [point_at(points, s, d)[0] for d in _frange(0.0, s[-1], spacing)]
    r = math.inf
    for a, b, c in zip(samples, samples[1:], samples[2:]):
        ab, bc, ca = math.dist(a[:2], b[:2]), math.dist(b[:2], c[:2]), math.dist(c[:2], a[:2])
        area2 = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
        if area2 > 1e-9:
            r = min(r, ab * bc * ca / (2 * area2))
    return r


def max_gradient(points):
    g = 0.0
    for a, b in zip(points, points[1:]):
        run = math.dist(a[:2], b[:2])
        if run > 1e-6:
            g = max(g, abs(b[2] - a[2]) / run)
    return g


def _frange(a, b, step):
    out, x = [], a
    while x < b - 1e-9:
        out.append(x)
        x += step
    out.append(b)
    return out


def simplify(points, tol):
    """Douglas-Peucker in plan (heights carried along)."""
    pts = [tuple(p) for p in points]
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        i, j = stack.pop()
        a, b = pts[i], pts[j]
        dx, dy = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(dx, dy)
        worst, at = 0.0, None
        for k in range(i + 1, j):
            p = pts[k]
            d = abs((p[0] - a[0]) * dy - (p[1] - a[1]) * dx) / ln if ln > 1e-9 else math.dist(p[:2], a[:2])
            if d > worst:
                worst, at = d, k
        if at is not None and worst > tol:
            keep[at] = True
            stack += [(i, at), (at, j)]
    return [p for p, k in zip(pts, keep) if k]


def plan_offset(a_pts, b_pts):
    """Largest plan distance from any point of a_pts to the polyline b_pts (sampled every metre)."""
    sb = arclengths(b_pts)
    sa = arclengths(a_pts)
    worst = 0.0
    for d in _frange(0.0, sa[-1], 1.0):
        p = point_at(a_pts, sa, d)[0]
        worst = max(worst, nearest(b_pts, sb, p[0], p[1])[0])
    return worst


def smooth_alignment(points, target_radius, max_offset=1.5):
    """Horizontal repair (brief §5.3): the surveyed line is simplified (Douglas-Peucker, max_offset / 2) to remove
    short noisy OSM segments, then every corner is replaced by a circular arc of `target_radius`, reduced where
    the arc would leave the line by more than max_offset / 2 or run past half of a neighbouring leg. Ends stay
    where they are (they meet other roads). Returns (points, achieved min radius, largest plan offset from the
    surveyed line) - the caller shows both; nothing is moved further than max_offset."""
    pts = [tuple(p) for p in points]
    if len(pts) < 3:
        return pts, min_radius(pts), 0.0
    base = simplify(pts, max_offset * 0.25)
    simple = _merge_short_legs(base, target_radius, pts, max_offset)
    if plan_offset(_fillet_all(simple, 0.01, math.inf)[0], pts) > max_offset:
        simple = base  # the merged tangents themselves leave the corridor: fillet the plain simplification
    out, used = _fillet_all(simple, target_radius, math.inf)
    if plan_offset(out, pts) > max_offset + 1e-9:
        lo, hi = 0.0, target_radius  # largest radius whose line stays within max_offset (offset grows with r)
        for _ in range(30):
            mid = (lo + hi) / 2
            if plan_offset(_fillet_all(simple, mid, math.inf)[0], pts) <= max_offset:
                lo = mid
            else:
                hi = mid
        out, used = _fillet_all(simple, lo, math.inf)
    achieved = min(used) if used else min_radius(out)
    return out, achieved, plan_offset(out, pts)


def _turn(a, b, c):
    u = (b[0] - a[0], b[1] - a[1])
    v = (c[0] - b[0], c[1] - b[1])
    lu, lv = math.hypot(*u), math.hypot(*v)
    if lu < 1e-9 or lv < 1e-9:
        return 0.0
    return math.acos(max(-1.0, min(1.0, (u[0] * v[0] + u[1] * v[1]) / (lu * lv))))


def _merge_short_legs(v, target_radius, original, max_offset):
    """Tangent fitting: where a leg is too short for the arcs at both its ends (OSM bends drawn as a cluster of
    short segments), replace its two corners by the intersection of the outer legs, so one arc can take the whole
    bend - accepted only when that virtual corner stays near the surveyed line."""
    v = [tuple(p) for p in v]
    changed = True
    while changed and len(v) > 3:
        changed = False
        best = None
        for i in range(1, len(v) - 2):
            b, c = v[i], v[i + 1]
            leg = math.dist(b[:2], c[:2])
            need = target_radius * (math.tan(_turn(v[i - 1], b, c) / 2) + math.tan(_turn(b, c, v[i + 2]) / 2))
            if leg >= need:
                continue
            if best is None or leg < best[0]:
                best = (leg, i)
        if best is None:
            break
        i = best[1]
        a, b, c, d = v[i - 1], v[i], v[i + 1], v[i + 2]
        hit = _line_intersection(a, b, d, c)
        if hit is None:
            break
        sl = arclengths(original)
        if nearest(original, sl, hit[0], hit[1])[0] > 2.0 * max_offset + target_radius * 0.5:
            break
        z = (b[2] + c[2]) / 2
        v = v[:i] + [(hit[0], hit[1], z)] + v[i + 2:]
        changed = True
    return v


def _line_intersection(a, b, d, c):
    """Intersection of the line a->b (beyond b) with the line d->c (beyond c), in plan; None when parallel or
    behind."""
    r = (b[0] - a[0], b[1] - a[1])
    q = (c[0] - d[0], c[1] - d[1])
    den = r[0] * q[1] - r[1] * q[0]
    if abs(den) < 1e-12:
        return None
    t = ((d[0] - a[0]) * q[1] - (d[1] - a[1]) * q[0]) / den
    u = ((d[0] - a[0]) * r[1] - (d[1] - a[1]) * r[0]) / den
    if t < 1.0 - 1e-9 or u < 1.0 - 1e-9:
        return None
    return (a[0] + r[0] * t, a[1] + r[1] * t)


def _fillet_all(simple, target_radius, bulge_budget):
    """(points, radii used) with every corner of `simple` rounded (radius reduced by the leg lengths)."""
    out, used = [simple[0]], []
    for i in range(1, len(simple) - 1):
        a, b, c = simple[i - 1], simple[i], simple[i + 1]
        u = (a[0] - b[0], a[1] - b[1])
        v = (c[0] - b[0], c[1] - b[1])
        lu, lv = math.hypot(*u), math.hypot(*v)
        if lu < 1e-6 or lv < 1e-6:
            continue
        inner = math.acos(max(-1.0, min(1.0, (u[0] * v[0] + u[1] * v[1]) / (lu * lv))))
        turn = math.pi - inner
        if turn < math.radians(1.0):
            out.append(b)
            continue
        r = target_radius
        bulge = 1.0 / math.cos(turn / 2) - 1.0          # arc midpoint to corner distance = r * bulge
        if bulge > 1e-9:
            r = min(r, bulge_budget / bulge)
        r = min(r, 0.5 * min(lu, lv) / math.tan(turn / 2))
        used.append(r)
        t = r * math.tan(turn / 2)
        p1 = (b[0] + u[0] / lu * t, b[1] + u[1] / lu * t)
        p2 = (b[0] + v[0] / lv * t, b[1] + v[1] / lv * t)
        bis = (u[0] / lu + v[0] / lv, u[1] / lu + v[1] / lv)
        lb = math.hypot(*bis)
        cx, cy = b[0] + bis[0] / lb * r / math.cos(turn / 2), b[1] + bis[1] / lb * r / math.cos(turn / 2)
        a1, a2 = math.atan2(p1[1] - cy, p1[0] - cx), math.atan2(p2[1] - cy, p2[0] - cx)
        da = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
        n = max(2, int(math.ceil(abs(da) / math.radians(7.5))))
        za = b[2] + (a[2] - b[2]) * t / lu
        zc = b[2] + (c[2] - b[2]) * t / lv
        for k in range(n + 1):
            f = k / n
            ang = a1 + da * f
            out.append((cx + r * math.cos(ang), cy + r * math.sin(ang), za + (zc - za) * f))
    out.append(simple[-1])
    return out, used


def fit_profile(points, max_grade=0.10, smooth_m=15.0, max_change=None, keep_ends=True):
    """Vertical repair: Gaussian-smoothed heights along the road (sigma = smooth_m / 2.5), then the grade limited
    by forward/backward passes; ends kept (they meet other roads). max_change (m) bounds the change from the
    surveyed heights. Returns (points, achieved max grade, largest height change)."""
    pts = [tuple(p) for p in points]
    if len(pts) < 3:
        return pts, max_gradient(pts), 0.0
    s = arclengths(pts)
    z0 = [p[2] for p in pts]
    sigma = max(0.1, smooth_m / 2.5)
    z = []
    for i, si in enumerate(s):
        wsum = zsum = 0.0
        for j, sj in enumerate(s):
            d = sj - si
            if abs(d) > 3 * sigma:
                continue
            w = math.exp(-0.5 * (d / sigma) ** 2)
            wsum += w
            zsum += w * z0[j]
        z.append(zsum / wsum)
    if keep_ends:
        z[0], z[-1] = z0[0], z0[-1]
    for _ in range(4):
        for k in range(1, len(z)):
            run = s[k] - s[k - 1]
            z[k] = min(max(z[k], z[k - 1] - max_grade * run), z[k - 1] + max_grade * run)
        for k in range(len(z) - 2, -1, -1):
            run = s[k + 1] - s[k]
            z[k] = min(max(z[k], z[k + 1] - max_grade * run), z[k + 1] + max_grade * run)
        if keep_ends:
            z[0], z[-1] = z0[0], z0[-1]
    if max_change is not None:
        z = [min(max(a, b - max_change), b + max_change) for a, b in zip(z, z0)]
    out = [(p[0], p[1], zz) for p, zz in zip(pts, z)]
    return out, max_gradient(out), max(abs(a - b) for a, b in zip(z, z0))
