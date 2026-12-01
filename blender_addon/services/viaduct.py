# SPDX-License-Identifier: GPL-3.0-or-later
"""Masonry viaduct construction (V1.4 brief §20). Pure Python (no bpy): tests/test_viaduct.py.

The transport alignment (railway or road centreline at deck level) is the reference; the viaduct is built beneath
and around it. Geometry is computed in station coordinates (s along the alignment, x across, z up) and mapped onto
the alignment's plan frame, so curved viaducts follow it.

  plan_piers    pier centres along the alignment: regular spacing (span + pier width), explicit overrides, and
                exclusion zones (roads, paths, water) that push a pier to the zone edge - spans become asymmetric
                instead of a pier landing in a road; spans longer than max_span are reported
  span_mesh     one span: spandrel walls (both faces), arch barrel (semicircular or segmental intrados), the
                half piers either side down to the ground, deck and parapets with copings
  clearance     the intrados height above crossings (roads, paths, water) against their required clearance

UVs are in world metres (brick courses never stretch whatever the span, rise or height). This is visual
game-world construction, not structural engineering.
"""
import math

DEFAULTS = {"span": 9.144, "pier_width": 2.0, "deck_width": 8.534, "rise": None, "arch": "semicircular",
            "crown_depth": 1.2, "parapet_height": 1.1, "parapet_thickness": 0.35, "coping": 0.1,
            "brick_repeat": 0.9, "max_span": 25.0, "abutment": 3.0, "samples": 12}


# ---- alignment frames ------------------------------------------------------------------------------------
def _lengths(line):
    out = [0.0]
    for a, b in zip(line, line[1:]):
        out.append(out[-1] + math.dist(a[:2], b[:2]))
    return out


def frame_at(line, s_line, s):
    """(point, tangent (x, y)) at plan distance s along a polyline."""
    s = max(0.0, min(s, s_line[-1]))
    for k in range(len(line) - 1):
        if s_line[k] <= s <= s_line[k + 1] + 1e-12:
            seg = s_line[k + 1] - s_line[k]
            f = 0.0 if seg <= 0 else (s - s_line[k]) / seg
            a, b = line[k], line[k + 1]
            p = tuple(a[j] + (b[j] - a[j]) * f for j in range(3))
            dx, dy = b[0] - a[0], b[1] - a[1]
            L = math.hypot(dx, dy) or 1.0
            return p, (dx / L, dy / L)
    a, b = line[-2], line[-1]
    L = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
    return line[-1], ((b[0] - a[0]) / L, (b[1] - a[1]) / L)


def to_world(line, s_line, s, x, z_rel):
    """Station coordinates -> world: z_rel relative to the alignment (deck) level at s."""
    p, (tx, ty) = frame_at(line, s_line, s)
    nx, ny = ty, -tx                               # +x = right of the direction of travel
    return (p[0] + nx * x, p[1] + ny * x, p[2] + z_rel)


# ---- piers -----------------------------------------------------------------------------------------------
def plan_piers(length, params=None, overrides=None, exclusions=()):
    """Pier centre stations along a viaduct of `length` metres between abutments. overrides: explicit stations
    (used as they are, sorted); exclusions: [(s0, s1)] where no pier may stand. Returns (piers, problems)."""
    p = dict(DEFAULTS, **(params or {}))
    half = p["pier_width"] / 2
    problems = []
    if overrides:
        piers = sorted(float(s) for s in overrides)
        for s in piers:
            for a, b in exclusions:
                if a - half < s < b + half:
                    problems.append(f"pier at {s:.1f} m stands in an exclusion zone {a:.1f}-{b:.1f} m")
    else:
        piers = []
        pitch = p["span"] + p["pier_width"]
        s = p["abutment"] + p["span"] + half
        while s < length - p["abutment"] - half - 0.5 * p["span"]:
            for a, b in exclusions:
                if a - half < s < b + half:
                    s = b + half                     # move it past the zone: the previous span grows
            if s < length - p["abutment"] - half - 0.5 * p["span"]:
                piers.append(round(s, 6))
            s += pitch
    edges = [p["abutment"]] + [x for s in piers for x in (s - half, s + half)] + [length - p["abutment"]]
    for k in range(0, len(edges) - 1, 2):
        clear = edges[k + 1] - edges[k]
        if clear > p["max_span"]:
            problems.append(f"span {k // 2 + 1} is {clear:.1f} m clear, longer than {p['max_span']:.0f} m: add a "
                            "pier or use a steel/concrete span")
        if clear <= 0.5:
            problems.append(f"span {k // 2 + 1} has no opening ({clear:.2f} m): piers overlap")
    return piers, problems


