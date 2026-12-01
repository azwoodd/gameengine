"""V1.2 procedural building shells (blender_addon/services/buildings.py): storeys, windows, door, roofs."""
import importlib.util
import math
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
for name in ("wb_addon", "wb_addon.services"):
    sys.modules.setdefault(name, types.ModuleType(name))
spec = importlib.util.spec_from_file_location("wb_addon.services.buildings", ROOT / "blender_addon/services/buildings.py")
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)

RECT = [(0, 0), (20, 0), (20, 10), (0, 10)]


def normal(verts, face):
    """Newell normal (unit) of a polygon."""
    nx = ny = nz = 0.0
    pts = [verts[i] for i in face]
    for a, b in zip(pts, pts[1:] + pts[:1]):
        nx += (a[1] - b[1]) * (a[2] + b[2])
        ny += (a[2] - b[2]) * (a[0] + b[0])
        nz += (a[0] - b[0]) * (a[1] + b[1])
    ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
    return nx / ln, ny / ln, nz / ln


class Shell(unittest.TestCase):
    def test_flat_rectangle_storeys_windows_door(self):
        r = B.building(RECT, 12.0)
        self.assertEqual((r["roof"], r["storeys"], r["eaves"]), ("flat", 4, 12.0))
        mats = r["materials"]
        bays = (6 + 3) * 2                       # 20 m -> 6 bays of 3.2 m, 10 m -> 3
        self.assertEqual(mats.count(B.GLASS), bays * 4 - 1)
        self.assertEqual(mats.count(B.DOOR), 1)
        self.assertEqual(mats.count(B.ROOF), 1)
        self.assertEqual(len(r["uvs"]), len(r["faces"]))
        for f, uv in zip(r["faces"], r["uvs"]):
            self.assertEqual(len(f), len(uv))
        xs = [v[0] for v in r["verts"]]
        ys = [v[1] for v in r["verts"]]
        zs = [v[2] for v in r["verts"]]
        self.assertEqual((min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)), (0.0, 20.0, 0.0, 10.0, 0.0, 12.0))
        door = [r["verts"][i] for f, m in zip(r["faces"], mats) if m == B.DOOR for i in f]
        self.assertEqual(min(v[2] for v in door), 0.0)                    # the door reaches the ground
        self.assertTrue(all(abs(v[1]) < 1e-9 or abs(v[1] - 0.15) < 1e-9 for v in door))  # on a long side, recessed

    def test_every_face_faces_out_or_up(self):
        for roof in B.ROOF_SHAPES:
            r = B.building(RECT, 14.0, roof=roof)
            for f, m in zip(r["faces"], r["materials"]):
                nrm = normal(r["verts"], f)
                c = [sum(r["verts"][i][k] for i in f) / len(f) for k in range(3)]
                if m == B.ROOF:
                    self.assertGreater(nrm[2], 0.3, (roof, f))
                elif m in (B.GLASS, B.DOOR) or (abs(nrm[2]) < 1e-6 and min(c[0], 20 - c[0], c[1], 10 - c[1]) < 1e-6):
                    # outer walls, panes and doors face away from the building's inside
                    inward = (10 - c[0], 5 - c[1])
                    self.assertLess(nrm[0] * inward[0] + nrm[1] * inward[1], 0, (roof, m, c))

    def test_gabled_ridge_on_the_long_axis_and_total_height(self):
        r = B.building(RECT, 14.0, roof="gabled")
        self.assertEqual(r["roof"], "gabled")
        top = max(v[2] for v in r["verts"])
        self.assertAlmostEqual(top, 14.0)
        ridge = [v for v in r["verts"] if abs(v[2] - top) < 1e-9]
        self.assertTrue(all(abs(v[1] - 5.0) < 1e-9 for v in ridge))     # ridge runs east-west at mid depth
        self.assertAlmostEqual(r["eaves"], 14.0 - 5.0 * math.tan(math.radians(35)))
        self.assertEqual(r["materials"].count(B.ROOF), 2)

    def test_hipped_and_pyramidal(self):
        r = B.building(RECT, 14.0, roof="hipped")
        ridge = sorted({round(v[0], 6) for v in r["verts"] if abs(v[2] - 14.0) < 1e-9})
        self.assertEqual(ridge, [5.0, 15.0])                               # inset by half the 10 m side
        self.assertEqual(r["materials"].count(B.ROOF), 4)
        hexagon = [(5 * math.cos(k * math.pi / 3), 5 * math.sin(k * math.pi / 3)) for k in range(6)]
        p = B.building(hexagon, 10.0, roof="pyramidal")
        self.assertEqual((p["roof"], p["materials"].count(B.ROOF)), ("pyramidal", 6))

    def test_fallbacks_and_limits(self):
        ell = [(0, 0), (20, 0), (20, 8), (8, 8), (8, 20), (0, 20)]
        self.assertEqual(B.building(ell, 10.0, roof="gabled")["roof"], "flat")      # concave: flat roof
        trapezoid = [(0, 0), (10, 0), (8, 6), (2, 6)]
        self.assertEqual(B.building(trapezoid, 10.0, roof="gabled")["roof"], "pyramidal")
        self.assertEqual(B.building(RECT, 10.0, roof="dome")["roof"], "flat")       # unknown shape
        r = B.building(RECT, 8.0, roof="gabled", roof_height=20.0)
        self.assertAlmostEqual(r["eaves"], 4.0)                            # roof at most half the height
        cw = B.building(RECT[::-1], 12.0)                                  # clockwise input is reversed
        self.assertEqual(len(cw["faces"]), len(B.building(RECT, 12.0)["faces"]))
        plain = B.building(RECT, 12.0, windows=False)
        self.assertEqual(plain["materials"].count(B.GLASS), 0)
        self.assertLess(len(plain["faces"]), 10)
        small = B.building([(0, 0), (2, 0), (2, 2), (0, 2)], 3.0)          # too small for a bay: plain walls
        self.assertEqual(small["materials"].count(B.GLASS), 0)
        self.assertEqual(B.building(RECT, 12.0, levels=2)["storeys"], 2)



