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
            "step": 2.0, "thickness": 0.3, "corner_radius": 6.0}
LIMITS = {"gradient_warn": 0.10, "gradient_max": 0.20, "radius_warn": 15.0}


# ---- V1.4 cross-section changes along a road (brief §17: width transitions without distortion) ----------------
# params["sections"] = [{"s": station m, "taper": m, "width"|"pavement_left"|"pavement_right"|"kerb":
# value, "lanes": n}, ...]: from station s the road changes to these values over `taper` metres (smoothstep, so the
# kerb line is an S-shaped taper, not a kink). Kerbs keep their height and section; they are moved, never scaled.
SECTION_FIELDS = ("width", "pavement_left", "pavement_right", "kerb")
TAPER_DEFAULT = 15.0          # configurable modelling default (not a verified standard)
MIN_WIDTH = 2.5


def _with_sides(p):
    p = dict(p)
    p["pavement_left"] = float(p.get("pavement_left", p["pavement"]))
    p["pavement_right"] = float(p.get("pavement_right", p["pavement"]))
    return p


def sections(params):
    return sorted((dict(x) for x in (params or {}).get("sections") or []), key=lambda x: float(x["s"]))


def section_at(params, s):
    """Road parameters in force at station s (metres along the resampled road). Without sections: the road's own
    parameters (pavement_left / pavement_right default to `pavement`). `pavement` becomes the wider side."""
    p = _with_sides(dict(DEFAULTS, **(params or {})))
    full = {k: float(p[k]) for k in SECTION_FIELDS}
    lanes = p.get("lanes")
    out = dict(full)
    for sec in sections(p):
        s0 = float(sec["s"])
        if s <= s0:
            break
        L = float(sec.get("taper", p.get("taper", TAPER_DEFAULT)))
        nxt = {k: float(sec.get(k, full[k])) for k in SECTION_FIELDS}
        f = 1.0 if L <= 1e-9 else min(1.0, (s - s0) / L)
        f = f * f * (3 - 2 * f)
        out = {k: full[k] + (nxt[k] - full[k]) * f for k in SECTION_FIELDS}
        if "lanes" in sec:                       # lane lines change once the taper has made room for them
            lanes = sec["lanes"] if f >= 1.0 else min(int(lanes if lanes is not None else 2), int(sec["lanes"]))
        full = nxt
    q = dict(p, **out)
    q["pavement"] = max(q["pavement_left"], q["pavement_right"])
    if lanes is not None:
        q["lanes"] = lanes
    q.pop("sections", None)
    if p.get("dropped") or p.get("crossings"):
        q["ramped"] = True
        q["drop_left"], q["drop_right"] = drop_at(p, s, "left"), drop_at(p, s, "right")
    return q


def envelope(params):
    """The widest cross-section a road reaches anywhere (fillet radius, bend checks, junction footprints)."""
    p = _with_sides(dict(DEFAULTS, **(params or {})))
    for sec in sections(p):
        for k in SECTION_FIELDS:
            if k in sec:
                p[k] = max(float(p[k]), float(sec[k]))
    p["pavement"] = max(p["pavement_left"], p["pavement_right"])
    p.pop("sections", None)
    return p


def section_problems(params, length=None):
    """Sections that cannot be built: overlapping tapers, a station off the road, impossible widths."""
    out = []
    p = dict(DEFAULTS, **(params or {}))
    prev_end = -math.inf
    for sec in sections(p):
        s0 = float(sec["s"])
        L = float(sec.get("taper", p.get("taper", TAPER_DEFAULT)))
        if L < 0:
            out.append(f"section at {s0:g} m: negative taper length")
        if s0 < prev_end - 1e-6:
            out.append(f"section at {s0:g} m starts inside the previous taper (ends at {prev_end:g} m)")
        if length is not None and (s0 < 0 or s0 + L > length + 1e-6):
            out.append(f"section at {s0:g} m (+{L:g} m taper) is off the road (0-{length:.1f} m)")
        if float(sec.get("width", MIN_WIDTH)) < MIN_WIDTH:
            out.append(f"section at {s0:g} m: carriageway narrower than {MIN_WIDTH} m")
        for k in ("pavement_left", "pavement_right", "kerb"):
            if float(sec.get(k, 0.0)) < 0:
                out.append(f"section at {s0:g} m: negative {k.replace('_', ' ')}")
        prev_end = s0 + max(L, 0.0)
    return out


def stations(points):
    s = [0.0]
    for a, b in zip(points, points[1:]):
        s.append(s[-1] + math.dist(a[:2], b[:2]))
    return s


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


def closed(points):
    """A closed ring (roundabout drawn as one curve): the last point repeats the first."""
    return len(points) > 3 and math.dist(points[0][:2], points[-1][:2]) < 1e-3


def seam_normals(points):
    """{0: n, len-1: n} mitred left normal at a closed ring's seam (scaled so the strip keeps its width), for
    pieces of the ring that start or end there; {} for an open polyline."""
    if not closed(points):
        return {}
    t_in = (points[-1][0] - points[-2][0], points[-1][1] - points[-2][1])
    t_out = (points[1][0] - points[0][0], points[1][1] - points[0][1])
    li, lo = math.hypot(*t_in) or 1.0, math.hypot(*t_out) or 1.0
    bx, by = t_in[0] / li + t_out[0] / lo, t_in[1] / li + t_out[1] / lo
    lb = math.hypot(bx, by) or 1.0
    n = (-by / lb, bx / lb)
    own = (-t_out[1] / lo, t_out[0] / lo)
    scale = 1.0 / max(own[0] * n[0] + own[1] * n[1], 0.5)
    return {"start": (n[0] * scale, n[1] * scale), "end": (n[0] * scale, n[1] * scale)}


def frames(points):
    """Per point: (position, unit tangent (plan), unit left normal (plan)). A closed ring uses its wrap-around
    neighbours at the seam."""
    out = []
    n = len(points)
    ring = closed(points)
    for i, p in enumerate(points):
        a = points[max(0, i - 1)] if not (ring and i == 0) else points[-2]
        b = points[min(n - 1, i + 1)] if not (ring and i == n - 1) else points[1]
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
    pl = float(params.get("pavement_left", params["pavement"]))
    pr = float(params.get("pavement_right", params["pavement"]))
    pf = params["pavement_fall"]
    pfl, pfr = pf * pl, pf * pr
    edge = -fall
    if not params.get("ramped"):
        return {"road": [(w, edge), (0.0, 0.0), (-w, edge)],
                "pavement_left": [(w + pl, edge + k + pfl), (w, edge + k)],
                "pavement_right": [(-w, edge + k), (-w - pr, edge + k + pfr)]}
    # V1.4: roads with dropped kerbs / crossings: one more pavement vertex where the ramp meets the footway, so a
    # dropped kerb lowers the kerb line and ramps the pavement up to its normal level (colinear when not dropped)
    out = {"road": [(w, edge), (0.0, 0.0), (-w, edge)]}
    for name, pw, sign, drop in (("pavement_left", pl, 1, params.get("drop_left", 0.0)),
                                 ("pavement_right", pr, -1, params.get("drop_right", 0.0))):
        r = ramp_width(pw)
        kerb = edge + k - drop * max(0.0, k - DROPPED_KERB)
        sec = [(sign * (w + pw), edge + k + pf * pw), (sign * (w + r), edge + k + pf * r), (sign * w, kerb)]
        out[name] = sec if sign > 0 else sec[::-1]
    return out


