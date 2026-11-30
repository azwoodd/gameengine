"""V1.3 road network planning (blender_addon/services/road_network.py) - regression fixtures for the failures found
with real Manchester OSM data (docs/v1.3/DEFECTS.md R01-R05). No Blender needed.

    python3 -B -m unittest tests.test_road_network -v
"""
import importlib.util
import math
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
for name in ("wb_addon", "wb_addon.services"):
    sys.modules.setdefault(name, types.ModuleType(name))


def _load(name):
    spec = importlib.util.spec_from_file_location(f"wb_addon.services.{name}", ROOT / f"blender_addon/services/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


R = _load("roads")
N = _load("road_network")
P = {"width": 7.3}


def arc(cx, cy, r, a0, a1, n, z=30.0):
    return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * k / n)), cy + r * math.sin(math.radians(a0 + (a1 - a0) * k / n)), z)
            for k in range(n + 1)]


def line(a, b, z=30.0):
    return [(a[0], a[1], z), (b[0], b[1], z)]


def net(**roads):
    return {name: (R.road_points(pts, P), P) for name, pts in roads.items()}


def kept_length(plan, road):
    return sum(b - a for a, b in plan["spans"][road])


class OsmSplitWays(unittest.TestCase):
    """R01: one street split into two OSM ways at a shared node (Deansgate-like curve)."""

    def setUp(self):
        self.roads = net(way1=arc(0, 0, 200, -20, 0, 8), way2=arc(0, 0, 200, 0, 20, 8), side=line((200, 40), (260, 45)))

    def test_v12_cut_tens_of_metres_at_the_split(self):
        # The defect, kept as evidence: V1.2's junction finder makes the split a 32 m junction.
        js = R.junctions(self.roads)
        split = [j for j in js if j["roads"] == {"way1", "way2"}]
        self.assertEqual(len(split), 1)
        self.assertGreater(split[0]["radius"], 30)

    def test_split_is_a_joint_not_a_junction(self):
        plan = N.plan(self.roads)
        self.assertEqual(len(plan["joints"]), 1)
        self.assertEqual(sorted(e[0] for e in plan["joints"][0]["ends"]), ["way1", "way2"])
        self.assertFalse(any(set(j["roads"]) == {"way1", "way2"} for j in plan["junctions"]))
        self.assertAlmostEqual(kept_length(plan, "way1"), plan["lengths"]["way1"], places=6)
        t = [j for j in plan["junctions"] if "side" in j["roads"]]
        self.assertEqual(len(t), 1)
        self.assertLess(t[0]["radius"], 15)
        # way2 keeps everything except the T's exact cut
        lost = plan["lengths"]["way2"] - kept_length(plan, "way2")
        self.assertAlmostEqual(lost, 2 * t[0]["radius"], delta=0.01)

    def test_joint_normals_are_mitred(self):
        plan = N.plan(self.roads)
        mitre = N.joint_normals(plan, self.roads)
        a, b = mitre[("way1", "end")], mitre[("way2", "start")]
        self.assertAlmostEqual(a[0], b[0], places=9)   # one shared cross-section line (same mitre vector)
        self.assertAlmostEqual(a[1], b[1], places=9)
        self.assertGreaterEqual(math.hypot(*a), 1.0)   # lengthened so the width is kept across the mitre


