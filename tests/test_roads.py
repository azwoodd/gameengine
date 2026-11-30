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


def _edges_manifold(faces):
    count = {}
    for f in faces:
        for a, b in zip(f, f[1:] + f[:1]):
            key = (min(a, b), max(a, b))
            count[key] = count.get(key, 0) + 1
    return all(c == 2 for c in count.values())


class JunctionLayout(unittest.TestCase):
    def setUp(self):
        self.net = {"ew": (R.road_points([(-60, 0, 1.0), (60, 0, 1.0)]), {}),
                    "ns": (R.road_points([(0, -60, 1.0), (0, 60, 1.0)]), {}),
                    "t": (R.road_points([(40, 3.0, 1.0), (40, 60, 1.0)]), {})}
        self.js = R.junctions(self.net)
        self.cross = min(self.js, key=lambda j: math.hypot(j["x"], j["y"]))
        self.tee = max(self.js, key=lambda j: math.hypot(j["x"], j["y"]))

    def test_radius_leaves_room_for_a_kerb_return(self):
        self.assertAlmostEqual(self.cross["radius"], 3.65 + 6.0, places=6)     # 90 degrees: w + corner radius
        acute = R.junction_radius({}, {}, (1, 0), (math.cos(math.radians(30)), math.sin(math.radians(30))))
        self.assertGreater(acute, 5.65 / math.tan(math.radians(15)) - 1e-9)    # pavements clear at 30 degrees

    def test_arms_sorted_counter_clockwise_and_outward(self):
        arms = R.junction_arms(self.cross, self.net, self.js)
        self.assertEqual(len(arms), 4)
        angles = [math.atan2(a["d"][1], a["d"][0]) for a in arms]
        self.assertEqual(angles, sorted(angles))
        for a in arms:  # direction points away from the centre
            self.assertGreater(a["p"][0] * a["d"][0] + a["p"][1] * a["d"][1], 0)
        self.assertEqual(len(R.junction_arms(self.tee, self.net, self.js)), 3)

    def test_crossroads_patch_corners_and_give_way(self):
        arms = R.junction_arms(self.cross, self.net, self.js)
        lay = R.junction_layout(self.cross, arms)
        pv, pf = lay["patch"]
        self.assertTrue(_edges_manifold(pf))
        top = [v for v in pv if v[2] > 0.8]
        # the kerb return between the east arm (left kerb y = 3.65) and the north arm (right kerb x = 3.65)
        # bulges into the corner: its midpoint is the quadratic's midpoint 0.25 a + 0.5 c + 0.25 b
        east = next(a for a in arms if a["d"][0] > 0.5)
        ex = east["p"][0]
        mid = (0.25 * ex + 0.5 * 3.65 + 0.25 * 3.65, 0.25 * 3.65 + 0.5 * 3.65 + 0.25 * ex)
        self.assertTrue(any(math.hypot(v[0] - mid[0], v[1] - mid[1]) < 1e-6 for v in top))
        self.assertTrue(all(abs(v[2] - (1.0 - 0.025 * 3.65)) < 1e-9 for v in top if math.hypot(v[0], v[1]) > 1))
        cv, cf, cu = lay["corners"]
        self.assertTrue(_edges_manifold(cf))
        self.assertEqual(len(cu), len(cf))
        for v in cv:  # corner pavements stay off both carriageways
            self.assertGreaterEqual(max(abs(v[0]), abs(v[1])), 3.65 - 1e-6)
        kerb_top = 1.0 - 0.025 * 3.65 + 0.125
        self.assertTrue(any(abs(v[2] - kerb_top) < 1e-9 for v in cv))
        self.assertEqual(lay["major"], "ns")
        gv, gq = lay["give_way"]
        self.assertTrue(gq)
        for v in gv:  # only across the east-west arms, on the approach (left-hand traffic) lane
            self.assertLess(abs(v[1]), 3.65)
            self.assertGreater(abs(v[0]), 9.0)
            self.assertLess(v[1] * (1 if v[0] > 0 else -1), 0.0)  # east arm: approach heads west, lane south
            self.assertAlmostEqual(v[2], 1.0 - 0.025 * abs(v[1]) + 0.006, places=9)

    def test_t_junction_straight_kerb_opposite_and_give_way_on_the_stem(self):
        arms = R.junction_arms(self.tee, self.net, self.js)
        lay = R.junction_layout(self.tee, arms)
        self.assertEqual(lay["major"], "ew")
        pv, pf = lay["patch"]
        self.assertTrue(_edges_manifold(pf))
        south = [v for v in pv if v[1] < -1 and v[2] > 0.8]
        self.assertTrue(south and all(abs(v[1] + 3.65) < 1e-9 for v in south))  # straight kerb opposite the T
        gv, _ = lay["give_way"]
        self.assertTrue(gv and all(40.0 < v[0] < 40.0 + 3.65 and v[1] > 9.0 for v in gv))  # stem, east lane
        right = R.junction_layout(self.tee, arms, drive_side="right")["give_way"][0]
        self.assertTrue(all(40.0 - 3.65 < v[0] < 40.0 for v in right))