DROPPED_KERB = 0.025     # kerb upstand at a dropped kerb (configurable default; see the dimension register)
DROP_TRANSITION = 1.0    # length of the transition kerbs either side of a drop


def ramp_width(pavement):
    """Width of the pavement ramp at a dropped kerb: 1.2 m (about 1:12 for a 0.1 m drop), at most 60 % of the
    pavement so a footway remains."""
    return min(1.2, 0.6 * pavement) if pavement > 0 else 0.0


def kerb_drops(params):
    """[(side, s0, s1, tactile)] dropped-kerb ranges: the user's ("dropped") and those of every pedestrian
    crossing (both sides, tactile paving)."""
    out = [(d["side"], float(d["from"]), float(d["to"]), bool(d.get("tactile", False)))
           for d in (params or {}).get("dropped") or []]
    for c in (params or {}).get("crossings") or []:
        half = float(c.get("width", CROSSING_WIDTH)) / 2 + 0.6
        for side in ("left", "right"):
            out.append((side, float(c["at"]) - half, float(c["at"]) + half, True))
    return out


CROSSING_WIDTH = 3.2     # zebra crossing width along the road (configurable default; provisional TSM range)


def drop_at(params, s, side):
    """0..1: how far the kerb on `side` is dropped at station s (smoothstep over the transition kerbs)."""
    best = 0.0
    for sd, a, b, _ in kerb_drops(params):
        if sd != side:
            continue
        if a <= s <= b:
            return 1.0
        d = (a - s) if s < a else (s - b)
        if d < DROP_TRANSITION:
            f = 1.0 - d / DROP_TRANSITION
            best = max(best, f * f * (3 - 2 * f))
    return best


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
    params = envelope(params)
    a = analyse(points)
    if a["max_gradient"] > LIMITS["gradient_max"]:
        out.append(f"gradient {a['max_gradient'] * 100:.1f} % exceeds {LIMITS['gradient_max'] * 100:.0f} % (cars cannot climb it)")
    if a["min_radius"] < params["width"] / 2 + params["pavement"]:
        out.append(f"bend radius {a['min_radius']:.1f} m is tighter than the road's half width: the edges fold over")
    return out


def warnings(points, params):
    out = []
    params = envelope(params)
    a = analyse(points)
    if LIMITS["gradient_warn"] < a["max_gradient"] <= LIMITS["gradient_max"]:
        out.append(f"steep: {a['max_gradient'] * 100:.1f} % gradient")
    if params["width"] / 2 + params["pavement"] <= a["min_radius"] < LIMITS["radius_warn"]:
        out.append(f"tight bend: {a['min_radius']:.1f} m radius")
    return out


def build_strip(points, section, thickness, uv_scale=4.0, keep=None, normals=None, rows=None):
    """Extruded strip: section = [(offset, dz)] left->right. Returns (vertices, quads, uvs per quad corner).
    Top surface, the two side faces and the bottom are generated (closed for collision). keep[i] False drops
    segment i (between points i and i+1), e.g. inside a junction; every remaining run is capped.
    normals (V1.3): {point index: (nx, ny)} replaces the left normal there - a mitred joint between two roads
    (the vector may be longer than 1 so the road keeps its width across the mitre).
    rows (V1.4): a section per point (same point count each) for cross-sections that change along the road; a
    segment whose rows both have no width is dropped. UVs are in world metres (uv_scale metres per repeat) both
    along and across - V1.3 stretched one repeat across the whole section - so widening or narrowing never
    stretches the material: across-road u is the lateral offset, vertical faces use the height."""
    fr = frames(points)
    for i, n in (normals or {}).items():
        k = i % len(fr)
        fr[k] = (fr[k][0], fr[k][1], tuple(n))
    rows_sec = rows if rows is not None else [section] * len(fr)
    verts, faces, uvs = [], [], []
    m = len(rows_sec[0])
    along = 0.0
    out_rows = []
    for i, (p, t, n) in enumerate(fr):
        if i:
            along += math.dist(fr[i - 1][0][:2], p[:2])
        sec = rows_sec[i]
        ring = list(sec) + [(off, dz - thickness) for off, dz in reversed(sec)]
        row = []
        for off, dz in ring:
            row.append(len(verts))
            verts.append((p[0] + n[0] * off, p[1] + n[1] * off, p[2] + dz))
        out_rows.append((row, along, ring))
    widths = [abs(r[0][0] - r[-1][0]) for r in rows_sec]
    keep = list(keep) if keep is not None else [True] * (len(out_rows) - 1)
    for i in range(len(keep)):
        if widths[i] < 1e-6 and widths[i + 1] < 1e-6:
            keep[i] = False
    nring = 2 * m

    def u_of(ring, k, j):
        (o0, z0), (o1, z1) = ring[k], ring[(k + 1) % nring]
        o, z = ring[(k + j) % nring]
        return -o / uv_scale if abs(o1 - o0) >= abs(z1 - z0) else z / uv_scale

    for i, ((ra, va, ga), (rb, vb, gb)) in enumerate(zip(out_rows, out_rows[1:])):
        if not keep[i]:
            continue
        for k in range(nring):  # top (k < m-1), right wall, bottom, left wall: a closed strip for collision
            a, b = ra[k], ra[(k + 1) % nring]
            c, d = rb[(k + 1) % nring], rb[k]
            faces.append((a, d, c, b))
            uvs.append(((u_of(ga, k, 0), va / uv_scale), (u_of(gb, k, 0), vb / uv_scale),
                        (u_of(gb, k, 1), vb / uv_scale), (u_of(ga, k, 1), va / uv_scale)))
    # caps at the start and end of every kept run
    for i in range(len(out_rows)):
        before = i > 0 and keep[i - 1]
        after = i < len(out_rows) - 1 and keep[i]
        ring = out_rows[i][2]
        cap_uv = [(-o / uv_scale, z / uv_scale) for o, z in ring]
        if after and not before:
            faces.append(tuple(reversed(out_rows[i][0])))
            uvs.append(tuple(reversed(cap_uv)))
        if before and not after:
            faces.append(tuple(out_rows[i][0]))
            uvs.append(tuple(cap_uv))
    used = sorted({v for f in faces for v in f})
    remap = {v: k for k, v in enumerate(used)}
    return [verts[v] for v in used], [tuple(remap[v] for v in f) for f in faces], uvs


def section_rows(points, params, part, s_offset=0.0):
    """Per point of `points` (a span starting at station s_offset), the `part` cross-section in force there."""
    sl = stations(points)
    return [profile(section_at(params, s_offset + s))[part] for s in sl]


def feature_stations(params):
    """Stations where the cross-section shape changes abruptly enough to need a vertex row (dropped kerb ends and
    their transitions)."""
    out = set()
    for _, a, b, _ in kerb_drops(params):
        for x in (a - DROP_TRANSITION, a - DROP_TRANSITION / 2, a, b, b + DROP_TRANSITION / 2, b + DROP_TRANSITION):
            out.add(round(x, 4))
    return sorted(out)


