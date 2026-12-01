"""V1.3 layered terrain weights and splat images (blender_addon/services/terrain_layers.py), no Blender needed."""
import importlib.util
import math
from pathlib import Path
import struct
import sys
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wb_terrain_layers", ROOT / "blender_addon/services/terrain_layers.py")
TL = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = TL
spec.loader.exec_module(TL)


def grid_tile(x0, y0, size, step, height):
    """Triangles of a regular grid tile with z = height(x, y) (two per quad, consistent diagonal)."""
    n = int(round(size / step))
    tris = []
    for i in range(n):
        for j in range(n):
            xa, xb = x0 + i * step, x0 + (i + 1) * step
            ya, yb = y0 + j * step, y0 + (j + 1) * step
            p = lambda x, y: (x, y, height(x, y))  # noqa: E731
            tris.append((p(xa, ya), p(xb, ya), p(xb, yb)))
            tris.append((p(xa, ya), p(xb, yb), p(xa, yb)))
    return tris


def read_png(data):
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, w, h = 8, b"", 0, 0
    while pos < len(data):
        n = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + n]
        if kind == b"IHDR":
            w, h = struct.unpack(">II", body[:8])
        elif kind == b"IDAT":
            idat += body
        pos += 12 + n
    raw = zlib.decompress(idat)
    rows = [raw[r * (3 * w + 1) + 1:(r + 1) * (3 * w + 1)] for r in range(h)]
    return w, h, rows


class Weights(unittest.TestCase):
    def test_flat_open_ground_is_grass(self):
        self.assertEqual(TL.layer_weights(0.0, None, 10.0), (0.0, 0.0, 0.0))

    def test_steep_ground_is_rock_banks_are_soil(self):
        s, g, r = TL.layer_weights(60.0, None, 10.0)
        self.assertEqual(r, 1.0)
        self.assertEqual(s + g, 0.0)
        s, g, r = TL.layer_weights(25.0, None, 10.0)
        self.assertGreater(s, 0.3)
        self.assertEqual(r, 0.0)

    def test_roadside_is_gravel_fading_with_distance(self):
        near = TL.layer_weights(0.0, 0.2, 10.0)[1]
        mid = TL.layer_weights(0.0, 1.75, 10.0)[1]
        far = TL.layer_weights(0.0, 3.5, 10.0)[1]
        self.assertEqual(near, 1.0)
        self.assertTrue(0.0 < mid < 1.0)
        self.assertEqual(far, 0.0)

    def test_weights_never_exceed_one(self):
        for slope in range(0, 90, 3):
            for d in (None, 0.0, 1.0, 2.0, 5.0):
                w = TL.layer_weights(float(slope), d, 0.0)
                self.assertLessEqual(sum(w), 1.0 + 1e-9)
                self.assertTrue(all(v >= 0 for v in w))

    def test_rock_above_height(self):
        rules = {"rock_above_m": 100.0}
        self.assertEqual(TL.layer_weights(0.0, None, 90.0, rules)[2], 0.0)
        self.assertEqual(TL.layer_weights(0.0, None, 110.0, rules)[2], 1.0)


class Fields(unittest.TestCase):
    def test_height_and_slope_of_a_plane(self):
        hf = TL.HeightField(grid_tile(0, 0, 20, 2, lambda x, y: 0.5 * x))
        self.assertAlmostEqual(hf.height(7.3, 4.1), 3.65)
        slope, z = hf.slope_deg(10, 10)
        self.assertAlmostEqual(slope, math.degrees(math.atan(0.5)), places=6)
        # On the tile edge the one-sided difference still measures the same plane.
        self.assertAlmostEqual(hf.slope_deg(0.0, 10)[0], math.degrees(math.atan(0.5)), places=6)
        self.assertIsNone(hf.height(-5, 3))

    def test_road_distance(self):
        road = [((0, 0, 0), (10, 0, 0), (10, 4, 0)), ((0, 0, 0), (10, 4, 0), (0, 4, 0))]
        rd = TL.RoadDistance(road, reach=3.0)
        self.assertEqual(rd(5, 2), 0.0)
        self.assertAlmostEqual(rd(5, 5.5), 1.5)
        self.assertIsNone(rd(5, 9))


