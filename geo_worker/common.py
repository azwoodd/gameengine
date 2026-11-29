"""Shared helpers: stable IDs, materials, mesh building, global grid splitting, canonical JSON."""
import hashlib
import json
import math
import uuid

import numpy as np

from glb import to_gltf, write_glb, MAX_VERTS_PER_PRIMITIVE

GENERATOR = {"name": "bobbin-mill geo_worker", "version": "1.0.0"}

# Semantic material names referenced by generated geometry (assets/starter_materials.json).
MATERIALS = ["brick", "sandstone", "slate", "cobble", "asphalt", "concrete", "pavement", "metal",
             "grass", "soil", "wood", "glass", "stone", "water_edge"]

# Used when assets/starter_materials.json is absent: constant colours (linear-ish sRGB values).
FALLBACK_COLOURS = {
    "brick": [0.55, 0.27, 0.2, 1], "sandstone": [0.72, 0.6, 0.45, 1], "slate": [0.25, 0.27, 0.3, 1],
    "cobble": [0.42, 0.4, 0.38, 1], "asphalt": [0.18, 0.18, 0.19, 1], "concrete": [0.6, 0.6, 0.58, 1],
    "pavement": [0.55, 0.54, 0.52, 1], "metal": [0.35, 0.36, 0.38, 1], "grass": [0.25, 0.4, 0.15, 1],
    "soil": [0.35, 0.27, 0.2, 1], "wood": [0.45, 0.32, 0.2, 1], "glass": [0.85, 0.9, 0.9, 0.25],
    "stone": [0.5, 0.47, 0.42, 1], "water_edge": [0.16, 0.15, 0.13, 1],
}

DEFAULT_TILE_M = {"glass": 1.0, "water_edge": 1.0}


def stable_id(provider, source_id, part):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"bobbinmill:{provider}:{source_id}:{part}"))


def material_id(name):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "bobbinmill:material:" + name))


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def rnd(v, nd=4):
    """Round floats for JSON records (geometry in GLBs keeps full float32)."""
    if isinstance(v, (list, tuple)):
        return [rnd(x, nd) for x in v]
    if isinstance(v, (float, np.floating)):
        r = round(float(v), nd)
        return 0.0 if r == 0 else r
    if isinstance(v, np.integer):
        return int(v)
    return v


def hash01(*parts):
    """Deterministic pseudo-random number in [0, 1) from arbitrary parts."""
    h = hashlib.sha256("|".join(str(p) for p in parts).encode()).digest()
    return int.from_bytes(h[:8], "little") / 2.0 ** 64


class MaterialTable:
    """tile_m per semantic material, from assets/starter_materials.json when present."""

    def __init__(self, starter=None):
        self.tile = {}
        self.entries = {}
        for m in (starter or {}).get("materials", []):
            self.entries[m["name"]] = m
            if m.get("tile_m"):
                self.tile[m["name"]] = float(m["tile_m"])

    def tile_m(self, name):
        return self.tile.get(name, DEFAULT_TILE_M.get(name, 2.0))


class MeshBuilder:
    """Accumulates triangles per material in the authoring frame, relative to a local origin."""

    def __init__(self, materials, origin):
        self.mt = materials
        self.origin = np.asarray(origin, dtype=np.float64)
        self.parts = {}   # material -> [positions list, normals list, uvs list, indices list, count]

    def _part(self, mat):
        return self.parts.setdefault(mat, [[], [], [], [], 0])

    def add(self, mat, pos, nor, uv_m, idx):
        """pos/nor (N,3) authoring frame (absolute), uv_m (N,2) in metres, idx (M,) local indices."""
        pos = np.asarray(pos, dtype=np.float64)
        if len(pos) == 0:
            return
        p = self._part(mat)
        if p[4] + len(pos) > MAX_VERTS_PER_PRIMITIVE:
            raise ValueError(f"material {mat}: more than {MAX_VERTS_PER_PRIMITIVE} vertices in one mesh")
        tile = self.mt.tile_m(mat)
        p[0].append(pos - self.origin)
        p[1].append(np.asarray(nor, dtype=np.float64))
        p[2].append(np.asarray(uv_m, dtype=np.float64) / tile)
        p[3].append(np.asarray(idx, dtype=np.int64) + p[4])
        p[4] += len(pos)

    def quad(self, mat, a, b, c, d, uv=None):
        """Planar quad a-b-c-d counter-clockwise seen from the front; flat normal."""
        q = np.array([a, b, c, d], dtype=np.float64)
        n = np.cross(q[1] - q[0], q[2] - q[0])
        ln = np.linalg.norm(n)
        if ln < 1e-12:
            n = np.cross(q[2] - q[0], q[3] - q[0])
            ln = np.linalg.norm(n)
            if ln < 1e-12:
                return
        n = n / ln
        if uv is None:
            uv = [[0, 0], [1, 0], [1, 1], [0, 1]]
        self.add(mat, q, np.tile(n, (4, 1)), uv, [0, 1, 2, 0, 2, 3])

    def wall(self, mat, p0, p1, z0, z1, u0=0.0, outward=None):
        """Vertical quad from p0 to p1 (xy) between heights z0 < z1, facing to the right of p0->p1
        unless `outward` says otherwise.  UV: u along the wall (metres), v down from the top."""
        p0 = np.asarray(p0, dtype=np.float64)
        p1 = np.asarray(p1, dtype=np.float64)
        length = float(np.hypot(*(p1[:2] - p0[:2])))
        if length < 1e-6 or z1 - z0 < 1e-6:
            return u0
        a = [p0[0], p0[1], z0]
        b = [p1[0], p1[1], z0]
        c = [p1[0], p1[1], z1]
        d = [p0[0], p0[1], z1]
        h = z1 - z0
        uv = [[u0, h], [u0 + length, h], [u0 + length, 0], [u0, 0]]
        # a-b-c-d CCW seen from the right-hand side of p0->p1
        self.quad(mat, a, b, c, d, uv)
        return u0 + length

    def empty(self):
        return not self.parts

    def bounds(self):
        allp = np.concatenate([np.concatenate(p[0]) for p in self.parts.values()])
        return allp.min(axis=0) + self.origin, allp.max(axis=0) + self.origin

    def glb(self):
        names = sorted(self.parts)
        prims = []
        for mat in names:
            pos, nor, uv, idx, _ = self.parts[mat]
            pos = np.concatenate(pos)
            nor = np.concatenate(nor)
            ln = np.linalg.norm(nor, axis=1, keepdims=True)
            nor = nor / np.where(ln > 0, ln, 1)
            prims.append({"positions": to_gltf(pos), "normals": to_gltf(nor),
                          "uvs": np.concatenate(uv), "indices": np.concatenate(idx)})
        return write_glb(prims, names), names