def insert_stations(points, wanted, s_offset=0.0):
    """`points` with extra points inserted at the (absolute) stations `wanted` that fall inside the span."""
    sl = stations(points)
    marks = [w - s_offset for w in wanted if sl[0] + 1e-3 < w - s_offset < sl[-1] - 1e-3]
    out = []
    for i in range(len(points)):
        if i:
            for m in marks:
                if sl[i - 1] + 1e-3 < m < sl[i] - 1e-3:
                    t = (m - sl[i - 1]) / (sl[i] - sl[i - 1])
                    out.append(tuple(points[i - 1][k] + (points[i][k] - points[i - 1][k]) * t for k in range(3)))
        out.append(tuple(points[i]))
    return out


def tactile_strips(points, params, s_offset=0.0, depth=0.8, lift=0.004):
    """(verts, quads, uvs) of tactile (blister) paving on the ramps of crossings' dropped kerbs: `depth` metres
    from the kerb line across the ramp, the crossing's width along the road, lying on the ramp surface."""
    verts, faces, uvs = [], [], []
    sl = stations(points)
    fr = frames(points)
    for side, a, b, tactile in kerb_drops(params):
        if not tactile:
            continue
        rows = []
        for (p, t, n), s in zip(fr, sl):
            st = s + s_offset
            if not (a - 1e-6 <= st <= b + 1e-6):
                continue
            q = section_at(params, st)
            sec = profile(q)["pavement_left" if side == "left" else "pavement_right"]
            kerb = sec[-1] if side == "left" else sec[0]
            top = sec[-2] if side == "left" else sec[1]
            sign = 1 if side == "left" else -1
            o0 = abs(kerb[0])
            d = min(depth, abs(top[0]) - o0) if abs(top[0]) > o0 else 0.0
            if d <= 0:
                continue
            z0 = kerb[1]
            z1 = z0 + (top[1] - z0) * d / max(1e-6, abs(top[0]) - o0)
            rows.append([(p[0] + n[0] * sign * o0, p[1] + n[1] * sign * o0, p[2] + z0 + lift),
                         (p[0] + n[0] * sign * (o0 + d), p[1] + n[1] * sign * (o0 + d), p[2] + z1 + lift), st])
        for r0, r1 in zip(rows, rows[1:]):
            base = len(verts)
            verts += [r0[0], r1[0], r1[1], r0[1]]
            faces.append((base, base + 1, base + 2, base + 3) if side == "right" else (base + 3, base + 2, base + 1, base))
            uv = [(r0[2] / 0.4, 0.0), (r1[2] / 0.4, 0.0), (r1[2] / 0.4, depth / 0.4), (r0[2] / 0.4, depth / 0.4)]
            uvs.append(tuple(uv) if side == "right" else tuple(reversed(uv)))
    return verts, faces, uvs


def edge_line(points, params, side, s_offset=0.0, at="kerb"):
    """Plan/height polyline of a road edge that follows the cross-section changes: side +1 left, -1 right;
    at = "kerb" (top of the kerb face, carriageway edge) or "back" (back of the pavement). For repeating
    fixed-size kerb / edging assets along a road whose width changes (they are placed, never stretched)."""
    out = []
    for (p, t, n), s in zip(frames(points), stations(points)):
        q = section_at(params, s_offset + s)
        w = q["width"] / 2
        z = p[2] - q["crossfall"] * w + q["kerb"]
        off = w
        if at == "back":
            pw = q["pavement_left"] if side > 0 else q["pavement_right"]
            off, z = w + pw, z + q["pavement_fall"] * pw
        out.append((p[0] + n[0] * off * side, p[1] + n[1] * off * side, z))
    return out


def segment_keep(points, exclusions):
    """Per segment: False when its midpoint lies inside an exclusion circle (x, y, r)."""
    keep = []
    for a, b in zip(points, points[1:]):
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        keep.append(not any(math.hypot(mx - x, my - y) < r for x, y, r in exclusions))
    return keep


def fillet(points, radius, segments_per_90=6, gentle_deg=None):
    """Round the polyline's corners with circular arcs of `radius` (reduced where the neighbouring segments
    are too short). OSM ways and poly curves have sharp vertices; a road cannot follow a zero-radius corner.
    gentle_deg (V1.3): corners turning less than this are samples of a curve, not designed corners - they get
    the largest arc that fits their legs (a 200 m curve stays a 200 m curve; V1.2 gave every vertex a ~7 m arc
    and reported "tight bend" on gentle curves)."""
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
        use = radius
        if gentle_deg is not None and turn < math.radians(gentle_deg):
            use = max(radius, 0.5 * min(lu, lv) * math.tan(inner / 2))   # tangent length = half the shorter leg
        t = use / math.tan(inner / 2)   # tangent length from the corner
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
    p = envelope(params)
    return resample(fillet(centreline, p["width"] / 2 + p["pavement"] + 1.0, gentle_deg=30.0), p["step"])


def road_geometry(centreline, params=None, exclusions=()):
    """{part: (verts, faces, uvs)} for the carriageway and both pavements (kerb faces are the pavement edges).
    Sharp corners are rounded first (radius = half the road width + pavement + 1 m). Segments inside the
    exclusion circles (junctions) are left out."""
    p = dict(DEFAULTS, **(params or {}))
    pts = road_points(centreline, p)
    keep = segment_keep(pts, exclusions)
    return {name: build_strip(pts, None, p["thickness"], keep=keep, rows=section_rows(pts, p, name))
            for name in profile(section_at(p, 0.0))}, pts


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


def _direction_at(points, x, y):
    """Unit plan direction of the polyline segment nearest to (x, y)."""
    best, out = math.inf, (1.0, 0.0)
    for a, b in zip(points, points[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        l2 = dx * dx + dy * dy
        if l2 < 1e-12:
            continue
        t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / l2))
        d = math.hypot(x - a[0] - dx * t, y - a[1] - dy * t)
        if d < best:
            ln = math.sqrt(l2)
            best, out = d, (dx / ln, dy / ln)
    return out


def junction_radius(pa, pb, da, db):
    """Radius of the junction circle where roads with params pa, pb meet with plan directions da, db. The
    kerb lines of neighbouring arms meet w / tan(phi / 2) from the centre (phi = the acute crossing angle, at
    least 20 degrees); the circle leaves `corner_radius` beyond that for the kerb return, and at least
    clears the pavements (h / tan(phi / 2))."""
    pa, pb = dict(DEFAULTS, **pa), dict(DEFAULTS, **pb)
    w = max(pa["width"], pb["width"]) / 2
    h = max(pa["width"] / 2 + pa["pavement"], pb["width"] / 2 + pb["pavement"])
    cos = abs(da[0] * db[0] + da[1] * db[1])
    phi = max(math.radians(20.0), math.acos(min(1.0, cos)))
    tan = math.tan(phi / 2)
    return max(h / tan, w / tan + max(pa["corner_radius"], pb["corner_radius"]))


