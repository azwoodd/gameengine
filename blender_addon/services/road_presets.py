# SPDX-License-Identifier: GPL-3.0-or-later
"""UK road presets and markings (V1.3, brief §7). Pure Python (no bpy): tests/test_road_presets.py.

Cross-section presets give a starting point per street type; every value stays editable per road. Markings are
NOT applied to every road: each preset chooses its centre/lane/edge lines, each side has its own kerb marking
(none / single or double yellow / bus lane / cycle lane / parking bays), and arc-length ranges override a side
locally ("double yellow from 0 to 15 m on the left").

Dimensions come from data/road_markings_uk.json. They are PROVISIONAL - the Traffic Signs Manual Chapter 5 could
not be fetched from the build environment (docs/v1.3/DEFECTS.md R07) - and are read from that table so a
correction is a data edit. Preset widths are design starting points in the range of Manual for Streets /
DMRB practice, likewise to be verified.
"""
import json
import math
from pathlib import Path

FALLBACK_LINES = {
    "centre": {"width": 0.10, "mark": 4.0, "gap": 8.0, "colour": "white"},
    "hazard": {"width": 0.15, "mark": 6.0, "gap": 2.0, "colour": "white"},
    "lane": {"width": 0.10, "mark": 3.0, "gap": 9.0, "colour": "white"},
    "solid": {"width": 0.10, "mark": 0.0, "gap": 0.0, "colour": "white"},
    "edge": {"width": 0.10, "mark": 0.0, "gap": 0.0, "colour": "white", "inset": 0.30},
    "single_yellow": {"width": 0.075, "kerb_offset": 0.25, "colour": "yellow"},
    "double_yellow": {"width": 0.075, "spacing": 0.075, "kerb_offset": 0.25, "colour": "yellow"},
    "bus_lane": {"width": 0.25, "mark": 0.0, "gap": 0.0, "colour": "white", "lane_width": 3.0},
    "cycle_lane": {"width": 0.15, "mark": 0.0, "gap": 0.0, "colour": "white", "lane_width": 1.5},
    "cycle_lane_advisory": {"width": 0.10, "mark": 1.0, "gap": 1.0, "colour": "white", "lane_width": 1.5},
    "parking_bay": {"width": 0.05, "bay_width": 2.0, "colour": "white"},
    "give_way": {"width": 0.2, "mark": 0.6, "gap": 0.3, "spacing": 0.3, "colour": "white"},
    "zebra_stripe": {"width": 0.5, "gap": 0.5, "colour": "white"},
    "zigzag": {"width": 0.1, "mark": 2.0, "count": 8, "amplitude": 0.25, "kerb_offset": 0.25, "colour": "white"},
}
SIDE_MARKINGS = ("none", "single_yellow", "double_yellow", "bus_lane", "cycle_lane", "cycle_lane_advisory",
                 "parking_bay")
CENTRE_STYLES = ("none", "centre", "hazard", "solid")

