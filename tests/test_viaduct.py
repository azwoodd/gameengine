"""V1.4 brief §20: masonry viaduct planning and geometry (no Blender)."""
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "blender_addon"))
from services import viaduct as V  # noqa: E402


class Piers(unittest.TestCase):
    def test_regular_spacing(self):
        piers, problems = V.plan_piers(100.0)
        self.assertEqual(problems, [])
        gaps = [b - a for a, b in zip(piers, piers[1:])]
        self.assertTrue(all(abs(g - (9.144 + 2.0)) < 1e-6 for g in gaps))
        sp = V.spans(100.0, piers)
        self.assertAlmostEqual(sp[0][0], 3.0)
        self.assertAlmostEqual(sp[0][1] - sp[0][0], 9.144, places=6)

    def test_exclusion_moves_pier_and_reports_long_span(self):
        piers, problems = V.plan_piers(100.0, exclusions=[(20.0, 30.0)])        # a road under the viaduct
        self.assertFalse(any(19.0 < s < 31.0 for s in piers), piers)
        sp = V.spans(100.0, piers)
        widest = max(b - a for a, b in sp)
        self.assertGreater(widest, 9.144)                                       # asymmetric span over the road
        self.assertEqual(problems, [])
        _, problems = V.plan_piers(100.0, params={"max_span": 12.0}, exclusions=[(20.0, 40.0)])
        self.assertTrue(any("longer than" in p for p in problems), problems)

    def test_overrides(self):
        piers, problems = V.plan_piers(50.0, overrides=[30.0, 14.0])
        self.assertEqual(piers, [14.0, 30.0])
        self.assertEqual(problems, [])
        _, problems = V.plan_piers(60.0, overrides=[25.0], exclusions=[(24.0, 28.0)])
        self.assertTrue(any("exclusion" in p for p in problems))
        _, problems = V.plan_piers(60.0, overrides=[20.0, 21.0])
        self.assertTrue(any("overlap" in p for p in problems))


class Geometry(unittest.TestCase):
    def setUp(self):
        self.line = [(0.0, y, 12.0) for y in range(0, 101, 5)]          # deck level 12 m, along +Y
        self.s = V._lengths(self.line)

    def test_arch_shapes(self):
        semi, rise = V.intrados(0.0, 10.0, None, "semicircular", 10)
        self.assertAlmostEqual(rise, 5.0)
        self.assertAlmostEqual(max(z for _, z in semi), 5.0)
        self.assertAlmostEqual(semi[0][1], 0.0, places=9)
        seg, r2 = V.intrados(0.0, 10.0, 2.0, "segmental", 10)
        self.assertAlmostEqual(r2, 2.0)
        self.assertAlmostEqual(max(z for _, z in seg), 2.0)

    def test_span_mesh_levels_and_uv_scale(self):
        ground = lambda s, x: 0.5 * s / 10.0                                     # noqa: E731 sloping ground
        m, info = V.span_mesh(self.line, self.s, (3.0, 12.144), None, 13.144, ground)
        self.assertAlmostEqual(info["crown_z"], 12.0 - 1.2)
        self.assertAlmostEqual(info["springing_z"], 12.0 - 1.2 - 9.144 / 2)
        heights = [p["height_m"] for p in info["piers"]]
        self.assertNotAlmostEqual(heights[0], heights[1], places=3)               # supports follow the slope
        self.assertEqual(len(m.faces), len(m.uvs))
        # world-metre UVs: a 0.9 m brick repeat means a 9.144 m span covers ~10.2 repeats, not 1
        spandrel = [uv for uv, sl in zip(m.uvs, m.slots) if sl == "brick"]
        us = [u for quad in spandrel for u, _ in quad]
        self.assertGreater(max(us) - min(us), 10.0)
        self.assertIn("stone_trim", m.slots)
        self.assertIn("brick_arch", m.slots)

    def test_curved_viaduct_follows_alignment(self):
        R = 200.0
        line = [(R * (1 - math.cos(math.radians(a))), R * math.sin(math.radians(a)), 10.0) for a in range(0, 31)]
        s = V._lengths(line)
        m, _ = V.span_mesh(line, s, (40.0, 49.144), 39.0, 50.144, lambda s_, x: 0.0)
        for v in m.verts:
            d = min(math.dist(v[:2], p[:2]) for p in line)
            self.assertLess(d, 8.534 / 2 + 0.6)                                  # within the deck half-width

    def test_wide_opening_is_flattened_above_ground(self):
        m, info = V.span_mesh(self.line, self.s, (20.0, 42.0), 19.0, 43.0, lambda s, x: 2.0)
        self.assertEqual(info["arch"], "segmental")
        self.assertGreaterEqual(info["springing_z"], 3.0 - 1e-9)            # ground 2 m + 1 m minimum pier
        self.assertIn("flattened", info["note"])

    def test_clearance(self):
        _, info = V.span_mesh(self.line, self.s, (3.0, 12.144), None, 13.144, lambda s, x: 0.0)
        ok = V.clearance([info], [{"station": 7.5, "surface_z": 0.0, "required_m": 5.0, "name": "road"}])
        self.assertEqual(ok, [])
        # crown 10.8 m: a surface at 7 m leaves 3.8 m, less than the 5 m required
        low = V.clearance([info], [{"station": 7.5, "surface_z": 7.0, "required_m": 5.0, "name": "raised road"}])
        self.assertTrue(low and "clearance" in low[0])
        blocked = V.clearance([info], [{"station": 12.6, "surface_z": 0.0, "required_m": 2.0, "name": "path"}])
        self.assertTrue(blocked and "pier" in blocked[0])


if __name__ == "__main__":
    unittest.main()