def junctions(roads, merge=3.0):
    """roads: {name: (resampled points, params)}. Crossings and T-junctions between different roads (an end
    within the other road's half width also counts). Returns [{"x", "y", "z", "roads": set, "radius"}]."""
    found = []
    names = sorted(roads)

    def add(x, y, z, a, b):
        pa, pb = roads[a][1], roads[b][1]
        radius = junction_radius(pa, pb, _direction_at(roads[a][0], x, y), _direction_at(roads[b][0], x, y))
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


def nearest_station(points, x, y):
    """(distance in plan, road z at the nearest point, signed lateral offset (+ left), station along the road)."""
    best = (math.inf, 0.0, 0.0, 0.0)
    s0 = 0.0
    for a, b in zip(points, points[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        l2 = dx * dx + dy * dy
        ln = math.sqrt(l2) or 1.0
        t = 0.0 if l2 < 1e-12 else max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / l2))
        px, py = a[0] + dx * t, a[1] + dy * t
        d = math.hypot(x - px, y - py)
        if d < best[0]:
            side = ((x - a[0]) * (-dy) + (y - a[1]) * dx) / ln
            best = (d, a[2] + (b[2] - a[2]) * t, side, s0 + t * ln)
        s0 += ln
    return best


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


def _tri_z(tri, x, y):
    """z of the plan point (x, y) on triangle tri, or None when outside it."""
    (x0, y0, z0), (x1, y1, z1), (x2, y2, z2) = tri
    den = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
    if abs(den) < 1e-12:
        return None
    l0 = ((y1 - y2) * (x - x2) + (x2 - x1) * (y - y2)) / den
    l1 = ((y2 - y0) * (x - x2) + (x0 - x2) * (y - y2)) / den
    l2 = 1 - l0 - l1
    if min(l0, l1, l2) < -1e-9:
        return None
    return l0 * z0 + l1 * z1 + l2 * z2


def conform(vertices, roads, params=None, embankment=0.5, margin=0.05, surfaces=(), depth=0.2):
    """Terrain vertices (x, y, z) graded to the roads: under the road and pavements the ground sits `depth`
    below the finished surface (inside the 0.3 m slab, so terrain triangles that span a kerb or a crown cannot
    poke through); from the back of the pavement (`margin` below it) it blends back to the original ground
    along an embankment of slope `embankment` (rise/run) - cut or fill as needed. roads: resampled centrelines, or (centreline, params)
    pairs for roads with their own cross-section. surfaces: extra finished-surface triangles (junction patches
    and corner pavements, from junction_layout) that take priority. Returns new z list and the largest change."""
    base = dict(DEFAULTS, **(params or {}))
    items = []
    for r in roads:
        if isinstance(r, tuple) and len(r) == 2 and isinstance(r[1], dict):
            pts, prm = r[0], dict(base, **r[1])
        else:
            pts, prm = r, base
        box = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts),
               min(p[2] for p in pts) - 1.0, max(p[2] for p in pts) + 1.0)
        items.append((pts, prm, box, envelope(prm), bool(prm.get("sections")) or
                      prm.get("pavement_left", prm["pavement"]) != prm.get("pavement_right", prm["pavement"])))
    tris = []
    for t in surfaces:
        tris.append((t, (min(v[0] for v in t), min(v[1] for v in t), max(v[0] for v in t), max(v[1] for v in t))))
    # V1.3: grid index of the surface triangles (8 m cells, grown by the 6 m embankment reach) - V1.2 tested every
    # junction triangle against every terrain vertex.
    cell, reach_pad = 8.0, 6.0
    grid = {}
    for k, (_, (x0, y0, x1, y1)) in enumerate(tris):
        for gx in range(int(math.floor((x0 - reach_pad) / cell)), int(math.floor((x1 + reach_pad) / cell)) + 1):
            for gy in range(int(math.floor((y0 - reach_pad) / cell)), int(math.floor((y1 + reach_pad) / cell)) + 1):
                grid.setdefault((gx, gy), []).append(k)
    out = []
    worst = 0.0
    for x, y, z in vertices:
        target = None
        near = [tris[k] for k in grid.get((int(math.floor(x / cell)), int(math.floor(y / cell))), ())]
        for t, (x0, y0, x1, y1) in near:
            if x0 - 1e-9 <= x <= x1 + 1e-9 and y0 - 1e-9 <= y <= y1 + 1e-9:
                tz = _tri_z(t, x, y)
                if tz is not None:
                    target = tz - depth if target is None else min(target, tz - depth)
        if target is None:
            target = z
            best = None
            for pts, p, box, env, varies in items:
                half = env["width"] / 2 + env["pavement"]
                reach_max = half + (max(abs(z - box[4]), abs(z - box[5])) / embankment if embankment > 0 else 0.0)
                if x < box[0] - reach_max or x > box[2] + reach_max or y < box[1] - reach_max or y > box[3] + reach_max:
                    continue
                if varies:                              # V1.4: the cross-section in force at this station / side
                    d, rz, side, st = nearest_station(pts, x, y)
                    p = section_at(p, st)
                    p["pavement"] = p["pavement_left"] if side > 0 else p["pavement_right"]
                    half = p["width"] / 2 + p["pavement"]
                else:
                    d, rz, side = nearest_on_polyline(pts, x, y)
                if d <= half:
                    lateral = abs(side)
                    surface = rz - p["crossfall"] * min(lateral, p["width"] / 2)
                    if lateral > p["width"] / 2:
                        surface += p["kerb"] + p["pavement_fall"] * (lateral - p["width"] / 2)
                    best = surface - min(depth, p["thickness"] - 0.05)
                    break
                extra = d - half
                edge = rz - p["crossfall"] * p["width"] / 2 + p["kerb"] + p["pavement_fall"] * p["pavement"] - margin
                # embankment band: |z - edge| may grow by `embankment` per metre away from the formation
                reach = abs(z - edge) / embankment if embankment > 0 else 0.0
                if extra < reach:
                    bound = embankment * extra
                    cand = min(max(z, edge - bound), edge + bound)
                    if best is None or abs(cand - z) > abs(best - z):
                        best = cand
            # V1.3 defect R06: embankments around junction surfaces too (corner pavements reach beyond the road
            # footprints; V1.2 left the ground beside them untouched, so terrain triangles crossed their edges).
            for t, (x0, y0, x1, y1) in near:
                reach = 6.0
                if not (x0 - reach <= x <= x1 + reach and y0 - reach <= y <= y1 + reach):
                    continue
                d, sz = _nearest_on_triangle(t, x, y)
                edge = sz - margin
                reach = abs(z - edge) / embankment if embankment > 0 else 0.0
                if d < reach:
                    bound = embankment * d
                    cand = min(max(z, edge - bound), edge + bound)
                    if best is None or abs(cand - z) > abs(best - z):
                        best = cand
            if best is not None:
                target = best
        worst = max(worst, abs(target - z))
        out.append(target)
    return out, worst


def _nearest_on_triangle(tri, x, y):
    """(plan distance from (x, y) to the triangle, surface z at the nearest point)."""
    z = _tri_z(tri, x, y)
    if z is not None:
        return 0.0, z
    best = (math.inf, 0.0)
    for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
        dx, dy = b[0] - a[0], b[1] - a[1]
        l2 = dx * dx + dy * dy
        t = 0.0 if l2 < 1e-12 else max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / l2))
        d = math.hypot(x - a[0] - dx * t, y - a[1] - dy * t)
        if d < best[0]:
            best = (d, a[2] + (b[2] - a[2]) * t)
    return best


