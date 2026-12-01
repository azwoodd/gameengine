"""V1.4 brief §21-§22: canal walls and terrain grading against them (no Blender)."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "blender_addon"))
from services import walls as W  # noqa: E402

# bank along +Y at x = 0, coping underside at 1.0 m; water on the left (-X)
BANK = [(0.0, float(y), 1.0) for y in range(0, 41, 4)]
P = {"water_side": "left", "water_level": 0.3, "depth": 1.5}


class Wall(unittest.TestCase):
    def test_geometry_sides_and_heights(self):
        verts, faces, uvs, slots = W.wall_mesh(BANK, P)
        self.assertEqual(len(verts), 8 * len(BANK))
        self.assertEqual(len(faces), len(uvs))
        xs = [v[0] for v in verts]
        zs = [v[2] for v in verts]
        self.assertAlmostEqual(min(zs), 0.3 - 1.5)                 # bed
        self.assertAlmostEqual(max(zs), 1.0 + 0.15)                # coping top
        self.assertAlmostEqual(max(xs), 0.45 + 0.05)               # back face + coping overhang, bank side (+X)
        self.assertLess(min(xs), -0.2)                             # battered water face leans into the water
        self.assertIn("stone", slots)
        # brick UVs in world metres: 40 m of wall = 40 / 0.9 repeats
        us = [u for f, s in zip(uvs, slots) if s == "brick" for u, _ in f]
        self.assertAlmostEqual(max(us) - min(us), 40 / 0.9, places=3)

    def test_right_hand_water(self):
        verts, *_ = W.wall_mesh(BANK, dict(P, water_side="right"))
        self.assertLess(min(v[0] for v in verts), -0.45)          # the bank (and back face) is now -X
        a, b = W.towpath_line(BANK, dict(P, water_side="right"))
        self.assertLess(b[0][0], a[0][0])

    def test_towpath(self):
        a, b = W.towpath_line(BANK, P)
        self.assertAlmostEqual(a[0][0], 0.5)
        self.assertAlmostEqual(b[0][0], 2.5)
        self.assertAlmostEqual(a[0][2], 1.15)


class Grading(unittest.TestCase):
    def test_zones(self):
        cases = {-3.0: "water", 0.2: "under", 1.5: "towpath", 4.0: "blend", 9.0: "outside", -9.5: "far_blend",
                 -20.0: "outside"}
        for x, zone in cases.items():
            z, got = W.grade(x, 20.0, 1.4, BANK, P)
            self.assertEqual(got, zone, x)
        self.assertEqual(W.grade(-3.0, 20.0, 1.4, BANK, P)[0], 0.3 - 1.5)
        self.assertAlmostEqual(W.grade(1.5, 20.0, 1.4, BANK, P)[0], 1.0 + 0.15 - 0.05)
        z_mid = W.grade(4.0, 20.0, 1.4, BANK, P)[0]
        self.assertTrue(1.1 < z_mid < 1.4)
        self.assertEqual(W.grade(-3.0, 60.0, 1.4, BANK, P), (1.4, "outside"))   # well beyond the wall's end
        z, zone = W.grade(-3.0, 41.5, 1.4, BANK, P)                               # fading out past the end
        self.assertEqual(zone, "end_blend")
        self.assertTrue(0.3 - 1.5 < z < 1.4)
        a = W.grade(-3.0, 40.0 + 1e-7, 1.4, BANK, P)[0]                           # no step at the end line
        b = W.grade(-3.0, 40.0 - 1e-7, 1.4, BANK, P)[0]
        self.assertAlmostEqual(a, b, places=4)

    def test_far_side_rises_without_a_cliff(self):
        zs = [W.grade(-8.0 - d / 10, 20.0, 0.3, BANK, P)[0] for d in range(0, 31)]     # 8 m .. 11 m out
        self.assertAlmostEqual(zs[0], 0.3 - 1.5)
        self.assertAlmostEqual(zs[-1], 0.3)
        self.assertTrue(all(b >= a - 1e-9 for a, b in zip(zs, zs[1:])))
        self.assertLess(max(b - a for a, b in zip(zs, zs[1:])), 0.1)                   # 0.1 m steps: a slope

    def test_two_walls_do_not_undo_each_other(self):
        bed = 0.3 - 1.5
        self.assertEqual(W.combine([(bed, "water"), (0.8, "far_blend")], 1.4), bed)      # a blend never raises
        self.assertEqual(W.combine([(0.8, "far_blend"), (bed, "water")], 1.4), bed)      # order-independent
        self.assertEqual(W.combine([(0.6, "blend"), (0.9, "end_blend")], 1.4), 0.6)
        self.assertEqual(W.combine([(1.1, "towpath"), (0.6, "blend")], 1.4), 1.1)        # hard zones win
        self.assertEqual(W.combine([(1.4, "outside")], 1.4), 1.4)
        self.assertEqual(W.combine([], 1.4), 1.4)
        x0, y0, x1, y1 = W.reach(BANK, P)
        self.assertTrue(x0 < -11 and x1 > 6 and y0 < -3 and y1 > 43)

    def test_water_outline(self):
        ring = W.water_outline(BANK, P)
        self.assertEqual(len(ring), 2 * len(BANK))
        self.assertAlmostEqual(min(x for x, _ in ring), -8.0)
        self.assertAlmostEqual(max(x for x, _ in ring), 0.0)
        area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1])) / 2
        self.assertAlmostEqual(area, 8.0 * 40.0)                                        # counter-clockwise
        right = W.water_outline(BANK, dict(P, water_side="right", canal_half_width=5.0))
        self.assertAlmostEqual(max(x for x, _ in right), 5.0)

    def test_facing_walls_share_one_water_body(self):
        far = [(-12.0, float(y), 1.0) for y in range(0, 41, 4)]               # the other bank, water on its right
        pf = dict(P, water_side="right", canal_half_width=6.0)
        pn = dict(P, canal_half_width=6.0)
        self.assertTrue(W.facing(BANK, pn, far, pf))
        self.assertTrue(W.facing(BANK, pn, far[::-1], dict(pf, water_side="left")))   # drawn the other way
        self.assertFalse(W.facing(BANK, pn, far, dict(pf, water_level=0.5)))          # different water level
        self.assertFalse(W.facing(BANK, pn, [(-30.0, float(y), 1.0) for y in range(0, 41, 4)], pf))  # too far
        self.assertFalse(W.facing(BANK, pn, far, dict(pf, water_side="left")))        # back to back
        ring = W.pair_outline(BANK, far)
        area = sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(ring, ring[1:] + ring[:1])) / 2
        self.assertAlmostEqual(area, 12.0 * 40.0)
        self.assertAlmostEqual(W.pair_outline(BANK, far[::-1])[0][0], ring[0][0])

    def test_protrusions_check_triangle_surfaces(self):
        bed = 0.3 - 1.5
        # a triangle whose vertices sit outside the footprint but whose surface crosses the wall top
        spanning = ((-1.0, 10.0, bed), (1.5, 10.0, 1.1), (1.5, 12.0, 1.1))
        self.assertEqual(len(W.protrusions([spanning], BANK, P)), 1)
        graded = ((-1.0, 10.0, bed), (0.0, 10.0, bed), (0.0, 12.0, bed))
        behind = ((0.45, 10.0, 1.1), (1.5, 10.0, 1.1), (1.5, 12.0, 1.1))
        self.assertEqual(W.protrusions([graded, behind], BANK, P), [])


if __name__ == "__main__":
    unittest.main()
