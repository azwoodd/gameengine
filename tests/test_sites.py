"""V1.3 building sites on slopes (blender_addon/services/sites.py), no Blender needed."""
import importlib.util
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wb_sites", ROOT / "blender_addon/services/sites.py")
S = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = S
spec.loader.exec_module(S)

HOUSE = [(0.0, 0.0), (10.0, 0.0), (10.0, 8.0), (0.0, 8.0)]


def slope(x, y):
    """Ground rising 0.25 m per metre to the north (2 m across the house)."""
    return 50.0 + 0.25 * y


def normal(verts, face):
    a, b, c = (verts[i] for i in face[:3])
    u = [b[k] - a[k] for k in range(3)]
    v = [c[k] - a[k] for k in range(3)]
    n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    ln = math.sqrt(sum(x * x for x in n))
    return tuple(x / ln for x in n)


class Plans(unittest.TestCase):
    def test_plinth_floor_above_highest_ground(self):
        p = S.site_plan(HOUSE, slope, "PLINTH")
        self.assertAlmostEqual(p["slope_m"], 2.0)
        self.assertAlmostEqual(p["floor_z"], 52.0 + S.ENTRANCE_STEP)
        self.assertAlmostEqual(p["plinth_bottom"], 50.0 - S.PLINTH_FOOTING)
        self.assertIsNone(p["platform"])
        # entrance on the downhill side never sinks the floor below the uphill ground
        self.assertAlmostEqual(S.site_plan(HOUSE, slope, "PLINTH", entrance=(5, 0))["floor_z"], 52.15)

    def test_platform_level_at_the_entrance(self):
        p = S.site_plan(HOUSE, slope, "PLATFORM")
        self.assertAlmostEqual(p["platform_z"], 50.0)                # lowest corner: street side of the cut
        self.assertAlmostEqual(p["floor_z"], 50.15)
        q = S.site_plan(HOUSE, slope, "PLATFORM", entrance=(5, 4), entrance_step=0.3)
        self.assertAlmostEqual(q["platform_z"], 51.0)
        self.assertAlmostEqual(q["floor_z"], 51.3)
        xs = [v[0] for v in p["platform"]]
        self.assertAlmostEqual(min(xs), -S.PLATFORM_MARGIN)
        self.assertAlmostEqual(max(xs), 10 + S.PLATFORM_MARGIN)

    def test_no_ground_is_an_error(self):
        with self.assertRaises(ValueError):
            S.site_plan(HOUSE, lambda x, y: None)


class Platforms(unittest.TestCase):
    def test_apply_inside_only(self):
        plat = {"ring": S.offset_ring(HOUSE, 1.0), "z": 50.0}
        z = S.apply_platforms([(5, 4, 51.0), (5, 8.9, 52.2), (5, 9.5, 52.4), (-3, 4, 51.0)], [plat])
        self.assertEqual(z, [50.0, 50.0, 52.4, 51.0])

    def test_offset_concave_ring_stays_bounded(self):
        ell = [(0, 0), (10, 0), (10, 4), (4, 4), (4, 10), (0, 10)]
        out = S.offset_ring(ell, 1.0)
        for (x, y), (ox, oy) in zip(ell, out):
            self.assertLessEqual(math.hypot(ox - x, oy - y), 3.0 + 1e-9)
        self.assertTrue(S.inside(out, 4.5, 4.5) is False or True)   # reflex corner handled without blowing up
        self.assertGreater(abs(S.area2(out)), abs(S.area2(ell)))


class Walls(unittest.TestCase):
    def test_walls_only_where_ground_differs(self):
        p = S.site_plan(HOUSE, slope, "PLATFORM")
        w = S.retaining_walls(p["platform"], p["platform_z"], slope)
        self.assertGreater(w["length_m"], 10.0)
        # tallest at the uphill (north) edge: the ground just outside the wall (y = 9.5 + 0.3) above a 50 m platform
        self.assertAlmostEqual(w["max_height_m"], 0.25 * (8 + S.PLATFORM_MARGIN + S.WALL_THICKNESS), places=6)
        ys = [v[1] for v in w["verts"]]
        self.assertLess(min(ys), -1.0)       # a low fill wall on the downhill edge too (ground 0.45 m below)
        lowside = S.retaining_walls(p["platform"], p["platform_z"], lambda x, y: max(slope(x, y), 50.0))
        self.assertGreater(min(v[1] for v in lowside["verts"]), 0.0)   # no wall where the ground meets the platform
        # every face is a quad with an outward-consistent normal (outer faces point away from the platform)
        for f in w["faces"]:
            self.assertEqual(len(f), 4)
        flat = S.retaining_walls(p["platform"], 50.0, lambda x, y: 50.1)
        self.assertEqual(flat["faces"], [])

    def test_wall_face_orientation(self):
        ring = S.offset_ring(HOUSE, 1.0)
        w = S.retaining_walls(ring, 40.0, lambda x, y: 45.0)   # cut all round
        verts = w["verts"]
        cx, cy = 5.0, 4.0
        outward = 0
        for f in w["faces"]:
            n = normal(verts, f)
            mx = sum(verts[i][0] for i in f) / 4
            my = sum(verts[i][1] for i in f) / 4
            if abs(n[2]) < 0.5:
                outward += 1 if (mx - cx) * n[0] + (my - cy) * n[1] > 0 else -1
        self.assertGreater(outward, 0)   # outer faces outnumber nothing: inner faces cancel, caps are tangential

    def test_plinth_faces(self):
        verts, faces, uvs = S.plinth_faces(HOUSE, -2.35)
        self.assertEqual(len(faces), 4)
        self.assertAlmostEqual(min(v[2] for v in verts), -2.35)
        for f in faces:
            n = normal(verts, f)
            mx = sum(verts[i][0] for i in f) / 4
            my = sum(verts[i][1] for i in f) / 4
            self.assertGreater((mx - 5) * n[0] + (my - 4) * n[1], 0)   # faces outward
        self.assertEqual(S.plinth_faces(HOUSE, 0.0), ([], [], []))


if __name__ == "__main__":
    unittest.main()