def faces_near_roads(faces, roads, junction_list=(), pad=2.0):
    """faces: [(cx, cy, size)] plan centre and largest edge length. True for faces that lie on or next to a
    road (its carriageway + pavements + pad) or a junction circle - the faces to refine before conform().
    roads: resampled centrelines or (centreline, params) pairs."""
    items = []
    for r in roads:
        pts, prm = (r[0], envelope(r[1])) if isinstance(r, tuple) and len(r) == 2 and isinstance(r[1], dict) else (r, DEFAULTS)
        reach = prm["width"] / 2 + prm["pavement"] + pad
        box = (min(p[0] for p in pts) - reach, min(p[1] for p in pts) - reach,
               max(p[0] for p in pts) + reach, max(p[1] for p in pts) + reach)
        items.append((pts, reach, box))
    out = []
    for cx, cy, size in faces:
        hit = any(math.hypot(cx - j["x"], cy - j["y"]) < j["radius"] + pad + size for j in junction_list)
        if not hit:
            for pts, reach, box in items:
                if box[0] - size <= cx <= box[2] + size and box[1] - size <= cy <= box[3] + size:
                    if nearest_on_polyline(pts, cx, cy)[0] < reach + size:
                        hit = True
                        break
        out.append(hit)
    return out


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


# ---- junction layout: kerb returns, corner pavements, give-way markings (V1.2) ------------------------------
def _line_cross(p, d, q, e):
    """Intersection of lines p + s d and q + u e (plan): (s, u) or None when (nearly) parallel."""
    den = d[0] * e[1] - d[1] * e[0]
    if abs(den) < 1e-6:
        return None
    wx, wy = q[0] - p[0], q[1] - p[1]
    return (wx * e[1] - wy * e[0]) / den, (wx * d[1] - wy * d[0]) / den


def _bezier(a, c, b, t):
    if c is None:
        return tuple(a[i] + (b[i] - a[i]) * t for i in range(len(a)))
    u = 1 - t
    return tuple(u * u * a[i] + 2 * u * t * c[i] + t * t * b[i] for i in range(len(a)))


def junction_arms(junction, roads, js=None):
    """The road ends ("arms") leaving a junction. roads: {name: (resampled points, params)}; js: all junctions
    (to cut each road at every junction it has). Returns [{"road", "p" (x, y, z) centreline at the cut,
    "d" outward plan direction, "params"}] sorted counter-clockwise by direction."""
    js = js if js is not None else [junction]
    arms = []
    for name in sorted(junction["roads"]):
        pts, params = roads[name]
        p = dict(DEFAULTS, **params)
        excl = [(x["x"], x["y"], x["radius"]) for x in js if name in x["roads"]]
        keep = segment_keep(pts, excl)
        fr = frames(pts)
        sl = stations(pts)
        for i in range(len(pts)):
            before = i > 0 and keep[i - 1]
            after = i < len(pts) - 1 and keep[i]
            if before == after:
                continue
            q, t, _ = fr[i]
            if math.hypot(q[0] - junction["x"], q[1] - junction["y"]) >= junction["radius"] + 2 * p["step"]:
                continue
            d = t if after else (-t[0], -t[1])
            at = section_at(p, sl[i])                   # the cross-section where the arm is cut
            # pavements relative to the arm's outward direction (an arm leaving backwards swaps the road's sides)
            at["pw_left"], at["pw_right"] = ((at["pavement_left"], at["pavement_right"]) if after
                                             else (at["pavement_right"], at["pavement_left"]))
            arms.append({"road": name, "p": q, "d": d, "params": at})
    arms.sort(key=lambda a: math.atan2(a["d"][1], a["d"][0]))
    return arms


def _arm_section(arm):
    """An arm from road_network.plan carries the road's own parameters ("raw") and its cut station: lay the junction
    out with the cross-section in force there, each pavement on its side of the arm's outward direction."""
    if "raw" not in arm or not (arm["raw"] or {}).get("sections") and "pavement_left" not in (arm["raw"] or {}) \
            and "pavement_right" not in (arm["raw"] or {}):
        return arm
    at = section_at(arm["raw"], arm["s"])
    at["pw_left"], at["pw_right"] = ((at["pavement_left"], at["pavement_right"]) if arm.get("forward", True)
                                     else (at["pavement_right"], at["pavement_left"]))
    return dict(arm, params=at)


def _through_side(a, b, la, radius):
    """Kerb and pavement-back points along the road itself between two arms of the same road (the side of a
    through road opposite the side road), from arm a's kerb point `la` to arm b's; None when the arms carry no
    road points (older callers) or the junction straddles a closed ring's seam."""
    arm_a, arm_b = a["arm"], b["arm"]
    pts, sl = arm_a.get("pts"), arm_a.get("sl")
    if pts is None or sl is None:
        return None
    s_a, s_b = float(arm_a["s"]), float(arm_b["s"])
    s_lo, s_hi = min(s_a, s_b), max(s_a, s_b)
    if s_hi - s_lo > 4.0 * radius:
        return None

    def at(sv):
        k = max(0, min(len(sl) - 2, next((i for i in range(len(sl) - 1) if sl[i + 1] >= sv), len(sl) - 2)))
        f = (sv - sl[k]) / max(1e-9, sl[k + 1] - sl[k])
        return tuple(pts[k][i] + (pts[k + 1][i] - pts[k][i]) * f for i in range(3))
    line = [at(s_lo)] + [p for p, sv in zip(pts, sl) if s_lo + 1e-6 < sv < s_hi - 1e-6] + [at(s_hi)]
    if s_a > s_b:
        line = line[::-1]                                   # from arm a to arm b
    fr = frames(line)
    p0, _, n0 = fr[0]
    sign = 1.0 if (la[0] - p0[0]) * n0[0] + (la[1] - p0[1]) * n0[1] > 0 else -1.0
    half, pw = a["half"], a["pwl"]
    kerb = [(p[0] + n[0] * sign * half, p[1] + n[1] * sign * half) for p, _, n in fr]
    back = [(p[0] + n[0] * sign * (half + pw), p[1] + n[1] * sign * (half + pw)) for p, _, n in fr]
    return kerb, back


def _major_road(arms):
    """The priority road: the widest road passing through (two arms), else the widest; ties by name."""
    count = {}
    for a in arms:
        count[a["road"]] = count.get(a["road"], 0) + 1
    return max(count, key=lambda r: (count[r] >= 2, next(a["params"]["width"] for a in arms if a["road"] == r), r))