def spans(length, piers, params=None):
    """[(s_start, s_end)] clear openings between abutment faces and pier faces."""
    p = dict(DEFAULTS, **(params or {}))
    half = p["pier_width"] / 2
    faces = [p["abutment"]] + [x for s in piers for x in (s - half, s + half)] + [length - p["abutment"]]
    return [(faces[k], faces[k + 1]) for k in range(0, len(faces) - 1, 2)]


def intrados(s0, s1, rise, kind="semicircular", n=12):
    """[(s, z_above_springing)] of the arch soffit across a clear opening s0..s1."""
    c = s1 - s0
    r_semi = c / 2
    rise = r_semi if (kind == "semicircular" or rise is None) else min(rise, r_semi)
    R = (c * c / 4 + rise * rise) / (2 * rise)      # segmental radius (= c/2 for semicircular)
    mid = (s0 + s1) / 2
    out = []
    for i in range(n + 1):
        s = s0 + c * i / n
        dz = math.sqrt(max(R * R - (s - mid) ** 2, 0.0)) - (R - rise)
        out.append((s, max(dz, 0.0)))
    return out, rise


# ---- meshes ----------------------------------------------------------------------------------------------
class MeshOut:
    def __init__(self):
        self.verts, self.faces, self.uvs, self.slots = [], [], [], []

    def quad(self, pts, uvs, slot):
        base = len(self.verts)
        self.verts += pts
        self.faces.append(tuple(range(base, base + len(pts))))
        self.uvs.append(uvs)
        self.slots.append(slot)


