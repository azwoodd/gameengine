# SPDX-License-Identifier: GPL-3.0-or-later
"""Canal and retaining walls with terrain integration (V1.4 brief §21-§22). Pure Python (no bpy):
tests/test_walls.py.

A wall follows a bank curve at coping-underside level. The water (or low) side is `water_side` ("left"/"right" of
the curve direction); the wall's water face stands on the bank line, its back face `thickness` metres into the
bank. Heights per point: from the authored bed (water level - depth) up to the coping. The towpath runs behind
the coping.

Terrain integration is exact rather than vertex-snapped: the terrain mesh is cut along the wall's water-face and
back-face lines (so no terrain triangle spans the wall), then every terrain vertex is graded by which zone it is in:

  water     between the canal centre and the water face -> the bed (LiDAR does not see submerged geometry)
  under     inside the wall footprint -> hidden inside the wall (bed level)
  towpath   behind the wall within the towpath width -> just under the towpath surface
  blend     a blend band back to the surveyed height (behind the towpath; beyond the far edge of the water zone,
            `canal_half_width` from the wall; and past both ends of the wall)
  outside   unchanged (the surveyed height, kept in an attribute so re-grading never compounds)
"""
import math

DEFAULTS = {"water_side": "left", "water_level": 0.0, "depth": 1.5, "thickness": 0.45, "batter": 0.1,
            "coping_width": 0.55, "coping_height": 0.15, "towpath": 2.0, "blend": 3.0, "towpath_drop": 0.05,
            "canal_half_width": 8.0, "brick_repeat": 0.9}
# zone boundaries are cut into the terrain; vertices within 1 mm of a cut line (float32 mesh coordinates) are on it
EDGE_TOL = 1e-3


def _lengths(line):
    out = [0.0]
    for a, b in zip(line, line[1:]):
        out.append(out[-1] + math.dist(a[:2], b[:2]))
    return out