class Junctions(unittest.TestCase):
    def test_crossroads_four_arms_exact_cuts(self):
        roads = net(ns=line((0, -60), (0, 60)), ew=line((-60, 0), (60, 0)))
        plan = N.plan(roads)
        self.assertEqual(len(plan["junctions"]), 1)
        j = plan["junctions"][0]
        self.assertEqual(len(j["arms"]), 4)
        self.assertAlmostEqual(j["radius"], 7.3 / 2 + 6.0, places=6)   # (w + r_c) / tan 45
        for arm in j["arms"]:
            self.assertAlmostEqual(math.hypot(arm["p"][0], arm["p"][1]), j["radius"], places=6)
        self.assertEqual(plan["spans"]["ns"], [(0.0, 60 - j["radius"]), (60 + j["radius"], 120.0)])

    def test_acute_crossing_radius_is_capped(self):
        roads = net(a=line((-80, 0), (80, 0)), b=line((-80, -14), (80, 14)))  # ~10 degrees
        j = N.plan(roads)["junctions"][0]
        self.assertLessEqual(j["radius"], j["cap"] + 1e-9)
        self.assertLess(j["radius"], 20)

    def test_t_junction_three_arms_stem_cut(self):
        roads = net(main=line((-50, 0), (50, 0)), stem=line((0, 1.0), (0, 40)))
        plan = N.plan(roads)
        j = plan["junctions"][0]
        self.assertEqual(sorted(a["road"] for a in j["arms"]), ["main", "main", "stem"])
        self.assertEqual(len(plan["spans"]["stem"]), 1)

    def test_closely_spaced_junctions_shrink_not_delete(self):
        # R03: two side streets 16 m apart on one main road; V1.2 circles overlapped and removed the road between.
        roads = net(main=line((-80, 0), (80, 0)), s1=line((-8, 0.5), (-8, 40)), s2=line((8, 0.5), (8, 40)))
        plan = N.plan(roads)
        self.assertEqual(len(plan["junctions"]), 2)
        spans = plan["spans"]["main"]
        self.assertEqual(len(spans), 3, spans)  # left, between, right
        between = spans[1]
        self.assertGreaterEqual(between[1] - between[0], N.MIN_SPAN_M - 1e-9)
        self.assertTrue(any("reduced to fit" in w for w in plan["warnings"]))

    def test_junctions_too_close_become_one(self):
        roads = net(main=line((-80, 0), (80, 0)), s1=line((-3, 0.5), (-3, 40)), s2=line((3, 0.5), (3, 40)))
        plan = N.plan(roads)
        self.assertEqual(len(plan["junctions"]), 1)
        self.assertEqual(set(plan["junctions"][0]["roads"]), {"main", "s1", "s2"})

    def test_grade_separated_crossing_is_not_a_junction(self):
        bridge = [(0, -60, 36.0), (0, 60, 36.0)]
        roads = net(under=line((-60, 0), (60, 0)), bridge=bridge)
        plan = N.plan(roads)
        self.assertEqual(plan["junctions"], [])
        self.assertEqual(len(plan["separated"]), 1)
        self.assertAlmostEqual(kept_length(plan, "under"), 120.0)

    def test_three_ways_sharing_a_node(self):
        roads = net(a=line((0, 0), (50, 0)), b=line((0, 0), (-30, 40)), c=line((0, 0), (-30, -40)))
        plan = N.plan(roads)
        self.assertEqual(len(plan["junctions"]), 1)
        self.assertEqual(len(plan["junctions"][0]["arms"]), 3)
        self.assertEqual(plan["joints"], [])

    def test_sharp_end_to_end_corner_is_a_junction(self):
        roads = net(a=line((-50, 0), (0, 0)), b=line((0, 0), (0, 50)))   # 90 degree turn between two ways
        plan = N.plan(roads)
        self.assertEqual(len(plan["junctions"]), 1)
        self.assertEqual(plan["joints"], [])

    def test_layout_from_planned_arms(self):
        roads = net(ns=line((0, -60), (0, 60)), ew=line((-60, 0), (60, 0)))
        j = N.plan(roads)["junctions"][0]
        layout = R.junction_layout(j, j["arms"])
        self.assertIsNotNone(layout)
        self.assertGreater(len(layout["surface"]), 8)
        self.assertEqual(len(layout["give_way"][1]) > 0, True)


class AlignmentRepair(unittest.TestCase):
    def test_sharp_osm_vertex_repaired_within_offset(self):
        # R04: "Bend radius 0.8 m is tighter than the road's half width" - a sharp vertex with short OSM segments.
        pts = [(0, 0, 30), (20, 0, 30), (21.5, 1.2, 30), (23, 4, 30), (24, 20, 30)]
        roads = R.road_points(pts, P)
        bad = R.problems(roads, dict(R.DEFAULTS, **P))
        self.assertTrue(any("bend radius" in p for p in bad), bad)
        # A ~86 degree turn: within 3 m of the surveyed line an arc can reach about 7 m radius; 6.65 m (half
        # footprint + 1 m) is what the road needs.
        fixed, radius, offset = N.smooth_alignment(pts, target_radius=6.65, max_offset=3.0)
        self.assertGreaterEqual(radius, 6.6)
        self.assertLessEqual(offset, 3.0 + 1e-9)
        self.assertEqual(fixed[0][:2], (0.0, 0.0))
        self.assertAlmostEqual(fixed[-1][0], 24.0)
        self.assertEqual(R.problems(R.road_points(fixed, P), dict(R.DEFAULTS, **P)), [])

    def test_offset_limit_is_respected_and_reported(self):
        pts = [(0, 0, 0), (10, 0, 0), (10, 10, 0)]  # a right angle with 10 m legs
        fixed, radius, offset = N.smooth_alignment(pts, target_radius=50.0, max_offset=1.0)
        self.assertLessEqual(offset, 1.0 + 1e-9)
        self.assertLess(radius, 50.0)   # cannot reach it without moving the road further: reported, not forced

    def test_noisy_lidar_profile(self):
        # R05: "Gradient 41.8% exceeds 20%" - draped heights with LiDAR noise / kerb steps every few metres.
        pts = [(x * 2.0, 0.0, 30.0 + (0.8 if x % 5 == 2 else 0.0) + 0.01 * x) for x in range(40)]
        self.assertGreater(N.max_gradient(pts), 0.4)
        fixed, grade, change = N.fit_profile(pts, max_grade=0.08, smooth_m=15.0)
        self.assertLessEqual(grade, 0.08 + 1e-9)
        self.assertLess(change, 0.9)
        self.assertEqual(fixed[0][2], pts[0][2])
        self.assertEqual(fixed[-1][2], pts[-1][2])