class Splat(unittest.TestCase):
    def setUp(self):
        # A valley: steep sides (rock), gentle banks (soil), flat floor (grass); a road along y = 60 .. 64.
        def h(x, y):
            return 0.0 if x < 40 else (0.4 * (x - 40) if x < 70 else 12.0 + 1.5 * (x - 70))
        self.a = grid_tile(0, 0, 50, 1, h)
        self.b = grid_tile(50, 0, 50, 1, h)
        self.hf = TL.HeightField(self.a + self.b)
        self.road = TL.RoadDistance([((0, 60, 0), (100, 60, 0), (100, 64, 0)), ((0, 60, 0), (100, 64, 0), (0, 64, 0))])

    def test_neighbouring_tiles_share_identical_edge_weights(self):
        ba = TL.tile_bounds([p for t in self.a for p in t])
        bb = TL.tile_bounds([p for t in self.b for p in t])
        self.assertEqual(ba[2], bb[0])
        wa, ha, ra = TL.splat(ba, self.hf, self.road)
        wb, hb, rb = TL.splat(bb, self.hf, self.road)
        self.assertEqual((wa, ha), (52, 52))           # ~1 m texels (multiple of 4), centres on both edges
        self.assertEqual((wa, ha), (wb, hb))
        east_of_a = [row[3 * (wa - 1):3 * wa] for row in ra]
        west_of_b = [row[0:3] for row in rb]
        self.assertEqual(east_of_a, west_of_b)
        self.assertTrue(any(px != b"\x00\x00\x00" for px in east_of_a))  # the seam is not trivially all grass

    def test_layers_land_where_expected(self):
        bb = TL.tile_bounds([p for t in self.b for p in t])
        w, h, rows = TL.splat(bb, self.hf, None)
        xs, ys = TL.sample_positions(bb, (w, h))
        row = rows[25]
        near = lambda vals, v: min(range(len(vals)), key=lambda i: abs(vals[i] - v))  # noqa: E731
        pick = lambda x: row[3 * near(xs, x):3 * near(xs, x) + 3]  # noqa: E731
        self.assertEqual(pick(90.0)[2], 255)       # 56 degree slope: rock
        self.assertGreater(pick(60.0)[0], 60)      # 22 degree bank: partly soil (smoothstep 16-30 deg)
        self.assertEqual(ys[0], 50.0)              # row 0 is the north edge (image top)
        cov = TL.coverage(rows)
        self.assertAlmostEqual(sum(cov), 1.0, places=6)

    def test_road_gives_gravel_verges(self):
        ba = TL.tile_bounds([p for t in self.a for p in t])
        bounds = (ba[0], 50.0, ba[2], 100.0)
        hf = TL.HeightField(grid_tile(0, 50, 50, 1, lambda x, y: 0.0))
        w, h, rows = TL.splat(bounds, hf, self.road)
        xs, ys = TL.sample_positions(bounds, (w, h))
        g_at = lambda y: rows[min(range(h), key=lambda j: abs(ys[j] - y))][3 * 10 + 1]  # noqa: E731
        self.assertEqual(g_at(62.0), 255)   # on the road
        self.assertTrue(0 < g_at(66.0) < 255)  # 2 m beyond the road edge: fading
        self.assertEqual(g_at(70.0), 0)

    def test_png_round_trip_and_determinism(self):
        bb = TL.tile_bounds([p for t in self.b for p in t])
        w, h, rows = TL.splat(bb, self.hf, self.road)
        data = TL.png_rgb(w, h, rows)
        self.assertEqual(read_png(data), (w, h, rows))
        self.assertEqual(data, TL.png_rgb(*TL.splat(bb, self.hf, self.road)))

    def test_preview_mapping_matches_engine_remap(self):
        (su, sv), (ou, ov) = TL.preview_mapping((51, 26))
        # uv 0 -> first texel centre, uv 1 -> last texel centre (engine: (uv * (N - 1) + 0.5) / N)
        self.assertAlmostEqual(0 * su + ou, 0.5 / 51)
        self.assertAlmostEqual(1 * sv + ov, 25.5 / 26)

    def test_resolution_follows_texel_size(self):
        self.assertEqual(TL.resolution((0, 0, 125, 125), 1.0), (128, 128))
        self.assertEqual(TL.resolution((0, 0, 125, 125), 2.0), (64, 64))
        self.assertEqual(TL.resolution((0, 0, 2, 2), 1.0), (TL.MIN_RES, TL.MIN_RES))
        self.assertEqual(TL.resolution((0, 0, 5000, 10), 1.0), (TL.MAX_RES, 12))
        for span in (3, 17, 50, 125, 250, 999):
            self.assertTrue(all(n % 4 == 0 for n in TL.resolution((0, 0, span, span), 1.0)))


if __name__ == "__main__":
    unittest.main()