def junction_layout(junction, arms, samples=8, drive_side="left", thickness=0.3, lift=0.006):
    """Geometry closing a junction between its arms (from junction_arms):
      * "patch": (verts, faces) asphalt slab from the arm mouths around the kerb returns (closed, fan from the
        junction centre so the crown blends);
      * "corners": (verts, faces, uvs) kerbed pavement returns between neighbouring arms - each a quadratic
        curve tangent to both kerb lines (a straight kerb where the kerbs are in line, e.g. opposite a T);
      * "give_way": (verts, quads) UK-style double broken give-way lines (0.6 m marks, 0.3 m gaps, 0.2 m wide,
        0.3 m apart) across the approach lane of every arm except the major road's (drive_side left = UK);
      * "major": the priority road's name;
      * "surface": the finished top surface as triangles ((x, y, z) x 3), for conform(surfaces=...).
    Returns None for fewer than 2 arms."""
    if len(arms) < 2:
        return None
    arms = [_arm_section(a) for a in arms]
    n_arms = len(arms)
    info = []
    for a in arms:
        p, d, prm = a["p"], a["d"], a["params"]
        n = (-d[1], d[0])
        half = prm["width"] / 2
        edge_z = p[2] - prm["crossfall"] * half
        kerb_z = edge_z + prm["kerb"]
        # V1.4: each side of the arm (relative to its outward direction) keeps its own pavement width
        pwl, pwr = float(prm.get("pw_left", prm["pavement"])), float(prm.get("pw_right", prm["pavement"]))
        info.append({"p": p, "d": d, "n": n, "half": half, "pwl": pwl, "pwr": pwr, "edge_z": edge_z,
                     "kerb_z": kerb_z, "back_zl": kerb_z + prm["pavement_fall"] * pwl,
                     "back_zr": kerb_z + prm["pavement_fall"] * pwr, "road": a["road"], "prm": prm, "arm": a})

    def side(k, sign, extra=0.0):
        i = info[k]
        off = sign * (i["half"] + extra)
        return (i["p"][0] + i["n"][0] * off, i["p"][1] + i["n"][1] * off)

    def control(pa, da, pb, db, centre_r):
        hit = _line_cross(pa, da, pb, db)
        if hit is None:
            return None
        s, u = hit
        c = (pa[0] + da[0] * s, pa[1] + da[1] * s)
        if s > 0.5 or u > 0.5 or math.hypot(c[0] - junction["x"], c[1] - junction["y"]) > 3 * centre_r:
            return None
        return c

    ring = []  # carriageway outline, counter-clockwise: (x, y, z)
    corners_v, corners_f, corners_uv = [], [], []
    surface = []  # finished-surface triangles (for terrain conforming)
    for k in range(n_arms):
        a, b = info[k], info[(k + 1) % n_arms]
        ra, la = side(k, -1), side(k, +1)
        ring.append((ra[0], ra[1], a["edge_z"]))
        ring.append((la[0], la[1], a["edge_z"]))
        rb = side((k + 1) % n_arms, -1)
        lb_back = side(k, +1, a["pwl"])
        rb_back = side((k + 1) % n_arms, -1, b["pwr"])
        # V1.4: the through side of a road passing the junction follows the road itself (a curved major road,
        # e.g. a roundabout's ring, keeps its arc instead of a chord between its two arms)
        through = _through_side(a, b, la, junction["radius"]) if a["road"] == b["road"] else None
        if through is not None:
            kerb_pts, back_pts = through
        else:
            c_kerb = control(la, a["d"], rb, b["d"], junction["radius"])
            c_back = control(lb_back, a["d"], rb_back, b["d"], junction["radius"] + max(a["pwl"], b["pwr"]))
            if c_kerb is None or c_back is None:  # in line (e.g. opposite a T) or degenerate: straight kerb
                c_kerb = c_back = None
            kerb_pts = [_bezier(la, c_kerb, rb, t / samples) for t in range(samples + 1)]
            back_pts = [_bezier(lb_back, c_back, rb_back, t / samples) for t in range(samples + 1)]
        nk = len(kerb_pts) - 1
        for t in range(1, nk):
            z = a["edge_z"] + (b["edge_z"] - a["edge_z"]) * t / nk
            ring.append((kerb_pts[t][0], kerb_pts[t][1], z))
        if min(a["pwl"], b["pwr"]) <= 0:
            continue
        rows = []
        for t in range(nk + 1):
            f = t / nk
            kz = a["kerb_z"] + (b["kerb_z"] - a["kerb_z"]) * f
            bz = a["back_zl"] + (b["back_zr"] - a["back_zl"]) * f
            rows.append([(back_pts[t][0], back_pts[t][1], bz), (kerb_pts[t][0], kerb_pts[t][1], kz)])
        for r0, r1 in zip(rows, rows[1:]):
            surface.append((r0[0], r0[1], r1[1]))
            surface.append((r0[0], r1[1], r1[0]))
        v, fcs, uv = loft(rows, thickness)
        base = len(corners_v)
        corners_v += v
        corners_f += [tuple(i + base for i in f) for f in fcs]
        corners_uv += uv

    # patch: fan from the junction centre (the crown), closed slab
    m = len(ring)
    cz = sum(i["p"][2] for i in info) / n_arms
    verts = [(junction["x"], junction["y"], cz)] + ring + [(junction["x"], junction["y"], cz - thickness)] + \
            [(x, y, z - thickness) for x, y, z in ring]
    faces = []
    for k in range(m):
        a, b = 1 + k, 1 + (k + 1) % m
        surface.append((verts[0], verts[a], verts[b]))
        faces.append((0, a, b))
        faces.append((m + 1, m + 1 + b, m + 1 + a))
        faces.append((a, m + 1 + a, m + 1 + b, b))

    # give-way markings on the minor arms
    major = _major_road(arms)
    gv, gq = [], []
    approach = -1.0 if drive_side == "left" else 1.0
    for i in info:
        if i["road"] == major:
            continue
        half, d, n, p = i["half"], i["d"], i["n"], i["p"]
        fall = i["prm"]["crossfall"]
        for along in (0.15, 0.15 + 0.2 + 0.3):  # two lines, 0.3 m apart (inner edges)
            o = 0.15
            while o + 0.6 <= half - 0.15 + 1e-9:
                base = len(gv)
                for off in (o, o + 0.6):
                    for da in (along, along + 0.2):
                        x = p[0] + n[0] * off * approach + d[0] * da
                        y = p[1] + n[1] * off * approach + d[1] * da
                        gv.append((x, y, p[2] - fall * off + lift))
                gq.append((base, base + 2, base + 3, base + 1) if approach < 0 else (base, base + 1, base + 3, base + 2))
                o += 0.9
    return {"patch": (verts, faces), "corners": (corners_v, corners_f, corners_uv), "give_way": (gv, gq), "major": major,
            "surface": surface}


def loft(rows, thickness, uv_scale=4.0):
    """Closed slab through rows of top points (each row left -> right across, rows along the run): top, both
    sides, bottom (thickness below) and end caps. Returns (vertices, faces, uvs per face corner)."""
    verts, faces, uvs = [], [], []
    m = len(rows[0])
    ring = 2 * m
    idx = []
    along, prev = 0.0, None
    for row in rows:
        mid = tuple(sum(p[i] for p in row) / m for i in range(3))
        if prev is not None:
            along += math.dist(prev[:2], mid[:2])
        prev = mid
        r = []
        for p in row:
            r.append(len(verts))
            verts.append(tuple(p))
        for p in reversed(row):
            r.append(len(verts))
            verts.append((p[0], p[1], p[2] - thickness))
        idx.append((r, along))
    for (ra, va), (rb, vb) in zip(idx, idx[1:]):
        for k in range(ring):
            a, b = ra[k], ra[(k + 1) % ring]
            c, d = rb[(k + 1) % ring], rb[k]
            faces.append((a, d, c, b))
            ua, ub = k / max(1, m - 1), (k + 1) / max(1, m - 1)
            uvs.append(((ua, va / uv_scale), (ua, vb / uv_scale), (ub, vb / uv_scale), (ub, va / uv_scale)))
    faces.append(tuple(reversed(idx[0][0])))
    uvs.append(tuple((0.0, 0.0) for _ in idx[0][0]))
    faces.append(tuple(idx[-1][0]))
    uvs.append(tuple((0.0, 0.0) for _ in idx[-1][0]))
    return verts, faces, uvs


