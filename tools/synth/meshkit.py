"""Small deterministic mesh kit for authored (non-geographic) content.

Geometry is built in the authoring frame (x east, y north, z up, metres) relative to an asset
origin, then written as a GLB whose vertices are glTF Y-up: authoring (x, y, z) -> glTF (x, z, -y)
(geo_worker/glb.py:to_gltf, the only place the conversion happens).  Front faces are
counter-clockwise.  UVs are texture repeats: metres / tile_m (assets/starter_materials.json),
glTF convention (v down).  Output bytes depend only on the inputs.

Primitives are grouped per material; the GLB material order is the order given by `order` (or
first use), and asset manifests list the same names in the same order (slot 0 decides the
collision surface).
"""
import json
import math
import sys
import uuid
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "geo_worker"))
from glb import to_gltf, write_glb, MAX_VERTS_PER_PRIMITIVE  # noqa: E402

STARTER = ROOT / "assets/starter_materials.json"
UP = np.array([0.0, 0.0, 1.0])


def sid(*parts):
    """Stable UUID for synthetic/manual content: uuid5(URL, 'bobbinmill:' + ':'.join(parts))."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "bobbinmill:" + ":".join(str(p) for p in parts)))


def material_id(name):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "bobbinmill:material:" + name))


def load_starter():
    return {m["name"]: m for m in json.loads(STARTER.read_text())["materials"]}


class Tiles:
    def __init__(self, starter=None):
        starter = starter if starter is not None else load_starter()
        self.tile = {n: float(m["tile_m"]) for n, m in starter.items() if m.get("tile_m")}

    def __call__(self, name):
        return self.tile.get(name, 1.0)


TILES = Tiles()


def r6(v):
    """Round coordinates for JSON (6 decimals, no -0.0)."""
    if isinstance(v, (list, tuple, np.ndarray)):
        return [r6(x) for x in v]
    r = round(float(v), 6)
    return 0.0 if r == 0 else r


def yaw_quat(yaw_deg):
    """Rotation about authoring +Z (counter-clockwise seen from above), xyzw."""
    h = math.radians(yaw_deg) / 2
    s, c = round(math.sin(h), 9), round(math.cos(h), 9)
    n = math.sqrt(s * s + c * c)
    return [0.0, 0.0, s / n if s else 0.0, c / n]


class Mesh:
    """Triangles per material in the authoring frame, relative to the asset origin."""

    def __init__(self, order=()):
        self.parts = {}
        for m in order:
            self.parts[m] = [[], [], [], [], 0]

    def add(self, mat, pos, nor, uv_m, idx):
        pos = np.asarray(pos, dtype=np.float64)
        if len(pos) == 0:
            return
        p = self.parts.setdefault(mat, [[], [], [], [], 0])
        if p[4] + len(pos) > MAX_VERTS_PER_PRIMITIVE:
            raise ValueError(f"material {mat}: more than {MAX_VERTS_PER_PRIMITIVE} vertices")
        p[0].append(pos)
        p[1].append(np.asarray(nor, dtype=np.float64))
        p[2].append(np.asarray(uv_m, dtype=np.float64) / TILES(mat))
        p[3].append(np.asarray(idx, dtype=np.int64).reshape(-1) + p[4])
        p[4] += len(pos)

    # -- planar faces with automatic world-consistent UVs ------------------------------------
    @staticmethod
    def planar_uv(points, n):
        if abs(n[2]) > 0.7:
            return np.stack([points[:, 0], -points[:, 1] * np.sign(n[2])], axis=1)
        t = np.cross(UP, n)
        t /= np.linalg.norm(t)
        return np.stack([points @ t, -points[:, 2]], axis=1)

    def poly(self, mat, pts):
        """Planar convex polygon, counter-clockwise seen from the front (fan triangulation)."""
        q = np.asarray(pts, dtype=np.float64)
        n = np.zeros(3)
        for k in range(1, len(q) - 1):
            n += np.cross(q[k] - q[0], q[k + 1] - q[0])
        ln = np.linalg.norm(n)
        if ln < 1e-12:
            return
        n /= ln
        idx = []
        for k in range(1, len(q) - 1):
            idx += [0, k, k + 1]
        self.add(mat, q, np.tile(n, (len(q), 1)), self.planar_uv(q, n), idx)

    def quad(self, mat, a, b, c, d):
        self.poly(mat, [a, b, c, d])

    def box(self, mat, lo, hi, skip=(), mats=None):
        """Axis-aligned box lo..hi. skip: face names to omit ('-x','+x','-y','+y','-z','+z').
        mats: optional per-face material overrides."""
        x0, y0, z0 = lo
        x1, y1, z1 = hi
        faces = {
            "-x": [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)],
            "+x": [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)],
            "-y": [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)],
            "+y": [(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)],
            "-z": [(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)],
            "+z": [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],
        }
        for name, f in faces.items():
            if name not in skip:
                self.poly((mats or {}).get(name, mat), f)

    def cylinder(self, mat, centre, r0, r1, z0, z1, segments=12, caps=(True, True)):
        """Vertical frustum (smooth sides) from (centre, z0, radius r0) to (z1, radius r1)."""
        cx, cy = centre
        ang = np.linspace(0, 2 * math.pi, segments + 1)
        ring0 = np.stack([cx + r0 * np.cos(ang), cy + r0 * np.sin(ang), np.full_like(ang, z0)], 1)
        ring1 = np.stack([cx + r1 * np.cos(ang), cy + r1 * np.sin(ang), np.full_like(ang, z1)], 1)
        slope = (r0 - r1) / max(z1 - z0, 1e-9)
        nor = np.stack([np.cos(ang), np.sin(ang), np.full_like(ang, slope)], 1)
        nor /= np.linalg.norm(nor, axis=1, keepdims=True)
        pos = np.concatenate([ring0, ring1])
        nn = np.concatenate([nor, nor])
        rm = max(r0, r1)
        uv = np.concatenate([np.stack([ang * rm, -ring0[:, 2]], 1), np.stack([ang * rm, -ring1[:, 2]], 1)])
        m = segments + 1
        idx = []
        for k in range(segments):
            a, b, c, d = k, k + 1, m + k + 1, m + k
            idx += [a, b, c, a, c, d]
        self.add(mat, pos, nn, uv, idx)
        if caps[1] and r1 > 0:
            self.poly(mat, ring1[:-1])
        if caps[0] and r0 > 0:
            self.poly(mat, ring0[:-1][::-1])

    def blob(self, mat, centre, radii, rings=8, segments=12, wobble=0.0, seed=0):
        """Smooth closed ellipsoid with an optional deterministic radial wobble (foliage, rocks)."""
        cx, cy, cz = centre
        pos, nor, uv, idx = [], [], [], []
        for r in range(rings + 1):
            th = math.pi * r / rings
            for s in range(segments + 1):
                ph = 2 * math.pi * s / segments
                d = np.array([math.sin(th) * math.cos(ph), math.sin(th) * math.sin(ph), math.cos(th)])
                k = 1.0
                if wobble and 0 < r < rings:
                    ss = s % segments
                    k += wobble * math.sin(3.1 * ss + 1.7 * r + seed) * math.cos(2.3 * r + 0.9 * ss + seed)
                p = np.array([cx, cy, cz]) + d * np.array(radii) * k
                pos.append(p)
                n = d / np.array(radii)
                nor.append(n / np.linalg.norm(n))
                uv.append([ph * max(radii[:2]), -th * radii[2]])
        m = segments + 1
        for r in range(rings):
            for s in range(segments):
                a, b, c, d = r * m + s, r * m + s + 1, (r + 1) * m + s + 1, (r + 1) * m + s
                if r > 0:
                    idx += [a, d, b]
                if r < rings - 1:
                    idx += [b, d, c]
        self.add(mat, pos, nor, uv, idx)

    def empty(self):
        return all(p[4] == 0 for p in self.parts.values())

    def names(self):
        return [m for m, p in self.parts.items() if p[4]]

    def bounds(self):
        allp = np.concatenate([np.concatenate(p[0]) for p in self.parts.values() if p[4]])
        return allp.min(axis=0), allp.max(axis=0)

    def triangles(self):
        return sum(sum(len(i) for i in p[3]) // 3 for p in self.parts.values())

    def glb(self):
        names = self.names()
        prims = []
        for mat in names:
            pos, nor, uv, idx, _ = self.parts[mat]
            pos = np.concatenate(pos)
            nor = np.concatenate(nor)
            ln = np.linalg.norm(nor, axis=1, keepdims=True)
            nor = nor / np.where(ln > 0, ln, 1)
            prims.append({"positions": to_gltf(pos), "normals": to_gltf(nor),
                          "uvs": np.concatenate(uv), "indices": np.concatenate(idx)})
        return write_glb(prims, names, generator="bobbin-mill tools/synth"), names


def manifest_materials(names, source_dir, starter=None):
    """Material records (source manifest v2) for starter materials, with textures hard-linked
    (or copied) under source_dir/tex/<name>/ so manifest paths stay inside the manifest root."""
    import os
    import shutil
    starter = starter if starter is not None else load_starter()
    out = []
    for name in names:
        m = starter[name]
        tex = {"base": None, "normal": None, "orm": None, "ao": None, "roughness": None, "metallic": None}
        for role, key in (("base", "base"), ("normal", "normal"), ("orm", "arm"), ("ao", "ao"),
                          ("roughness", "roughness"), ("metallic", "metallic")):
            f = m.get("files", {}).get(key)
            if not f:
                continue
            src = ROOT / f
            rel = f"tex/{name}/{src.name}"
            dst = Path(source_dir) / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not (dst.exists() and dst.stat().st_size == src.stat().st_size and dst.read_bytes() == src.read_bytes()):
                if dst.exists():
                    dst.unlink()
                try:
                    os.link(src, dst)
                except OSError:
                    shutil.copyfile(src, dst)
            tex[role] = rel
        c = m.get("constants", {})
        out.append({"id": material_id(name), "name": name, "base_color": c.get("base_color", [1, 1, 1, 1]),
                    "metallic": c.get("metallic", 0.0), "roughness": c.get("roughness", 1.0),
                    "alpha": m.get("alpha", "opaque"), "alpha_cutoff": 0.5, "surface": m["surface"],
                    "max_size": m.get("runtime_max_size") or 1024, "textures": tex})
    return out
