"""Generate the SYNTHETIC 1 km x 1 km benchmark world (G2). Not real geography.

  python3 -B tools/synth/synthetic_world.py --out worlds/synthetic [--seed 20261129]

Writes <out>/world.json (schemas/world.schema.json), <out>/source/manifest.json (source manifest
version 2, docs/ASSET_CONTRACT_V1.md), <out>/source/meshes/*.glb, <out>/source/vehicles/hatchback.json,
<out>/source/tex/<material>/ (hard links to assets/materials) and <out>/source/report.json.
Everything is a pure function of the seed: two runs give byte-identical files.

Layout (authoring frame: x east, y north, z up, metres; origin at the SW corner; 8 x 8 runtime cells
of 125 m): gentle analytic hills; a 100 m street grid (centrelines at 50 + 100 k) of 9.375 m asphalt
carriageways with 3.125 m pavements raised 0.15 m behind kerbs; perimeter blocks of ten building
archetypes; three landmark plazas; three parks; a pond park with water exits, the player spawn and
a vehicle spawn; street furniture shared by many placements. See docs/SYNTHETIC_WORLD.md.
"""
import argparse
import hashlib
import json
import math
import shutil
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

import archetypes as arch  # noqa: E402
from meshkit import Mesh, manifest_materials, r6, sid, yaw_quat  # noqa: E402

TAG = "synthetic"
WORLD_KEY = "benchmark-1km-v1"
WORLD_ID = sid(TAG, "world", WORLD_KEY)
SIZE = 1000.0
CELL = 125.0
NCELL = 8
SP = 1.5625                       # terrain/road grid spacing (125 / 80)
NSQ = int(SIZE / SP)              # 640 squares per side
SQ_PER_CELL = int(CELL / SP)      # 80
ROADS = [50.0 + 100.0 * k for k in range(10)]
ROAD_HALF = 3 * SP                # 4.6875 -> 9.375 m carriageway
PAVE_HALF = 5 * SP                # 7.8125 -> 3.125 m pavements
KERB = 0.15
POND_C = (500.0, 500.0)
POND_AB = (26.0, 18.0)
POND_DEPTH = 1.5

PARKS = {(2, 7), (8, 3), (3, 2)}
POND_BLOCK = (5, 5)
PLAZAS = {(7, 8): "tower_concrete", (2, 4): "tower_sandstone", (8, 6): "clock_tower_brick"}
BUS_ROADS = (2, 5, 7)
AVENUES = (3, 6)

LOD_BUILDING = {"ratios": [0.5, 0.25], "max_error": 0.02}
LOD_PROP = {"ratios": [0.5, 0.25], "max_error": 0.02}
LOD_TERRAIN = {"ratios": [0.5, 0.25], "max_error": 0.002}


# ---- deterministic noise ---------------------------------------------------------------------------------

class Rand:
    """Hash-based deterministic random numbers (independent of numpy's generator streams)."""

    def __init__(self, seed):
        self.seed = int(seed)

    def u(self, *parts):
        h = hashlib.sha256(("%d|" % self.seed + "|".join(str(p) for p in parts)).encode()).digest()
        return int.from_bytes(h[:8], "little") / 2.0 ** 64


class Terrain:
    def __init__(self, rnd):
        self.ph = [2 * math.pi * rnd.u("phase", k) for k in range(8)]
        hc = self.base(np.array([POND_C[0]]), np.array([POND_C[1]]))[0]
        self.pond_ground = float(hc)
        self.pond_surface = round(float(hc) - 0.3, 4)
        self.pond_bottom = round(self.pond_surface - POND_DEPTH, 4)

    def base(self, x, y):
        p = self.ph
        return (10.0 + 3.0 * np.sin(2 * np.pi * x / 700 + p[0]) * np.cos(2 * np.pi * y / 900 + p[1])
                + 1.5 * np.sin(2 * np.pi * (x + y) / 420 + p[2])
                + 0.4 * np.sin(2 * np.pi * x / 97 + p[3]) * np.sin(2 * np.pi * y / 83 + p[4])
                + 0.15 * np.sin(2 * np.pi * (x - 2 * y) / 41 + p[5]))

    @staticmethod
    def pond_r(x, y):
        return np.sqrt(((x - POND_C[0]) / POND_AB[0]) ** 2 + ((y - POND_C[1]) / POND_AB[1]) ** 2)

    def height(self, x, y):
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        h = self.base(x, y)
        r = self.pond_r(x, y)
        w = 1.0 - smoothstep(1.5, 2.6, r)
        h = h * (1 - w) + self.pond_ground * w
        s = self.pond_surface
        bank = s + 0.3 * smoothstep(1.0, 1.2, r)
        h = np.where(r < 1.2, np.where(r < 1.0, s - POND_DEPTH * (1 - r * r), bank), h)
        return h


def smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


# ---- grid classification ---------------------------------------------------------------------------------

def strip_index(v):
    """0..10: number of road centrelines west/south of v."""
    return int(sum(1 for r in ROADS if r < v))


def road_dist(v):
    return np.min(np.abs(np.asarray(v)[..., None] - np.array(ROADS)), axis=-1)


class Grid:
    def __init__(self, terrain):
        xs = np.arange(NSQ + 1) * SP
        X, Y = np.meshgrid(xs, xs, indexing="ij")
        self.h = terrain.height(X, Y)                       # (641, 641) vertex heights
        e = SP
        hx = (terrain.height(X + e, Y) - terrain.height(X - e, Y)) / (2 * e)
        hy = (terrain.height(X, Y + e) - terrain.height(X, Y - e)) / (2 * e)
        n = np.stack([-hx, -hy, np.ones_like(hx)], axis=-1)
        self.n = n / np.linalg.norm(n, axis=-1, keepdims=True)
        c = (np.arange(NSQ) + 0.5) * SP
        dx, dy = road_dist(c), road_dist(c)
        DX, DY = np.meshgrid(dx, dy, indexing="ij")
        road = (DX < ROAD_HALF) | (DY < ROAD_HALF)
        pave = ~road & ((DX < PAVE_HALF) | (DY < PAVE_HALF))
        self.cls = np.where(road, 2, np.where(pave, 1, 0))  # (640, 640) square classes

    def surface(self, x, y, raised=False):
        """Exact mesh height at (x, y) (same triangulation as the terrain/road meshes)."""
        fi, fj = x / SP, y / SP
        i, j = min(int(fi), NSQ - 1), min(int(fj), NSQ - 1)
        fx, fy = fi - i, fj - j
        h = self.h
        h00, h10, h01, h11 = h[i, j], h[i + 1, j], h[i, j + 1], h[i + 1, j + 1]
        if fx >= fy:
            z = h00 + fx * (h10 - h00) + fy * (h11 - h10)
        else:
            z = h00 + fx * (h11 - h01) + fy * (h01 - h00)
        if raised and self.cls[i, j] == 1:
            z += KERB
        return float(z)


def block_type(bx, by):
    if bx in (0, 10) or by in (0, 10):
        return "belt"
    if (bx, by) == POND_BLOCK:
        return "pond"
    if (bx, by) in PARKS:
        return "park"
    if (bx, by) in PLAZAS:
        return "plaza"
    return "urban"


def terrain_material(x, y, rnd_ph):
    bt = block_type(strip_index(x), strip_index(y))
    if bt == "plaza":
        return "pavement"
    v = math.sin(x / 13.0 + rnd_ph[6]) * math.cos(y / 17.0 + rnd_ph[7]) + 0.5 * math.sin((x + y) / 7.0)
    if bt == "urban":
        return "soil" if v > 0.9 else "grass"
    return "soil" if v > 1.15 else "grass"


# ---- per-cell meshes ---------------------------------------------------------------------------------------

