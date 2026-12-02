"""V1.4 brief §16-§17, §26: dropped kerbs, zebra crossings and roundabouts (no Blender)."""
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
LINE = [(0.0, 0.0, 1.0), (100.0, 0.0, 1.0)]
BASE = {"width": 7.3, "pavement": 2.0}


class DroppedKerbs(unittest.TestCase):
    def test_existing_roads_unchanged(self):
        self.assertEqual(len(R.profile(R.section_at(BASE, 10.0))["pavement_left"]), 2)   # no extra vertex

    def test_kerb_drops_and_pavement_ramps(self):
        p = dict(BASE, dropped=[{"side": "left", "from": 40.0, "to": 46.0}])
        self.assertEqual(R.drop_at(p, 43.0, "left"), 1.0)
        self.assertEqual(R.drop_at(p, 43.0, "right"), 0.0)
        self.assertEqual(R.drop_at(p, 30.0, "left"), 0.0)
        self.assertTrue(0 < R.drop_at(p, 39.5, "left") < 1)                       # transition kerb
        flat = R.profile(R.section_at(p, 20.0))["pavement_left"]
        down = R.profile(R.section_at(p, 43.0))["pavement_left"]
        edge = 1.0 * 0 - 0.025 * 3.65
        self.assertAlmostEqual(flat[-1][1] - edge, 0.125)                         # kerb upstand normally
        self.assertAlmostEqual(down[-1][1] - edge, R.DROPPED_KERB)                # 25 mm at the drop
        self.assertAlmostEqual(down[0][1], flat[0][1])                            # back of the footway unchanged
        self.assertAlmostEqual(down[1][1], flat[1][1])                            # ramp meets the footway level
        self.assertAlmostEqual(down[1][0] - down[2][0], R.ramp_width(2.0))
        # colinear when not dropped: the extra vertex does not change the surface
        (x0, z0), (x1, z1), (x2, z2) = flat
        self.assertAlmostEqual((z1 - z2) / (x1 - x2), (z0 - z2) / (x0 - x2), places=9)

    def test_geometry_has_rows_at_the_drop(self):
        p = dict(BASE, dropped=[{"side": "right", "from": 40.0, "to": 46.0, "tactile": True}])
        pts = R.insert_stations(R.road_points(LINE, p), R.feature_stations(p))
        xs = [round(q[0], 3) for q in pts]
        for x in (39.0, 40.0, 46.0, 47.0):
            self.assertIn(x, xs)
        v, f, uv = R.tactile_strips(pts, p)
        self.assertTrue(f)
        self.assertTrue(all(39.99 <= q[0] <= 46.01 and q[1] < -3.6 for q in v))


class Crossings(unittest.TestCase):
    def setUp(self):
        self.p = dict(BASE, preset="main", centre="centre", crossings=[{"at": 50.0, "width": 3.2, "kind": "zebra"}])
        self.lines, _ = RP.load_table(ROOT)
        self.pts = R.road_points(LINE, self.p)

    def test_crossing_drops_both_kerbs_with_tactile_paving(self):
        drops = R.kerb_drops(self.p)
        self.assertEqual({d[0] for d in drops}, {"left", "right"})
        self.assertTrue(all(d[3] for d in drops))
        self.assertEqual(R.drop_at(self.p, 50.0, "left"), 1.0)

    def test_stripes_giveway_zigzags_and_cleared_lines(self):
        out = RP.markings(self.pts, self.p, self.lines, section=lambda st: R.section_at(self.p, st))
        v = out["white"][0]
        stripes = {round(q[1], 2) for q in v if 48.5 < q[0] < 51.5}
        self.assertGreaterEqual(len(stripes), 12)                                  # 7 stripes x 2 edges
        z0, z1 = RP.crossing_zone(self.p["crossings"][0], self.lines)
        centre = [q for q in v if abs(q[1]) < 0.06 and (q[0] < z0 - 0.1 or q[0] > z1 + 0.1)]
        self.assertTrue(centre)                                                   # centre line outside the zone
        # inside the zone, the only paint near the centre is zig-zag (diagonal) or stripes / give-way lines
        gw = [q for q in v if abs(q[0] - (50 - 1.6 - 1.0)) < 0.11 and q[1] > 0]
        self.assertTrue(gw)                                                       # give-way line, approach lane
        zig = [q for q in v if z0 < q[0] < 50 - 3 and abs(abs(q[1]) - (3.65 - 0.25 - 0.25)) < 0.36]
        self.assertGreater(len(zig), 8 * 4)

    def test_beacons_on_both_pavements(self):
        items = R.street_furniture(self.pts, self.p, trees=False, lamps=False)
        beacons = [i for i in items if i[0] == "beacon"]
        self.assertEqual(len(beacons), 2)
        self.assertEqual({round(i[2], 2) for i in beacons}, {round(3.65 + 0.5, 2), round(-3.65 - 0.5, 2)})


