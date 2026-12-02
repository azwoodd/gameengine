"""V1.4 Phase E: mesh decals projected onto surfaces (no Blender)."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "blender_addon"))
from services import decals as D  # noqa: E402


def road(x, y):
    """A crowned 7.3 m road (2.5 % crossfall) with a 125 mm kerb at |y| > 3.65; nothing beyond 6 m."""
    if abs(y) > 6.0:
        return None
    z = -0.025 * min(abs(y), 3.65) + (0.125 if abs(y) > 3.65 else 0.0)
    ny = 0.0 if abs(y) > 3.65 else (-0.025 if y > 0 else 0.025)
    return ((x, y, z), (0.0, ny, 1.0))


class Decals(unittest.TestCase):
    def test_follows_the_crown_and_lifts(self):
        verts, faces, uvs, dropped = D.project((0.0, 0.0, 0.0), {"size_x": 3.0, "size_y": 3.0, "divisions": 6}, road)
        self.assertEqual(dropped, 0)
        self.assertEqual(len(faces), 36)
        for x, y, z in verts:
            self.assertAlmostEqual(z, -0.025 * abs(y) + 0.008, delta=1e-3)          # 8 mm above the crowned surface
        self.assertEqual({u for uv in uvs for u, _ in uv}, {k / 6 for k in range(7)})

    def test_no_bridging_across_the_kerb_or_off_the_edge(self):
        verts, faces, uvs, dropped = D.project((0.0, 4.0, 0.0), {"size_x": 2.0, "size_y": 6.0, "divisions": 12}, road)
        self.assertGreater(dropped, 0)
        for f in faces:
            zs = [verts[i][2] for i in f]
            self.assertLess(max(zs) - min(zs), 0.06 + 0.25 * 6.0 / 12)
            self.assertTrue(all(abs(verts[i][1]) <= 6.0 + 1e-6 for i in f))

    def test_rotation(self):
        pts = D.grid((10.0, 0.0), 4.0, 1.0, 90.0, 1)
        xs = sorted(round(p[0], 6) for p in pts)
        self.assertEqual(xs, [9.5, 9.5, 10.5, 10.5])                                # 4 m along y after 90 degrees


if __name__ == "__main__":
    unittest.main()