# Starting points per street type (metres; carriageway width includes a central reservation when present).
PRESETS = {
    "residential": {"label": "Residential street", "width": 5.5, "pavement": 2.0, "kerb": 0.125, "lanes": 2,
                    "centre": "none", "edges": False, "surface": "asphalt"},
    "narrow_urban": {"label": "Narrow urban street", "width": 4.8, "pavement": 1.5, "kerb": 0.125, "lanes": 2,
                     "centre": "none", "edges": False, "surface": "asphalt"},
    "rural": {"label": "Rural road", "width": 6.0, "pavement": 0.0, "kerb": 0.0, "lanes": 2, "centre": "centre",
              "edges": True, "surface": "asphalt"},
    "main": {"label": "Main road", "width": 7.3, "pavement": 2.5, "kerb": 0.125, "lanes": 2, "centre": "centre",
             "edges": False, "surface": "asphalt"},
    "dual_carriageway": {"label": "Dual carriageway", "width": 2 * 7.3 + 2.5, "reservation": 2.5, "pavement": 2.0,
                         "kerb": 0.125, "lanes": 4, "centre": "none", "edges": True, "surface": "asphalt"},
    "one_way": {"label": "One-way street", "width": 6.0, "pavement": 2.0, "kerb": 0.125, "lanes": 2, "oneway": True,
                "centre": "none", "edges": False, "surface": "asphalt"},
    "service": {"label": "Service road", "width": 4.8, "pavement": 0.0, "kerb": 0.0, "lanes": 2, "centre": "none",
                "edges": False, "surface": "asphalt"},
    "alleyway": {"label": "Alleyway", "width": 3.0, "pavement": 0.0, "kerb": 0.0, "lanes": 1, "oneway": True,
                 "centre": "none", "edges": False, "surface": "concrete"},
    "cycle_route": {"label": "Cycle route", "width": 3.0, "pavement": 0.0, "kerb": 0.0, "lanes": 0, "centre": "lane",
                    "edges": False, "surface": "asphalt", "drive": False},
    "pedestrian_area": {"label": "Pedestrian area", "width": 6.0, "pavement": 0.0, "kerb": 0.0, "crossfall": 0.01,
                        "lanes": 0, "centre": "none", "edges": False, "surface": "pavement", "drive": False},
}
# Which road class (data/roads/engineering.json) a road built from a preset is audited against: its minimum width,
# turning radius and gradient.
AUDIT_CLASS = {"residential": "residential", "narrow_urban": "living_street", "rural": "unclassified",
               "main": "primary", "dual_carriageway": "trunk", "one_way": "residential", "service": "service",
               "alleyway": "alley", "cycle_route": "cycleway", "pedestrian_area": "pedestrian"}


def audit_class(preset):
    return AUDIT_CLASS.get(preset, "residential")


PRESET_KEYS = ("width", "pavement", "kerb", "crossfall", "reservation", "lanes", "oneway", "centre", "edges",
               "surface", "drive")


def load_table(engine_dir=None):
    """Line dimensions: data/road_markings_uk.json under the engine, else the built-in copy."""
    lines = {k: dict(v) for k, v in FALLBACK_LINES.items()}
    status = "built-in provisional values"
    if engine_dir:
        path = Path(engine_dir) / "data" / "road_markings_uk.json"
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
            for k, v in doc.get("lines", {}).items():
                lines.setdefault(k, {}).update(v)
            status = doc.get("status", status)
        except (OSError, ValueError):
            pass
    return lines, status


def preset_params(name):
    """Road parameters for a preset (only the cross-section and marking keys)."""
    p = PRESETS[name]
    return {k: p[k] for k in PRESET_KEYS if k in p} | {"preset": name}


def _frames(points):
    out = []
    n = len(points)
    for i, p in enumerate(points):
        a, b = points[max(0, i - 1)], points[min(n - 1, i + 1)]
        tx, ty = b[0] - a[0], b[1] - a[1]
        ln = math.hypot(tx, ty) or 1.0
        out.append((p, (-ty / ln, tx / ln)))
    return out


def _arc(points):
    s = [0.0]
    for a, b in zip(points, points[1:]):
        s.append(s[-1] + math.dist(a[:2], b[:2]))
    return s


def _line(out, points, s_abs, offset, width, intervals, surface_dz, lift=0.006, half_at=None):
    """Quads for a line `width` wide at lateral `offset`, over absolute arc-length intervals, lying on the
    road surface (surface_dz(offset, half) gives the height relative to the centreline point). V1.4: `offset`
    may be a function of the local half width (half_at(s)), so lines follow width transitions."""
    fr = _frames(points)
    verts, quads = out
    for a, b in intervals:
        idx = [i for i, s in enumerate(s_abs) if a - 1e-6 <= s <= b + 1e-6]
        # interpolate exact ends
        rows = []
        for s_target in [a] + [s_abs[i] for i in idx if a + 1e-6 < s_abs[i] < b - 1e-6] + [b]:
            k = max(0, min(len(s_abs) - 2, next((i for i in range(len(s_abs) - 1) if s_abs[i + 1] >= s_target), len(s_abs) - 2)))
            seg = s_abs[k + 1] - s_abs[k]
            t = 0.0 if seg < 1e-9 else (s_target - s_abs[k]) / seg
            p = tuple(points[k][j] + (points[k + 1][j] - points[k][j]) * t for j in range(3))
            n0, n1 = fr[k][1], fr[k + 1][1]
            n = (n0[0] + (n1[0] - n0[0]) * t, n0[1] + (n1[1] - n0[1]) * t)
            ln = math.hypot(*n) or 1.0
            rows.append((p, (n[0] / ln, n[1] / ln), s_target))
        if len(rows) < 2 or b - a < 0.05:
            continue
        base = len(verts)
        for p, n, st in rows:
            h = half_at(st) if half_at else None
            centre = offset(h) if callable(offset) else offset
            for side in (-0.5, 0.5):
                o = centre + side * width
                verts.append((p[0] + n[0] * o, p[1] + n[1] * o, p[2] + surface_dz(o, h) + lift))
        for k in range(len(rows) - 1):
            q = base + 2 * k
            quads.append((q, q + 2, q + 3, q + 1))