class Conform(unittest.TestCase):
    def test_terrain_follows_road_with_embankments(self):
        road = R.resample([(-50, 0, 2.0), (50, 0, 2.0)], 2.0)
        grid = [(x, y, z) for x in range(-20, 21, 2) for y in range(-20, 21) for z in (0.0, 5.0)]
        new, worst = R.conform(grid, [road])
        for (x, y, z0), z in zip(grid, new):
            surface = 2.0 - 0.025 * min(abs(y), 3.65) + (0.125 if abs(y) > 3.65 else 0.0)
            if abs(y) <= 5.65:
                self.assertLess(z, surface)                   # never above the road / pavement surface
                self.assertGreater(z, surface - 0.25 - 0.025 * 2)  # inside the 0.3 m slab, not in a trench
            else:
                edge = 2.0 - 0.025 * 3.65 + 0.125 + 0.025 * 2.0 - 0.05  # back of the pavement
                d = abs(y) - 5.65
                self.assertLessEqual(abs(z - edge), 0.5 * d + 1e-9 if abs(z0 - edge) > 0.5 * d else abs(z0 - edge) + 1e-9)
        self.assertGreater(worst, 1.0)
        far = R.conform([(0, 40, 9.0)], [road])[0][0]
        self.assertEqual(far, 9.0)  # beyond the embankment the original ground is untouched



class ConformWideRoadsAndJunctions(unittest.TestCase):
    def test_road_params_used_for_a_wide_road(self):
        road = R.resample([(-50, 0, 2.0), (50, 0, 2.0)], 2.0)
        prm = {"width": 9.0}
        grid = [(0.0, y / 4, 3.0) for y in range(-30, 31)]  # ground 1 m above the road: cut
        new, _ = R.conform(grid, [(road, prm)])
        for (x, y, _), z in zip(grid, new):
            if abs(y) <= 4.5:   # the whole 9 m carriageway, not just the default 7.3 m
                self.assertLess(z, 2.0 - 0.025 * abs(y))
            elif abs(y) <= 6.5:
                self.assertLess(z, 2.0 - 0.025 * 4.5 + 0.125 + 0.025 * (abs(y) - 4.5) + 1e-9)

    def test_ground_stays_below_the_junction_patch_and_kerb_returns(self):
        net = {"ew": (R.road_points([(-60, 0, 1.0), (60, 0, 1.0)]), {}),
               "ns": (R.road_points([(0, -60, 1.0), (0, 60, 1.0)]), {})}
        js = R.junctions(net)
        lay = R.junction_layout(js[0], R.junction_arms(js[0], net, js))
        grid = [(x / 2, y / 2, 1.5) for x in range(-30, 31) for y in range(-30, 31)]
        new, _ = R.conform(grid, [net["ew"], net["ns"]], surfaces=lay["surface"])
        hits = 0
        for (x, y, _), z in zip(grid, new):
            for t in lay["surface"]:
                tz = R._tri_z(t, x, y)
                if tz is not None:
                    hits += 1
                    self.assertLessEqual(z, tz - 0.2 + 1e-9)
        self.assertGreater(hits, 1000)
        # a point inside the kerb return (asphalt now) but within a pavement width of both centrelines
        z = new[grid.index((5.0, 5.0, 1.5))]
        self.assertLess(z, 1.0 - 0.025 * 3.65)



class StreetFurniture(unittest.TestCase):
    def test_lamps_behind_kerbs_trees_in_verges(self):
        pts = R.road_points([(0, 0, 1.0), (120, 0, 1.0)])
        items = R.street_furniture(pts)
        lamps = [i for i in items if i[0] == "lamp"]
        trees = [i for i in items if i[0] == "tree"]
        self.assertTrue(lamps and trees)
        for kind, x, y, z, yaw in lamps:
            self.assertAlmostEqual(abs(y), 3.65 + 0.5)                              # 0.5 m behind the kerb
            self.assertAlmostEqual(z, 1.0 - 0.025 * 3.65 + 0.125 + 0.025 * 0.5)     # on the pavement surface
            arm = (-math.sin(yaw), math.cos(yaw))                                   # +Y of the post
            self.assertLess(arm[1] * y, 0)                                          # the arm reaches over the road
        north = sorted(x for k, x, y, z, w in lamps if y > 0)
        south = sorted(x for k, x, y, z, w in lamps if y < 0)
        self.assertEqual(north[1] - north[0], 30.0)
        self.assertEqual(south[0] - north[0], 15.0)                                 # staggered sides
        for kind, x, y, z, yaw in trees:
            self.assertAlmostEqual(abs(y), 3.65 + 2.0 + 1.5)
            self.assertTrue(all(math.hypot(x - lx, y - ly) > 4.0 for _, lx, ly, _, _ in lamps))
        self.assertTrue(all(3.0 <= i[1] <= 117.0 for i in items))

    def test_clear_of_junctions_and_off_without_pavements(self):
        pts = R.road_points([(-60, 0, 1.0), (60, 0, 1.0)])
        items = R.street_furniture(pts, exclusions=[(0.0, 0.0, 9.65)])
        self.assertTrue(items)
        self.assertTrue(all(math.hypot(x, y) > 10.65 for _, x, y, _, _ in items))
        self.assertEqual(R.street_furniture(pts, {"pavement": 0.0}), [])
        self.assertFalse([i for i in R.street_furniture(pts, trees=False) if i[0] == "tree"])


if __name__ == "__main__":
    unittest.main()
