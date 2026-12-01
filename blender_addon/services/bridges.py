# SPDX-License-Identifier: GPL-3.0-or-later
"""Steel railway bridges and modern concrete road bridges (V1.4 brief §20). Pure Python (no bpy):
tests/test_bridges.py.

Like the masonry viaduct (services/viaduct.py), the transport alignment (railway or road centreline at deck level)
is the reference and the bridge is built beneath and around it, in station coordinates (s along the alignment, x
across, z relative to the deck level at s), so curved and sloping alignments work. Pier planning, exclusion zones
(roads, paths, water crossed) and explicit pier stations are shared with the viaduct.

Families:
  steel_plate    deck girder bridge: ballast/deck plate on two plate girders (I-sections with web stiffeners),
                 cross-girders and X-bracing between the girders; masonry piers and abutments (Victorian railway)
  steel_lattice  through truss: a Warren lattice girder each side (top and bottom chords, diagonals, verticals),
                 cross-girders under the deck, top lateral bracing; masonry piers and abutments
  concrete       modern road bridge: deck slab on a box girder, concrete barriers with a steel rail, expansion
                 joints over every support, columns with crossheads, concrete abutments

Dimensions are configurable modelling defaults (data/infrastructure/dimensions.json lists their status), not
verified standards. UVs are in world metres, so materials keep their physical scale whatever the span. This is
visual game-world construction, not structural engineering.
"""
import math

from . import viaduct as V

FAMILIES = ("steel_plate", "steel_lattice", "concrete")

DEFAULTS = {
    "steel_plate": {"span": 18.0, "pier_width": 2.0, "deck_width": 8.5, "deck_depth": 0.5, "girder_depth": 1.8,
                    "flange": 0.55, "parapet_height": 1.1, "abutment": 4.0, "max_span": 35.0, "supports": "masonry"},
    "steel_lattice": {"span": 30.0, "pier_width": 2.5, "deck_width": 8.5, "deck_depth": 0.6, "truss_height": 5.0,
                      "panel": 3.75, "abutment": 4.0, "max_span": 60.0, "supports": "masonry"},
    "concrete": {"span": 25.0, "pier_width": 1.4, "deck_width": 11.0, "deck_depth": 1.6, "barrier_height": 0.9,
                 "abutment": 4.0, "max_span": 45.0, "supports": "columns"},
}
COMMON = {"brick_repeat": 0.9, "metal_repeat": 1.0, "concrete_repeat": 2.0, "step": 2.0, "min_pier": 0.5}


def params_for(family, params=None):
    if family not in FAMILIES:
        raise ValueError(f"unknown bridge family {family!r} (one of {', '.join(FAMILIES)})")
    p = dict(COMMON, **DEFAULTS[family], family=family)
    p.update({k: v for k, v in (params or {}).items() if v is not None and k != "family"})
    return p


def structure_depth(p):
    """Deck level to the soffit (underside of the structure) - what clearance is measured against."""
    if p["family"] == "steel_plate":
        return p["deck_depth"] + p["girder_depth"]
    if p["family"] == "steel_lattice":
        return p["deck_depth"] + 0.9                     # cross-girders under the deck plate
    return p["deck_depth"]


# ---- geometry helpers (station coordinates -> world) ------------------------------------------------------
def _stations(s0, s1, step):
    n = max(1, int(math.ceil((s1 - s0) / step)))
    return [s0 + (s1 - s0) * k / n for k in range(n + 1)]