def _segment(out, points, s_abs, a, b, width, surface_dz, half_at=None, lift=0.006):
    """One straight paint segment from (s_a, offset_a) to (s_b, offset_b) - offsets may be functions of the local
    half width - `width` wide (zig-zag marks)."""
    fr = _frames(points)

    def at(s, offset):
        k = max(0, min(len(s_abs) - 2, next((i for i in range(len(s_abs) - 1) if s_abs[i + 1] >= s), len(s_abs) - 2)))
        seg = s_abs[k + 1] - s_abs[k]
        t = 0.0 if seg < 1e-9 else max(0.0, min(1.0, (s - s_abs[k]) / seg))
        p = tuple(points[k][j] + (points[k + 1][j] - points[k][j]) * t for j in range(3))
        n0, n1 = fr[k][1], fr[k + 1][1]
        n = (n0[0] + (n1[0] - n0[0]) * t, n0[1] + (n1[1] - n0[1]) * t)
        ln = math.hypot(*n) or 1.0
        n = (n[0] / ln, n[1] / ln)
        h = half_at(s) if half_at else None
        o = offset(h) if callable(offset) else offset
        return p, n, o, h
    verts, quads = out
    pa, na, oa, ha = at(*a)
    pb, nb, ob, hb = at(*b)
    base = len(verts)
    for p, n, o, h in ((pa, na, oa, ha), (pb, nb, ob, hb)):
        for side in (-0.5, 0.5):
            q = o + side * width
            verts.append((p[0] + n[0] * q, p[1] + n[1] * q, p[2] + surface_dz(q, h) + lift))
    quads.append((base, base + 2, base + 3, base + 1))


def _cut(intervals, holes):
    """Intervals with the holes removed."""
    out = []
    for a, b in intervals:
        pieces = [(a, b)]
        for h0, h1 in holes:
            nxt = []
            for x, y in pieces:
                if h1 <= x or h0 >= y:
                    nxt.append((x, y))
                    continue
                if x < h0:
                    nxt.append((x, h0))
                if h1 < y:
                    nxt.append((h1, y))
            pieces = nxt
        out += [(x, y) for x, y in pieces if y - x > 0.05]
    return out


def crossing_zone(c, lines):
    """(start, end) of a zebra crossing's controlled area: the crossing, the give-way lines and the zig-zags."""
    zz = lines["zigzag"]
    half = float(c.get("width", 3.2)) / 2
    reach = half + 1.0 + 0.5 + zz["count"] * zz["mark"]
    return float(c["at"]) - reach, float(c["at"]) + reach


def _dashes(s0, s1, mark, gap, phase=0.0):
    if mark <= 0:
        return [(s0, s1)]
    out, s = [], s0 - (s0 - phase) % (mark + gap)
    while s < s1:
        a, b = max(s0, s), min(s1, s + mark)
        if b - a > 0.05:
            out.append((a, b))
        s += mark + gap
    return out


def side_marking_at(params, side, s_mid):
    """Kerb-side marking in force at arc length s_mid: the last range covering it, else the side's default."""
    kind = params.get("left_kerb" if side > 0 else "right_kerb", "none")
    for r in params.get("ranges", []):
        if r.get("side") in ("both", "left" if side > 0 else "right") and r["from"] <= s_mid <= r["to"]:
            kind = r["kind"]
    return kind


