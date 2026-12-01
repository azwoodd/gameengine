"""V1.4 brief §18-§19: railway geometry - gauge through curves, distance-based sleepers, sweeps, validation,
turnouts, crossovers and the railway graph (no Blender)."""
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "blender_addon"))
from services import railway as R  # noqa: E402


def arc(radius, degrees, step_deg=2.0, z0=0.0, grade=0.0):
    pts = []
    n = int(degrees / step_deg)
    for i in range(n + 1):
        a = math.radians(i * step_deg)
        s = radius * a
        pts.append((radius * math.sin(a), radius * (1 - math.cos(a)), z0 + grade * s))
    return pts


class Gauge(unittest.TestCase):
    def test_gauge_holds_on_straight_and_curves(self):
        head = 0.072
        for radius in (150.0, 300.0, 1000.0):
            tracks = R.layout(arc(radius, 40), {"step": 1.0})
            left, right = tracks[0]["rails"]
            lo, hi = R.measured_gauge(left, right, head)
            self.assertAlmostEqual(lo, 1.435, delta=0.002, msg=radius)
            self.assertAlmostEqual(hi, 1.435, delta=0.002, msg=radius)
        straight = R.layout([(0, 0, 0), (0, 100, 0)])
        lo, hi = R.measured_gauge(*straight[0]["rails"], head)
        self.assertAlmostEqual(lo, 1.435, places=6)

    def test_double_track_and_cant(self):
        tracks = R.layout(arc(400, 30), {"tracks": 2, "track_centres": 3.4, "cant": 0.1})
        self.assertEqual([t["offset"] for t in tracks], [-1.7, 1.7])
        d = R.plan_distance(tracks[0]["centre"][20], tracks[1]["centre"])
        self.assertAlmostEqual(d, 3.4, delta=0.005)
        left, right = tracks[0]["rails"]                  # curve turns left: right rail is the outer rail
        self.assertAlmostEqual(right[20][2] - left[20][2], 0.1, places=6)


class Sleepers(unittest.TestCase):
    def test_distance_based(self):
        coarse = [(0, 0, 0), (0, 100, 0)]
        fine = R.resample(coarse, 0.1)
        a = R.sleeper_frames(R.resample(coarse, 1.0), 0.65)
        b = R.sleeper_frames(fine, 0.65)
        self.assertEqual(len(a), len(b))                  # independent of control-point density
        self.assertEqual(len(a), 154)                     # 100 m / 0.65 m
        gaps = [b2[2] - b1[2] for b1, b2 in zip(a, a[1:])]
        self.assertTrue(all(abs(g - 0.65) < 1e-9 for g in gaps))
        curved = R.sleeper_frames(R.resample(arc(300, 20), 1.0), 0.65)
        pos = [f[0] for f in curved]
        gaps = [math.dist(p[:2], q[:2]) for p, q in zip(pos, pos[1:])]
        self.assertTrue(all(abs(g - 0.65) < 0.002 for g in gaps), (min(gaps), max(gaps)))
        yaw0 = curved[0][1]
        self.assertAlmostEqual(yaw0, math.atan2(-1, 0), delta=0.02)    # first sleeper: track heads +X (1 deg chord)