def span_mesh(line, s_line, opening, left_pier, right_pier, ground, params=None):
    """Geometry of one opening and the half piers bounding it.
    opening: (s0, s1) clear opening; left_pier/right_pier: (s_face_outer, s_face) station of the pier half beside
    the opening (outer = pier centre), or None at an abutment; ground(s, x) -> world ground z.
    Returns (MeshOut, info)."""
    p = dict(DEFAULTS, **(params or {}))
    s0, s1 = opening
    rep = p["brick_repeat"]
    w = p["deck_width"] / 2
    deck = lambda s: to_world(line, s_line, s, 0.0, 0.0)[2]                       # noqa: E731
    crown_z = min(deck(s0 + (s1 - s0) * k / 8) for k in range(9)) - p["crown_depth"]
    # a wide opening with a semicircular arch could put its springing below the ground: flatten it to a segmental
    # arch whose springing stays min_pier metres above the higher ground at the opening
    g_high = max(ground(s, x) for s in (s0, s1) for x in (-w, w))
    room = crown_z - (g_high + p.get("min_pier", 1.0))
    want_rise = p["rise"] if p["arch"] == "segmental" and p["rise"] else (s1 - s0) / 2
    flattened = None
    if room < want_rise:
        flattened = max(room, 0.3)
    kind = "segmental" if flattened is not None or p["arch"] == "segmental" else "semicircular"
    arch, rise = intrados(s0, s1, flattened if flattened is not None else p["rise"], kind, p["samples"])
    spring_z = crown_z - rise
    m = MeshOut()

    def wpt(s, x, z_abs):
        q = to_world(line, s_line, s, x, 0.0)
        return (q[0], q[1], z_abs)
    # spandrel walls: between the deck line and the intrados, both faces
    for side in (-1, 1):
        x = side * w
        for (sa, za), (sb, zb) in zip(arch, arch[1:]):
            pts = [wpt(sa, x, spring_z + za), wpt(sb, x, spring_z + zb), wpt(sb, x, deck(sb)), wpt(sa, x, deck(sa))]
            if side < 0:
                pts = pts[::-1]
            uv = [(q_s / rep, q_z / rep) for q_s, q_z in ((sa, spring_z + za), (sb, spring_z + zb), (sb, deck(sb)), (sa, deck(sa)))]
            m.quad(pts, uv[::-1] if side < 0 else uv, "brick")
    # arch barrel (soffit), facing down
    for (sa, za), (sb, zb) in zip(arch, arch[1:]):
        pts = [wpt(sa, -w, spring_z + za), wpt(sb, -w, spring_z + zb), wpt(sb, w, spring_z + zb), wpt(sa, w, spring_z + za)]
        m.quad(pts, [(sa / rep, -w / rep), (sb / rep, -w / rep), (sb / rep, w / rep), (sa / rep, w / rep)], "brick_arch")
    # half piers (or abutment faces) down to the ground
    piers_info = []
    for half, s_face, sign in ((left_pier, s0, -1), (right_pier, s1, 1)):
        if half is None:
            s_out = s_face - sign * 0.01
        else:
            s_out = half
        g = min(ground(s_face, -w), ground(s_face, w), ground(s_out, -w), ground(s_out, w))
        piers_info.append({"station": s_out, "ground_z": g, "height_m": spring_z - g})
        # inner face of the pier (towards the opening), from the ground up to the springing
        pts = [wpt(s_face, -w, g), wpt(s_face, w, g), wpt(s_face, w, spring_z), wpt(s_face, -w, spring_z)]
        if sign > 0:
            pts = pts[::-1]
        m.quad(pts, [(-w / rep, g / rep), (w / rep, g / rep), (w / rep, spring_z / rep), (-w / rep, spring_z / rep)], "brick")
        # pier faces on both sides of the viaduct, ground to deck
        sa, sb = sorted((s_out, s_face))
        for side in (-1, 1):
            x = side * w
            pts = [wpt(sa, x, g), wpt(sb, x, g), wpt(sb, x, deck(sb)), wpt(sa, x, deck(sa))]
            if side < 0:
                pts = pts[::-1]
            m.quad(pts, [(sa / rep, g / rep), (sb / rep, g / rep), (sb / rep, deck(sb) / rep), (sa / rep, deck(sa) / rep)], "brick")
        # spandrel above the pier between the pier face and the pier centre (closes the wall over the pier)
    # deck top (under the track bed) and parapets with copings
    ss = [s for s, _ in arch]
    s_lo = min(left_pier if left_pier is not None else s0, s0)
    s_hi = max(right_pier if right_pier is not None else s1, s1)
    ss = sorted(set([s_lo] + ss + [s_hi]))
    t, h, c = p["parapet_thickness"], p["parapet_height"], p["coping"]
    for sa, sb in zip(ss, ss[1:]):
        m.quad([wpt(sa, -w, deck(sa) - 0.25), wpt(sb, -w, deck(sb) - 0.25), wpt(sb, w, deck(sb) - 0.25), wpt(sa, w, deck(sa) - 0.25)],
               [(sa / rep, -w / rep), (sb / rep, -w / rep), (sb / rep, w / rep), (sa / rep, w / rep)], "brick")
        for side in (-1, 1):
            xo, xi = side * w, side * (w - t)
            for x0, x1, top in ((xo, xo, h - c), (xi, xi, h - c)):
                pts = [wpt(sa, x0, deck(sa)), wpt(sb, x0, deck(sb)), wpt(sb, x1, deck(sb) + top), wpt(sa, x1, deck(sa) + top)]
                if (side < 0) == (x0 == xo):
                    pts = pts[::-1]
                m.quad(pts, [(sa / rep, 0), (sb / rep, 0), (sb / rep, top / rep), (sa / rep, top / rep)], "brick")
            # coping: overhangs the parapet by 25 mm each side
            xa, xb = side * (w + 0.025), side * (w - t - 0.025)
            pts = [wpt(sa, xa, deck(sa) + h), wpt(sb, xa, deck(sb) + h), wpt(sb, xb, deck(sb) + h), wpt(sa, xb, deck(sa) + h)]
            if side > 0:
                pts = pts[::-1]
            m.quad(pts, [(sa, 0), (sb, 0), (sb, 0.5), (sa, 0.5)], "stone_trim")
    info = {"opening": [s0, s1], "clear_span_m": s1 - s0, "rise_m": rise, "crown_z": crown_z, "springing_z": spring_z,
            "piers": piers_info, "arch": kind,
            "note": (f"arch flattened to segmental (rise {rise:.2f} m) to keep the springing above the ground"
                     if flattened is not None else None)}
    return m, info


