"""V1.3 UK road presets and markings (blender_addon/services/road_presets.py), no Blender needed."""
import importlib.util
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wb_road_presets", ROOT / "blender_addon/services/road_presets.py")
RP = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = RP
spec.loader.exec_module(RP)
LINES, STATUS = RP.load_table(ROOT)
STRAIGHT = [(0.0, float(y), 10.0) for y in range(0, 41, 2)]   # 40 m north; left of travel = -x


def offsets(verts):
    """Distinct lateral centres of the generated quads (x of the vertices, paired)."""
    xs = sorted({round(v[0], 3) for v in verts})
    return xs


def params(name, **extra):
    p = {"crossfall": 0.025, "kerb": 0.125} | RP.preset_params(name)
    p.update(extra)
    return p


class Presets(unittest.TestCase):
    def test_table_is_marked_provisional(self):
        self.assertIn("PROVISIONAL", STATUS)
        self.assertEqual(set(RP.FALLBACK_LINES) - set(LINES), set())

    def test_every_preset_builds(self):
        for name in RP.PRESETS:
            with self.subTest(name=name):
                out = RP.markings(STRAIGHT, params(name), LINES)
                for colour in ("white", "yellow"):
                    v, q = out[colour]
                    self.assertTrue(all(max(i for i in quad) < len(v) for quad in q))

    def test_residential_has_no_centre_line_main_road_does(self):
        self.assertEqual(RP.markings(STRAIGHT, params("residential"), LINES)["white"][1], [])
        white = RP.markings(STRAIGHT, params("main"), LINES)["white"]
        self.assertTrue(white[1])
        self.assertEqual(offsets(white[0]), [-0.05, 0.05])   # one 0.10 m line on the centre

    def test_double_yellow_on_one_side_only_and_ranges(self):
        p = params("residential", left_kerb="double_yellow")
        verts, quads = RP.markings(STRAIGHT, p, LINES)["yellow"]
        xs = offsets(verts)
        self.assertEqual(len(xs), 4)                  # two lines, two edges each
        self.assertTrue(all(x < 0 for x in xs))       # left of travel only
        half = p["width"] / 2
        self.assertAlmostEqual(-xs[0], half - 0.25 + 0.0375, places=3)
        # a range switches the right side to single yellow from 10 to 20 m only
        p["ranges"] = [{"from": 10.0, "to": 20.0, "side": "right", "kind": "single_yellow"}]
        verts, _ = RP.markings(STRAIGHT, p, LINES)["yellow"]
        right = [v for v in verts if v[0] > 0]
        self.assertTrue(right)
        self.assertAlmostEqual(min(v[1] for v in right), 10.0, places=6)
        self.assertAlmostEqual(max(v[1] for v in right), 20.0, places=6)

    def test_range_continues_across_spans(self):
        p = params("residential", left_kerb="none", ranges=[{"from": 5.0, "to": 30.0, "side": "left", "kind": "single_yellow"}])
        span = STRAIGHT[5:]   # starts at 10 m along the road
        verts, _ = RP.markings(span, p, LINES, s_offset=10.0)["yellow"]
        self.assertAlmostEqual(min(v[1] for v in verts), 10.0, places=6)
        self.assertAlmostEqual(max(v[1] for v in verts), 30.0, places=6)

    def test_dual_carriageway_and_one_way(self):
        dual = params("dual_carriageway")
        xs = offsets(RP.markings(STRAIGHT, dual, LINES)["white"][0])
        res = dual["reservation"]
        self.assertTrue(any(abs(abs(x) - (res / 2 + 0.3)) < 0.06 for x in xs))   # inner edge lines
        one = params("one_way")
        xs = offsets(RP.markings(STRAIGHT, one, LINES)["white"][0])
        self.assertEqual(xs, [-0.05, 0.05])   # one lane line between the two lanes

    def test_lines_lie_on_the_crowned_surface(self):
        p = params("main", left_kerb="single_yellow")
        verts, _ = RP.markings(STRAIGHT, p, LINES)["yellow"]
        for x, y, z in verts:
            self.assertAlmostEqual(z, 10.0 - 0.025 * min(abs(x), p["width"] / 2) + 0.006, places=6)

    def test_cycle_and_pedestrian_presets_carry_no_traffic(self):
        self.assertEqual(RP.feature_lanes(params("cycle_route"), 2), 0)
        self.assertEqual(RP.feature_lanes(params("pedestrian_area"), 2), 0)
        self.assertEqual(RP.feature_lanes(params("main"), 2), 2)


if __name__ == "__main__":
    unittest.main()