def sweep(out, line, s_line, s0, s1, section, slot, rep, step=2.0, caps=True):
    """Extrude a closed cross-section [(x, z_rel)] along the alignment from s0 to s1 (follows plan curves and the
    deck gradient). UVs in world metres: u along the alignment, v around the section."""
    ss = _stations(s0, s1, step)
    rings = [[V.to_world(line, s_line, s, x, z) for x, z in section] for s in ss]
    perim = [0.0]
    for a, b in zip(section, section[1:] + section[:1]):
        perim.append(perim[-1] + math.dist(a, b))
    m = len(section)
    for i in range(len(ss) - 1):
        for k in range(m):
            k2 = (k + 1) % m
            pts = [rings[i][k], rings[i + 1][k], rings[i + 1][k2], rings[i][k2]]
            uvs = [((ss[i] - s0) / rep, perim[k] / rep), ((ss[i + 1] - s0) / rep, perim[k] / rep),
                   ((ss[i + 1] - s0) / rep, perim[k + 1] / rep), ((ss[i] - s0) / rep, perim[k + 1] / rep)]
            out.quad(pts, uvs, slot)
    if caps:
        for ring, rev in ((rings[0], True), (rings[-1], False)):
            pts = list(reversed(ring)) if rev else list(ring)
            sec = list(reversed(section)) if rev else section
            out.quad(pts, [(x / rep, z / rep) for x, z in sec], slot)


def member(out, a, b, w, h, slot, rep):
    """A straight box member between world points a and b with a w x h section (bracing, diagonals, columns)."""
    d = [b[i] - a[i] for i in range(3)]
    L = math.sqrt(sum(c * c for c in d)) or 1e-9
    d = [c / L for c in d]
    ref = (0.0, 0.0, 1.0) if abs(d[2]) < 0.95 else (1.0, 0.0, 0.0)
    side = (d[1] * ref[2] - d[2] * ref[1], d[2] * ref[0] - d[0] * ref[2], d[0] * ref[1] - d[1] * ref[0])
    sl = math.sqrt(sum(c * c for c in side)) or 1e-9
    side = [c / sl for c in side]
    up = (side[1] * d[2] - side[2] * d[1], side[2] * d[0] - side[0] * d[2], side[0] * d[1] - side[1] * d[0])
    corners = []
    for p in (a, b):
        for su, uu in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            corners.append(tuple(p[i] + side[i] * su * w / 2 + up[i] * uu * h / 2 for i in range(3)))
    perim = [0.0, w, w + h, 2 * w + h, 2 * w + 2 * h]
    for k in range(4):
        k2 = (k + 1) % 4
        out.quad([corners[k], corners[4 + k], corners[4 + k2], corners[k2]],
                 [(0, perim[k] / rep), (L / rep, perim[k] / rep), (L / rep, perim[k + 1] / rep),
                  (0, perim[k + 1] / rep)], slot)
    out.quad([corners[3], corners[2], corners[1], corners[0]], [(0, 0), (w / rep, 0), (w / rep, h / rep), (0, h / rep)], slot)
    out.quad([corners[4], corners[5], corners[6], corners[7]], [(0, 0), (w / rep, 0), (w / rep, h / rep), (0, h / rep)], slot)


def block(out, line, s_line, s0, s1, x0, x1, z_bottom_world, z_top_rel, slot, rep):
    """A vertical block (pier, abutment, column) between stations s0..s1 and x0..x1, from a world height at the
    bottom (the ground) up to z_top_rel relative to the deck: brick/concrete courses stay level and to scale."""
    corners = []
    for z_kind in ("bottom", "top"):
        for s, x in ((s0, x0), (s1, x0), (s1, x1), (s0, x1)):
            q = V.to_world(line, s_line, s, x, z_top_rel)
            corners.append((q[0], q[1], z_bottom_world if z_kind == "bottom" else q[2]))
    b, t = corners[:4], corners[4:]
    for k in range(4):
        k2 = (k + 1) % 4
        w = math.dist(b[k][:2], b[k2][:2])
        out.quad([b[k], b[k2], t[k2], t[k]], [(0, b[k][2] / rep), (w / rep, b[k2][2] / rep),
                                              (w / rep, t[k2][2] / rep), (0, t[k][2] / rep)], slot)
    out.quad([t[0], t[1], t[2], t[3]], [(0, 0), ((s1 - s0) / rep, 0), ((s1 - s0) / rep, (x1 - x0) / rep),
                                       (0, (x1 - x0) / rep)], slot)
    out.quad([b[3], b[2], b[1], b[0]], [(0, 0), ((s1 - s0) / rep, 0), ((s1 - s0) / rep, (x1 - x0) / rep),
                                       (0, (x1 - x0) / rep)], slot)