def cell_meshes(grid, terrain, ci, cj):
    """Terrain, road and pavement meshes for runtime cell (ci, cj); origin at the cell's SW corner."""
    i0, j0 = ci * SQ_PER_CELL, cj * SQ_PER_CELL
    ox, oy = i0 * SP, j0 * SP
    origin = np.array([ox, oy, 0.0])
    ter, road, pave = Mesh(), Mesh(), Mesh()
    buckets = {}
    for i in range(i0, i0 + SQ_PER_CELL):
        for j in range(j0, j0 + SQ_PER_CELL):
            c = grid.cls[i, j]
            if c == 0:
                key = ("t", terrain_material((i + 0.5) * SP, (j + 0.5) * SP, terrain.ph))
            elif c == 2:
                key = ("r", "asphalt")
            else:
                key = ("p", "pavement")
            buckets.setdefault(key, []).append((i, j))
    for (kind, mat), squares in sorted(buckets.items()):
        target = {"t": ter, "r": road, "p": pave}[kind]
        lift = KERB if kind == "p" else 0.0
        vid, pos, nor, idx = {}, [], [], []

        def v(a, b):
            k = (a, b)
            if k not in vid:
                vid[k] = len(pos)
                pos.append((a * SP - ox, b * SP - oy, grid.h[a, b] + lift))
                nor.append(grid.n[a, b])
            return vid[k]
        for i, j in squares:
            a, b, c, d = v(i, j), v(i + 1, j), v(i + 1, j + 1), v(i, j + 1)
            idx += [a, b, c, a, c, d]
        pos = np.array(pos)
        uv = np.stack([pos[:, 0] + ox, -(pos[:, 1] + oy)], axis=1)
        target.add(mat, pos, nor, uv, idx)
    # kerb faces: every pavement-square edge whose neighbour is not pavement
    for i in range(i0, i0 + SQ_PER_CELL):
        for j in range(j0, j0 + SQ_PER_CELL):
            if grid.cls[i, j] != 1:
                continue
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ni, nj = i + di, j + dj
                if 0 <= ni < NSQ and 0 <= nj < NSQ and grid.cls[ni, nj] == 1:
                    continue
                if di == 1:
                    e = [(i + 1, j), (i + 1, j + 1)]
                elif di == -1:
                    e = [(i, j + 1), (i, j)]
                elif dj == 1:
                    e = [(i + 1, j + 1), (i, j + 1)]
                else:
                    e = [(i, j), (i + 1, j)]
                p, q = e
                P = lambda g, up: (g[0] * SP - ox, g[1] * SP - oy, grid.h[g] + up)  # noqa: E731
                pave.quad("pavement", P(p, 0.0), P(q, 0.0), P(q, KERB), P(p, KERB))
    return origin, ter, road, pave


# ---- world layout ------------------------------------------------------------------------------------------

