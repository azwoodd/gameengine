"""Canal / basin water bodies: levels, bed carving, canal walls, swim exits, access steps.

Water level is estimated per connected water body (polygons closer than 0.5 m whose interior DTM
levels agree within 0.3 m; locks and separate canal pounds kept apart)
from the DTM sampled along the water edge (10th percentile of the bank-line samples inside the
fixed acquisition area), so it is identical for every chunk.  LIDAR does not measure the canal
bed: depth is the default 1.5 m (estimated).
"""
import math
from dataclasses import dataclass, field

import numpy as np
import shapely

DEPTH = 1.5
EXIT_MAX_RISE = 1.2
CARVE_SHRINK = 0.3
LEVEL_TOL = 0.3


@dataclass
class WaterBody:
    feature: object
    polygon: object           # shapely Polygon (authoring frame)
    part: int
    body: str                 # connected-body key (smallest member id)
    surface_z: float
    bottom_z: float
    level_method: str
    edge_samples: int
    flags: dict = field(default_factory=dict)


def _is_lock(f):
    tags = f.props.get("source_tags") or []
    return any(k == "water" and v == "lock" for k, v in tags)


def plan(src, area_xy):
    """All water polygons with their level; area_xy = fixed acquisition box (authoring frame)."""
    polys = []
    for f in src.of("water"):
        g = f.geom
        if g.geom_type not in ("Polygon", "MultiPolygon"):
            continue
        g = shapely.make_valid(g)
        for k, q in enumerate(q for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon" and q.area > 4.0):
            polys.append((f, k, shapely.orient_polygons(q)))
    polys.sort(key=lambda t: (t[0].id, t[1]))
    # connected bodies (union-find), locks separate
    parent = list(range(len(polys)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    # a polygon's own level (median DTM over its interior shrunk by 2 m) only decides connectivity:
    # touching polygons belong to one body when their levels agree within LEVEL_TOL (canal pounds
    # separated by locks are different bodies)
    own = []
    for f, k, q in polys:
        inner = q.buffer(-2.0)
        v = src.dtm.centres_in(inner) if not inner.is_empty else np.zeros(0)
        own.append(float(np.median(v)) if len(v) >= 5 else None)
    for i in range(len(polys)):
        for j in range(i + 1, len(polys)):
            if _is_lock(polys[i][0]) or _is_lock(polys[j][0]):
                continue
            if own[i] is not None and own[j] is not None and abs(own[i] - own[j]) > LEVEL_TOL:
                continue
            if polys[i][2].distance(polys[j][2]) < 0.5:
                a, b = find(i), find(j)
                parent[max(a, b)] = min(a, b)
    groups = {}
    for i in range(len(polys)):
        groups.setdefault(find(i), []).append(i)
    area = shapely.box(*area_xy)
    out = []
    for root, members in sorted(groups.items()):
        samples = []
        for i in members:
            edge = shapely.segmentize(polys[i][2].exterior, 1.0).intersection(area)
            if edge.is_empty:
                continue
            pts = np.concatenate([np.asarray(l.coords) for l in getattr(edge, "geoms", [edge]) if not l.is_empty])
            v = src.dtm.bilinear(pts[:, 0], pts[:, 1])
            samples.append(v[np.isfinite(v)])
        samples = np.concatenate(samples) if samples else np.zeros(0)
        key = polys[members[0]][0].id
        if len(samples) >= 10:
            surface = float(np.percentile(samples, 10))
            method = "dtm_edge_p10 (EA LIDAR 2022)"
        else:
            surface = 0.0
            method = "none: no DTM edge samples, placeholder at H0"
        for i in members:
            f, k, q = polys[i]
            wb = WaterBody(f, q, k, key, round(surface, 3), round(surface - DEPTH, 3), method, int(len(samples)))
            wb.flags["depth"] = f"estimated default {DEPTH} m (LIDAR does not measure the bed)"
            if q.interiors:
                wb.flags["holes"] = f"{len(q.interiors)} island(s) kept in carving, dropped in feature polygon"
            out.append(wb)
    return out


def carve(bodies, x, y, z):
    """Cut terrain to the bed inside every water polygon shrunk by CARVE_SHRINK."""
    x = np.asarray(x)
    y = np.asarray(y)
    out = np.array(z, dtype=np.float64)
    inside_any = np.zeros(len(out), dtype=bool)
    for wb in bodies:
        shrunk = wb.polygon.buffer(-CARVE_SHRINK)
        if shrunk.is_empty:
            continue
        mn = shrunk.bounds
        cand = (x >= mn[0]) & (x <= mn[2]) & (y >= mn[1]) & (y <= mn[3])
        if not cand.any():
            continue
        idx = np.nonzero(cand)[0]
        ins = shapely.contains_xy(shrunk, x[idx], y[idx])
        sel = idx[ins]
        out[sel] = np.minimum(out[sel], wb.bottom_z)
        inside_any[sel] = True
    return out, inside_any


def feature_polygon(poly, box):
    """Clip a water polygon to the chunk box; return exterior rings with 3..256 points."""
    clip = poly.intersection(box)
    parts = [q for q in getattr(clip, "geoms", [clip]) if q.geom_type == "Polygon" and q.area > 0.5]
    rings = []
    for q in sorted(parts, key=lambda q: (round(q.bounds[0], 3), round(q.bounds[1], 3))):
        ext = shapely.Polygon(q.exterior)
        tol = 0.0
        while True:
            r = ext if tol == 0 else ext.simplify(tol, preserve_topology=True)
            n = len(r.exterior.coords) - 1
            if n <= 256:
                break
            tol = 0.05 if tol == 0 else tol * 2
        coords = np.asarray(shapely.orient_polygons(r).exterior.coords)[:-1]
        if len(coords) >= 3:
            rings.append((coords, tol))
    return rings


def bank_top(dtm, pts, outward):
    v = dtm.bilinear(pts[:, 0] + outward[:, 0], pts[:, 1] + outward[:, 1])
    return v


def edge_runs(poly, chunk_m, split):
    """Water-edge polylines split on the global chunk grid (shared with roads)."""
    out = []
    rings = [poly.exterior] + list(poly.interiors)
    for ri, ring in enumerate(rings):
        coords = np.asarray(ring.coords)
        verts = split(coords, chunk_m, max_step=2.0)
        out.append((ri, verts))
    return out


def wall_and_exits(mb, wb, verts, idx, dtm, ring_is_hole):
    """Canal wall along one edge run; returns low-bank exit candidates [(x, y, z)]."""
    xy = np.array([[verts[i][0], verts[i][1]] for i in idx])
    s = np.array([verts[i][2] for i in idx])
    exits = []
    if len(xy) < 2:
        return exits
    d = np.diff(xy, axis=0)
    ln = np.hypot(d[:, 0], d[:, 1])
    ln[ln == 0] = 1
    # CCW exterior: water on the left, land on the right. Holes are CW: land still on the right.
    right = np.stack([d[:, 1] / ln, -d[:, 0] / ln], axis=1)
    mids = (xy[:-1] + xy[1:]) / 2
    tops = bank_top(dtm, mids, right * 1.0)
    tops = np.where(np.isfinite(tops), tops, wb.surface_z + 0.5)
    tops = np.maximum(tops, wb.surface_z + 0.2)
    for k in range(len(xy) - 1):
        # wall faces the water (left side): build it from p1 to p0 so its right side is the water
        mb.wall("stone", xy[k + 1], xy[k], wb.bottom_z - 0.2, float(tops[k]), u0=float(s[k]))
        if tops[k] - wb.surface_z <= EXIT_MAX_RISE:
            p = mids[k] + right[k] * 0.6
            exits.append((float(s[k]), float(p[0]), float(p[1]), float(tops[k])))
    # thin exits to at most one per 10 m of edge
    thin = []
    for e in exits:
        if not thin or e[0] - thin[-1][0] >= 10.0:
            thin.append(e)
    return [[round(e[1], 3), round(e[2], 3), round(e[3], 3)] for e in thin]


def steps_mesh(mb, wb, p_edge, along, into_water, bank_z, width=1.2, rise_max=0.22, tread=0.3):
    """Simple stone steps against the wall, parallel to it, from the bed up to the bank top.

    p_edge: point on the water edge (xy); along: unit vector along the wall; into_water: unit
    vector pointing into the water.  Returns the exit point at the top of the flight."""
    total = bank_z - wb.bottom_z
    n = max(2, int(math.ceil(total / rise_max)))
    rise = total / n
    p_edge = np.asarray(p_edge, dtype=np.float64)
    along = np.asarray(along, dtype=np.float64)
    into = np.asarray(into_water, dtype=np.float64)
    for i in range(n):
        z1 = wb.bottom_z + (i + 1) * rise
        a = p_edge + along * (i * tread)
        b = p_edge + along * ((i + 1) * tread)
        c = b + into * width
        d = a + into * width
        quad = [a, b, c, d]
        # orientation: make the ring CCW seen from above
        area = sum(quad[k][0] * quad[(k + 1) % 4][1] - quad[(k + 1) % 4][0] * quad[k][1] for k in range(4))
        if area < 0:
            quad = quad[::-1]
        z0 = wb.bottom_z - 0.2
        u = 0.0
        for k in range(4):
            u = mb.wall("stone", quad[k], quad[(k + 1) % 4], z0, z1, u0=u)
        mb.quad("stone", *[[q[0], q[1], z1] for q in quad], uv=[[q[0], -q[1]] for q in quad])
    top = p_edge + along * ((n - 0.5) * tread) - into * 0.6
    return [round(float(top[0]), 3), round(float(top[1]), 3), round(float(bank_z), 3)], n