# ---- street furniture (V1.2) ----------------------------------------------------------------------------
def street_furniture(points, params=None, exclusions=(), lamp_spacing=30.0, tree_spacing=15.0, trees=True,
                     lamps=True):
    """Lamp posts and street trees along a resampled centre line: [(kind, x, y, z, yaw_rad)].
    Lamps stand 0.5 m behind the kerb on both sides, staggered (each side every `lamp_spacing`), arm over the
    road; trees stand in the verge 1.5 m behind the pavement every `tree_spacing`, clear of the lamps. Nothing
    is placed inside the junction circles (`exclusions`) or within 3 m of a road end. Heights follow the
    pavement surface (kerb + fall) or the verge (back of the pavement)."""
    p0 = dict(DEFAULTS, **(params or {}))
    if envelope(p0)["pavement"] <= 0:
        return []
    fr = frames(points)
    s = [0.0]
    for a, b in zip(points, points[1:]):
        s.append(s[-1] + math.dist(a[:2], b[:2]))
    total = s[-1]

    def local(d, side):
        """(half width, kerb-top dz, this side's pavement, pavement fall) at station d (V1.4 sections)."""
        q = section_at(p0, d)
        pw = q["pavement_left"] if side > 0 else q["pavement_right"]
        return q["width"] / 2, -q["crossfall"] * q["width"] / 2 + q["kerb"], pw, q["pavement_fall"]

    def at(d):
        i = min(range(len(s) - 1), key=lambda k: abs(s[k] - d) if s[k] <= d <= s[k + 1] else 1e9)
        t = (d - s[i]) / max(1e-9, s[i + 1] - s[i])
        q = tuple(points[i][k] + (points[i + 1][k] - points[i][k]) * t for k in range(3))
        return q, fr[i][1], fr[i][2]

    def clear(x, y):
        return all(math.hypot(x - jx, y - jy) > r + 1.0 for jx, jy, r in exclusions)

    out = []
    placed_lamps = []
    beacons = []
    for c in p0.get("crossings") or []:               # V1.4: Belisha beacons at both ends of every zebra
        if c.get("kind", "zebra") != "zebra":
            continue
        d = float(c["at"]) + float(c.get("width", CROSSING_WIDTH)) / 2 + 0.6
        if not (0.0 <= d <= total):
            continue
        q, t, n = at(d)
        for side in (1, -1):
            half, edge_dz, pw, fall = local(d, side)
            if pw <= 0:
                continue
            off = half + 0.5
            x, y = q[0] + n[0] * off * side, q[1] + n[1] * off * side
            out.append(("beacon", x, y, q[2] + edge_dz + fall * 0.5, 0.0))
            beacons.append((x, y))
    for side in (1, -1) if lamps else ():
        d = 3.0 + (lamp_spacing / 2 if side < 0 else 0.0)
        while d <= total - 3.0:
            q, t, n = at(d)
            half, edge_dz, pw, fall = local(d, side)
            off = half + 0.5
            x, y = q[0] + n[0] * off * side, q[1] + n[1] * off * side
            if pw > 0 and clear(x, y) and all(math.hypot(x - bx, y - by) > 3.0 for bx, by in beacons):
                z = q[2] + edge_dz + fall * 0.5
                yaw = math.atan2(-n[0] * -side, n[1] * -side)  # +Y of the post points at the road
                out.append(("lamp", x, y, z, yaw))
                placed_lamps.append((x, y))
            d += lamp_spacing
    if trees:
        for side in (1, -1):
            d = 3.0 + tree_spacing / 2
            while d <= total - 3.0:
                q, t, n = at(d)
                half, edge_dz, pw, fall = local(d, side)
                off = half + pw + 1.5
                x, y = q[0] + n[0] * off * side, q[1] + n[1] * off * side
                if pw > 0 and clear(x, y) and all(math.hypot(x - lx, y - ly) > 4.0 for lx, ly in placed_lamps + beacons):
                    z = q[2] + edge_dz + fall * pw
                    out.append(("tree", x, y, z, 0.0))
                d += tree_spacing
    return out


# ---- V1.3: validation against the actual triangles (brief §6) ---------------------------------------------
def _bary_z(tri, x, y):
    return _tri_z(tri, x, y)


def protrusions(terrain_tris, surface_tris, tolerance=0.005, cell=4.0, limit=5000):
    """Where the terrain is above a finished road surface. V1.2 checked only terrain vertex heights, so a terrain
    triangle spanning a crown or a kerb could still cut through the road between its vertices (V1.3 defect R06).

    terrain_tris / surface_tris: [((x, y, z), (x, y, z), (x, y, z))] in world metres; surface triangles may include
    the slabs' undersides (only the uppermost surface at each point is tested, whatever the face orientation).
    Tested both ways:
      * every surface triangle's corners, edge midpoints and centroid against the terrain triangle under it;
      * every terrain vertex that lies over a surface triangle against that surface.
    Returns [(x, y, terrain_z, surface_z)] (at most `limit`), worst first."""
    def index(tris):
        grid = {}
        for k, t in enumerate(tris):
            x0 = min(v[0] for v in t); x1 = max(v[0] for v in t)
            y0 = min(v[1] for v in t); y1 = max(v[1] for v in t)
            for gx in range(int(math.floor(x0 / cell)), int(math.floor(x1 / cell)) + 1):
                for gy in range(int(math.floor(y0 / cell)), int(math.floor(y1 / cell)) + 1):
                    grid.setdefault((gx, gy), []).append(k)
        return grid

    def z_at(grid, tris, x, y):
        best = None
        for k in grid.get((int(math.floor(x / cell)), int(math.floor(y / cell))), ()):
            z = _tri_z(tris[k], x, y)
            if z is not None and (best is None or z > best):
                best = z
        return best

    tgrid = index(terrain_tris)
    sgrid = index(surface_tris)
    out = []
    for t in surface_tris:
        a, b, c = t
        samples = [a, b, c, tuple((a[i] + b[i]) / 2 for i in range(3)), tuple((b[i] + c[i]) / 2 for i in range(3)),
                   tuple((c[i] + a[i]) / 2 for i in range(3)), tuple((a[i] + b[i] + c[i]) / 3 for i in range(3))]
        for x, y, z in samples:
            top = z_at(sgrid, surface_tris, x, y)
            if top is not None and z < top - 0.01:
                continue  # a slab's underside: only the uppermost finished surface matters
            tz = z_at(tgrid, terrain_tris, x, y)
            if tz is not None and tz > z + tolerance:
                out.append((x, y, tz, z))
    seen = set()
    for t in terrain_tris:
        for x, y, z in t:
            key = (round(x, 4), round(y, 4))
            if key in seen:
                continue
            seen.add(key)
            sz = z_at(sgrid, surface_tris, x, y)
            if sz is not None and z > sz + tolerance:
                out.append((x, y, z, sz))
    out.sort(key=lambda p: -(p[2] - p[3]))
    return out[:limit]