def _i_section(xc, z_top, depth, flange, tf=0.04, tw=0.02):
    """Closed I-girder outline centred on x = xc, top flange at z_top."""
    h, f = depth, flange / 2
    zb = z_top - h
    return [(xc - f, z_top), (xc - f, z_top - tf), (xc - tw / 2, z_top - tf), (xc - tw / 2, zb + tf), (xc - f, zb + tf),
            (xc - f, zb), (xc + f, zb), (xc + f, zb + tf), (xc + tw / 2, zb + tf), (xc + tw / 2, z_top - tf),
            (xc + f, z_top - tf), (xc + f, z_top)]


# ---- spans -------------------------------------------------------------------------------------------------
def span_mesh(line, s_line, s0, s1, params):
    """The superstructure of one span between support centre lines s0 and s1. Returns (MeshOut, info)."""
    p = params
    out = V.MeshOut()
    W = p["deck_width"] / 2
    mrep, crep = p["metal_repeat"], p["concrete_repeat"]
    fam = p["family"]
    if fam == "steel_plate":
        dd, gd = p["deck_depth"], p["girder_depth"]
        sweep(out, line, s_line, s0, s1, [(-W, -dd), (W, -dd), (W, 0.0), (-W, 0.0)], "steel", mrep)    # deck plate
        gx = W - 0.9
        for xc in (-gx, gx):
            sweep(out, line, s_line, s0, s1, _i_section(xc, -dd, gd, p["flange"]), "steel", mrep)
            for s in _stations(s0 + 0.75, s1 - 0.75, 1.5):                                         # web stiffeners
                for side in (-1, 1):
                    a = V.to_world(line, s_line, s, xc + side * 0.06, -dd - 0.04)
                    b = V.to_world(line, s_line, s, xc + side * 0.06, -dd - gd + 0.04)
                    member(out, a, b, 0.08, 0.02, "steel", mrep)
        for s in _stations(s0 + 0.5, s1 - 0.5, 2.5):                                                # cross-girders
            a, b = V.to_world(line, s_line, s, -gx, -dd - 0.3), V.to_world(line, s_line, s, gx, -dd - 0.3)
            member(out, a, b, 0.25, 0.5, "steel", mrep)
        bays = _stations(s0 + 0.5, s1 - 0.5, 5.0)
        for sa, sb in zip(bays, bays[1:]):                                                          # X-bracing
            for (xa, za), (xb, zb) in (((-gx, -dd - 0.6), (gx, -dd - gd + 0.2)), ((-gx, -dd - gd + 0.2), (gx, -dd - 0.6))):
                member(out, V.to_world(line, s_line, sa, xa, za), V.to_world(line, s_line, sb, xb, zb), 0.12, 0.12,
                       "steel", mrep)
        for side in (-1, 1):                                                                        # steel parapets
            xa, xb = sorted((side * W, side * (W - 0.1)))
            h = p["parapet_height"]
            sweep(out, line, s_line, s0, s1, [(xa, 0.0), (xb, 0.0), (xb, h), (xa, h)], "steel", mrep)
        soffit = dd + gd
    elif fam == "steel_lattice":
        dd, th, panel = p["deck_depth"], p["truss_height"], p["panel"]
        tx = W + 0.4
        sweep(out, line, s_line, s0, s1, [(-W, -dd), (W, -dd), (W, 0.0), (-W, 0.0)], "steel", mrep)    # deck
        n = max(2, int(round((s1 - s0) / panel)))
        nodes = [s0 + (s1 - s0) * k / n for k in range(n + 1)]
        bottom, top = -dd - 0.2, -dd - 0.2 + th
        for side in (-1, 1):
            x = side * tx
            for z in (bottom, top):                                                             # chords
                sweep(out, line, s_line, nodes[0] if z == bottom else nodes[1], nodes[-1] if z == bottom else nodes[-2],
                      [(x - 0.25, z - 0.2), (x + 0.25, z - 0.2), (x + 0.25, z + 0.2), (x - 0.25, z + 0.2)], "steel",
                      mrep, step=panel)
            for k in range(n):                                                                  # Warren diagonals
                a_s, b_s = nodes[k], nodes[k + 1]
                if k == 0:
                    a, b = V.to_world(line, s_line, a_s, x, bottom), V.to_world(line, s_line, b_s, x, top)
                elif k == n - 1:
                    a, b = V.to_world(line, s_line, a_s, x, top), V.to_world(line, s_line, b_s, x, bottom)
                elif k % 2:
                    a, b = V.to_world(line, s_line, a_s, x, top), V.to_world(line, s_line, b_s, x, bottom)
                else:
                    a, b = V.to_world(line, s_line, a_s, x, bottom), V.to_world(line, s_line, b_s, x, top)
                member(out, a, b, 0.3, 0.3, "steel", mrep)
            for k in range(1, n):                                                               # verticals
                member(out, V.to_world(line, s_line, nodes[k], x, bottom), V.to_world(line, s_line, nodes[k], x, top),
                       0.2, 0.2, "steel", mrep)
        for k in range(n + 1):                                                                  # cross-girders
            s = nodes[k]
            member(out, V.to_world(line, s_line, s, -tx, bottom), V.to_world(line, s_line, s, tx, bottom), 0.3, 0.7,
                   "steel", mrep)
        for k in range(1, n - 1):                                                               # top bracing
            member(out, V.to_world(line, s_line, nodes[k], -tx, top), V.to_world(line, s_line, nodes[k], tx, top),
                   0.2, 0.3, "steel", mrep)
            member(out, V.to_world(line, s_line, nodes[k], -tx, top), V.to_world(line, s_line, nodes[k + 1], tx, top),
                   0.12, 0.12, "steel", mrep)
        soffit = dd + 0.9
    else:                                                                                       # concrete
        dd = p["deck_depth"]
        slab = 0.3
        bw = W * 0.55
        sweep(out, line, s_line, s0, s1, [(-W, -slab), (-bw, -slab), (-bw * 0.8, -dd), (bw * 0.8, -dd), (bw, -slab),
                                          (W, -slab), (W, 0.0), (-W, 0.0)], "concrete", crep)
        bh = p["barrier_height"]
        for side in (-1, 1):                                                                    # barriers + rail
            x0, x1 = side * W, side * (W - 0.5)
            sec = [(x0, 0.0), (x1, 0.0), (side * (W - 0.35), 0.25), (side * (W - 0.2), bh), (x0, bh)]
            if side > 0:
                sec = sec[::-1]                                                                 # counter-clockwise
            sweep(out, line, s_line, s0, s1, sec, "concrete", crep)
            sweep(out, line, s_line, s0, s1, [(side * (W - 0.15) - 0.05, bh + 0.15), (side * (W - 0.15) + 0.05, bh + 0.15),
                                              (side * (W - 0.15) + 0.05, bh + 0.25), (side * (W - 0.15) - 0.05, bh + 0.25)],
                  "steel", mrep)
        for s in (s0, s1):                                                                      # expansion joints
            a, b = max(s0, s - 0.06), min(s1, s + 0.06)                                         # closed thin strips
            sweep(out, line, s_line, a, b, [(-W + 0.5, 0.0), (W - 0.5, 0.0), (W - 0.5, 0.008), (-W + 0.5, 0.008)],
                  "joint", mrep, step=1.0)
        soffit = dd
    info = {"opening": [s0, s1], "span_m": s1 - s0, "soffit_rel": -soffit}
    return out, info