def _normals(line):
    """Right-hand plan normals at each point (averaged at joints)."""
    out = []
    n = len(line)
    for i in range(n):
        a, b = line[max(0, i - 1)], line[min(n - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy) or 1.0
        out.append((dy / L, -dx / L))
    return out


def side_sign(params):
    """+1 when the water is on the right of the curve direction, -1 on the left."""
    return 1.0 if params.get("water_side", "left") == "right" else -1.0


def offset_line(line, dist):
    """Plan offset to the right by `dist` (negative = left), z kept."""
    nr = _normals(line)
    return [(p[0] + n[0] * dist, p[1] + n[1] * dist, p[2]) for p, n in zip(line, nr)]


def wall_mesh(line, params=None):
    """(verts, faces, uvs, slots) of the wall: water face (battered), back face, top under the coping, coping
    (overhanging both faces), and both end faces. `line` z = coping underside."""
    p = dict(DEFAULTS, **(params or {}))
    sgn = side_sign(p)
    bed = p["water_level"] - p["depth"]
    nr = _normals(line)
    s = _lengths(line)
    rep = p["brick_repeat"]
    verts, faces, uvs, slots = [], [], [], []

    def ring(i):
        """The 8 cross-section points at line point i: wall body (water face battered) then the coping."""
        x0, y0, z = line[i]
        nx, ny = nr[i]
        into = (-sgn * nx, -sgn * ny)              # plan direction from the water face into the bank

        def pt(d, zz):
            return (x0 + into[0] * d, y0 + into[1] * d, zz)
        H = max(z - bed, 0.1)
        bat = H * p["batter"]
        t, cw, ch = p["thickness"], p["coping_width"], p["coping_height"]
        over = (cw - t) / 2
        return [pt(-bat, bed), pt(0.0, z), pt(t, z), pt(t, bed),
                pt(-over, z), pt(-over, z + ch), pt(t + over, z + ch), pt(t + over, z)]
    rings = [ring(i) for i in range(len(line))]
    for i, r in enumerate(rings):
        verts += r
    def quad(a, b, slot, u0, u1, v0, v1, flip):
        f = (a, b, b + 8, a + 8) if not flip else (a + 8, b + 8, b, a)
        faces.append(f)
        uv = [(u0, v0), (u0, v1), (u1, v1), (u1, v0)] if not flip else [(u1, v0), (u1, v1), (u0, v1), (u0, v0)]
        uvs.append(uv)
        slots.append(slot)
    flip = sgn > 0
    for i in range(len(line) - 1):
        k = i * 8
        ua, ub = s[i] / rep, s[i + 1] / rep
        zb = line[i][2]
        quad(k + 0, k + 1, "brick", ua, ub, (zb - p["depth"]) / rep, zb / rep, flip)      # water face
        quad(k + 2, k + 3, "brick", ua, ub, zb / rep, (zb - p["depth"]) / rep, flip)      # back face
        quad(k + 4, k + 5, "stone", ua, ub, 0, 0.15, flip)                                # coping front
        quad(k + 5, k + 6, "stone", ua, ub, 0, 0.55, flip)                                # coping top
        quad(k + 6, k + 7, "stone", ua, ub, 0, 0.15, flip)                                # coping back
        quad(k + 7, k + 4, "stone", ua, ub, 0, 0.55, flip)                                # coping underside
        quad(k + 3, k + 0, "brick", ua, ub, 0, 0.45, flip)                                # wall base
    for k, rev in ((0, False), ((len(line) - 1) * 8, True)):                              # end faces
        for idx in ((k, k + 1, k + 2, k + 3), (k + 4, k + 5, k + 6, k + 7)):
            faces.append(tuple(reversed(idx)) if (rev != flip) else idx)
            uvs.append([(0, 0), (0, 1), (1, 1), (1, 0)])
            slots.append("brick" if idx[0] == k else "stone")
    return verts, faces, uvs, slots


def towpath_line(line, params=None):
    """(inner edge at the back of the coping, outer edge) of the towpath, at the coping top level."""
    p = dict(DEFAULTS, **(params or {}))
    into = -side_sign(p)                           # right-offset sign that points into the bank
    back = p["thickness"] + (p["coping_width"] - p["thickness"]) / 2
    start = offset_line(line, into * back)
    end = offset_line(line, into * (back + p["towpath"]))
    lift = p["coping_height"]
    return ([(x, y, z + lift) for x, y, z in start], [(x, y, z + lift) for x, y, z in end])


# ---- terrain zones -------------------------------------------------------------------------------------------
def _seg_dist_signed(px, py, a, b):
    """(distance to segment, signed offset along the right-hand normal, parameter t clamped to 0..1, raw t)."""
    ax, ay = b[0] - a[0], b[1] - a[1]
    L2 = ax * ax + ay * ay or 1e-12
    raw = ((px - a[0]) * ax + (py - a[1]) * ay) / L2
    t = max(0.0, min(1.0, raw))
    cx, cy = a[0] + ax * t, a[1] + ay * t
    L = math.sqrt(L2)
    signed = ((px - a[0]) * ay - (py - a[1]) * ax) / L       # + = right of a->b
    return math.hypot(px - cx, py - cy), signed, t, raw


def station(line, px, py):
    """(signed right-hand offset from the line, interpolated line z, along, beyond) of a plan point. `beyond` is
    how far past either end of the wall the point lies (0 alongside the wall)."""
    s = _lengths(line)
    best = None
    for i in range(len(line) - 1):
        d, sg, t, raw = _seg_dist_signed(px, py, line[i], line[i + 1])
        if best is None or d < best[0]:
            z = line[i][2] + (line[i + 1][2] - line[i][2]) * t
            best = (d, sg, z, i, raw, s[i] + t * (s[i + 1] - s[i]))
    if best is None:
        return None
    d, sg, z, i, raw, along = best
    seg0 = math.dist(line[0][:2], line[1][:2]) or 1.0
    segn = math.dist(line[-2][:2], line[-1][:2]) or 1.0
    beyond = 0.0
    if i == 0 and raw < 0:
        beyond = -raw * seg0
    elif i == len(line) - 2 and raw > 1:
        beyond = (raw - 1.0) * segn
    if beyond > 0:                                  # signed offset measured from the end, not the far segment
        e = line[0] if i == 0 else line[-1]
        a, b = (line[0], line[1]) if i == 0 else (line[-2], line[-1])
        L = math.dist(a[:2], b[:2]) or 1.0
        sg = ((px - e[0]) * (b[1] - a[1]) - (py - e[1]) * (b[0] - a[0])) / L
    return sg, z, along, beyond


def _zone(into, z_line, surveyed_z, p):
    bed = p["water_level"] - p["depth"]
    back = p["thickness"] + (p["coping_width"] - p["thickness"]) / 2
    top = z_line + p["coping_height"] - p["towpath_drop"]
    half = p["canal_half_width"]
    if into < -half - p["blend"]:
        return surveyed_z, "outside"
    if into < -half - EDGE_TOL:                     # vertices on the cut line itself belong to the water zone
        f = (-half - into) / p["blend"]             # the far side rises back to the surveyed terrain: no cliff
        f = f * f * (3 - 2 * f)
        return bed + (surveyed_z - bed) * f, "far_blend"
    if into < 0.0:
        return bed, "water"
    if into <= p["thickness"] + EDGE_TOL:            # the back-face cut line belongs to the footprint
        return bed, "under"
    if into <= back + p["towpath"]:
        return top, "towpath"
    if into <= back + p["towpath"] + p["blend"]:
        f = (into - back - p["towpath"]) / p["blend"]
        f = f * f * (3 - 2 * f)
        return top + (surveyed_z - top) * f, "blend"
    return surveyed_z, "outside"


def grade(px, py, surveyed_z, line, params=None):
    """(new z, zone) for a terrain vertex at (px, py) whose surveyed height is surveyed_z. Beyond the wall's ends
    the grading fades back to the surveyed terrain over the blend distance (no step at the end line)."""
    p = dict(DEFAULTS, **(params or {}))
    st = station(line, px, py)
    if st is None:
        return surveyed_z, "outside"
    sg, z_line, _, beyond = st
    into = -side_sign(p) * sg                      # metres from the water face into the bank (+) or the water (-)
    z, zone = _zone(into, z_line, surveyed_z, p)
    if beyond <= 0.0 or zone == "outside":
        return z, zone
    if beyond >= p["blend"]:
        return surveyed_z, "outside"
    f = beyond / p["blend"]
    f = f * f * (3 - 2 * f)
    return z + (surveyed_z - z) * f, "end_blend"


HARD_ZONES = ("water", "under", "towpath")


def combine(results, surveyed_z):
    """Height of a terrain vertex graded by several walls: [(z, zone)] from grade() for each wall. Independent of
    the order the walls were built in, so building, rebuilding or removing any wall regrades consistently:
    a water / footprint / towpath zone wins over blends (the lowest if walls conflict), otherwise the lowest
    blend, otherwise the surveyed height."""
    hard = [z for z, zone in results if zone in HARD_ZONES]
    if hard:
        return min(hard)
    soft = [z for z, zone in results if zone != "outside"]
    return min(soft) if soft else surveyed_z


def reach(line, params=None):
    """Plan bounding box (x0, y0, x1, y1) of everything grade() can change for this wall."""
    p = dict(DEFAULTS, **(params or {}))
    r = max(p["canal_half_width"] + p["blend"], p["thickness"] + p["coping_width"] + p["towpath"] + p["blend"]) \
        + p["blend"] + 1.0
    xs, ys = [q[0] for q in line], [q[1] for q in line]
    return min(xs) - r, min(ys) - r, max(xs) + r, max(ys) + r


def water_outline(line, params=None):
    """Plan ring (x, y) of the water surface: from the wall's water face out to `canal_half_width`, at the water
    level. Ordered counter-clockwise."""
    p = dict(DEFAULTS, **(params or {}))
    out = offset_line(line, side_sign(p) * p["canal_half_width"])
    ring = [(x, y) for x, y, _ in line] + [(x, y) for x, y, _ in reversed(out)]
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1]))
    return ring if area > 0 else ring[::-1]


