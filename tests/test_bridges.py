"""V1.4 brief §20: steel railway bridges and concrete road bridges (no Blender)."""
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "blender_addon"))
from services import bridges as B  # noqa: E402

LINE = [(0.0, float(y), 10.0) for y in range(0, 121, 10)]      # deck level 10 m, 120 m long, heading north
SL = B.V._lengths(LINE)


def ground(s, x):
    return 0.02 * s                                              # 2 % slope rising along the bridge


def uv_ratios(out, slot):
    r = []
    for f, uv, sl in zip(out.faces, out.uvs, out.slots):
        if sl != slot or len(f) != 4:
            continue
        p = [out.verts[i] for i in f]
        a = [p[1][k] - p[0][k] for k in range(3)]
        b = [p[3][k] - p[0][k] for k in range(3)]
        cx = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
        area = math.sqrt(sum(c * c for c in cx))
        ua = (uv[1][0] - uv[0][0], uv[1][1] - uv[0][1])
        ub = (uv[3][0] - uv[0][0], uv[3][1] - uv[0][1])
        uva = abs(ua[0] * ub[1] - ua[1] * ub[0])
        if area > 0.05:
            r.append(uva / area)
    return r


class Planning(unittest.TestCase):
    def test_families_and_defaults(self):
        self.assertEqual(B.params_for("concrete")["supports"], "columns")
        self.assertEqual(B.params_for("steel_plate", {"span": 22.0})["span"], 22.0)
        with self.assertRaises(ValueError):
            B.params_for("timber")

    def test_piers_avoid_crossings_and_spans_meet(self):
        for fam in B.FAMILIES:
            p = B.params_for(fam)
            piers, openings, problems = B.plan(120.0, p, exclusions=[(40.0, 52.0)])
            half = p["pier_width"] / 2
            self.assertTrue(all(not (40 - half < s < 52 + half) for s in piers), (fam, piers))
            self.assertEqual(openings[0][0], p["abutment"])
            self.assertEqual(openings[-1][1], 120.0 - p["abutment"])
            self.assertTrue(all(a[1] == b[0] for a, b in zip(openings, openings[1:])))
            self.assertEqual(problems, [])

    def test_long_span_reported(self):
        p = B.params_for("steel_plate")
        _, _, problems = B.plan(120.0, p, overrides=[60.0])
        self.assertTrue(any("longer-span family" in x for x in problems), problems)


class Geometry(unittest.TestCase):
    def test_materials_keep_world_scale(self):
        for fam, slot, rep in (("steel_plate", "steel", 1.0), ("steel_lattice", "steel", 1.0),
                               ("concrete", "concrete", 2.0)):
            p = B.params_for(fam)
            for s0, s1 in ((4.0, 22.0), (4.0, 40.0)):                     # two different span lengths
                out, info = B.span_mesh(LINE, SL, s0, s1, p)
                ratios = uv_ratios(out, slot)
                self.assertTrue(ratios, fam)
                bad = [r for r in ratios if abs(r * rep * rep - 1) > 0.02]
                self.assertLess(len(bad), len(ratios) * 0.02 + 1, (fam, s1 - s0, bad[:5]))

    def test_supports_reach_the_ground_and_the_soffit(self):
        for fam in B.FAMILIES:
            p = B.params_for(fam)
            out, info = B.supports_mesh(LINE, SL, 50.0, ground, p)
            zs = [v[2] for v in out.verts]
            self.assertLess(min(zs), ground(50.0, 0) - 0.4)                     # founded below the ground
            self.assertAlmostEqual(max(zs), 10.0 - B.structure_depth(p), places=6)
            self.assertAlmostEqual(info["height_m"], 10.0 - B.structure_depth(p) - ground(50 - p["pier_width"] / 2, 0),
                                   places=6)

    def test_lattice_truss_rises_above_the_deck(self):
        p = B.params_for("steel_lattice")
        out, _ = B.span_mesh(LINE, SL, 4.0, 34.0, p)
        self.assertGreater(max(v[2] for v in out.verts), 10.0 + p["truss_height"] - 1.5)

    def test_clearance(self):
        p = B.params_for("concrete")
        infos = [B.span_mesh(LINE, SL, a, b, p)[1] for a, b in ((4.0, 29.0), (29.0, 54.0))]
        ok = [{"station": 40.0, "surface_z": 2.0, "required_m": 5.0, "name": "road"}]
        self.assertEqual(B.clearance(infos, ok, LINE, SL), [])
        low = [{"station": 40.0, "surface_z": 4.0, "required_m": 5.3, "name": "road"}]
        self.assertTrue(B.clearance(infos, low, LINE, SL))
        under = [{"station": 80.0, "surface_z": 0.0, "required_m": 5.0, "name": "path"}]
        self.assertIn("no opening", B.clearance(infos, under, LINE, SL)[0])


if __name__ == "__main__":
    unittest.main()