def supports_mesh(line, s_line, s, ground, params, abutment_side=None):
    """A pier (masonry, or columns with a crosshead) at station s: from the ground up to the soffit. Returns
    (MeshOut, info)."""
    p = params
    out = V.MeshOut()
    W = p["deck_width"] / 2
    top = -structure_depth(p)
    half = p["pier_width"] / 2
    g = min(ground(s + d, x) for d in (-half, 0.0, half) for x in (-W, 0.0, W))
    deck_z = V.to_world(line, s_line, s, 0.0, 0.0)[2]
    height = deck_z + top - g
    if p["supports"] == "columns":
        cap_d = 1.0
        block(out, line, s_line, s - half, s + half, -W + 0.5, W - 0.5, deck_z + top - cap_d, top, "concrete",
              p["concrete_repeat"])
        n = 2 if p["deck_width"] > 9 else 1
        xs = [0.0] if n == 1 else [-W * 0.45, W * 0.45]
        for x in xs:
            block(out, line, s_line, s - half * 0.8, s + half * 0.8, x - 0.6, x + 0.6, g - 0.5, top - cap_d, "concrete",
                  p["concrete_repeat"])
    else:
        block(out, line, s_line, s - half, s + half, -W - 0.5, W + 0.5, g - 0.5, top - 0.3, "brick", p["brick_repeat"])
        block(out, line, s_line, s - half - 0.1, s + half + 0.1, -W - 0.6, W + 0.6, deck_z + top - 0.3, top,
              "stone_trim", 0.6)                                                                # bearing pad / cap
    return out, {"station": s, "ground_z": g, "height_m": height}


