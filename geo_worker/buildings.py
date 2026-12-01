"""Building massing from footprints: estimated heights, simple roofs, real-scale facade UVs.

These are coarse procedural massings driven by mapped footprints and LIDAR, never exact
reconstructions.  Each building records how its height was obtained and a confidence.
"""
import math
from dataclasses import dataclass, field

import numpy as np
import shapely

from common import MeshBuilder

LEVEL_H = 3.2
DEFAULT_H = 10.0
PITCH_DEG = 35.0
FACADE = {"brick": "brick", "stone": "sandstone", "sandstone": "sandstone", "concrete": "concrete",
          "glass": "concrete", "metal": "metal", "wood": "wood", "plaster": "concrete"}


@dataclass
class BuildingPlan:
    feature: object
    footprint: object            # shapely Polygon/MultiPolygon (authoring frame), CCW exteriors
    centroid: tuple
    ground_min: float
    ground_med: float
    height: float
    method: str
    confidence: str
    dsm_height: float | None
    roof: str                    # flat | gabled | hipped | canopy
    wall_mat: str
    floors: int
    base_offset: float = 0.0     # min_height (structures that start above ground)
    flags: dict = field(default_factory=dict)


def _ml_height(props):
    for s in props.get("sources") or []:
        if s.get("property") == "/properties/height":
            return s.get("dataset") or "unknown"
    return None