def markings(points, params, lines, s_offset=0.0, s_total=None, section=None):
    """{"white": (verts, quads), "yellow": (verts, quads)} for one road span. points: the span's centreline;
    s_offset: arc length of the span start along the whole road (ranges and dash phase are road-wide).
    section (V1.4): function station -> road parameters in force there (width transitions): edge, lane and
    kerb-side lines follow the local width, and lane lines change where the lane count changes."""
    fall = params.get("crossfall", 0.025)
    res = params.get("reservation", 0.0)
    half0 = params["width"] / 2

    def half_at(st):
        return section(st)["width"] / 2 if section else half0

    def surface_dz(o, h):
        return -fall * min(abs(o), h if h is not None else half0)

    out = {"white": ([], []), "yellow": ([], [])}
    s_local = _arc(points)
    s_abs = [s + s_offset for s in s_local]
    s0, s1 = s_abs[0], s_abs[-1]
    oneway = bool(params.get("oneway"))

    crossings = [c for c in params.get("crossings") or [] if c.get("kind", "zebra") == "zebra"]
    holes = [crossing_zone(c, lines) for c in crossings]

    def put(colour, offset, spec, intervals, clip=True):
        if clip and holes:                  # V1.4: no other lines inside a zebra's zig-zag area
            intervals = _cut(intervals, holes)
        _line(out[colour], points, s_abs, offset, spec["width"], intervals, surface_dz, half_at=half_at)

    def clip(intervals, a, b):
        return [(max(x, a), min(y, b)) for x, y in intervals if min(y, b) - max(x, a) > 0.05]

    # pieces of constant lane count (sections may change it)
    cuts = {s0, s1}
    for sec in params.get("sections") or []:
        for c in (float(sec["s"]), float(sec["s"]) + float(sec.get("taper", params.get("taper", 15.0)))):
            if s0 < c < s1:
                cuts.add(c)
    cuts = sorted(cuts)
    pieces = [(a, b, int((section((a + b) / 2) if section else params).get("lanes", 2))) for a, b in zip(cuts, cuts[1:])]
    lane_dash = (lines["lane"]["mark"], lines["lane"]["gap"])

    centre = params.get("centre", "centre")
    if res > 0:  # dual carriageway: solid inner edges along the reservation, lane lines per carriageway
        for sign in (1, -1):
            inner = sign * (res / 2 + lines["edge"].get("inset", 0.3))
            put("white", inner, lines["edge"], [(s0, s1)])
            for a, b, lanes in pieces:
                n = max(1, lanes // 2)
                for k in range(1, n):
                    put("white", (lambda h, sg=sign, kk=k, nn=n: sg * (res / 2 + (h - res / 2) * kk / nn)),
                        lines["lane"], clip(_dashes(s0, s1, *lane_dash), a, b))
    elif centre != "none" and not oneway:
        spec = lines[centre]
        put("white", 0.0, spec, _dashes(s0, s1, spec.get("mark", 0.0), spec.get("gap", 0.0)))
    elif centre != "none" and params.get("lanes", 2) == 0:  # cycle route: a dashed centre divider
        spec = lines[centre]
        put("white", 0.0, spec, _dashes(s0, s1, spec.get("mark", 0.0), spec.get("gap", 0.0)))
    for a, b, lanes in pieces:
        if oneway and lanes > 1 and res <= 0:
            for k in range(1, lanes):
                put("white", (lambda h, kk=k, nn=lanes: -h + 2 * h * kk / nn), lines["lane"],
                    clip(_dashes(s0, s1, *lane_dash), a, b))
        elif lanes > 2 and res <= 0 and not oneway:
            per = lanes // 2
            for sign in (1, -1):
                for k in range(1, per):
                    put("white", (lambda h, sg=sign, kk=k, pp=per: sg * h * kk / pp), lines["lane"],
                        clip(_dashes(s0, s1, *lane_dash), a, b))
    if params.get("edges", "preset" not in params):  # roads made before presets (V1.2) keep their edge lines
        inset = lines["edge"].get("inset", 0.3)
        for sign in (1, -1):
            put("white", (lambda h, sg=sign: sg * (h - inset)), lines["edge"], [(s0, s1)])
    # kerb-side markings, piecewise along the road (ranges override the side default)
    cuts = sorted({s0, s1} | {r[k] for r in params.get("ranges", []) for k in ("from", "to") if s0 < r[k] < s1})
    for side in (1, -1):
        for a, b in zip(cuts, cuts[1:]):
            kind = side_marking_at(params, side, (a + b) / 2)
            if kind == "none":
                continue
            spec = lines[kind]
            if kind in ("single_yellow", "double_yellow"):
                ko = spec.get("kerb_offset", 0.25)
                put("yellow", (lambda h, sg=side: sg * (h - ko)), spec, [(a, b)])
                if kind == "double_yellow":
                    gap = spec["width"] + spec.get("spacing", 0.075)
                    put("yellow", (lambda h, sg=side: sg * (h - ko - gap)), spec, [(a, b)])
            elif kind in ("bus_lane", "cycle_lane", "cycle_lane_advisory"):
                lw = spec.get("lane_width", 1.5)
                put("white", (lambda h, sg=side: sg * (h - lw)), spec, _dashes(a, b, spec.get("mark", 0.0), spec.get("gap", 0.0)))
            elif kind == "parking_bay":
                bw = spec.get("bay_width", 2.0)
                put("white", (lambda h, sg=side: sg * (h - bw)), spec, [(a, b)])
    # V1.4 zebra crossings: stripes, give-way lines and zig-zags (dimensions from the provisional TSM table)
    zs, gw, zz = lines["zebra_stripe"], lines["give_way"], lines["zigzag"]
    for c in crossings:
        at, half_c = float(c["at"]), float(c.get("width", 3.2)) / 2
        if not (s0 - half_c <= at <= s1 + half_c):
            continue
        h = half_at(at)
        pitch = zs["width"] + zs["gap"]
        n = max(1, int((2 * h - 0.3) // pitch + (1 if (2 * h - 0.3) % pitch >= zs["width"] else 0)))
        first = -(n * pitch - zs["gap"]) / 2 + zs["width"] / 2
        for k in range(n):
            put("white", first + k * pitch, zs, [(at - half_c, at + half_c)], clip=False)
        # give-way lines across the approach lanes (drive on the left: +s traffic uses the left half)
        for sline, lo, hi in ((at - half_c - 1.0, 0.0 if not oneway else -1.0, 1.0),
                              (at + half_c + 1.0, -1.0, 0.0)):
            if oneway and sline > at:
                continue
            for x0, x1 in _dashes(lo * h, hi * h, gw["mark"], gw["gap"], phase=lo * h):
                put("white", (x0 + x1) / 2, {"width": x1 - x0}, [(sline - gw["width"] / 2, sline + gw["width"] / 2)],
                    clip=False)
        # zig-zags along both kerbs (and the centre of a two-way road), on both approaches
        bases = [lambda hh: hh - zz["kerb_offset"] - zz["amplitude"], lambda hh: -(hh - zz["kerb_offset"] - zz["amplitude"])]
        if not oneway:
            bases.append(lambda hh: 0.0)
        for direction in (-1, 1):
            start = at + direction * (half_c + 1.5)
            for base in bases:
                for k in range(zz["count"]):
                    sa = start + direction * k * zz["mark"]
                    sb = sa + direction * zz["mark"]
                    amp = zz["amplitude"] * (1 if k % 2 == 0 else -1)
                    _segment(out["white"], points, s_abs,
                             (sa, lambda hh, b=base, a=amp: b(hh) + a), (sb, lambda hh, b=base, a=amp: b(hh) - a),
                             zz["width"], surface_dz, half_at)
    return out


def feature_lanes(params, highway_lanes):
    """Lanes published for traffic: a preset that is not for cars publishes 0."""
    if params.get("drive") is False:
        return 0
    return highway_lanes