def facing(line_a, params_a, line_b, params_b, slack=1.0):
    """True when walls a and b face each other across one canal: each lies on the other's water side, roughly
    parallel, with their water zones meeting (distance <= both half-widths + slack) and the same water level.
    Then one water body spans face to face (pair_outline) instead of two meeting at the centreline (a seam)."""
    pa, pb = dict(DEFAULTS, **(params_a or {})), dict(DEFAULTS, **(params_b or {}))
    if abs(pa["water_level"] - pb["water_level"]) > 1e-3:
        return False

    def offsets(line, p, other):
        out = []
        for q in other:
            st = station(line, q[0], q[1])
            if st is None or st[3] > 0.5:
                continue                                    # beyond this wall's ends
            out.append(side_sign(p) * st[0])                # + = on this wall's water side
        return out
    ab, ba = offsets(line_a, pa, line_b), offsets(line_b, pb, line_a)
    if len(ab) < 2 or len(ba) < 2:
        return False
    reach = pa["canal_half_width"] + pb["canal_half_width"] + slack
    for d in (ab, ba):
        if min(d) <= 0.5 or max(d) > reach or max(d) - min(d) > 2.0:
            return False
    return True


def pair_outline(line_a, line_b):
    """Plan ring (counter-clockwise) of the water between two facing walls: along a's water face, then back
    along b's."""
    a = [(x, y) for x, y, _ in line_a]
    b = [(x, y) for x, y, _ in line_b]
    da = (a[-1][0] - a[0][0], a[-1][1] - a[0][1])
    db = (b[-1][0] - b[0][0], b[-1][1] - b[0][1])
    if da[0] * db[0] + da[1] * db[1] > 0:                   # drawn the same way: walk b backwards
        b = b[::-1]
    ring = a + b
    area = sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(ring, ring[1:] + ring[:1]))
    return ring if area > 0 else ring[::-1]


def protrusions(triangles, line, params=None, tol=0.02):
    """Terrain triangles (3 world points each) that rise through the wall or above the water: their vertices or
    centroid are inside the wall footprint / water zone but above the bed + tol. Checks the actual triangle
    surfaces (centroids and edge midpoints too), not only vertices."""
    p = dict(DEFAULTS, **(params or {}))
    bed = p["water_level"] - p["depth"]
    bad = []
    for tri in triangles:
        pts = list(tri) + [tuple((tri[a][k] + tri[b][k]) / 2 for k in range(3)) for a, b in ((0, 1), (1, 2), (2, 0))] \
            + [tuple(sum(q[k] for q in tri) / 3 for k in range(3))]
        for q in pts:
            st = station(line, q[0], q[1])
            if st is None or st[3] > EDGE_TOL:        # beyond the wall's ends: graded back to the terrain
                continue
            into = -side_sign(p) * st[0]
            if -p["canal_half_width"] + EDGE_TOL <= into <= p["thickness"] - EDGE_TOL and q[2] > bed + tol:
                bad.append(tri)
                break
    return bad