def abutment(line, s_line, s_from, s_to, ground, params):
    """Abutment block from s_from to s_to (the end of the bridge), from the ground up to the deck."""
    p = params
    out = V.MeshOut()
    W = p["deck_width"] / 2
    masonry = p["family"] != "concrete"
    g = min(ground(s, x) for s in (s_from, s_to) for x in (-W, W))
    slot, rep = ("brick", p["brick_repeat"]) if masonry else ("concrete", p["concrete_repeat"])
    block(out, line, s_line, s_from, s_to, -W - 0.8, W + 0.8, g - 0.5, -0.05, slot, rep)
    if masonry:
        block(out, line, s_line, s_from, s_to, -W - 0.9, W + 0.9, V.to_world(line, s_line, s_from, 0, -0.35)[2],
              -0.05, "stone_trim", 0.6)
    return out


def clearance(infos, crossings, line, s_line):
    """crossings [{"station", "surface_z", "required_m", "name"}] -> problems (a crossing under a support, or the
    soffit too low above it)."""
    problems = []
    for c in crossings:
        span = next((i for i in infos if i["opening"][0] <= c["station"] <= i["opening"][1]), None)
        if span is None:
            problems.append(f"{c['name']}: no opening at {c['station']:.1f} m (a support stands on it)")
            continue
        soffit = V.to_world(line, s_line, c["station"], 0.0, span["soffit_rel"])[2]
        h = soffit - c["surface_z"]
        if h < c["required_m"]:
            problems.append(f"{c['name']}: {h:.2f} m clearance under the deck at {c['station']:.1f} m, "
                            f"{c['required_m']:.2f} m required")
    return problems


def plan(length, params, overrides=None, exclusions=()):
    """Pier stations and openings (support centre to support centre, abutment faces at the ends) for a bridge of
    `length`. Returns (piers, openings, problems)."""
    p = params
    vp = {"span": p["span"], "pier_width": p["pier_width"], "abutment": p["abutment"], "max_span": p["max_span"]}
    piers, problems = V.plan_piers(length, vp, overrides, exclusions)
    problems = [x.replace("add a pier or use a steel/concrete span", "add a pier or choose a longer-span family")
                for x in problems]
    edges = [p["abutment"]] + list(piers) + [length - p["abutment"]]
    return piers, list(zip(edges, edges[1:])), problems
