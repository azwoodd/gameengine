"""Fictional Castlefield warehouse interior (G5): tools/synth/warehouse.py -> overrides.json additions.

Checks the assembled source manifest (worlds/castlefield/source/manifest.json) carries the interior,
door, shell and furniture, that the portal graph is valid, doorway clear sizes suit the character
capsule, the shell mesh leaves walkable openings free and closes the windows, furniture lies inside
rooms, and the door is bound to its portal. No network, no native tools.
"""
import json
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/synth"))
sys.path.insert(0, str(ROOT / "geo_worker"))

import warehouse as wh  # noqa: E402
from glb import read_glb  # noqa: E402

WORLD = ROOT / "worlds/castlefield"
SRC = WORLD / "source"


def basis(p):
    """Authoring (x east, y north, z up) -> runtime (x, y up, z = -north)."""
    return np.array([p[0], p[2], -p[1]], dtype=np.float64)


def tri_box_overlap(tri, lo, hi):
    """Separating-axis test: does triangle (3,3) intersect the open box lo..hi?"""
    c = (lo + hi) / 2
    h = (hi - lo) / 2
    v = tri - c
    e = [v[1] - v[0], v[2] - v[1], v[0] - v[2]]
    axes = [np.eye(3)[i] for i in range(3)] + [np.cross(e[0], e[1])]
    axes += [np.cross(np.eye(3)[i], ej) for i in range(3) for ej in e]
    for a in axes:
        if np.linalg.norm(a) < 1e-12:
            continue
        p = v @ a
        r = h @ np.abs(a)
        if p.min() >= r - 1e-9 or p.max() <= -r + 1e-9:
            return False
    return True


class WarehouseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((SRC / "manifest.json").read_text(encoding="utf-8"))
        cls.overrides = json.loads((SRC / "overrides.json").read_text(encoding="utf-8"))
        cls.ids = wh.ids()
        f = cls.manifest["features"]
        cls.interior = next((i for i in f["interiors"] if i["id"] == cls.ids["interior"]), None)
        cls.door = next((d for d in f["doors"] if d["id"] == cls.ids["door"]), None)
        cls.placements = {p["id"]: p for p in cls.manifest["placements"]}
        cls.assets = {a["id"]: a for a in cls.manifest["assets"]}

    def test_overrides_match_generator(self):
        recs, files = wh.additions()
        mine = {r["id"]: r for r in recs}
        present = {a["id"]: a for a in self.overrides["additions"] if a["id"] in mine}
        self.assertEqual(present, mine)
        for rel, data in files.items():
            self.assertEqual((SRC / rel).read_bytes(), data, rel)

    def test_manifest_contains_interior_and_door(self):
        self.assertIsNotNone(self.interior)
        self.assertIsNotNone(self.door)
        self.assertIn(self.ids["shell"], self.placements)
        self.assertIn(self.ids["door_placement"], self.placements)
        for a in self.overrides["additions"]:
            if "placement" in a:
                self.assertIn(a["id"], self.placements)
                self.assertIn(a["asset"]["id"], self.assets)
        shell = self.assets[self.placements[self.ids["shell"]]["asset"]]
        self.assertEqual(shell["collision"], "mesh")
        self.assertEqual(self.assets[self.placements[self.ids["door_placement"]]["asset"]]["collision"], "box")

    def test_rooms(self):
        rooms = self.interior["rooms"]
        self.assertEqual(len(rooms), 2)
        for r in rooms:
            lo, hi = np.array(r["bounds"][0]), np.array(r["bounds"][1])
            size = hi - lo
            self.assertGreaterEqual(size[0], 6.0)
            self.assertGreaterEqual(size[2], 6.0)
            self.assertTrue(3.5 <= size[1] <= 4.5, size)
            self.assertAlmostEqual(lo[1], 0.0)

    def test_portal_graph(self):
        rooms = {r["id"] for r in self.interior["rooms"]}
        portals = self.interior["portals"]
        self.assertTrue(3 <= len(portals) <= 4)
        doors = {d["id"] for d in self.manifest["features"]["doors"]}
        adj = {}
        for p in portals:
            self.assertTrue({p["a"], p["b"]} <= rooms | {"outside"})
            self.assertNotEqual(p["a"], p["b"])
            self.assertTrue(p["door"] is None or p["door"] in doors)
            if not p["walk"]:
                self.assertTrue(p["see"])
                self.assertIsNone(p["door"])
            adj.setdefault(p["a"], set()).add(p["b"])
            adj.setdefault(p["b"], set()).add(p["a"])
        walk = {}
        for p in portals:
            if p["walk"]:
                walk.setdefault(p["a"], set()).add(p["b"])
                walk.setdefault(p["b"], set()).add(p["a"])
        seen, todo = {"outside"}, ["outside"]
        while todo:
            for n in walk.get(todo.pop(), ()):
                if n not in seen:
                    seen.add(n)
                    todo.append(n)
        self.assertEqual(seen, rooms | {"outside"}, "every room reachable on foot from outside")
        a, b = self.ids["room_a"], self.ids["room_b"]
        # cycle: outside -> A -> B -> outside (through the room B window)
        self.assertIn(a, adj["outside"])
        self.assertIn(b, adj[a])
        self.assertIn("outside", adj[b])
        kinds = sorted((p["see"], p["walk"], p["door"] is not None) for p in portals)
        self.assertIn((True, True, True), kinds)    # interior door
        self.assertIn((True, True, False), kinds)   # open entrance
        self.assertIn((True, False, False), kinds)  # window

    def test_doorway_dimensions(self):
        for p in self.interior["portals"]:
            poly = np.array(p["polygon"])
            ext = poly.max(axis=0) - poly.min(axis=0)
            width = max(ext[0], ext[2])
            if p["walk"]:
                self.assertGreaterEqual(width, 1.0, p["id"])
                self.assertGreaterEqual(ext[1], 2.1, p["id"])
                self.assertAlmostEqual(poly[:, 1].min(), 0.0)

    def test_shell_openings(self):
        """Walkable openings are free of shell triangles; window openings are glazed."""
        shell = self.assets[self.placements[self.ids["shell"]]["asset"]]
        _, prims = read_glb((SRC / shell["glb"]).read_bytes())
        tris = np.concatenate([p["POSITION"][p["INDICES"].reshape(-1, 3)] for p in prims]).astype(np.float64)
        for p in self.interior["portals"]:
            poly = np.array(p["polygon"])
            lo, hi = poly.min(axis=0), poly.max(axis=0)
            thin = int(np.argmin(hi - lo))
            lo, hi = lo.copy(), hi.copy()
            lo[thin] -= 0.2
            hi[thin] += 0.2
            inner_lo, inner_hi = lo + 0.01, hi - 0.01
            hits = sum(tri_box_overlap(t, inner_lo, inner_hi) for t in tris)
            if p["walk"]:
                self.assertEqual(hits, 0, f"portal {p['id']} obstructed by {hits} shell triangles")
            else:
                self.assertGreater(hits, 0, f"window {p['id']} has no pane")

    def test_door_bound_to_portal(self):
        d = self.door
        self.assertFalse(d["open"])
        self.assertEqual(d["placement"], self.ids["door_placement"])
        portal = next(p for p in self.interior["portals"] if p["id"] == d["portal"])
        self.assertEqual(portal["door"], d["id"])
        self.assertEqual({portal["a"], portal["b"]}, {self.ids["room_a"], self.ids["room_b"]})
        # the panel (closed) lies in the portal plane and covers the opening
        shell = self.placements[self.ids["shell"]]
        dp = self.placements[d["placement"]]
        local = basis(dp["position_m"]) - basis(shell["position_m"])
        poly = np.array(portal["polygon"])
        self.assertAlmostEqual(local[0], poly[:, 0].mean(), places=3)
        self.assertTrue(poly[:, 2].min() < local[2] < poly[:, 2].max())
        hinge = local + np.array(d["hinge_local_m"])
        self.assertTrue(poly[:, 2].min() - 0.05 <= hinge[2] <= poly[:, 2].max() + 0.05)
        door_asset = self.assets[dp["asset"]]
        _, prims = read_glb((SRC / door_asset["glb"]).read_bytes())
        pts = np.concatenate([p["POSITION"] for p in prims])
        span = pts.max(axis=0) - pts.min(axis=0)
        self.assertGreaterEqual(span[2], 1.0)
        self.assertGreaterEqual(span[1], 2.1)

    def test_props_inside_rooms(self):
        shell = self.placements[self.ids["shell"]]
        rooms = self.interior["rooms"]
        special = {self.ids["shell"], self.ids["door_placement"]}
        props = [a["id"] for a in self.overrides["additions"]
                 if "placement" in a and a["id"] not in special
                 and a["asset"]["glb"].startswith("manual/warehouse/")]
        self.assertGreaterEqual(len(props), 8)
        count = {r["id"]: 0 for r in rooms}
        for pid in props:
            p = self.placements[pid]
            self.assertEqual(self.assets[p["asset"]]["collision"], "box")
            local = basis(p["position_m"]) - basis(shell["position_m"])
            inside = [r["id"] for r in rooms if np.all(local >= np.array(r["bounds"][0]))
                      and np.all(local <= np.array(r["bounds"][1]))]
            self.assertEqual(len(inside), 1, pid)
            count[inside[0]] += 1
        self.assertTrue(all(c >= 3 for c in count.values()), count)
        # the door panel is not a room member (it lies in the partition)
        dl = basis(self.placements[self.ids["door_placement"]]["position_m"]) - basis(shell["position_m"])
        for r in rooms:
            self.assertFalse(np.all(dl >= np.array(r["bounds"][0])) and np.all(dl <= np.array(r["bounds"][1])))

    def test_floor_above_terrain(self):
        """The finished floor is no lower than the generated terrain inside the footprint (+ step <= 0.2 m)."""
        terr = []
        for d in sorted(SRC.glob("chunks/c_*/chunk.json")):
            for r in json.loads(d.read_text(encoding="utf-8"))["records"]:
                if r.get("kind") == "terrain":
                    terr.append(r)
        ox, oy, oz = wh.ORIGIN
        heights, landing = [], []
        ey = wh.ENTRANCE["y"]
        for r in terr:
            pos = np.array(r["placement"]["position_m"])
            _, prims = read_glb((SRC / r["asset"]["glb"]).read_bytes())
            for p in prims:
                a = np.stack([p["POSITION"][:, 0], -p["POSITION"][:, 2], p["POSITION"][:, 1]], 1) + pos
                m = (a[:, 0] >= ox) & (a[:, 0] <= ox + wh.W) & (a[:, 1] >= oy) & (a[:, 1] <= oy + wh.D)
                heights += list(a[m, 2])
                m = (a[:, 0] >= ox - 2.5) & (a[:, 0] <= ox - 1.0) & (a[:, 1] >= oy + ey[0]) & (a[:, 1] <= oy + ey[1])
                landing += list(a[m, 2])
        self.assertGreater(len(heights), 50)
        self.assertLess(max(heights), oz, "terrain pokes through the floor")
        # ground in front of the landing step -> step top (floor - 0.1) -> floor: each rise <= 0.2 m
        self.assertGreater(len(landing), 0)
        self.assertLessEqual((oz - 0.1) - min(landing), 0.2)
        self.assertGreaterEqual((oz - 0.1) - max(landing), -0.05)


if __name__ == "__main__":
    unittest.main()
