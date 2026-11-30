"""V1.2 road tools (blender_addon/services/roads.py): cross-section, gradient/radius checks and terrain
conforming (roads shape the terrain; no terrain above a road surface; embankments blend back)."""
import importlib.util
import math
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
for name in ("wb_addon", "wb_addon.services"):
    sys.modules.setdefault(name, types.ModuleType(name))
spec = importlib.util.spec_from_file_location("wb_addon.services.roads", ROOT / "blender_addon/services/roads.py")
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)


class Geometry(unittest.TestCase):
    def test_crown_kerb_and_closed_strip(self):
        parts, pts = R.road_geometry([(0, 0, 1.0), (40, 0, 1.0)])
        verts, faces, uvs = parts["road"]
        top = [v for v in verts if abs(v[0]) < 1e-9]  # first row
        zs = sorted({round(v[2], 5) for v in top})
        self.assertIn(1.0, zs)                                    # crown at the centreline height
        self.assertIn(round(1.0 - 0.025 * 3.65, 5), zs)           # edges 2.5 % lower
        lv, _, _ = parts["pavement_left"]
        kerb_top = max(v[2] for v in lv if abs(v[0]) < 1e-9 and abs(v[1] - 3.65) < 1e-6)
        self.assertAlmostEqual(kerb_top, 1.0 - 0.025 * 3.65 + 0.125, places=6)
        self.assertEqual(len(faces), (len(pts) - 1) * 6 + 2)    # 3-point section: 6 quads per segment + caps
        self.assertTrue(all(len(f) in (4, 6) for f in faces))  # 6-gon caps are triangulated by the operator

    def test_resample_and_frames(self):
        pts = R.resample([(0, 0, 0), (10, 0, 1)], 2.0)
        self.assertEqual(len(pts), 6)
        p, t, n = R.frames(pts)[2]
        self.assertAlmostEqual(t[0], 1.0)
        self.assertAlmostEqual(n[1], 1.0)  # left of an eastbound road is north

    def test_gradient_and_radius_checks(self):
        steep = R.resample([(0, 0, 0), (20, 0, 5)], 2.0)  # 25 %
        self.assertTrue(any("gradient" in p for p in R.problems(steep, R.DEFAULTS)))
        bend = [(5 * math.cos(a / 20 * math.pi), 5 * math.sin(a / 20 * math.pi), 0) for a in range(21)]
        self.assertTrue(any("bend radius" in p for p in R.problems(R.resample(bend, 1.0), R.DEFAULTS)))
        ok = R.resample([(0, 0, 0), (100, 0, 6)], 2.0)  # 6 %
        self.assertEqual(R.problems(ok, R.DEFAULTS), [])
        self.assertEqual(R.warnings(ok, R.DEFAULTS), [])


class Fillet(unittest.TestCase):
    def test_sharp_corner_is_rounded_to_the_road_radius(self):
        corner = [(0, 0, 0), (50, 0, 0), (50, 50, 0)]   # a 90 degree OSM-style corner
        _, pts = R.road_geometry(corner)
        self.assertEqual(R.problems(pts, R.DEFAULTS), [])
        self.assertGreater(R.analyse(pts)["min_radius"], 3.65 + 2.0)
        short = [(0, 0, 0), (2, 0, 0), (2, 2, 0)]        # too short to round: still refused
        self.assertTrue(R.problems(R.resample(R.fillet(short, 6.65), 2.0), R.DEFAULTS))


class Markings(unittest.TestCase):
    def test_dashes_and_edges_lie_on_the_crowned_surface(self):
        pts = R.resample([(0, 0, 1.0), (60, 0, 1.0)], 2.0)
        verts, quads = R.markings(pts)
        centre = [v for v in verts if abs(v[1]) < 0.06]
        self.assertTrue(centre and all(abs(v[2] - (1.0 + 0.006 - 0.025 * abs(v[1]))) < 1e-9 for v in centre))
        edge = [v for v in verts if abs(v[1] - 3.35) < 0.06]
        self.assertTrue(edge and all(abs(v[2] - (1.0 - 0.025 * abs(v[1]) + 0.006)) < 1e-9 for v in edge))
        dash_x = sorted({round(v[0], 3) for v in centre})
        self.assertEqual(dash_x[0], 0.0)
        self.assertNotIn(6.0, dash_x)  # 4 m dash, 8 m gap: no centre-line paint at x = 6 m
        self.assertIn(12.0, dash_x)


class Junctions(unittest.TestCase):
    def test_crossing_and_t_junction_found_and_cut(self):
        ew = R.road_points([(-60, 0, 1.0), (60, 0, 1.0)])
        ns = R.road_points([(0, -60, 1.0), (0, 60, 1.0)])
        t = R.road_points([(40, 3.0, 1.0), (40, 60, 1.0)])   # T: starts at the east-west road's edge
        js = R.junctions({"ew": (ew, {}), "ns": (ns, {}), "t": (t, {})})
        self.assertEqual(len(js), 2)
        cross = min(js, key=lambda j: math.hypot(j["x"], j["y"]))
        self.assertAlmostEqual(cross["x"], 0.0, places=6)
        self.assertEqual(cross["roads"], {"ew", "ns"})
        self.assertGreater(cross["radius"], 3.65 + 2.0)
        excl = [(j["x"], j["y"], j["radius"]) for j in js]
        parts, pts = R.road_geometry([(-60, 0, 1.0), (60, 0, 1.0)], exclusions=excl)
        verts = parts["pavement_left"][0]
        self.assertFalse(any(math.hypot(v[0], v[1] - 4.65) < cross["radius"] - 2.5 for v in verts))  # pavement cut
        road_verts = parts["road"][0]
        self.assertTrue(any(v[0] < -20 for v in road_verts) and any(v[0] > 20 for v in road_verts))
        mv, mq = R.markings(pts, exclusions=excl)
        self.assertFalse(any(math.hypot(v[0], v[1]) < cross["radius"] - 2.5 for v in mv))
        edges = [(x, y, 1.0) for x in (-cross["radius"], cross["radius"]) for y in (-3.65, 3.65)] + \
                [(x, y, 1.0) for y in (-cross["radius"], cross["radius"]) for x in (-3.65, 3.65)]
        pv, pf = R.junction_patch(cross, edges)
        self.assertEqual(len(pv), 16) and self.assertEqual(len(pf), 2 + 8)


class Conform(unittest.TestCase):
    def test_terrain_follows_road_with_embankments(self):
        road = R.resample([(-50, 0, 2.0), (50, 0, 2.0)], 2.0)
        grid = [(x, y, z) for x in range(-20, 21, 2) for y in range(-20, 21) for z in (0.0, 5.0)]
        new, worst = R.conform(grid, [road])
        for (x, y, z0), z in zip(grid, new):
            surface = 2.0 - 0.025 * min(abs(y), 3.65) + (0.125 if abs(y) > 3.65 else 0.0)
            if abs(y) <= 5.65:
                self.assertLess(z, surface)                   # never above the road / pavement surface
                self.assertGreater(z, surface - 0.1)          # and not left in a trench under it
            else:
                edge = 2.0 - 0.025 * 3.65 + 0.125 - 0.05
                d = abs(y) - 5.65
                self.assertLessEqual(abs(z - edge), 0.5 * d + 1e-9 if abs(z0 - edge) > 0.5 * d else abs(z0 - edge) + 1e-9)
        self.assertGreater(worst, 1.0)
        far = R.conform([(0, 40, 9.0)], [road])[0][0]
        self.assertEqual(far, 9.0)  # beyond the embankment the original ground is untouched


if __name__ == "__main__":
    unittest.main()