if __name__ == "__main__":
    unittest.main()


class TerrainValidation(unittest.TestCase):
    """R06: Conform checked terrain vertices only; a terrain triangle could still cut through the road."""

    def test_coarse_triangle_over_a_crown_is_detected(self):
        # A coarse terrain triangle with one vertex up on the bank (0.5 m, outside the road) and the others 0.05 m
        # under the road: no terrain vertex inside the road footprint is above it, yet the triangle's plane rises
        # through the carriageway between its vertices.
        road = [((-5, -3.65, 0.0), (5, -3.65, 0.0), (5, 0, 0.09)), ((-5, -3.65, 0.0), (5, 0, 0.09), (-5, 0, 0.09))]
        bank = [((-5, -8, 0.5), (5, -8, 0.5), (5, 2, -0.05)), ((-5, -8, 0.5), (5, 2, -0.05), (-5, 2, -0.05))]
        hits = R.protrusions(bank, road)
        self.assertTrue(hits, "a terrain triangle above the carriageway must be found")
        worst = hits[0]
        self.assertGreater(worst[2] - worst[3], 0.05)

    def test_terrain_safely_under_the_road(self):
        road = [((-5, -3, 0.0), (5, -3, 0.0), (5, 3, 0.0)), ((-5, -3, 0.0), (5, 3, 0.0), (-5, 3, 0.0))]
        ground = [((-10, -10, -0.2), (10, -10, -0.2), (10, 10, -0.2)), ((-10, -10, -0.2), (10, 10, -0.2), (-10, 10, -0.2))]
        self.assertEqual(R.protrusions(ground, road), [])

    def test_conform_base_keeps_manual_edits(self):
        current = [1.0, 2.5, 3.0]
        source = [1.2, 2.0, None]       # vertex 2 never conformed
        last = [1.0, 2.0, None]         # vertex 1 was sculpted after the last conform (2.0 -> 2.5)
        base, new_source = R.conform_base(current, source, last)
        self.assertEqual(base, [1.2, 2.5, 3.0])
        self.assertEqual(new_source, [1.2, 2.5, 3.0])


class SlabOrientation(unittest.TestCase):
    def test_top_up_bottom_down_regardless_of_winding(self):
        top = [(0, 0, 0.0), (0, 4, 0.0), (4, 4, 0.0), (4, 0, 0.0)]          # clockwise from above (points down)
        bottom = [(0, 0, -0.3), (4, 0, -0.3), (4, 4, -0.3), (0, 4, -0.3)]
        side = [(0, 0, 0.0), (0, 0, -0.3), (4, 0, -0.3), (4, 0, 0.0)]
        self.assertEqual(R.orient_slab_faces([top, bottom, side]), [True, False, None])

    def test_underside_samples_are_not_protrusions(self):
        slab_top = ((-5, -3, 0.0), (5, -3, 0.0), (5, 3, 0.0))
        slab_bottom = ((-5, -3, -0.3), (5, 3, -0.3), (5, -3, -0.3))
        ground = [((-10, -10, -0.2), (10, -10, -0.2), (10, 10, -0.2)), ((-10, -10, -0.2), (10, 10, -0.2), (-10, 10, -0.2))]
        self.assertEqual(R.protrusions(ground, [slab_top, slab_bottom]), [])