class Styles(unittest.TestCase):
    def openings(self, r, mat, floor_top=3.0):
        out = []
        for f, m in zip(r["faces"], r["materials"]):
            if m == mat:
                vs = [r["verts"][i] for i in f]
                zs = [v[2] for v in vs]
                if max(zs) <= floor_top + 1e-6:
                    out.append((max(zs) - min(zs), max(math.dist(vs[0][:2], v[:2]) for v in vs)))
        return out

    def test_shopfront_ground_floor(self):
        plain = B.building(RECT, 12.0)
        shop = B.building(RECT, 12.0, shopfront=True)
        g_plain = self.openings(plain, B.GLASS)
        g_shop = self.openings(shop, B.GLASS)
        self.assertTrue(g_plain and g_shop)
        self.assertGreater(min(h for h, w in g_shop), max(h for h, w in g_plain))   # taller glazing
        self.assertGreater(min(w for h, w in g_shop), max(w for h, w in g_plain))   # wider glazing
        upper = [m for f, m in zip(shop["faces"], shop["materials"]) if m == B.GLASS]
        self.assertEqual(len(upper), len([m for m in plain["materials"] if m == B.GLASS]))  # same bay count

    def test_style_mapping_and_materials(self):
        self.assertEqual(B.style_for("office", levels=6), ("office", False))
        self.assertEqual(B.style_for("commercial", levels=2), ("residential", True))
        self.assertEqual(B.style_for("warehouse", shop=True), ("industrial", False))
        self.assertEqual(B.style_for("church"), ("civic", False))
        self.assertEqual(B.style_for("yes", shop=True), ("residential", True))
        self.assertEqual(B.wall_material("yes", "plaster"), "concrete")
        self.assertEqual(B.wall_material("house", None, 0), B.wall_material("house", None, 0))  # deterministic
        self.assertEqual({B.wall_material("house", None, k) for k in range(5)}, {"brick", "sandstone", "concrete"})
        office = B.building(RECT, 24.0, style="office")
        self.assertEqual(office["storeys"], 7)                                          # 3.5 m storeys
        ind = B.building(RECT, 10.0, style="industrial")
        self.assertLess(ind["materials"].count(B.GLASS), B.building(RECT, 10.0)["materials"].count(B.GLASS))



class LitWindows(unittest.TestCase):
    def test_fraction_deterministic_and_glass_otherwise(self):
        dark = B.building(RECT, 12.0)
        lit = B.building(RECT, 12.0, lit_fraction=0.35, seed=7)
        windows = dark["materials"].count(B.GLASS)
        n_lit = lit["materials"].count(B.LIT)
        self.assertEqual(lit["materials"].count(B.GLASS) + n_lit, windows)        # same windows, some lit
        self.assertTrue(0.15 * windows < n_lit < 0.55 * windows, (n_lit, windows))
        self.assertEqual(B.building(RECT, 12.0, lit_fraction=0.35, seed=7)["materials"], lit["materials"])
        self.assertNotEqual(B.building(RECT, 12.0, lit_fraction=0.35, seed=8)["materials"], lit["materials"])
        self.assertEqual(lit["materials"].count(B.DOOR), 1)                       # the door never lights


if __name__ == "__main__":
    unittest.main()


class GroundFloor(unittest.TestCase):
    """V1.3 brief §9: adjustable ground-floor height."""

    def test_ground_floor_height(self):
        ring = [(0, 0), (12, 0), (12, 8), (0, 8)]
        equal = B.building(ring, 9.0, levels=3)
        tall = B.building(ring, 9.0, levels=3, ground_floor_m=4.2)
        self.assertEqual(equal, B.building(ring, 9.0, levels=3, ground_floor_m=None))   # V1.2 output unchanged
        zs = sorted({round(v[2], 3) for v in tall["verts"]})
        self.assertIn(4.2, zs)                  # first-floor line
        self.assertIn(6.6, zs)                  # (9 - 4.2) / 2 per upper storey
        doors = [i for i, m in enumerate(tall["materials"]) if m == B.DOOR]
        self.assertTrue(doors)
        self.assertLessEqual(max(tall["verts"][j][2] for i in doors for j in tall["faces"][i]), 4.2)