class World:
    def __init__(self, seed):
        self.rnd = Rand(seed)
        self.terrain = Terrain(self.rnd)
        self.grid = Grid(self.terrain)
        self.assets = {}        # name -> (asset record, mesh)
        self.placements = []
        self.counter = {}
        self.footprints = []    # (x0, y0, x1, y1) occupied by buildings (for prop avoidance)

    def asset(self, name, mesh, collision, lod, cast_shadow=True):
        if name not in self.assets:
            self.assets[name] = ({"id": sid(TAG, WORLD_KEY, "asset", name), "glb": f"meshes/{name}.glb",
                                  "materials": mesh.names(), "collision": collision, "lod": lod,
                                  "cast_shadow": cast_shadow}, mesh)
        return self.assets[name][0]["id"]

    def place(self, name, kind, pos, yaw=0.0, scale=1.0):
        k = self.counter.get(kind, 0)
        self.counter[kind] = k + 1
        x, y, z = pos
        if not (0.0 <= x < SIZE and 0.0 <= y < SIZE):
            raise ValueError(f"placement {kind}/{k} outside the world: {pos}")
        self.placements.append({"id": sid(TAG, WORLD_KEY, "placement", kind, k), "asset": self.assets[name][0]["id"],
                                "position_m": r6([x, y, z]), "rotation_xyzw": yaw_quat(yaw), "scale": r6(scale),
                                "_kind": kind})

    def free(self, x, y, margin=1.0):
        return all(not (a - margin <= x <= c + margin and b - margin <= y <= d + margin) for a, b, c, d in self.footprints)

    # ---- content ---------------------------------------------------------------------------
    def build(self):
        g, t = self.grid, self.terrain
        for ci in range(NCELL):
            for cj in range(NCELL):
                origin, ter, road, pave = cell_meshes(g, t, ci, cj)
                pos = (float(origin[0]), float(origin[1]), 0.0)
                self.asset(f"terrain_{ci}_{cj}", ter, "mesh", LOD_TERRAIN, cast_shadow=False)
                self.place(f"terrain_{ci}_{cj}", "terrain", pos)
                if not road.empty():
                    self.asset(f"road_{ci}_{cj}", road, "mesh", None, cast_shadow=False)
                    self.place(f"road_{ci}_{cj}", "road", pos)
                if not pave.empty():
                    self.asset(f"pavement_{ci}_{cj}", pave, "mesh", None, cast_shadow=False)
                    self.place(f"pavement_{ci}_{cj}", "pavement", pos)
        for spec in arch.BUILDINGS + arch.LANDMARKS:
            self.asset(spec[0], arch.building(spec), "mesh", LOD_BUILDING)
        for name, (fn, col) in arch.PROPS.items():
            self.asset(name, fn(), col, LOD_PROP)
        self.blocks()
        self.street_furniture()
        self.belt_trees()

    def block_bounds(self, b):
        lo = 0.0 if b == 0 else ROADS[b - 1] + PAVE_HALF
        hi = SIZE if b == 10 else ROADS[b] - PAVE_HALF
        return lo, hi

    def blocks(self):
        specs = {s[0]: s for s in arch.BUILDINGS + arch.LANDMARKS}
        names = [s[0] for s in arch.BUILDINGS]
        for bx in range(1, 10):
            for by in range(1, 10):
                bt = block_type(bx, by)
                x0, x1 = self.block_bounds(bx)
                y0, y1 = self.block_bounds(by)
                if bt == "urban":
                    self.perimeter(bx, by, x0, x1, y0, y1, names, specs)
                elif bt == "plaza":
                    name = PLAZAS[(bx, by)]
                    s = specs[name]
                    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
                    fy = cy - s[2] / 2
                    self.place(name, "landmark", (cx, fy, self.grid.surface(cx, fy)), 0.0)
                    self.footprints.append((cx - s[1] / 2, fy, cx + s[1] / 2, fy + s[2]))
                    for k in range(12):
                        a = 2 * math.pi * (k + 0.5) / 12
                        r = max(s[1], s[2]) / 2 + 9.0
                        px, py = cx + r * math.cos(a), cy + r * 0.9 * math.sin(a)
                        if k % 2:
                            self.place("tree", "tree", (px, py, self.grid.surface(px, py)),
                                       360 * self.rnd.u("pt", bx, by, k), 0.8 + 0.4 * self.rnd.u("ps", bx, by, k))
                        else:
                            yaw = math.degrees(math.atan2(-(cx - px), cy - py))
                            self.place("bench", "bench", (px, py, self.grid.surface(px, py)), yaw)
                elif bt == "park":
                    self.park(bx, by, x0, x1, y0, y1)
                elif bt == "pond":
                    self.pond(x0, x1, y0, y1)

    def perimeter(self, bx, by, x0, x1, y0, y1, names, specs):
        setback, maxd = 1.0, 22.0
        sides = [  # (start, end, fixed, axis, yaw): building front centre along the side
            ("S", x0 + 1.0, x1 - 1.0, y0 + setback, 0.0),
            ("N", x0 + 1.0, x1 - 1.0, y1 - setback, 180.0),
            ("W", y0 + setback + maxd + 1.5, y1 - setback - maxd - 1.5, x0 + setback, -90.0),
            ("E", y0 + setback + maxd + 1.5, y1 - setback - maxd - 1.5, x1 - setback, 90.0),
        ]
        for side, s0, s1, fixed, yaw in sides:
            s = s0 + 3.0 * self.rnd.u("gap0", bx, by, side)
            k = 0
            while True:
                name = names[int(self.rnd.u("arch", bx, by, side, k) * len(names))]
                w, d = specs[name][1], specs[name][2]
                if s + w > s1:
                    break
                c = s + w / 2
                if self.rnd.u("empty", bx, by, side, k) < 0.18:
                    # empty lot: a tree and a bench in a small yard
                    if side in "SN":
                        px, py = c, fixed + (6.0 if side == "S" else -6.0)
                    else:
                        px, py = fixed + (6.0 if side == "W" else -6.0), c
                    self.place("tree", "tree", (px, py, self.grid.surface(px, py)), 360 * self.rnd.u("yt", bx, by, side, k))
                else:
                    if side in "SN":
                        px, py = c, fixed
                        fp = (c - w / 2, fixed, c + w / 2, fixed + d) if side == "S" else (c - w / 2, fixed - d, c + w / 2, fixed)
                    else:
                        px, py = fixed, c
                        fp = (fixed, c - w / 2, fixed + d, c + w / 2) if side == "W" else (fixed - d, c - w / 2, fixed, c + w / 2)
                    self.place(name, "building", (px, py, self.grid.surface(px, py)), yaw)
                    self.footprints.append(fp)
                s += w + 0.5 + 3.0 * self.rnd.u("gap", bx, by, side, k)
                k += 1
        # courtyard trees
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        for k in range(3):
            px = cx + (self.rnd.u("cx", bx, by, k) - 0.5) * 12
            py = cy + (self.rnd.u("cy", bx, by, k) - 0.5) * 12
            if self.free(px, py, 3.0):
                self.place("tree", "tree", (px, py, self.grid.surface(px, py)), 360 * self.rnd.u("cyaw", bx, by, k),
                           0.7 + 0.5 * self.rnd.u("csc", bx, by, k))

    def park(self, bx, by, x0, x1, y0, y1):
        n = 0
        for a in range(6):
            for b in range(6):
                px = x0 + 6 + (a + 0.5) * (x1 - x0 - 12) / 6 + (self.rnd.u("jx", bx, by, a, b) - 0.5) * 6
                py = y0 + 6 + (b + 0.5) * (y1 - y0 - 12) / 6 + (self.rnd.u("jy", bx, by, a, b) - 0.5) * 6
                if self.rnd.u("keep", bx, by, a, b) < 0.7:
                    self.place("tree", "tree", (px, py, self.grid.surface(px, py)), 360 * self.rnd.u("yaw", bx, by, a, b),
                               0.75 + 0.5 * self.rnd.u("sc", bx, by, a, b))
                    n += 1
        for k in range(4):
            px = x0 + 10 + k * (x1 - x0 - 20) / 3
            py = (y0 + y1) / 2
            self.place("bench", "bench", (px, py, self.grid.surface(px, py)), 0.0)
            self.place("litter_bin", "litter_bin", (px + 1.6, py, self.grid.surface(px + 1.6, py)), 0.0)

    def pond(self, x0, x1, y0, y1):
        t = self.terrain
        a, b = POND_AB
        n = 48
        self.pond_polygon = [r6([POND_C[0] + a * math.cos(2 * math.pi * k / n), POND_C[1] + b * math.sin(2 * math.pi * k / n)])
                             for k in range(n)]
        self.pond_exits = []
        for k in range(14):
            ang = 2 * math.pi * (k + 0.25) / 14
            px, py = POND_C[0] + 1.06 * a * math.cos(ang), POND_C[1] + 1.06 * b * math.sin(ang)
            self.pond_exits.append(r6([px, py, self.grid.surface(px, py)]))
        for k in range(16):
            ang = 2 * math.pi * k / 16
            px, py = POND_C[0] + 1.55 * a * math.cos(ang), POND_C[1] + 1.65 * b * math.sin(ang)
            self.place("tree", "tree", (px, py, self.grid.surface(px, py)), 22.5 * k, 0.8 + 0.4 * self.rnd.u("pond", k))
        for k in range(6):
            ang = 2 * math.pi * (k + 0.5) / 6
            px, py = POND_C[0] + 1.3 * a * math.cos(ang), POND_C[1] + 1.35 * b * math.sin(ang)
            yaw = math.degrees(math.atan2(-(POND_C[0] - px), POND_C[1] - py))
            self.place("bench", "bench", (px, py, self.grid.surface(px, py)), yaw)
        # player spawn on the lawn south of the pond, facing north over the water
        sx, sy = POND_C[0], POND_C[1] - 1.45 * b
        self.spawn = {"id": sid(TAG, WORLD_KEY, "spawn", 0), "position_m": r6([sx, sy, self.grid.surface(sx, sy) + 0.05]),
                      "yaw_deg": 0.0}
        # vehicle on the street south of the pond park (y = 450), eastbound in the left (north) lane
        vx, vy = POND_C[0] + 12.0, ROADS[4] + 2.3
        self.vehicle = {"id": sid(TAG, WORLD_KEY, "vehicle", 0), "definition": "vehicles/hatchback.json",
                        "position_m": r6([vx, vy, self.grid.surface(vx, vy) + 0.05]), "yaw_deg": -90.0}

    def street_furniture(self):
        g = self.grid
        lamp_off = ROAD_HALF + 0.6
        for k, rc in enumerate(ROADS):
            for axis in "xy":                       # axis: direction the road runs along
                for side in (-1, 1):
                    for m in range(40):
                        s = 12.5 + 25.0 * m
                        off = rc + side * lamp_off
                        x, y = (s, off) if axis == "x" else (off, s)
                        yaw = (0.0 if side < 0 else 180.0) if axis == "x" else (-90.0 if side < 0 else 90.0)
                        self.place("streetlight", "streetlight", (x, y, g.surface(x, y, True)), yaw)
                    # benches + bins mid-block, alternating sides
                    for m in range(10):
                        if (m + k) % 2 != (0 if side < 0 else 1):
                            continue
                        s = 100.0 * m + 2.0
                        if s < 8.0:
                            continue
                        off = rc + side * (PAVE_HALF - 0.6)
                        x, y = (s, off) if axis == "x" else (off, s)
                        yaw = (180.0 if side < 0 else 0.0) if axis == "x" else (90.0 if side < 0 else -90.0)
                        self.place("bench", "bench", (x, y, g.surface(x, y, True)), yaw)
                        x2, y2 = ((s + 1.7, off) if axis == "x" else (off, s + 1.7))
                        self.place("litter_bin", "litter_bin", (x2, y2, g.surface(x2, y2, True)), 0.0)
                    # bus shelters
                    if k in BUS_ROADS:
                        for m in range(5):
                            s = 200.0 * m + (75.0 if side < 0 else 125.0)
                            off = rc + side * (PAVE_HALF - 1.7)
                            x, y = (s, off) if axis == "x" else (off, s)
                            yaw = (180.0 if side < 0 else 0.0) if axis == "x" else (90.0 if side < 0 else -90.0)
                            self.place("bus_shelter", "bus_shelter", (x, y, g.surface(x, y, True)), yaw)
                    # avenue trees between the lamps
                    if k in AVENUES:
                        for m in range(1, 40):
                            s = 25.0 * m
                            if min(abs(s - r) for r in ROADS) < 10.0:
                                continue
                            off = rc + side * (ROAD_HALF + 1.8)
                            x, y = (s, off) if axis == "x" else (off, s)
                            self.place("tree", "tree", (x, y, g.surface(x, y, True)), 360 * self.rnd.u("av", k, axis, side, m),
                                       0.85 + 0.3 * self.rnd.u("avs", k, axis, side, m))
        # bollards at every junction corner (two per corner)
        for rx in ROADS:
            for ry in ROADS:
                for sx in (-1, 1):
                    for sy in (-1, 1):
                        cx, cy = rx + sx * (ROAD_HALF + 0.45), ry + sy * (ROAD_HALF + 0.45)
                        for dx, dy in ((sx * 1.2, 0.0), (0.0, sy * 1.2)):
                            x, y = cx + dx, cy + dy
                            self.place("bollard", "bollard", (x, y, g.surface(x, y, True)), 0.0)

    def belt_trees(self):
        k = 0
        for edge in range(4):
            for m in range(50):
                s = 10.0 + 20.0 * m + (self.rnd.u("belt", edge, m) - 0.5) * 6
                d = 14.0 + self.rnd.u("beltd", edge, m) * 16.0
                if min(abs(s - r) for r in ROADS) < 12.0:
                    continue
                x, y = [(s, d), (s, SIZE - d), (d, s), (SIZE - d, s)][edge]
                self.place("tree", "tree", (x, y, self.grid.surface(x, y)), 360 * self.rnd.u("belty", edge, m),
                           0.8 + 0.5 * self.rnd.u("belts", edge, m))
                k += 1

    def roads_features(self):
        out = []
        for k, rc in enumerate(ROADS):
            for axis in "xy":
                pts = []
                for m in range(41):
                    s = min(25.0 * m, SIZE - 0.01)
                    x, y = (s, rc) if axis == "x" else (rc, s)
                    pts.append(r6([x, y, self.grid.surface(x, y)]))
                name = f"Synthetic {'East-West' if axis == 'x' else 'North-South'} Street {k + 1}"
                out.append({"id": sid(TAG, WORLD_KEY, "road", axis, k), "kind": "residential", "name": name,
                            "lanes": 2, "oneway": False, "width_m": 2 * ROAD_HALF, "layer": 0, "points_m": pts,
                            "source": {"provider": "synthetic", "note": "SYNTHETIC street grid, not real geography",
                                       "driving_side": "left"}})
        return out