def split_polyline_on_grid(points, chunk_m, max_step=None):
    """Split a polyline (N,2|3) at every chunk grid line it crosses and densify it.

    Returns a list of vertices (x, y, s, seg, kind) where s is the arc length from the start of
    the source polyline, seg is the index of the source segment the vertex lies on and kind is
    'orig' (source vertex), 'grid' (split point on a chunk line) or 'dens' (densified).
    Computation depends only on the source polyline, never on which chunk asks, so split vertices
    are bit-identical on both sides of a boundary.
    """
    pts = np.asarray(points, dtype=np.float64)[:, :2]
    out = [(pts[0, 0], pts[0, 1], 0.0, 0, "orig")]
    s_acc = 0.0
    for k in range(len(pts) - 1):
        (x0, y0), (x1, y1) = pts[k], pts[k + 1]
        dx, dy = x1 - x0, y1 - y0
        seglen = math.hypot(dx, dy)
        if seglen == 0:
            continue
        ts = set()
        for axis, a0, a1 in ((0, x0, x1), (1, y0, y1)):
            if a0 == a1:
                continue
            lo, hi = sorted((a0, a1))
            g = math.floor(lo / chunk_m) + 1
            while g * chunk_m < hi:
                ts.add(((g * chunk_m - a0) / (a1 - a0), axis, g * chunk_m))
                g += 1
        events = sorted(ts)
        cuts = []
        for t, axis, val in events:
            if 0 < t < 1:
                x = val if axis == 0 else x0 + t * dx
                y = val if axis == 1 else y0 + t * dy
                cuts.append((t, x, y, "grid"))
        if max_step:
            n = int(math.ceil(seglen / max_step))
            for q in range(1, n):
                cuts.append((q / n, x0 + q / n * dx, y0 + q / n * dy, "dens"))
        cuts.sort()
        for t, x, y, kind in cuts:
            out.append((x, y, s_acc + t * seglen, k, kind))
        s_acc += seglen
        out.append((x1, y1, s_acc, k, "orig"))
    # drop densified points that coincide with grid cuts
    clean = [out[0]]
    for v in out[1:]:
        if abs(v[2] - clean[-1][2]) < 1e-9:
            if v[4] == "grid":
                clean[-1] = v
            continue
        clean.append(v)
    return clean


def chunk_of(x, y, chunk_m):
    return (math.floor(x / chunk_m), math.floor(y / chunk_m))


def partition_by_chunk(verts, chunk_m):
    """Group consecutive split vertices into runs that lie in one chunk.

    Each run shares its first/last vertex with the neighbouring run (the grid split point).
    Returns [(chunk (i, j), [vertex indices])]."""
    runs = []
    for k in range(len(verts) - 1):
        mx = (verts[k][0] + verts[k + 1][0]) / 2
        my = (verts[k][1] + verts[k + 1][1]) / 2
        c = chunk_of(mx, my, chunk_m)
        if runs and runs[-1][0] == c and runs[-1][1][-1] == k:
            runs[-1][1].append(k + 1)
        else:
            runs.append((c, [k, k + 1]))
    return runs


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def yaw_quaternion(yaw_deg):
    """Rotation about authoring +Z (up); yaw 0 = facing north, positive = counter-clockwise."""
    h = math.radians(yaw_deg) / 2
    return [0.0, 0.0, round(math.sin(h), 9), round(math.cos(h), 9)]


def yaw_from_direction(dx, dy):
    """Yaw (deg) facing along authoring direction (dx east, dy north): 0 north, +CCW (west)."""
    return math.degrees(math.atan2(-dx, dy))
