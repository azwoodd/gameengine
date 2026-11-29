"""Terrain height model and per-runtime-cell grid meshes.

H(x, y) = DTM (bilinear between 1 m pixel centres) -> blended towards ground-road profiles
(smooth falloff) -> cut to the bed inside water polygons.  H depends only on the absolute
position and the global source set, so vertices on a shared cell/chunk edge are identical.
"""
import numpy as np
import shapely

import roads as roadmod
import water as watermod
from common import MeshBuilder

GRASS = {"grass", "park", "garden", "village_green", "recreation_ground", "meadow", "wood", "forest"}
SOIL = {"construction", "brownfield", "allotments", "farmland"}
PAVED = {"pedestrian"}


class HeightModel:
    def __init__(self, src, pieces, bodies):
        self.src = src
        self.pieces = pieces
        self.bodies = bodies

    def __call__(self, x, y, bounds=None):
        x = np.asarray(x, dtype=np.float64).ravel()
        y = np.asarray(y, dtype=np.float64).ravel()
        base = self.src.dtm.bilinear(x, y)
        missing = ~np.isfinite(base)
        base = np.where(missing, 0.0, base)
        if bounds is None:
            bounds = (x.min(), y.min(), x.max(), y.max())
        near = roadmod.terrain_influence(self.pieces, bounds)
        z, w = roadmod.flatten(near, x, y, base)
        z, wet = watermod.carve(self.bodies, x, y, z)
        return z, {"missing": missing, "road_weight": w, "wet": wet}


class SurfaceClasses:
    def __init__(self, src):
        def union(classes):
            gs = [f.geom for f in src.of("land_use") + src.of("land")
                  if f.props.get("class") in classes and f.geom.geom_type in ("Polygon", "MultiPolygon")]
            if not gs:
                return None
            u = shapely.union_all([shapely.make_valid(g) for g in gs])
            shapely.prepare(u)
            return u
        self.grass = union(GRASS)
        self.soil = union(SOIL)
        self.paved = union(PAVED)

    def classify(self, x, y, wet):
        mat = np.full(len(x), "concrete", dtype=object)
        for geom, name in ((self.paved, "pavement"), (self.soil, "soil"), (self.grass, "grass")):
            if geom is not None:
                mat[shapely.contains_xy(geom, x, y)] = name
        mat[wet] = "soil"
        return mat


def cell_mesh(hm, classes, mt, cell, cell_m, spacing=1.0):
    """Grid mesh for runtime cell (ci, cj); origin at the cell centre (z = 0)."""
    ci, cj = cell
    n = int(round(cell_m / spacing))
    x0, y0 = ci * cell_m, cj * cell_m
    ix = np.arange(-1, n + 2)
    gx, gy = np.meshgrid(x0 + ix * spacing, y0 + ix * spacing)     # rows = north index
    bounds = (x0 - spacing, y0 - spacing, x0 + cell_m + spacing, y0 + cell_m + spacing)
    zz, info = hm(gx.ravel(), gy.ravel(), bounds)
    zz = zz.reshape(gx.shape)
    # central-difference normals using the one-sample apron (identical across seams)
    dzdx = (zz[1:-1, 2:] - zz[1:-1, :-2]) / (2 * spacing)
    dzdy = (zz[2:, 1:-1] - zz[:-2, 1:-1]) / (2 * spacing)
    X, Y, Z = gx[1:-1, 1:-1], gy[1:-1, 1:-1], zz[1:-1, 1:-1]
    nor = np.stack([-dzdx, -dzdy, np.ones_like(dzdx)], axis=-1)
    nor /= np.linalg.norm(nor, axis=-1, keepdims=True)
    m = n + 1
    pos = np.stack([X, Y, Z], axis=-1).reshape(-1, 3)
    nor = nor.reshape(-1, 3)
    uv = np.stack([X.ravel(), -Y.ravel()], axis=1)
    # two triangles per quad, consistent diagonal; classify by triangle centroid
    r, c = np.meshgrid(np.arange(n), np.arange(n), indexing="ij")
    v00 = (r * m + c).ravel()
    v01 = v00 + 1
    v10 = v00 + m
    v11 = v10 + 1
    tris = np.concatenate([np.stack([v00, v01, v11], 1), np.stack([v00, v11, v10], 1)])
    cx = pos[tris, 0].mean(axis=1)
    cy = pos[tris, 1].mean(axis=1)
    wet = info["wet"].reshape(gx.shape)[1:-1, 1:-1].ravel()
    twet = wet[tris].all(axis=1)
    mats = classes.classify(cx, cy, twet)
    mb = MeshBuilder(mt, [x0 + cell_m / 2, y0 + cell_m / 2, 0.0])
    for name in sorted(set(mats)):
        t = tris[mats == name]
        used, inv = np.unique(t.ravel(), return_inverse=True)
        mb.add(name, pos[used], nor[used], uv[used], inv)
    missing = info["missing"].reshape(gx.shape)[1:-1, 1:-1]
    roadw = info["road_weight"].reshape(gx.shape)[1:-1, 1:-1]
    edges = {"south": Z[0, :], "north": Z[-1, :], "west": Z[:, 0], "east": Z[:, -1]}
    stats = {"vertices": int(len(pos)), "triangles": int(len(tris)),
             "dtm_missing_fraction": round(float(missing.mean()), 6),
             "road_modified_fraction": round(float((roadw > 0).mean()), 4),
             "water_bed_fraction": round(float(wet.mean()), 4),
             "z_min": round(float(Z.min()), 3), "z_max": round(float(Z.max()), 3),
             "materials": {k: int((mats == k).sum()) for k in sorted(set(mats))}}
    return mb, edges, stats
