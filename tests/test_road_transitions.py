"""V1.4 brief §17: roads that change cross-section along their length (width, each side's pavement, kerb height,
lane count) with smooth tapers, kerbs moved rather than stretched and materials at a constant world scale."""
import importlib.util
import math
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
for name in ("wb_addon", "wb_addon.services"):
    sys.modules.setdefault(name, types.ModuleType(name))


def _load(mod):
    spec = importlib.util.spec_from_file_location(f"wb_addon.services.{mod}", ROOT / f"blender_addon/services/{mod}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


R = _load("roads")
RP = _load("road_presets")
N = _load("road_network")

# 7.3 m road with 2 m pavements narrowing at 40 m (over 15 m) to 5.5 m with a 3 m left pavement and no right one
PARAMS = {"width": 7.3, "pavement": 2.0, "sections": [
    {"s": 40.0, "taper": 15.0, "width": 5.5, "pavement_left": 3.0, "pavement_right": 0.0}]}
LINE = [(0.0, 0.0, 1.0), (100.0, 0.0, 1.0)]


class Sections(unittest.TestCase):
    def test_before_during_after(self):
        a, m, b = (R.section_at(PARAMS, s) for s in (20.0, 47.5, 80.0))
        self.assertEqual((a["width"], a["pavement_left"], a["pavement_right"]), (7.3, 2.0, 2.0))
        self.assertEqual((b["width"], b["pavement_left"], b["pavement_right"]), (5.5, 3.0, 0.0))
        self.assertAlmostEqual(m["width"], (7.3 + 5.5) / 2)          # smoothstep: half way at mid-taper
        ws = [R.section_at(PARAMS, 40.0 + k / 4)["width"] for k in range(0, 61)]
        self.assertTrue(all(b2 <= a2 + 1e-12 for a2, b2 in zip(ws, ws[1:])))   # monotonic
        self.assertLess(max(a2 - b2 for a2, b2 in zip(ws, ws[1:])), 1.5 * 1.8 / 15 * 0.25 + 1e-9)
        self.assertAlmostEqual(ws[1] - ws[0], 0.0, places=2)           # tangent at both ends (no kink)

    def test_without_sections_unchanged(self):
        q = R.section_at({"width": 6.0, "pavement": 1.5}, 12.0)
        self.assertEqual((q["width"], q["pavement_left"], q["pavement_right"], q["pavement"]), (6.0, 1.5, 1.5, 1.5))

    def test_lanes_change_after_the_taper_makes_room(self):
        p = {"width": 7.3, "lanes": 2, "sections": [{"s": 30.0, "taper": 20.0, "width": 10.5, "lanes": 3}]}
        self.assertEqual(R.section_at(p, 40.0)["lanes"], 2)
        self.assertEqual(R.section_at(p, 55.0)["lanes"], 3)

    def test_problems_and_envelope(self):
        bad = {"width": 7.3, "sections": [{"s": 10.0, "taper": 20.0, "width": 6.0}, {"s": 20.0, "width": 5.0},
                                          {"s": 90.0, "taper": 20.0, "width": 1.0}]}
        probs = R.section_problems(bad, 100.0)
        self.assertTrue(any("inside the previous taper" in p for p in probs))
        self.assertTrue(any("off the road" in p for p in probs))
        self.assertTrue(any("narrower" in p for p in probs))
        self.assertEqual(R.section_problems(PARAMS, 100.0), [])
        env = R.envelope(PARAMS)
        self.assertEqual((env["width"], env["pavement"]), (7.3, 3.0))
        self.assertEqual(N.p_of(PARAMS)["pavement"], 3.0)             # junction footprints are conservative


class Geometry(unittest.TestCase):
    def setUp(self):
        self.parts, self.pts = R.road_geometry(LINE, PARAMS)

    def test_one_continuous_carriageway_and_kerbs_keep_their_height(self):
        rv = self.parts["road"][0]
        lv = self.parts["pavement_left"][0]
        for x in sorted({round(v[0], 6) for v in rv}):
            q = R.section_at(PARAMS, x)
            edge = max(v[1] for v in rv if abs(v[0] - x) < 1e-6)
            self.assertAlmostEqual(edge, q["width"] / 2, places=6)       # the carriageway edge follows the taper
            ys = [v for v in lv if abs(v[0] - x) < 1e-6]
            inner = min(ys, key=lambda v: v[1])
            self.assertAlmostEqual(inner[1], edge, places=6)              # pavement starts exactly at the kerb line
            top = max(v[2] for v in ys if abs(v[1] - inner[1]) < 1e-6)
            road_edge_z = max(v[2] for v in rv if abs(v[0] - x) < 1e-6 and abs(v[1] - edge) < 1e-6)
            self.assertAlmostEqual(top - road_edge_z, 0.125, places=6)    # kerb upstand never scaled

    def test_world_scale_uvs_through_the_taper(self):
        verts, faces, uvs = self.parts["road"]
        ratios = []
        for f, uv in zip(faces, uvs):
            p = [verts[i] for i in f]
            if len(f) != 4 or abs(p[0][2] - p[1][2]) > 0.2 and abs(p[1][2] - p[2][2]) > 0.2:
                continue
            n = (p[1][0] - p[0][0]) * (p[2][1] - p[0][1]) - (p[1][1] - p[0][1]) * (p[2][0] - p[0][0])
            area = abs(sum(p[i][0] * p[(i + 1) % 4][1] - p[(i + 1) % 4][0] * p[i][1] for i in range(4))) / 2
            uva = abs(sum(uv[i][0] * uv[(i + 1) % 4][1] - uv[(i + 1) % 4][0] * uv[i][1] for i in range(4))) / 2
            if area > 0.5 and abs(n) > 1e-9:
                ratios.append(uva / area)
        self.assertTrue(ratios)
        for r in ratios:
            self.assertAlmostEqual(r, 1 / 16.0, delta=1 / 16.0 * 0.03)     # 4 m per repeat, everywhere

    def test_right_pavement_ends_after_the_taper(self):
        rv = self.parts["pavement_right"][0]
        self.assertTrue(rv)
        self.assertLess(max(v[0] for v in rv), 55.0 + 2.0 + 1e-6)          # nothing beyond the taper end


class EdgesMarkingsFurniture(unittest.TestCase):
    def test_edge_line_follows_the_section(self):
        pts = R.road_points(LINE, PARAMS)
        left = R.edge_line(pts, PARAMS, 1)
        back = R.edge_line(pts, PARAMS, 1, at="back")
        for (x, y, z), (bx, by, bz) in zip(left, back):
            q = R.section_at(PARAMS, x)
            self.assertAlmostEqual(y, q["width"] / 2, places=6)
            self.assertAlmostEqual(by - y, q["pavement_left"], places=6)
            self.assertAlmostEqual(z, 1.0 - 0.025 * q["width"] / 2 + 0.125, places=6)

    def test_edge_lines_and_yellow_lines_follow_the_width(self):
        pts = R.road_points(LINE, PARAMS)
        lines, _ = RP.load_table(None)
        p = dict(PARAMS, edges=True, left_kerb="double_yellow")
        out = RP.markings(pts, p, lines, section=lambda st: R.section_at(p, st))
        verts = out["white"][0]
        for x, half in ((10.0, 3.65), (90.0, 2.75)):
            ys = [v[1] for v in verts if abs(v[0] - x) < 1e-6]
            self.assertTrue(any(abs(y - (half - 0.3)) < 0.06 for y in ys), (x, ys))
        yv = out["yellow"][0]
        far = [v[1] for v in yv if abs(v[0] - 90.0) < 1e-6]
        self.assertTrue(far and max(far) < 2.75 - 0.25 + 0.04 + 1e-6)

    def test_no_furniture_when_switched_off(self):
        pts = R.road_points(LINE, PARAMS)
        off = dict(PARAMS, pavement=0.0, pavement_left=0.0, pavement_right=0.0, sections=[])
        self.assertEqual(R.street_furniture(pts, off), [])

    def test_lamps_only_where_there_is_a_pavement(self):
        pts = R.road_points(LINE, PARAMS)
        items = R.street_furniture(pts, PARAMS, trees=False, lamp_spacing=10.0)
        right = [i for i in items if i[0] == "lamp" and i[2] < 0]
        self.assertTrue(right and all(i[1] < 55.0 for i in right))
        left = [i for i in items if i[0] == "lamp" and i[2] > 0]
        self.assertTrue(any(abs(i[2] - (2.75 + 0.5)) < 1e-6 for i in left if i[1] > 60))


class Junction(unittest.TestCase):
    def test_t_junction_in_the_narrow_part_uses_the_local_section(self):
        main = R.road_points(LINE, PARAMS)
        side = R.road_points([(90.0, 2.75, 1.0), (90.0, 40.0, 1.0)], {"width": 5.5, "pavement": 2.0})
        plan = N.plan({"main": (main, PARAMS), "side": (side, {"width": 5.5, "pavement": 2.0})})
        self.assertEqual(len(plan["junctions"]), 1)
        j = plan["junctions"][0]
        lay = R.junction_layout(j, j["arms"])
        pv = lay["patch"][0]
        self.assertAlmostEqual(min(v[1] for v in pv), -2.75, places=3)     # the 5.5 m carriageway, not 7.3 m
        cv = lay["corners"][0]
        self.assertTrue(cv and min(v[1] for v in cv) > 2.75 - 1e-6)         # no pavement on the right side there
        far = max(abs(v[0] - 90.0) for v in cv)                             # the arm mouths on the main road
        mouth = {round(v[1], 3) for v in cv if abs(abs(v[0] - 90.0) - far) < 1e-6}
        self.assertEqual(mouth, {2.75, 5.75})                               # kerb line and the 3 m pavement back


class Conform(unittest.TestCase):
    def test_terrain_follows_the_narrowed_footprint(self):
        pts = R.road_points(LINE, PARAMS)
        # 4.5 m right of the centreline: under the right pavement at 20 m, open ground at 80 m (no pavement)
        z, _ = R.conform([(20.0, -4.5, 3.0), (80.0, -9.0, 3.0)], [(pts, PARAMS)])
        self.assertLess(z[0], 1.3)
        self.assertAlmostEqual(z[1], 3.0, places=6)


if __name__ == "__main__":
    unittest.main()
