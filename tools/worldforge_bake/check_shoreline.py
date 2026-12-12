"""Synthetic fixtures for the read-only shoreline diagnostic (validation only; never a bake input)."""
import ast
import hashlib
import json
import math
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from scipy import ndimage

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import shoreline as sl

STEP = 30.
WEST, NORTH = 1000., 3000.          # outer grid edges; the NW cell centre is (1015, 2985)
SHAPE = (40, 40)                    # east edge 2200, south edge 1800


def make(lake=None, ground=None, slope=None, wet=None, share=None, other=None, play=None, level=120.5):
    lake = np.zeros(SHAPE, bool) if lake is None else lake
    full = lambda a, v: np.full(SHAPE, v, float) if a is None else np.asarray(a, float)
    return sl.Grid(lake=lake, ground=full(ground, 121.), slope=full(slope, 5.), wetness=full(wet, 8.),
                   water_share=np.where(lake, 1., 0.) if share is None else share,
                   other_water=np.zeros(SHAPE, bool) if other is None else other,
                   play=np.ones(SHAPE, bool) if play is None else play,
                   origin=(WEST+STEP/2, NORTH-STEP/2), step=STEP, lake_level_m=level)


def ident(e, n):
    """Local x east, z south, metres, unit scale (the engine convention without the ellipsoid)."""
    return np.asarray(e, float)-WEST, NORTH-np.asarray(n, float)


def half_plane():
    lake = np.zeros(SHAPE, bool)
    lake[:, 20:] = True              # mapped edge at e = 1600, lake to the east
    return lake