def clearance(spans_info, crossings):
    """crossings: [{"station", "surface_z", "required_m", "name"}] -> problems (crossing under a pier, or the
    intrados too low above it)."""
    problems = []
    for c in crossings:
        span = next((sp for sp in spans_info if sp["opening"][0] <= c["station"] <= sp["opening"][1]), None)
        if span is None:
            problems.append(f"{c['name']}: no opening at {c['station']:.1f} m (a pier or abutment stands on it)")
            continue
        s0, s1 = span["opening"]
        mid = (s0 + s1) / 2
        half = (s1 - s0) / 2
        rise = span["rise_m"]
        R = (half * half + rise * rise) / (2 * rise)
        dz = math.sqrt(max(R * R - (c["station"] - mid) ** 2, 0.0)) - (R - rise)
        height = span["springing_z"] + max(dz, 0.0) - c["surface_z"]
        if height < c["required_m"]:
            problems.append(f"{c['name']}: {height:.2f} m clearance under the arch at {c['station']:.1f} m, "
                            f"{c['required_m']:.2f} m required")
    return problems


def abutment_mesh(line, s_line, s_from, s_to, end_station, ground, params=None):
    """Solid abutment between stations s_from and s_to (one of them the alignment end `end_station`): side walls
    from the ground to the deck and the end face."""
    p = dict(DEFAULTS, **(params or {}))
    rep, w = p["brick_repeat"], p["deck_width"] / 2
    deck = lambda s: to_world(line, s_line, s, 0.0, 0.0)[2]                       # noqa: E731

    def wpt(s, x, z):
        q = to_world(line, s_line, s, x, 0.0)
        return (q[0], q[1], z)
    m = MeshOut()
    sa, sb = sorted((s_from, s_to))
    g = min(ground(s, x) for s in (sa, sb) for x in (-w, w))
    for side in (-1, 1):
        x = side * w
        pts = [wpt(sa, x, g), wpt(sb, x, g), wpt(sb, x, deck(sb)), wpt(sa, x, deck(sa))]
        m.quad(pts[::-1] if side < 0 else pts, [(sa / rep, g / rep), (sb / rep, g / rep), (sb / rep, deck(sb) / rep),
                                                (sa / rep, deck(sa) / rep)], "brick")
    e = end_station
    pts = [wpt(e, -w, g), wpt(e, w, g), wpt(e, w, deck(e)), wpt(e, -w, deck(e))]
    m.quad(pts if e > sa else pts[::-1], [(-w / rep, g / rep), (w / rep, g / rep), (w / rep, deck(e) / rep),
                                          (-w / rep, deck(e) / rep)], "brick")
    return m