class SweepAndSegments(unittest.TestCase):
    def test_sweep_counts_and_uv_scale(self):
        section = [(-0.075, 0), (0.075, 0), (0.0, 0.172)]
        line = R.resample([(0, 0, 0), (0, 10, 0)], 1.0)
        verts, faces, uvs = R.sweep(line, section, closed=True, uv_repeat=2.0)
        self.assertEqual((len(verts), len(faces)), (11 * 3, 10 * 3))
        self.assertAlmostEqual(uvs[-1][2][1], 5.0)        # 10 m at 2 m per repeat
        top = verts[2]
        self.assertAlmostEqual(top[2], 0.172)
        right = verts[1]
        self.assertGreater(right[0], 0)                   # +X of the section = right of travel

    def test_segments_bounded_and_split_at_chunks(self):
        line = R.insert_grid_points(R.resample([(0, 0, 0), (3, 600, 0)], 7.0), 250.0)
        self.assertTrue(any(abs(p[1] - 250) < 1e-9 for p in line))
        segs = R.segments(line, 100.0, chunk_m=250.0)
        self.assertEqual(segs[0][0], 0)
        self.assertEqual(segs[-1][1], len(line) - 1)
        for a, b in segs:
            self.assertLessEqual(math.dist(line[a][:2], line[b][:2]), 100.0 + 7.0)
            self.assertEqual(math.floor(line[a + 1][1] / 250), math.floor(line[b - 1][1] / 250))
        self.assertTrue(any(abs(line[b][1] - 250) < 1e-9 for a, b in segs))     # cut exactly on the edge


class Validation(unittest.TestCase):
    def test_limits(self):
        good = R.validate(arc(400, 30, step_deg=0.5, grade=0.01))   # dense like an evaluated Blender curve
        self.assertEqual(good["problems"], [])
        self.assertAlmostEqual(good["min_radius_m"], 400, delta=8)
        tight = R.validate(arc(80, 60))
        self.assertTrue(any("radius" in p for p in tight["problems"]))
        steep = R.validate([(0, 0, 0), (0, 100, 5)])
        self.assertTrue(any("gradient" in p for p in steep["problems"]))
        self.assertTrue(R.validate([(0, 0, 0), (0, 100, 0)], {"cant": 0.2})["problems"])


class Turnouts(unittest.TestCase):
    def test_turnout_angle_and_connectors(self):
        t = R.turnout(9.25, 245.0, "left")
        self.assertAlmostEqual(t["angle"], math.atan(1 / 9.25))
        div = t["connectors"]["diverging_heel"]
        f = div["forward"]
        self.assertAlmostEqual(math.atan2(-f[0], f[1]), t["angle"], places=6)   # leaves at the crossing angle
        self.assertLess(div["position"][0], 0)                                   # left hand: towards -X
        right = R.turnout(9.25, 245.0, "right")
        self.assertGreater(right["connectors"]["diverging_heel"]["position"][0], 0)
        # the lead is tangent to the straight at the toe
        p0, p1 = t["diverging"][0], t["diverging"][1]
        self.assertLess(abs(p1[0] - p0[0]) / (p1[1] - p0[1]), 0.01)

    def test_crossover_joins_parallel_tracks(self):
        c = R.crossover(9.25, 245.0, 3.4)
        a, b = c["link"][0], c["link"][-1]
        self.assertAlmostEqual(a[0], 1.7, places=6)
        self.assertAlmostEqual(b[0], -1.7, places=3)
        tail = c["link"][-2:]
        self.assertLess(abs(tail[1][0] - tail[0][0]), 0.01)   # leaves parallel to the left track
        with self.assertRaises(ValueError):
            R.crossover(8, 2000.0, 1.0)

    def test_graph(self):
        t = R.turnout(9.25, 245.0)
        main = [(0, -50, 0), (0, 0, 0)]
        g = R.graph({"main": main, "straight": t["straight"], "diverging": t["diverging"]},
                    [("main", 1, "straight", 0), ("main", 1, "diverging", 0)])
        self.assertEqual(len(g["nodes"]), 4)                    # toe shared by three edges
        toe = next(n for n in g["nodes"] if n["position"] == [0, 0, 0])["id"]
        self.assertEqual(sum(1 for e in g["edges"] if toe in (e["from"], e["to"])), 3)
        with self.assertRaises(ValueError):
            R.graph({"a": [(0, 0, 0), (0, 1, 0)], "b": [(5, 0, 0), (5, 1, 0)]}, [("a", 1, "b", 0)])


if __name__ == "__main__":
    unittest.main()
