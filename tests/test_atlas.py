"""V1.4 Phase T.5: atlas / trim-sheet regions (no Blender)."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wb_atlas_t", ROOT / "blender_addon/services/atlas.py")
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)

SQUARE = [(0.2, 0.3), (0.7, 0.3), (0.7, 0.8), (0.2, 0.8)]


class Regions(unittest.TestCase):
    def test_pixel_region_top_left_origin(self):
        r = A.pixel_region("sign", 0, 0, 256, 128, 1024, 512)       # top-left corner of the image
        self.assertEqual((r["u0"], r["u1"], r["v0"], r["v1"]), (0.0, 0.25, 0.75, 1.0))
        with self.assertRaises(ValueError):
            A.pixel_region("x", 900, 0, 256, 128, 1024, 512)

    def test_grid_and_strips(self):
        g = {r["name"]: r for r in A.grid_regions(4, 2)}
        self.assertEqual(len(g), 8)
        self.assertEqual((g["cell_0_0"]["u0"], g["cell_0_0"]["v1"]), (0.0, 1.0))     # row 0 is the top row
        self.assertEqual((g["cell_1_3"]["u1"], g["cell_1_3"]["v0"]), (1.0, 0.0))
        s = A.strip_regions([64, 128, 64], 256)
        self.assertEqual([(r["v0"], r["v1"]) for r in s], [(0.75, 1.0), (0.25, 0.75), (0.0, 0.25)])
        self.assertTrue(all(r["tile_u"] for r in s))
        with self.assertRaises(ValueError):
            A.strip_regions([200, 100], 256)

    def test_validate_and_roundtrip(self):
        regs = A.grid_regions(2, 1) + [{"name": "cell_0_0", "u0": 0.4, "v0": 0, "u1": 0.6, "v1": 1},
                                       {"name": "bad", "u0": 0.5, "v0": 0, "u1": 0.4, "v1": 1}]
        problems, notes = A.validate(regs)
        self.assertTrue(any("used twice" in p for p in problems))
        self.assertTrue(any("bad" in p for p in problems))
        self.assertTrue(notes)
        self.assertEqual(A.load(A.dump(regs)), regs)
        self.assertEqual(A.load("{oops"), [])
        self.assertEqual(A.validate(A.grid_regions(3, 3)), ([], []))

    def test_region_from_uvs(self):
        r = A.region_from_uvs("r", [(0.1, 0.2), (0.4, 0.9), (-0.5, 0.5)])
        self.assertEqual((r["u0"], r["v0"], r["u1"], r["v1"]), (0.0, 0.2, 0.4, 0.9))
        with self.assertRaises(ValueError):
            A.region_from_uvs("r", [(0.1, 0.1), (0.1, 0.1)])


class Remap(unittest.TestCase):
    REG = {"name": "r", "u0": 0.5, "v0": 0.0, "u1": 1.0, "v1": 0.5}

    def close(self, a, b):
        for (x0, y0), (x1, y1) in zip(a, b):
            self.assertAlmostEqual(x0, x1, places=9)
            self.assertAlmostEqual(y0, y1, places=9)

    def test_fit_and_padding(self):
        self.close(A.remap(SQUARE, self.REG), [(0.5, 0.0), (1.0, 0.0), (1.0, 0.5), (0.5, 0.5)])
        out = A.remap(SQUARE, self.REG, padding_px=8, img_size=(256, 256))
        p = 8 / 256
        self.close(out, [(0.5 + p, p), (1 - p, p), (1 - p, 0.5 - p), (0.5 + p, 0.5 - p)])
        self.assertEqual(A.mip_levels_clean(8), 4)
        with self.assertRaises(ValueError):
            A.remap(SQUARE, self.REG, padding_px=200, img_size=(256, 256))

    def test_rotation_and_mirror(self):
        r90 = A.remap(SQUARE, self.REG, rotation=90)
        # the bottom-left corner of the selection goes to the bottom-right of the region (anticlockwise turn)
        self.close(r90[:1], [(1.0, 0.0)])
        self.close(A.remap(SQUARE, self.REG, mirror_u=True)[:1], [(1.0, 0.0)])
        self.close(A.remap(SQUARE, self.REG, mirror_v=True)[:1], [(0.5, 0.5)])
        self.close(A.remap(SQUARE, self.REG, rotation=180)[:1], [(1.0, 0.5)])
        with self.assertRaises(ValueError):
            A.remap(SQUARE, self.REG, rotation=45)

    def test_keep_aspect_and_trim_tiling(self):
        wide = [(0, 0), (4, 0), (4, 1), (0, 1)]                     # a 4:1 kerb face
        out = A.remap(wide, self.REG, keep_aspect=True, img_size=(512, 512))
        us = [p[0] for p in out]
        vs = [p[1] for p in out]
        self.assertAlmostEqual(max(us) - min(us), 0.5)
        self.assertAlmostEqual(max(vs) - min(vs), 0.125)            # 4:1 kept, centred in the region
        self.assertAlmostEqual(min(vs), 0.1875)
        strip = A.strip_regions([128], 512)[0]                     # full width, tiles along U
        out = A.remap(wide, strip)
        self.assertEqual([p[0] for p in out], [0.0, 4.0, 4.0, 0.0])   # kerb length kept: the trim repeats
        self.assertEqual(sorted({p[1] for p in out}), [0.75, 1.0])


if __name__ == "__main__":
    unittest.main()