def oracle(lake, e, n):
    """Independent exact signed distance: nearest unit edge between a lake cell and a land cell."""
    segs = []
    rows, cols = lake.shape
    for r in range(rows):
        for c in range(cols):
            x0, y1 = WEST+c*STEP, NORTH-r*STEP
            if c+1 < cols and lake[r, c] != lake[r, c+1]:
                segs.append(((x0+STEP, y1-STEP), (x0+STEP, y1)))
            if r+1 < rows and lake[r, c] != lake[r+1, c]:
                segs.append(((x0, y1-STEP), (x0+STEP, y1-STEP)))
    a = np.array([s[0] for s in segs])
    b = np.array([s[1] for s in segs])
    p = np.array([e, n], float)
    d = b-a
    t = np.clip(((p-a)*d).sum(1)/(d*d).sum(1), 0, 1)
    dist = np.hypot(*(a+t[:, None]*d-p).T).min()
    r, c = int((NORTH-n)//STEP), int((e-WEST)//STEP)
    return -dist if lake[r, c] else dist


class Sign(unittest.TestCase):
    def test_positive_on_land_negative_in_lake_and_exact(self):
        g = make(lake=half_plane())
        rows = sl.sample(g, [1500., 1599., 1600., 1601., 1700.], [2400.]*5, ident)
        self.assertEqual([r["mask"] for r in rows], ["land", "land", "lake", "lake", "lake"])
        for row, want in zip(rows, (100., 1., 0., -1., -100.)):
            self.assertAlmostEqual(row["shore_distance_m"], want, places=9)
            self.assertEqual(row["missing"], [])

    def test_transect_crosses_once_at_the_mapped_edge(self):
        g = make(lake=half_plane())
        rows = sl.transect(g, (1700., 2400.), (-1., 0.), 0., 200., 4., ident)
        s = sl.summarise(rows)
        self.assertEqual(len(rows), 51)
        self.assertEqual(len(s["shore_crossings"]), 1)
        self.assertAlmostEqual(s["shore_crossings"][0]["s_m"], 100., places=9)
        self.assertEqual(s["shore_crossings"][0]["to"], "land")
        self.assertLess(rows[0]["shore_distance_m"], 0)
        self.assertGreater(rows[-1]["shore_distance_m"], 0)

    def test_matches_an_independent_edge_oracle_on_an_irregular_lake(self):
        rng = np.random.default_rng(7)
        lake = ndimage.gaussian_filter(rng.standard_normal(SHAPE), 3) > .05
        self.assertTrue(lake.any() and (~lake).any())
        g = make(lake=lake)
        e = rng.uniform(WEST+200, WEST+1000, 300)
        n = rng.uniform(NORTH-1000, NORTH-200, 300)
        rows = sl.sample(g, e, n, ident)
        known = 0
        for row, x, y in zip(rows, e, n):
            want = oracle(lake, x, y)
            if row["shore_distance_m"] is None:        # only when a nearer shore could lie off the grid
                self.assertGreater(abs(want), min(x-WEST, WEST+1200-x, NORTH-y, y-(NORTH-1200)))
            else:
                known += 1
                self.assertAlmostEqual(row["shore_distance_m"], want, places=9)
        self.assertGreater(known, 250)


class Continuity(unittest.TestCase):
    def test_distance_never_changes_faster_than_the_sample_spacing(self):
        rng = np.random.default_rng(11)
        lake = ndimage.gaussian_filter(rng.standard_normal(SHAPE), 3) > 0.
        g = make(lake=lake)
        for _ in range(25):
            o = rng.uniform(WEST+300, WEST+900, 2)
            o[1] = NORTH-(o[1]-WEST)
            a = rng.uniform(0, 2*math.pi)
            rows = sl.transect(g, tuple(o), (math.cos(a), math.sin(a)), -120., 120., 4., ident)
            self.assertLessEqual(sl.summarise(rows)["lipschitz_max"], 1.+1e-9)

    def test_tile_boundaries_change_only_the_tile_column(self):
        g = make(lake=half_plane(), ground=np.add.outer(np.arange(40.), np.arange(40.))+100.)
        tiled = sl.transect(g, (1700., 2400.), (-1., 0.), 0., 200., 4., ident, lambda e, n: int((e-2.)//100.))
        flat = sl.transect(g, (1700., 2400.), (-1., 0.), 0., 200., 4., ident, lambda e, n: 0)
        self.assertEqual(len(tiled), len(flat))
        for a, b in zip(tiled, flat):
            self.assertEqual({k: v for k, v in a.items() if k != "tile"}, {k: v for k, v in b.items() if k != "tile"})
        # Tile edges at e = 1602 (between s = 96 and 100) and e = 1502 (between s = 196 and 200).
        self.assertEqual(sl.summarise(tiled)["tile_crossings"],
                         [{"s_m": 98., "from": 16, "to": 15}, {"s_m": 198., "from": 15, "to": 14}])
        self.assertEqual(sl.summarise(flat)["tile_crossings"], [])


class Missing(unittest.TestCase):
    def test_nodata_in_the_support_is_reported_not_filled(self):
        wet = np.full(SHAPE, 8.)
        wet[10, 10] = np.nan
        g = make(lake=half_plane(), wet=wet)
        centre = (WEST+10.5*STEP, NORTH-10.5*STEP)
        far = (WEST+25.5*STEP, NORTH-25.5*STEP)
        a, b = sl.sample(g, [centre[0], far[0]], [centre[1], far[1]], ident)
        self.assertIsNone(a["wetness_index"])
        self.assertIn("wetness_index:nodata", a["missing"])
        self.assertIsNotNone(a["height_above_lake_m"])
        self.assertIsNotNone(a["shore_distance_m"])
        self.assertEqual(b["wetness_index"], 8.)
        self.assertEqual(b["missing"], [])

    def test_outside_the_grid_and_incomplete_support(self):
        g = make(lake=half_plane())
        out, edge = sl.sample(g, [900., 1590.], [2400., 2990.], ident)
        self.assertEqual(out["missing"], ["outside_grid"])
        for k in ("shore_distance_m", "height_above_lake_m", "slope_deg", "wetness_index", "confidence", "mask"):
            self.assertIsNone(out[k])
        self.assertIsNone(edge["height_above_lake_m"])
        self.assertIn("ground_orthometric_m:incomplete_support", edge["missing"])
        self.assertAlmostEqual(edge["shore_distance_m"], 10., places=9)   # no farther than the grid edge

    def test_a_shore_that_may_lie_beyond_the_grid_is_unknown(self):
        lake = np.zeros(SHAPE, bool)
        lake[18:22, 35:39] = True
        g = make(lake=lake)
        (row,) = sl.sample(g, [WEST+45.], [2400.], ident)
        self.assertIsNone(row["shore_distance_m"])
        self.assertIsNone(row["confidence"])
        self.assertIn("shore_beyond_grid", row["missing"])

    def test_a_grid_without_lake_or_without_land_is_refused(self):
        with self.assertRaises(ValueError):
            make(lake=np.zeros(SHAPE, bool))
        with self.assertRaises(ValueError):
            make(lake=np.ones(SHAPE, bool))


class Spacing(unittest.TestCase):
    def test_the_4_m_resampling_limit(self):
        g = make(lake=half_plane())
        for bad in (3.99, 0., -4., float("nan"), float("inf")):
            with self.assertRaises(ValueError) as caught:
                sl.transect(g, (1700., 2400.), (-1., 0.), 0., 200., bad, ident)
            self.assertIn("4 m", str(caught.exception))
        rows = sl.transect(g, (1700., 2400.), (-1., 0.), 0., 200., 4., ident)
        self.assertIsNone(rows[0]["spacing_m"])
        self.assertTrue(all(r["spacing_m"] >= 4. for r in rows[1:]))
        coarse = sl.transect(g, (1700., 2400.), (-1., 0.), 0., 200., 10., ident)
        self.assertEqual(len(coarse), 21)
        self.assertEqual(sl.summarise(coarse)["spacing_m"], 10.)


class Values(unittest.TestCase):
    def test_height_above_lake_uses_the_same_vertical_datum(self):
        centres = WEST+STEP/2+STEP*np.arange(40.)
        ground = np.tile(120.+.1*(centres-WEST), (40, 1))      # a plane: the cubic is exact
        g = make(lake=half_plane(), ground=ground, level=120.5)
        (row,) = sl.sample(g, [1500.], [2400.], ident)
        self.assertAlmostEqual(row["height_above_lake_m"], 120.+50.-120.5, places=9)

    def test_slope_and_wetness_come_from_the_fields(self):
        g = make(lake=half_plane(), slope=np.full(SHAPE, 17.), wet=np.full(SHAPE, 11.))
        (row,) = sl.sample(g, [1500.], [2400.], ident)
        self.assertEqual((row["slope_deg"], row["wetness_index"]), (17., 11.))

    def test_confidence_is_the_weaker_of_position_and_cover_agreement(self):
        lake = half_plane()
        share = np.where(lake, 1., 0.)
        share[20, 15] = .25                                   # land cell 135 m from the shore
        share[20, 25] = .9                                    # lake cell 165 m from the shore
        g = make(lake=lake, share=share)
        rows = sl.sample(g, [WEST+15.5*STEP, 1595., 1700., WEST+25.5*STEP], [NORTH-20.5*STEP, 2400., 2400., NORTH-20.5*STEP], ident)
        self.assertAlmostEqual(rows[0]["confidence"], .75)
        self.assertAlmostEqual(rows[0]["confidence_agreement"], .75)
        self.assertAlmostEqual(rows[1]["confidence"], 5./15.)
        self.assertAlmostEqual(rows[1]["confidence_position"], 5./15.)
        self.assertAlmostEqual(rows[2]["confidence"], 1.)
        self.assertAlmostEqual(rows[3]["confidence"], .9)


class Selection(unittest.TestCase):
    def scene(self):
        """Shore at e = 1600 on every row, slope 40 - row degrees. Rows 8 and 9 would be steepest but
        row 8 crosses a stream cell and row 9 re-enters a pond, so the steep bank is row 10. Rows outside
        the play square (< 8, >= 34) never qualify, so the gentle bank is row 33."""
        lake = half_plane()
        lake[9, 16] = True
        other = np.zeros(SHAPE, bool)
        other[8, 17] = True
        play = np.ones(SHAPE, bool)
        play[:8, :] = False
        play[34:, :] = False
        slope = np.tile((40.-np.arange(40.))[:, None], (1, 40))
        return make(lake=lake, slope=slope, other=other, play=play)

    def test_steep_gentle_and_tile_transects(self):
        g = self.scene()
        locate = lambda e, n: int((e-1605.)//1000.)          # one tile edge 5 m inland of the shore
        chosen = sl.choose(g, ident, locate, (1585., 2390.), s_from=-84., s_to=120., spacing=4.)
        self.assertEqual(list(chosen), ["steep", "gentle", "tile"])
        self.assertEqual(chosen["steep"]["cell"], [10, 19])
        self.assertEqual(chosen["gentle"]["cell"], [33, 19])
        self.assertEqual(chosen["tile"]["cell"], [20, 19])
        self.assertGreater(chosen["steep"]["summary"]["bank_mean_slope_deg"], 29.)
        self.assertAlmostEqual(chosen["gentle"]["summary"]["bank_mean_slope_deg"], 7.)
        for t in chosen.values():
            s = t["summary"]
            self.assertEqual([c["to"] for c in s["shore_crossings"]], ["land"])
            self.assertEqual(s["missing_samples"], 0)
            self.assertLess(t["direction"][0], -.99)         # lake to land, here westward
        tile = chosen["tile"]["summary"]
        shore = tile["shore_crossings"][0]["s_m"]
        self.assertTrue(any(abs(c["s_m"]-shore) <= 8. for c in tile["tile_crossings"]))

    def test_no_tile_crossing_at_any_shore_is_refused(self):
        with self.assertRaises(ValueError):
            sl.choose(self.scene(), ident, lambda e, n: 0, (1585., 2390.), s_from=-84., s_to=120., spacing=4.)


class Outputs(unittest.TestCase):
    def test_fresh_folder_json_and_csv(self):
        g = make(lake=half_plane())
        rows = sl.transect(g, (1700., 2400.), (-1., 0.), 0., 40., 4., ident, lambda e, n: 7)
        transects = {"t": {"cell": [20, 23], "samples": rows, "summary": sl.summarise(rows)}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out = root/"shore"
            digests = sl.write_outputs(out, {"format": "test"}, transects)
            doc = json.loads((out/"shoreline.json").read_text(encoding="utf-8"))
            self.assertEqual(doc["transects"]["t"]["cell"], [20, 23])
            self.assertIsNone(doc["transects"]["t"]["samples"][0]["spacing_m"])
            lines = (out/"shoreline.csv").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1+len(rows))
            self.assertTrue(lines[0].startswith("transect,index,s_m,"))
            self.assertEqual(digests["shoreline.csv"], hashlib.sha256((out/"shoreline.csv").read_bytes()).hexdigest())
            with self.assertRaises(FileExistsError):
                sl.write_outputs(out, {"format": "test"}, transects)

    def test_output_must_be_new_and_under_the_tests_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(sl.fresh_output(root/"new", root), (root/"new").resolve())
            (root/"used").mkdir()
            for bad in (root/"used", root.parent/"elsewhere"):
                with self.assertRaises(ValueError):
                    sl.fresh_output(bad, root)


class Inputs(unittest.TestCase):
    def analysis(self, root):
        fields = {"pilot_lake": half_plane(), "ground_orthometric_m": np.full(SHAPE, 121.),
                  "slope_deg": np.full(SHAPE, 5.), "wetness_index": np.full(SHAPE, 8.),
                  "water_share": np.where(half_plane(), 1., 0.), "water_body_mask": np.where(half_plane(), 2, 0).astype("u1"),
                  "play": np.ones(SHAPE, bool)}
        desc = {}
        for name, a in fields.items():
            data = np.ascontiguousarray(a).tobytes()
            (root/(name+".bin")).write_bytes(data)
            desc[name] = {"dtype": a.dtype.str, "shape": list(a.shape), "sha256": hashlib.sha256(data).hexdigest()}
        manifest = {"extent": [WEST, NORTH-1200, WEST+1200, NORTH], "spacing_m": STEP, "fields": desc,
                    "crs": "EPSG:27700", "hydrology": {"lake_level_m": 120.5}}
        data = json.dumps(manifest).encode()
        (root/"manifest.json").write_bytes(data)
        return hashlib.sha256(data).hexdigest()

    def test_pinned_analysis_loads_and_tampering_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sha = self.analysis(root)
            g, hashes = sl.load_analysis(root, sha)
            self.assertEqual(g.origin, (WEST+15., NORTH-15.))
            self.assertEqual(g.lake_level_m, 120.5)
            self.assertTrue(g.other_water.sum() == 0 and g.lake.sum() == 800)
            self.assertEqual(sorted(hashes), sorted(sl.FIELDS))
            with self.assertRaises(ValueError):
                sl.load_analysis(root, "0"*64)
            raw = bytearray((root/"slope_deg.bin").read_bytes())
            raw[0] ^= 1
            (root/"slope_deg.bin").write_bytes(bytes(raw))
            with self.assertRaises(ValueError):
                sl.load_analysis(root, sha)

    def test_anchor_and_analysis_pins_match_the_nature_pilot(self):
        tree = ast.parse((HERE.parents[1]/"scripts"/"worldforge"/"prepare_nature.py").read_text(encoding="utf-8"))
        pins = {t.id: ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
                for t in node.targets if isinstance(t, ast.Name) and t.id in ("ANCHOR", "ANALYSIS")}
        self.assertEqual(pins, {"ANCHOR": sl.ANCHOR, "ANALYSIS": sl.ANALYSIS})


if __name__ == "__main__":
    unittest.main(verbosity=2)