def plan(feature, dtm, dsm):
    p = feature.props
    if p.get("is_underground"):
        return None
    g = feature.geom
    if g.geom_type not in ("Polygon", "MultiPolygon") or g.area < 2.0:
        return None
    g = shapely.make_valid(g)
    polys = [q for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon" and q.area >= 1.0]
    if not polys:
        return None
    g = shapely.MultiPolygon([shapely.orient_polygons(q) for q in polys]) if len(polys) > 1 else shapely.orient_polygons(polys[0])
    c = g.centroid
    ring = shapely.segmentize(g.boundary, 1.0)
    coords = np.concatenate([np.asarray(r.coords) for r in getattr(ring, "geoms", [ring])])
    gv = dtm.bilinear(coords[:, 0], coords[:, 1])
    gv = gv[np.isfinite(gv)]
    flags = {}
    if len(gv) == 0:
        gv = np.array([0.0])
        flags["ground"] = "no DTM coverage: ground set to H0"
    ground_min, ground_med = float(gv.min()), float(np.median(gv))
    dsm_h = None
    if dsm is not None:
        inner = g.buffer(-1.0)
        vals = dsm.centres_in(inner) if not inner.is_empty else np.zeros(0)
        if len(vals) >= 8:
            dsm_h = float(np.median(vals) - ground_med)
    height, method, conf = None, None, None
    tag = p.get("height")
    ml = _ml_height(p) if tag else None
    if tag and tag > 0 and (not ml or ml == "OpenStreetMap"):
        height, method, conf = float(tag), "height_tag (OpenStreetMap via Overture)", "medium"
    elif p.get("num_floors"):
        height, method, conf = p["num_floors"] * LEVEL_H, f"levels x {LEVEL_H} m", "low"
    elif dsm_h is not None and dsm_h > 2.5:
        height, method, conf = dsm_h, "dsm_minus_dtm_median (EA LIDAR 2022)", "medium"
    elif tag and tag > 0:
        height, method, conf = float(tag), f"overture_height ({ml} estimate)", "low"
    else:
        height, method, conf = DEFAULT_H, "class_default", "none"
    if dsm_h is not None and dsm_h > 2.5 and method != "dsm_minus_dtm_median (EA LIDAR 2022)":
        if abs(height - dsm_h) > max(3.0, 0.35 * dsm_h):
            flags["uncertain"] = f"height {height:.1f} m disagrees with LIDAR DSM-DTM median {dsm_h:.1f} m"
    floors = int(p.get("num_floors") or max(1, round(height / LEVEL_H)))
    floors = min(max(floors, 1), 80)
    shape_tag = p.get("roof_shape")
    roof = "flat"
    if p.get("class") == "roof" or p.get("subtype") == "outbuilding" and p.get("class") == "roof":
        roof = "canopy"
        flags["uncertain"] = flags.get("uncertain", "canopy/roof structure: supports not modelled")
    elif shape_tag in ("gabled", "hipped") and g.geom_type == "Polygon" and not g.interiors:
        mrr = g.minimum_rotated_rectangle
        if mrr.area > 0 and g.area / mrr.area >= 0.85:
            roof = shape_tag
            flags["footprint_simplified"] = "minimum rotated rectangle (pitched roof)"
        else:
            flags["roof"] = f"roof_shape {shape_tag} on irregular footprint rendered flat"
    elif shape_tag and shape_tag != "flat":
        flags["roof"] = f"roof_shape {shape_tag} not supported; rendered flat"
    if not shape_tag:
        flags["roof_estimated"] = "no roof_shape in source; flat assumed"
    wall_mat = FACADE.get(p.get("facade_material") or "", "brick")
    base_offset = float(p.get("min_height") or 0.0)
    if base_offset > 0:
        flags["uncertain"] = flags.get("uncertain", f"min_height {base_offset} m: elevated structure")
    if g.geom_type == "MultiPolygon":
        flags["multipart"] = len(g.geoms)
    return BuildingPlan(feature, g, (float(c.x), float(c.y)), ground_min, ground_med, height, method, conf,
                        dsm_h, roof, wall_mat, floors, base_offset, flags)


def _triangulate(poly):
    tris = shapely.constrained_delaunay_triangles(poly)
    out = []
    for t in getattr(tris, "geoms", []):
        if not poly.buffer(1e-6).contains(t.centroid):
            continue
        q = np.asarray(t.exterior.coords)[:3]
        area = (q[1, 0] - q[0, 0]) * (q[2, 1] - q[0, 1]) - (q[2, 0] - q[0, 0]) * (q[1, 1] - q[0, 1])
        if abs(area) < 1e-9:
            continue
        out.append(q if area > 0 else q[::-1])
    return out


def mesh(b, mt, origin):
    mb = MeshBuilder(mt, origin)
    z0 = b.ground_min - 0.3 + b.base_offset
    top = b.ground_med + b.height
    if top - z0 < 2.0:
        top = z0 + 2.0
    polys = list(getattr(b.footprint, "geoms", [b.footprint]))
    if b.roof in ("gabled", "hipped"):
        polys = [shapely.orient_polygons(b.footprint.minimum_rotated_rectangle)]
    for poly in polys:
        if b.roof == "canopy":
            for tri in _triangulate(poly):
                pts = np.column_stack([tri, np.full(3, top)])
                mb.add("metal", pts, np.tile([0, 0, 1.0], (3, 1)), tri * [1, -1], [0, 1, 2])
                mb.add("metal", pts - [0, 0, 0.3], np.tile([0, 0, -1.0], (3, 1)), tri * [1, -1], [0, 2, 1])
            continue
        rings = [np.asarray(poly.exterior.coords)] + [np.asarray(r.coords) for r in poly.interiors]
        for ring in rings:
            u = 0.0
            for k in range(len(ring) - 1):
                a, c = ring[k], ring[k + 1]
                u = mb.wall(b.wall_mat, a, c, z0, top, u0=u)
                _windows(mb, a, c, b, top)
        if b.roof == "flat":
            for tri in _triangulate(poly):
                pts = np.column_stack([tri, np.full(3, top)])
                mb.add("concrete", pts, np.tile([0, 0, 1.0], (3, 1)), tri * [1, -1], [0, 1, 2])
        else:
            _pitched(mb, poly, top, b.roof, b.wall_mat)
    return mb


def blockout_mesh(b, mt, origin):
    """V1.4 blockout volume: the footprint extruded from the lowest ground to the estimated height, flat top, plain
    walls (no windows, no pitched roofs). Lightweight stand-in while the author rebuilds the area."""
    mb = MeshBuilder(mt, origin)
    z0 = b.ground_min - 0.3 + b.base_offset
    top = max(b.ground_med + b.height, z0 + 2.0)
    for poly in getattr(b.footprint, "geoms", [b.footprint]):
        for ring in [np.asarray(poly.exterior.coords)] + [np.asarray(r.coords) for r in poly.interiors]:
            u = 0.0
            for k in range(len(ring) - 1):
                u = mb.wall("concrete", ring[k], ring[k + 1], z0, top, u0=u)
        for tri in _triangulate(poly):
            pts = np.column_stack([tri, np.full(3, top)])
            mb.add("concrete", pts, np.tile([0, 0, 1.0], (3, 1)), tri * [1, -1], [0, 1, 2])
    return mb


def _windows(mb, a, c, b, top):
    """Procedural window strips (not surveyed): one glazed band per floor, 3 cm proud of the wall."""
    a = np.asarray(a)
    c = np.asarray(c)
    d = c - a
    L = float(np.hypot(*d))
    if L < 2.0 or b.height < 2.5:
        return
    t = d / L
    out = np.array([t[1], -t[0]]) * 0.03
    p0 = a + t * 0.6 + out
    p1 = c - t * 0.6 + out
    fh = b.height / b.floors
    for f in range(b.floors):
        za = b.ground_med + f * fh + 0.35 * fh
        zb = b.ground_med + f * fh + 0.78 * fh
        if zb > top - 0.2:
            break
        mb.wall("glass", p0, p1, za, zb)


def _pitched(mb, rect, eave, kind, gable_mat):
    q = np.asarray(rect.exterior.coords)[:4]
    e = [np.hypot(*(q[(k + 1) % 4] - q[k])) for k in range(4)]
    k = 0 if e[0] >= e[1] else 1           # q[k]->q[k+1] is a long side
    a, b, c, d = q[k], q[(k + 1) % 4], q[(k + 2) % 4], q[(k + 3) % 4]
    long_ = float(np.hypot(*(b - a)))
    short = float(np.hypot(*(c - b)))
    rise = min(short / 2 * math.tan(math.radians(PITCH_DEG)), 6.0)
    ridge_z = eave + rise
    m_ad = (a + d) / 2
    m_bc = (b + c) / 2
    if kind == "hipped" and long_ > short:
        t = (b - a) / long_
        r0 = m_ad + t * short / 2
        r1 = m_bc - t * short / 2
    else:
        r0, r1 = m_ad, m_bc
    A, B, C, D = ([*a, eave], [*b, eave], [*c, eave], [*d, eave])
    R0, R1 = [*r0, ridge_z], [*r1, ridge_z]

    def uvs(pts):
        return [[p[0], -p[1]] for p in pts]
    mb.quad("slate", A, B, R1, R0, uvs([A, B, R1, R0]))
    mb.quad("slate", C, D, R0, R1, uvs([C, D, R0, R1]))
    if kind == "hipped" and long_ > short:
        for tri in ((B, C, R1), (D, A, R0)):
            _tri(mb, "slate", tri)
    else:
        for tri in ((B, C, R1), (D, A, R0)):
            _tri(mb, gable_mat, tri)


def _tri(mb, mat, tri):
    p = np.asarray(tri, dtype=np.float64)
    n = np.cross(p[1] - p[0], p[2] - p[0])
    n = n / (np.linalg.norm(n) or 1)
    horiz = p[1] - p[0]
    horiz = horiz / (np.linalg.norm(horiz) or 1)
    uv = [[float(np.dot(q - p[0], horiz)), float(p[:, 2].max() - q[2])] for q in p]
    mb.add(mat, p, np.tile(n, (3, 1)), uv, [0, 1, 2])
