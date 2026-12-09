"""V1.5 road engineering audit (blender_addon/services/road_audit.py) on synthetic fixtures: one case per finding.
No Blender needed.

    python -B -m unittest tests.test_road_audit -v
"""
import importlib.util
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


_load("road_network")
A = _load("road_audit")
CONFIG = A.load_config(ROOT / "data" / "roads" / "engineering.json")


def line(name, pts, kind="residential", width=6.0, step=2.0):
    """Densify straight segments to `step` m."""
    out = []
    for a, b in zip(pts, pts[1:]):
        n = max(1, int(((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 / step))
        out += [tuple(a[k] + (b[k] - a[k]) * i / n for k in range(3)) for i in range(n)]
    out.append(tuple(pts[-1]))
    return {"name": name, "kind": kind, "width_m": width, "points": out}


def kinds(findings, severity=None):
    return sorted({f["kind"] for f in findings if severity is None or f["severity"] == severity})


class RoadAudit(unittest.TestCase):
    def test_clean_flat_road_has_no_findings(self):
        self.assertEqual(A.audit([line("flat", [(0, 0, 0), (200, 0, 0)])], config=CONFIG), [])

    def test_gradient_over_the_class_limit(self):
        f = A.audit([line("steep", [(0, 0, 0), (100, 0, 15.0)])], config=CONFIG)    # 15 % on a residential road
        g = [x for x in f if x["kind"] == "gradient"]
        self.assertEqual(len(g), 1)
        self.assertAlmostEqual(g[0]["value"], 0.15, places=2)
        ok = A.audit([line("gentle", [(0, 0, 0), (100, 0, 5.0)])], config=CONFIG)
        self.assertNotIn("gradient", kinds(ok))

    def test_abrupt_step_and_bridge_approach(self):
        r = line("ramp", [(0, 0, 0), (50, 0, 0)])
        r["points"] = r["points"][:10] + [(19.0, 0, 0.0), (19.5, 0, 0.6)] + [(p[0], 0, 0.6) for p in r["points"][10:]]
        self.assertIn("step", kinds(A.audit([r], config=CONFIG), "error"))
        joint = {"name": "deck joint", "points": [(0, 0, 5.0), (0.5, 0, 5.0), (1.0, 0, 5.08), (1.5, 0, 5.08)]}
        f = A.audit([], config=CONFIG, surface_profiles=[joint])
        self.assertEqual(kinds(f), ["approach step"])
        smooth = {"name": "smooth joint", "points": [(0, 0, 5.0), (0.5, 0, 5.01), (1.0, 0, 5.02)]}
        self.assertEqual(A.audit([], config=CONFIG, surface_profiles=[smooth]), [])

    def test_depression(self):
        f = A.audit([line("sag", [(0, 0, 1.0), (20, 0, 0.2), (40, 0, 1.0)])], config=CONFIG)
        self.assertIn("depression", kinds(f))
        shallow = A.audit([line("level", [(0, 0, 0.1), (20, 0, 0.0), (40, 0, 0.1)])], config=CONFIG)
        self.assertNotIn("depression", kinds(shallow))

    def test_cutting_and_embankment(self):
        def ground(x, y):
            return 0.0
        fill = A.audit([line("causeway", [(0, 0, 0), (10, 0, 3.0), (60, 0, 3.0), (70, 0, 0)])], ground=ground,
                       config=CONFIG)
        cut = A.audit([line("cut", [(0, 0, 0), (10, 0, -2.5), (60, 0, -2.5), (70, 0, 0)])], ground=ground,
                      config=CONFIG)
        self.assertIn("embankment", kinds(fill))
        self.assertIn("cutting", kinds(cut))
        tall = A.audit([line("tall", [(0, 0, 8.0), (60, 0, 8.0)])], ground=ground, config=CONFIG)
        self.assertEqual([f["severity"] for f in tall if f["kind"] == "embankment"], ["warning"])

    def test_gameplay_radius_and_width(self):
        corner = line("corner", [(0, 0, 0), (30, 0, 0), (30, 30, 0)], kind="primary", width=5.0)
        f = A.audit([corner], config=CONFIG)
        self.assertIn("tight radius", kinds(f))
        self.assertIn("narrow", kinds(f))

    def test_road_road_crossings(self):
        base = line("street", [(-50, 0, 0), (50, 0, 0)])
        at_grade = line("cross street", [(0, -50, 0.1), (0, 50, 0.1)])
        bad = line("half bridge", [(0, -50, 2.5), (0, 50, 2.5)])
        over = line("flyover", [(0, -50, 7.0), (0, 50, 7.0)], kind="primary", width=7.3)
        foot = line("footbridge", [(0, -50, 7.0), (0, 50, 7.0)], kind="footway", width=2.0)
        self.assertEqual(kinds(A.audit([base, at_grade], config=CONFIG)), ["at-grade crossing"])
        self.assertIn("insufficient separation", kinds(A.audit([base, bad], config=CONFIG), "error"))
        self.assertIn("overpass", kinds(A.audit([base, over], config=CONFIG)))
        self.assertIn("footbridge", kinds(A.audit([base, foot], config=CONFIG)))

    def test_rail_and_water_crossings(self):
        road = line("canal street", [(-50, 0, 0), (50, 0, 0)])
        rail_level = {"name": "tramway", "kind": "rail", "points": [(0, -50, 0.05), (0, 50, 0.05)]}
        rail_high = {"name": "viaduct", "kind": "rail", "points": [(0, -50, 8.0), (0, 50, 8.0)]}
        self.assertIn("level crossing", kinds(A.audit([road], rails=[rail_level], config=CONFIG)))
        self.assertIn("rail over road", kinds(A.audit([road], rails=[rail_high], config=CONFIG)))
        canal = {"name": "canal", "outline": [(-5, -20), (5, -20), (5, 20), (-5, 20)], "level": -0.2}
        self.assertIn("road at water level", kinds(A.audit([road], water=[canal], config=CONFIG), "error"))
        bridge = line("canal bridge", [(-50, 0, 0), (-10, 0, 0), (-4, 0, 3.0), (4, 0, 3.0), (10, 0, 0), (50, 0, 0)])
        self.assertIn("bridge over water", kinds(A.audit([bridge], water=[canal], config=CONFIG)))

    def test_wrong_level_junction(self):
        main = line("main road", [(-50, 0, 0), (50, 0, 0)], width=7.3)
        side_ok = line("side road", [(0, 0, 0.0), (0, 40, 0.5)])
        side_bad = line("ramp end", [(0, 0, 1.2), (0, 40, 1.5)])
        self.assertNotIn("wrong-level junction", kinds(A.audit([main, side_ok], config=CONFIG)))
        bad = A.audit([main, side_bad], config=CONFIG)
        self.assertEqual(kinds(bad), ["wrong-level junction"])     # a T-junction, not also a crossing

    def test_structures_are_not_embankments(self):
        deck = line("viaduct deck", [(0, 0, 8.0), (60, 0, 8.0)])
        deck["on_structure"] = True
        self.assertEqual(A.audit([deck], ground=lambda x, y: 0.0, config=CONFIG), [])

    def test_bridge_collision_must_be_the_mesh(self):
        f = A.deck_collision([{"name": "deck", "collision": "mesh"}, {"name": "deck 2", "collision": "box"}])
        self.assertEqual([x["subject"] for x in f], ["deck 2"])

    def test_findings_sorted_errors_first(self):
        f = A.audit([line("street", [(-50, 0, 0), (50, 0, 0)]), line("ramp end", [(0, 0, 1.2), (0, 40, 1.5)]),
                     line("steep", [(100, 0, 0), (200, 0, 15.0)])], config=CONFIG)
        sev = [x["severity"] for x in f]
        self.assertEqual(sev, sorted(sev, key=A.SEVERITY.index))


if __name__ == "__main__":
    unittest.main()