# ---- output ------------------------------------------------------------------------------------------------

def generate(out, seed=20261129):
    out = Path(out)
    src = out / "source"
    w = World(seed)
    w.build()
    meshes = src / "meshes"
    if meshes.exists():
        shutil.rmtree(meshes)
    meshes.mkdir(parents=True)
    tri = {}
    used_mats = set()
    for name, (rec, mesh) in sorted(w.assets.items()):
        data, names = mesh.glb()
        (src / rec["glb"]).write_bytes(data)
        tri[name] = mesh.triangles()
        used_mats.update(names)
    order = sorted(used_mats)
    mats = manifest_materials(order, src)
    mid = {m["name"]: m["id"] for m in mats}
    assets = []
    for name, (rec, _) in sorted(w.assets.items()):
        a = dict(rec)
        a["materials"] = [mid[n] for n in rec["materials"]]
        assets.append(a)
    (src / "vehicles").mkdir(exist_ok=True)
    shutil.copyfile(ROOT / "data/vehicles/hatchback.json", src / "vehicles/hatchback.json")
    collections = {}
    for p in w.placements:
        x, y = p["position_m"][:2]
        ci, cj = int(x // CELL), int(y // CELL)
        collections.setdefault(sid(TAG, WORLD_KEY, "collection", "cell", ci, cj), []).append(p["id"])
    kinds = {}
    placements = []
    for p in w.placements:
        kinds[p["_kind"]] = kinds.get(p["_kind"], 0) + 1
        placements.append({k: v for k, v in p.items() if k != "_kind"})
    water = {"id": sid(TAG, WORLD_KEY, "water", "pond"), "polygon_m": w.pond_polygon,
             "surface_z_m": w.terrain.pond_surface, "bottom_z_m": w.terrain.pond_bottom, "exits": w.pond_exits}
    manifest = {"version": 2, "id": WORLD_ID, "cell_m": CELL, "materials": mats,
                "assets": sorted(assets, key=lambda a: a["id"]),
                "placements": sorted(placements, key=lambda p: p["id"]),
                "collections": {k: sorted(v) for k, v in sorted(collections.items())},
                "features": {"spawns": [w.spawn], "water": [water], "interiors": [], "doors": [],
                             "vehicles": [w.vehicle], "roads": sorted(w.roads_features(), key=lambda r: r["id"])}}
    world = {"version": 1, "id": WORLD_ID, "crs": "EPSG:27700", "origin_e": 0, "origin_n": 0, "h0": 0.0,
             "chunk_m": 250, "cell_m": CELL, "buffer_m": 0}
    out.mkdir(parents=True, exist_ok=True)
    (out / "world.json").write_text(json.dumps(world, indent=1) + "\n")
    (src / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=False) + "\n")
    asset_tris = {n: tri[n] for n in tri}
    by_asset = {}
    for p in w.placements:
        by_asset[p["asset"]] = by_asset.get(p["asset"], 0) + 1
    name_of = {rec["id"]: n for n, (rec, _) in w.assets.items()}
    instanced = sum(asset_tris[name_of[a]] * c for a, c in by_asset.items())
    report = {"synthetic": True, "note": "SYNTHETIC benchmark world; not real geography",
              "world": WORLD_ID, "seed": seed, "size_m": SIZE, "cells": NCELL * NCELL,
              "assets": len(assets), "materials": len(mats), "placements": len(placements),
              "placements_by_kind": dict(sorted(kinds.items())), "collections": len(collections),
              "roads": len(manifest["features"]["roads"]),
              "lod0_triangles_unique": sum(asset_tris.values()), "lod0_triangles_instanced": instanced,
              "asset_triangles": dict(sorted(asset_tris.items())),
              "max_terrain_vertices_per_cell": max(sum(p[4] for p in w.assets[n][1].parts.values())
                                                   for n in w.assets if n.startswith("terrain_")),
              "pond": {"surface_z_m": w.terrain.pond_surface, "bottom_z_m": w.terrain.pond_bottom},
              "spawn": w.spawn, "vehicle": {k: w.vehicle[k] for k in ("position_m", "yaw_deg")}}
    (src / "report.json").write_text(json.dumps(report, indent=1) + "\n")
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default=str(ROOT / "worlds/synthetic"))
    p.add_argument("--seed", type=int, default=20261129)
    a = p.parse_args(argv)
    r = generate(a.out, a.seed)
    print(json.dumps({k: v for k, v in r.items() if k != "asset_triangles"}, indent=1))


if __name__ == "__main__":
    main()
