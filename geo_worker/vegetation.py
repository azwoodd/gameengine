"""Trees: one shared low-poly asset (original geometry) placed at mapped trees and sparsely in parks."""
import math

import numpy as np
import shapely

from common import MeshBuilder, hash01

TREE_H = 8.0            # nominal asset height (m); placements scale it
PARK_SPACING = 14.0     # jittered grid spacing for procedural park trees
PARK_KEEP = 0.3         # fraction of grid sites kept
PARK_CLASSES = {"park", "grass", "village_green", "recreation_ground", "meadow"}


def tree_mesh(mt):
    """Hexagonal trunk + faceted two-tier canopy, origin at the trunk base, 8 m tall."""
    mb = MeshBuilder(mt, [0.0, 0.0, 0.0])
    r_t = 0.22
    trunk = [(r_t * math.cos(a), r_t * math.sin(a)) for a in np.linspace(0, 2 * math.pi, 7)[:-1]]
    u = 0.0
    for k in range(6):
        u = mb.wall("wood", trunk[k], trunk[(k + 1) % 6], -0.2, 3.2, u0=u)
    # canopy: two stacked octagonal bicones (low poly), slightly offset
    for cz, rad, h_lo, h_hi, rot in ((4.6, 2.6, 1.6, 2.0, 0.0), (6.4, 1.9, 1.2, 1.6, math.pi / 8)):
        ring = [(rad * math.cos(a + rot), rad * math.sin(a + rot), cz) for a in np.linspace(0, 2 * math.pi, 9)[:-1]]
        top = (0.0, 0.0, cz + h_hi)
        bot = (0.0, 0.0, cz - h_lo)
        for k in range(8):
            a, b = ring[k], ring[(k + 1) % 8]
            for tri in ((a, b, top), (b, a, bot)):
                p = np.array(tri)
                n = np.cross(p[1] - p[0], p[2] - p[0])
                n /= np.linalg.norm(n)
                mb.add("grass", p, np.tile(n, (3, 1)), [[q[0] + q[2], -q[1]] for q in p], [0, 1, 2])
    return mb


def plan(src, buildings, roads_union, water_union):
    """Global list of tree sites: (source provider, source id, x, y, scale, yaw, procedural)."""
    sites = []
    mapped = []
    for f in src.of("land"):
        cls = f.props.get("class")
        if cls == "tree" and f.geom.geom_type == "Point":
            mapped.append((f.id, f.geom.x, f.geom.y, False))
        elif cls == "tree_row" and f.geom.geom_type == "LineString":
            L = f.geom.length
            n = max(1, int(L // 8.0))
            for k in range(n + 1):
                p = f.geom.interpolate(k / n if n else 0.0, normalized=True)
                mapped.append((f"{f.id}/{k}", p.x, p.y, False))
    blockers = shapely.union_all([g for g in (buildings, roads_union, water_union) if g is not None])
    mapped_pts = shapely.MultiPoint([(m[1], m[2]) for m in mapped]) if mapped else None
    for f in src.of("land_use") + [x for x in src.of("land") if x.props.get("class") in ("wood", "forest")]:
        if f.props.get("class") not in PARK_CLASSES | {"wood", "forest"}:
            continue
        g = f.geom
        if g.geom_type not in ("Polygon", "MultiPolygon"):
            continue
        mn = g.bounds
        gx0 = math.floor(mn[0] / PARK_SPACING)
        gy0 = math.floor(mn[1] / PARK_SPACING)
        for gx in range(gx0, int(math.ceil(mn[2] / PARK_SPACING)) + 1):
            for gy in range(gy0, int(math.ceil(mn[3] / PARK_SPACING)) + 1):
                if hash01("park-keep", f.id, gx, gy) >= PARK_KEEP:
                    continue
                x = (gx + 0.2 + 0.6 * hash01("jx", f.id, gx, gy)) * PARK_SPACING
                y = (gy + 0.2 + 0.6 * hash01("jy", f.id, gx, gy)) * PARK_SPACING
                pt = shapely.Point(x, y)
                if not g.contains(pt):
                    continue
                if blockers is not None and blockers.distance(pt) < 3.0:
                    continue
                if mapped_pts is not None and mapped_pts.distance(pt) < 6.0:
                    continue
                mapped.append((f"park-tree/{f.id}/{gx}/{gy}", x, y, True))
    for sid, x, y, proc in sorted(mapped):
        scale = 1.0
        method = "nominal"
        if src.dsm is not None:
            hh = src.dsm.bilinear([x], [y])[0] - src.dtm.bilinear([x], [y])[0]
            if np.isfinite(hh) and hh > 3.0:
                scale = float(min(max(hh / TREE_H, 0.6), 2.0))
                method = "dsm_minus_dtm"
        yaw = round(360.0 * hash01("yaw", sid), 3)
        provider = "bobbinmill-procedural" if proc else "overture"
        sites.append({"provider": provider, "source_id": sid, "x": x, "y": y, "scale": round(scale, 3),
                      "scale_method": method, "yaw_deg": yaw, "procedural": proc})
    return sites
