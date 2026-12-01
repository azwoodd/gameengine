# SPDX-License-Identifier: GPL-3.0-or-later
"""Building sites on sloping ground (V1.3, brief §9: terrain-aware foundations, entrance and ground-floor heights,
sloped sites, retaining walls). Pure Python (no bpy): tests/test_sites.py.

Two ways to sit a building on a slope:

  PLINTH    the ground floor is level at the highest ground under the footprint plus the entrance step; the walls
            continue down to the lowest ground as a plinth (a terraced house on a hill: steps up to the door on the
            downhill side). The terrain is not changed.
  PLATFORM  the ground floor is level at the ground height at the entrance (the lowest footprint corner by
            default, the street side in a typical cut) plus the step; a level platform a little larger than the
            footprint is cut/filled into the terrain, and retaining walls stand along the platform edge wherever
            the surrounding ground is more than `wall_min` above or below it.

Platform grading is non-destructive: it is stored with the building and applied by Conform Terrain from the
surveyed heights (roads are graded after platforms, so a road next to a building still wins).
"""
import math

ENTRANCE_STEP = 0.15
PLINTH_FOOTING = 0.2      # walls go this far below the lowest ground (no gap at the downhill corner)
PLATFORM_MARGIN = 1.5     # platform extends this far beyond the footprint
WALL_MIN = 0.3            # retaining walls where the ground differs from the platform by more than this
WALL_THICKNESS = 0.3
WALL_FOOTING = 0.4
WALL_COPING = 0.15


def area2(ring):
    return sum(ring[i - 1][0] * ring[i][1] - ring[i][0] * ring[i - 1][1] for i in range(len(ring)))


def offset_ring(ring, d):
    """Counter-clockwise ring offset outward by d (mitred, mitre length capped at 3 d)."""
    if area2(ring) < 0:
        ring = ring[::-1]
    n = len(ring)
    out = []
    for i in range(n):
        p0, p1, p2 = ring[i - 1], ring[i], ring[(i + 1) % n]
        e0 = (p1[0] - p0[0], p1[1] - p0[1])
        e1 = (p2[0] - p1[0], p2[1] - p1[1])
        l0, l1 = math.hypot(*e0) or 1.0, math.hypot(*e1) or 1.0
        n0 = (e0[1] / l0, -e0[0] / l0)   # outward normal of a CCW edge
        n1 = (e1[1] / l1, -e1[0] / l1)
        bx, by = n0[0] + n1[0], n0[1] + n1[1]
        bl = math.hypot(bx, by)
        if bl < 1e-9:
            out.append((p1[0] + n0[0] * d, p1[1] + n0[1] * d))
            continue
        bx, by = bx / bl, by / bl
        cos_half = max(bx * n0[0] + by * n0[1], 1.0 / 3.0)
        out.append((p1[0] + bx * d / cos_half, p1[1] + by * d / cos_half))
    return out


def inside(ring, x, y):
    c = False
    n = len(ring)
    for i in range(n):
        (x0, y0), (x1, y1) = ring[i - 1], ring[i]
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            c = not c
    return c


def site_plan(footprint, ground, mode="PLINTH", entrance_step=ENTRANCE_STEP, entrance=None,
              margin=PLATFORM_MARGIN):
    """footprint: CCW ring [(x, y)] (world plan); ground(x, y) -> z or None. Returns
    {"mode", "floor_z", "ground_min", "ground_max", "slope_m", "plinth_bottom", "platform": ring or None,
     "platform_z": level of the platform ground or None}. entrance: (x, y) of the door, or None (PLINTH: the
    highest ground; PLATFORM: the lowest corner - the street side of a cut site)."""
    pts = list(footprint)
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    samples = [ground(x, y) for x, y in pts + [(cx, cy)]]
    zs = [z for z in samples if z is not None]
    if not zs:
        raise ValueError("no ground under the footprint")
    gmin, gmax = min(zs), max(zs)
    plan = {"mode": mode, "ground_min": gmin, "ground_max": gmax, "slope_m": gmax - gmin, "platform": None,
            "platform_z": None}
    if mode == "PLINTH":
        at = ground(*entrance) if entrance is not None else None
        plan["floor_z"] = max(gmax if at is None else at, gmax) + entrance_step
        plan["plinth_bottom"] = gmin - PLINTH_FOOTING
        return plan
    if mode != "PLATFORM":
        raise ValueError(f"unknown site mode {mode!r}")
    at = ground(*entrance) if entrance is not None else None
    level = at if at is not None else gmin
    plan["platform_z"] = level
    plan["floor_z"] = level + entrance_step
    plan["plinth_bottom"] = level - PLINTH_FOOTING
    plan["platform"] = offset_ring(pts, margin)
    return plan