def conform_base(current, source, last):
    """Non-destructive re-conform (V1.3): per vertex, the height to grade from. A vertex unchanged since the
    last conform (current == last) grades from its surveyed `source` height, so moving or removing a road
    restores the ground it no longer needs; a vertex edited by hand since then grades from its edited height
    (manual sculpting is kept) and that becomes its new source. Returns (base heights, new source heights)."""
    base, new_source = [], []
    for c, s, l in zip(current, source, last):
        if s is None or l is None or abs(c - l) > 1e-4:
            base.append(c)
            new_source.append(c)
        else:
            base.append(s)
            new_source.append(s)
    return base, new_source


def orient_slab_faces(faces_xyz):
    """For a closed slab given as face polygons [[(x, y, z), ...]]: True for faces that must point up (the top
    surface), False for faces that must point down (the underside), None for side walls. Decided by height, not by
    winding (V1.3: junction patches came out of recalc_face_normals with some top faces pointing down)."""
    horiz = []
    for f in faces_xyz:
        if len(f) < 3:
            horiz.append(None)
            continue
        ax, ay = f[1][0] - f[0][0], f[1][1] - f[0][1]
        bx, by = f[2][0] - f[0][0], f[2][1] - f[0][1]
        area = abs(ax * by - ay * bx)
        span = max(abs(p[2] - f[0][2]) for p in f)
        horiz.append(area > 1e-8 and span < 0.5 * math.sqrt(area) + 0.05)
    tris = []
    for k, f in enumerate(faces_xyz):
        if horiz[k]:
            for i in range(1, len(f) - 1):
                tris.append((f[0], f[i], f[i + 1]))
    out = []
    for k, f in enumerate(faces_xyz):
        if not horiz[k]:
            out.append(None)
            continue
        cx = sum(p[0] for p in f) / len(f)
        cy = sum(p[1] for p in f) / len(f)
        cz = sum(p[2] for p in f) / len(f)
        above = any((z := _tri_z(t, cx, cy)) is not None and z > cz + 0.05 for t in tris)
        out.append(not above)
    return out


# ---- V1.4 roundabouts --------------------------------------------------------------------------------------------
ROUNDABOUT = {"diameter": 36.0, "width": 8.0, "footway": 2.0, "apron": 1.5, "segments": 72}


def roundabout_ring(centre, diameter, width, segments=72, start=0.0):
    """Clockwise (UK: traffic circulates clockwise) closed centreline of the circulatory carriageway: radius =
    diameter / 2 - width / 2, starting at angle `start` (radians); the first point is repeated at the end so the road
    network joins the two ends. The central island must keep at least 2 m radius."""
    rc = diameter / 2 - width / 2
    if rc - width / 2 < 2.0:
        raise ValueError(f"a {diameter:g} m roundabout cannot hold an {width:g} m circulatory carriageway and a "
                         "central island (at least 2 m radius)")
    cx, cy, cz = centre
    pts = [(cx + rc * math.cos(start - 2 * math.pi * k / segments), cy + rc * math.sin(start - 2 * math.pi * k / segments),
            cz) for k in range(segments)]
    return pts + [pts[0]]


def ring_start(centre, approach_ends):
    """Angle for the ring's start/end point: the middle of the widest gap between the approaches (the network does
    not make junctions at a road's own ends)."""
    if not approach_ends:
        return 0.0
    angs = sorted(math.atan2(p[1] - centre[1], p[0] - centre[0]) % (2 * math.pi) for p in approach_ends)
    gaps = [((angs[(k + 1) % len(angs)] - angs[k]) % (2 * math.pi) or 2 * math.pi, angs[k]) for k in range(len(angs))]
    gap, a = max(gaps)
    return a + gap / 2


def trim_to_circle(points, centre, radius):
    """An approach polyline cut where it first meets the circle (from its far end), ending on the circle. The end
    nearer the centre is cut. Returns (points, which end was cut "start"/"end") or raises ValueError."""
    cx, cy = centre[0], centre[1]
    d0 = math.hypot(points[0][0] - cx, points[0][1] - cy)
    d1 = math.hypot(points[-1][0] - cx, points[-1][1] - cy)
    end = "end" if d1 < d0 else "start"
    pts = list(points) if end == "end" else list(reversed(points))
    if math.hypot(pts[0][0] - cx, pts[0][1] - cy) <= radius:
        raise ValueError("the approach starts inside the roundabout")
    out = [pts[0]]
    for a, b in zip(pts, pts[1:]):
        da, db = math.hypot(a[0] - cx, a[1] - cy), math.hypot(b[0] - cx, b[1] - cy)
        if db > radius:
            out.append(b)
            continue
        lo, hi = 0.0, 1.0                           # bisection for the crossing point on segment a-b
        for _ in range(60):
            mid = (lo + hi) / 2
            q = tuple(a[i] + (b[i] - a[i]) * mid for i in range(3))
            if math.hypot(q[0] - cx, q[1] - cy) > radius:
                lo = mid
            else:
                hi = mid
        out.append(tuple(a[i] + (b[i] - a[i]) * lo for i in range(3)))
        break
    else:
        raise ValueError("the approach does not reach the roundabout")
    if len(out) < 2 or math.dist(out[0][:2], out[-1][:2]) < 5.0:
        raise ValueError("the approach is too short outside the roundabout")
    return (out if end == "end" else list(reversed(out))), end


def island_mesh(centre, radius, ring_z, kerb=0.15, segments=72):
    """(verts, faces, uvs) of the raised central island: a kerbed disc of `radius` (top `kerb` above the ring)."""
    cx, cy, cz = centre[0], centre[1], ring_z
    verts = [(cx, cy, cz + kerb + 0.05)]
    for k in range(segments):
        a = -2 * math.pi * k / segments
        x, y = cx + radius * math.cos(a), cy + radius * math.sin(a)
        verts.append((x, y, cz + kerb))
        verts.append((x, y, cz - 0.3))
    faces, uvs = [], []
    for k in range(segments):
        t0, t1 = 1 + 2 * k, 1 + 2 * ((k + 1) % segments)
        faces.append((0, t1, t0))
        uvs.append(((cx / 4, cy / 4), (verts[t1][0] / 4, verts[t1][1] / 4), (verts[t0][0] / 4, verts[t0][1] / 4)))
        b0, b1 = t0 + 1, t1 + 1
        faces.append((t0, t1, b1, b0))
        arc = 2 * math.pi * radius / segments
        uvs.append(((k * arc / 2, (kerb + 0.3) / 2), ((k + 1) * arc / 2, (kerb + 0.3) / 2), ((k + 1) * arc / 2, 0.0),
                    (k * arc / 2, 0.0)))
    return verts, faces, uvs