class Roundabouts(unittest.TestCase):
    def test_ring_is_clockwise_and_closed(self):
        ring = R.roundabout_ring((0, 0, 0), 36.0, 8.0)
        self.assertEqual(ring[0], ring[-1])
        area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:])) / 2
        self.assertLess(area, 0)                                                   # clockwise (drive on the left)
        self.assertAlmostEqual(math.hypot(*ring[5][:2]), 14.0)
        with self.assertRaises(ValueError):
            R.roundabout_ring((0, 0, 0), 18.0, 8.0)                                # island under 2 m

    def test_approach_trimmed_to_the_circle(self):
        pts, end = R.trim_to_circle([(0.0, -80.0, 0.0), (0.0, 0.0, 0.0)], (0, 0, 0), 18.0)
        self.assertEqual(end, "end")
        self.assertAlmostEqual(pts[-1][1], -18.0, places=6)
        pts, end = R.trim_to_circle([(0.0, 5.0, 0.0), (60.0, 5.0, 0.0)], (0, 0, 0), 18.0)
        self.assertEqual(end, "start")
        self.assertAlmostEqual(math.hypot(*pts[0][:2]), 18.0, places=6)
        with self.assertRaises(ValueError):
            R.trim_to_circle([(30.0, 30.0, 0.0), (60.0, 60.0, 0.0)], (0, 0, 0), 18.0)

    def test_network_makes_entries_t_junctions(self):
        south, _ = R.trim_to_circle([(0.0, -80.0, 0.0), (0.0, 0.0, 0.0)], (0, 0, 0), 18.0)
        east, _ = R.trim_to_circle([(80.0, 0.0, 0.0), (0.0, 0.0, 0.0)], (0, 0, 0), 18.0)
        start = R.ring_start((0, 0, 0), [south[-1], east[-1]])
        self.assertAlmostEqual(math.degrees(start) % 360, 135.0)                  # middle of the widest gap
        ring = R.roundabout_ring((0, 0, 0), 36.0, 8.0, start=start)
        rp = {"width": 8.0, "pavement": 2.0, "pavement_left": 2.0, "pavement_right": 1.5, "oneway": True}
        roads = {"ring": (R.road_points(ring, rp), rp), "south": (R.road_points(south, BASE), BASE),
                 "east": (R.road_points(east, BASE), BASE)}
        plan = N.plan(roads)
        self.assertEqual(plan["problems"], [])
        js = [j for j in plan["junctions"] if "ring" in j["roads"]]
        self.assertEqual(len(js), 2)
        self.assertEqual(plan["joints"], [])                                       # a closed ring has no free ends
        rpts = roads["ring"][0]
        seam = R.seam_normals(rpts)
        nx, ny = seam["start"]
        p0 = rpts[0]
        cosang = abs(nx * p0[0] + ny * p0[1]) / (math.hypot(*p0[:2]) * math.hypot(nx, ny))
        self.assertGreater(cosang, math.cos(math.radians(0.5)))                    # the seam normal is radial
        f = R.frames(rpts)                                                         # whole ring: wrap-around frames
        self.assertAlmostEqual(f[0][2][0], f[-1][2][0], places=9)
        self.assertAlmostEqual(f[0][2][1], f[-1][2][1], places=9)
        for j in js:
            lay = R.junction_layout(j, j["arms"])
            self.assertEqual(lay["major"], "ring")                                 # entries give way
            self.assertTrue(lay["give_way"][0])
            # the ring's inner side through the junction follows the circle (no chord cutting the apron)
            inner = [math.hypot(*q[:2]) for q in lay["corners"][0] if math.hypot(*q[:2]) < 12]
            self.assertTrue(inner and min(inner) > 8.4 and max(inner) < 10.01, (min(inner), max(inner)))


class RingPieces(unittest.TestCase):
    """Pieces of a curved road cut between junctions: no near-zero segments beside a cut, and every strip quad
    convex and consistently wound (a 1.5 m ring piece between two entries folded its apron, leaving a gap)."""

    def test_every_piece_strip_is_consistent(self):
        C = (0.0, 110.0, 0.0)
        south, _ = R.trim_to_circle([(0, 30, 0), (0, 110, 0)], C, 18)
        east, _ = R.trim_to_circle([(90, 110, 0), (0, 110, 0)], C, 18)
        ring = R.roundabout_ring(C, 36, 8, start=R.ring_start(C, [south[-1], east[-1]]))
        rp = dict(R.DEFAULTS, width=8.0, pavement=2.0, pavement_left=2.0, pavement_right=1.5, oneway=True)
        pts = R.road_points(ring, rp)
        sl = N.arclengths(pts)
        plan = N.plan({"ring": (pts, rp), "south": (R.road_points(south, BASE), BASE),
                       "east": (R.road_points(east, BASE), BASE)})
        for s0, s1 in plan["spans"]["ring"]:
            seg = N.slice_points(pts, sl, s0, s1)
            gaps = [math.dist(a[:2], b[:2]) for a, b in zip(seg, seg[1:])]
            self.assertGreater(min(gaps), min(0.25, (s1 - s0) / 4) - 1e-6, (s0, s1, gaps[:3]))
            normals = {}
            if s0 > 1e-6:
                normals[0] = N.smooth_normal(pts, sl, s0)
            if s1 < sl[-1] - 1e-6:
                normals[len(seg) - 1] = N.smooth_normal(pts, sl, s1)
            for part in ("road", "pavement_left", "pavement_right"):
                v, f, _ = R.build_strip(seg, None, 0.3, normals=normals, rows=R.section_rows(seg, rp, part, s0))
                signs = set()
                for face in f:
                    q = [v[i] for i in face]
                    if len(q) != 4 or max(p[2] for p in q) - min(p[2] for p in q) > 0.2:
                        continue                                             # top / bottom quads only
                    cr = [(q[(i + 1) % 4][0] - q[i][0]) * (q[(i + 2) % 4][1] - q[i][1]) -
                          (q[(i + 1) % 4][1] - q[i][1]) * (q[(i + 2) % 4][0] - q[i][0]) for i in range(4)]
                    self.assertTrue(all(c < 0 for c in cr) or all(c > 0 for c in cr), (part, s0, s1, q))
                    signs.add((sum(p[2] for p in q) > -0.1, cr[0] > 0))
                self.assertEqual(len(signs), 2, (part, s0, s1, signs))               # one winding per surface


if __name__ == "__main__":
    unittest.main()