def apply_platforms(points, platforms):
    """Terrain vertices (x, y, z) -> new z: inside a platform ring the ground is the platform level; later entries
    win where platforms overlap. platforms: [{"ring": [(x, y)], "z": level}]."""
    boxes = []
    for p in platforms:
        xs = [q[0] for q in p["ring"]]
        ys = [q[1] for q in p["ring"]]
        boxes.append((min(xs), min(ys), max(xs), max(ys)))
    out = []
    for x, y, z in points:
        for p, (x0, y0, x1, y1) in zip(platforms, boxes):
            if x0 <= x <= x1 and y0 <= y <= y1 and inside(p["ring"], x, y):
                z = p["z"]
        out.append(z)
    return out


def retaining_walls(ring, level, ground, step=1.0, wall_min=WALL_MIN, thickness=WALL_THICKNESS):
    """Retaining wall mesh along a platform ring where |ground - level| > wall_min. ground(x, y) -> z (the
    surveyed ground) or None. Returns {"verts": [(x, y, z)], "faces": [(i, i, i, i)], "length_m", "max_height_m"}.
    The wall is centred on the ring; each run is a closed box (outer, inner, top, ends)."""
    if area2(ring) < 0:
        ring = ring[::-1]
    verts, faces = [], []
    total, tallest = 0.0, 0.0
    n = len(ring)
    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        L = math.dist(a, b)
        if L < 1e-6:
            continue
        t = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
        nrm = (t[1], -t[0])
        k = max(1, int(math.ceil(L / step)))
        stations = []
        for s in range(k + 1):
            f = s / k
            x, y = a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
            g = ground(x + nrm[0] * thickness, y + nrm[1] * thickness)  # just outside the wall
            stations.append((x, y, g))
        run = []
        for st in stations + [None]:
            need = st is not None and st[2] is not None and abs(st[2] - level) > wall_min
            if need:
                run.append(st)
                continue
            if len(run) >= 2:
                h, ln = _wall_run(run, level, nrm, thickness, verts, faces)
                total += ln
                tallest = max(tallest, h)
            run = []
    return {"verts": verts, "faces": faces, "length_m": round(total, 3), "max_height_m": round(tallest, 3)}


def _wall_run(run, level, nrm, thickness, verts, faces):
    """One straight wall run: outer/inner faces, top, two ends. Returns (max visible height, length)."""
    h2 = thickness / 2
    rows = []
    tallest = 0.0
    for x, y, g in run:
        bottom = min(g, level) - WALL_FOOTING
        top = max(g, level) + WALL_COPING
        tallest = max(tallest, abs(g - level))
        base = len(verts)
        ox, oy = x + nrm[0] * h2, y + nrm[1] * h2
        ix, iy = x - nrm[0] * h2, y - nrm[1] * h2
        verts += [(ox, oy, bottom), (ox, oy, top), (ix, iy, top), (ix, iy, bottom)]
        rows.append(base)
    for r0, r1 in zip(rows, rows[1:]):
        faces.append((r0 + 0, r1 + 0, r1 + 1, r0 + 1))   # outer
        faces.append((r0 + 3, r0 + 2, r1 + 2, r1 + 3))   # inner
        faces.append((r0 + 1, r1 + 1, r1 + 2, r0 + 2))   # top
        faces.append((r0 + 0, r0 + 3, r1 + 3, r1 + 0))   # bottom
    first, last = rows[0], rows[-1]
    faces.append((first + 0, first + 1, first + 2, first + 3))
    faces.append((last + 3, last + 2, last + 1, last + 0))
    length = math.dist(run[0][:2], run[-1][:2])
    return tallest, length


def plinth_faces(ring, bottom_local):
    """Plinth walls under a building shell (local z 0 = ground floor): one quad per footprint edge from
    bottom_local (< 0) up to 0. Returns (verts, faces, uvs) with wall UVs in metres along the perimeter."""
    if bottom_local >= -1e-6:
        return [], [], []
    if area2(ring) < 0:
        ring = ring[::-1]
    verts, faces, uvs = [], [], []
    s = 0.0
    for i in range(len(ring)):
        a, b = ring[i], ring[(i + 1) % len(ring)]
        L = math.dist(a, b)
        if L < 1e-6:
            continue
        base = len(verts)
        verts += [(a[0], a[1], bottom_local), (b[0], b[1], bottom_local), (b[0], b[1], 0.0), (a[0], a[1], 0.0)]
        faces.append((base, base + 1, base + 2, base + 3))
        uvs.append([(s, bottom_local), (s + L, bottom_local), (s + L, 0.0), (s, 0.0)])
        s += L
    return verts, faces, uvs
