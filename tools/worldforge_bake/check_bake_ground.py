"""Fixtures for the WP4 bake driver glue: hydrology on corrected ground, the woodland cluster used
for the Holme Wood check, imagery dates per cell and the date gap. Synthetic inputs only."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bake_ground as bg


class Hydrology(unittest.TestCase):
    def valley(self):
        r, c = np.indices((40, 40))
        z = 150.+.8*np.abs(c-20)+.5*r            # V valley draining north (row 0)
        wbm = np.zeros(z.shape, dtype=np.uint8)
        wbm[18:26, 16:25] = 2                     # a lake in the valley floor
        z[18:26, 16:25] = 120.+np.where((r[18:26, 16:25]+c[18:26, 16:25]) % 2, .4, -.4)  # resampling ripple
        play = np.zeros(z.shape, dtype=bool)
        play[10:30, 10:30] = True
        return z, wbm, play

    def test_lake_level_and_flat_routing(self):
        z, wbm, play = self.valley()
        fields, summary = bg.hydrology(z, wbm, play)
        self.assertAlmostEqual(summary["lake_level_m"], 120., places=9)
        self.assertEqual(summary["lake_cells"], 72)
        lake = fields["pilot_lake"]
        np.testing.assert_array_equal(fields["conditioned_m"][lake] >= 120., True)
        self.assertTrue((fields["strahler"][~lake & play] > 0).any())
        np.testing.assert_array_equal(fields["strahler"][lake], 0)
        np.testing.assert_array_equal(z, self.valley()[0])  # input untouched

    def test_lake_is_a_sink_not_a_flooded_basin(self):
        """A DSM dam downstream (trees, a bridge) must not flood the shore into one routed flat:
        mapped water ends streams."""
        from scipy import ndimage
        z, wbm, play = self.valley()
        lake = wbm == 2
        shore = ndimage.binary_dilation(lake, iterations=2) & ~lake
        z[shore] = 125.                                  # low shore band just above the lake surface
        z[14:16, :] = np.maximum(z[14:16, :], 175.)      # dam across the valley north of the lake
        fields, _ = bg.hydrology(z, wbm, play)
        np.testing.assert_array_equal(fields["fill_depth_m"][shore], 0)
        np.testing.assert_array_equal(fields["flow_d8"][lake], 255)

    def test_no_lake_in_play_refused(self):
        z, wbm, play = self.valley()
        wbm[:] = 0
        with self.assertRaisesRegex(ValueError, "lake"):
            bg.hydrology(z, wbm, play)


class Woodland(unittest.TestCase):
    def test_component_through_seed_only(self):
        tree = np.zeros((20, 20))
        tree[2:8, 2:9] = .9        # the wood
        tree[8, 5] = .6            # still part of it (4-connected)
        tree[12:15, 12:15] = 1.    # another wood
        mask = bg.woodland_component(tree, (4, 4), share=.5)
        self.assertEqual(int(mask.sum()), 6*7+1)
        self.assertFalse(mask[13, 13])
        with self.assertRaisesRegex(ValueError, "not woodland"):
            bg.woodland_component(tree, (10, 10), share=.5)


class ImageryDates(unittest.TestCase):
    def setUp(self):
        self.east, self.north = np.meshgrid(1000.+30*np.arange(6), 5000.-30*np.arange(4))

    def square(self, e0, n0, e1, n1, value):
        ring = [[e0, n0], [e1, n0], [e1, n1], [e0, n1], [e0, n0]]
        return {"type": "Feature", "properties": {"date": value}, "geometry": {"type": "Polygon", "coordinates": [ring]}}

    def test_min_max_and_uncovered(self):
        to_bng = lambda x, y: (np.asarray(x, dtype=float), np.asarray(y, dtype=float))
        feats = [self.square(980, 4990, 1100, 5020, "2018-07-02"),      # cell centres: columns 0-3, row 0
                 self.square(1040, 4900, 1200, 5020, "2016-01-01")]     # columns 2-5, rows 0-3 (overlap: 2-3, row 0)
        lo, hi = bg.imagery_years(feats, to_bng, self.east, self.north, date_key="date")
        self.assertAlmostEqual(lo[0, 0], 2018+182/365, places=6)
        self.assertAlmostEqual(hi[0, 2], 2018+182/365, places=6)
        self.assertAlmostEqual(lo[0, 2], 2016., places=6)
        self.assertTrue(np.isnan(lo[3, 0]) and np.isnan(hi[3, 0]))   # no imagery date: explicit unknown
        self.assertAlmostEqual(lo[3, 5], 2016., places=6)

    def test_multipolygon_with_rings_of_different_lengths(self):
        # The provider's footprints include MultiPolygons whose parts differ in vertex count (031311033).
        to_bng = lambda x, y: (np.asarray(x, dtype=float), np.asarray(y, dtype=float))
        part1 = [[[980, 4990], [1040, 4990], [1040, 5020], [980, 5020], [980, 4990]]]                 # (0,0), (0,1)
        part2 = [[[1100, 4900], [1130, 4900], [1160, 4900], [1160, 4950], [1100, 4950], [1100, 4900]]]  # rows 2-3, cols 4-5
        feat = {"type": "Feature", "properties": {"date": "2017-01-01"},
                "geometry": {"type": "MultiPolygon", "coordinates": [part1, part2]}}
        lo, hi = bg.imagery_years([feat], to_bng, self.east, self.north, date_key="date")
        for rc in ((0, 0), (0, 1), (2, 4), (2, 5), (3, 4), (3, 5)):
            self.assertAlmostEqual(lo[rc], 2017., places=6)
            self.assertAlmostEqual(hi[rc], 2017., places=6)
        self.assertEqual(int(np.isfinite(lo).sum()), 6)

    def test_bad_date_refused(self):
        to_bng = lambda x, y: (np.asarray(x, dtype=float), np.asarray(y, dtype=float))
        with self.assertRaisesRegex(ValueError, "date"):
            bg.imagery_years([self.square(980, 4990, 1100, 5020, "July 2018")], to_bng,
                             self.east, self.north, date_key="date")

    def test_date_gap_against_elevation_epoch(self):
        lo = np.array([2012., 2016., 2009., np.nan])
        hi = np.array([2014., 2021., 2013., np.nan])
        gap = bg.date_gap(lo, hi, epoch=(2011., 2015.), unknown=99.)
        np.testing.assert_allclose(gap, [0., 6., 2., 99.])


class AnalysisWriter(unittest.TestCase):
    def test_extra_nodata_recorded_and_defaults_kept(self):
        import json
        import tempfile
        import analyse_loweswater as al
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)/"analysis"
            fields = {"canopy_height_m": np.full((280, 280), np.nan), "flow_d8": np.zeros((280, 280), np.uint8),
                      "slope_deg": np.zeros((280, 280))}
            al.write_analysis(out, fields, {"purpose": "test"}, nodata={"canopy_height_m": "NaN"})
            doc = json.loads((out/"manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(doc["fields"]["canopy_height_m"]["nodata"], "NaN")
        self.assertEqual(doc["fields"]["flow_d8"]["nodata"], 255)
        self.assertIsNone(doc["fields"]["slope_deg"]["nodata"])


class AlphaMasks(unittest.TestCase):
    def test_woody_and_open_ground(self):
        tree = np.array([.9, .9, .9, .0, .0, .0, .6])
        built = np.array([0., .3, 0., 0., 0., .1, 0.])
        water = np.array([0., 0., 0., 0., 0., 0., .6])
        chm = np.array([15., 15., np.nan, .4, 6., .2, 12.])
        valid = np.array([1., 1., .2, 1., 1., 1., 1.])
        woody, open_ = bg.alpha_masks(tree, built, water, chm, valid)
        np.testing.assert_array_equal(woody, [True, False, False, False, False, False, False])
        np.testing.assert_array_equal(open_, [False, False, False, True, False, False, False])


class Spawn(unittest.TestCase):
    def test_flat_open_ground_beside_the_wood(self):
        r, c = np.indices((20, 20))
        slope = np.full((20, 20), 12.)
        slope[10:16, 2:18] = 2.                          # a gentle shelf south of the wood
        slope[12, 9] = .5                                # flattest cell, but too far from the wood
        slope[11, 6] = 1.                                # flat, 2 cells from the wood
        wood = (r >= 5) & (r < 9) & (c >= 4) & (c < 10)
        lake = (r < 3)
        eligible = ~wood & ~lake
        east, north = 1000.+30*c, 5000.-30*r
        picks = bg.spawn_candidates(slope, eligible, wood, east, north, near_cells=(1, 3), limit=3)
        self.assertEqual((picks[0]["row"], picks[0]["col"]), (11, 6))
        self.assertEqual((picks[0]["bng_e"], picks[0]["bng_n"]), (1180., 4670.))
        self.assertTrue(all(1 <= p["cells_from_wood"] <= 3 for p in picks))
        self.assertEqual(picks, bg.spawn_candidates(slope, eligible, wood, east, north, near_cells=(1, 3), limit=3))


class Command(unittest.TestCase):
    def test_cli_starts_in_isolated_mode(self):
        import subprocess
        script = Path(__file__).resolve().parent/"bake_ground.py"
        run = subprocess.run([sys.executable, "-I", "-B", str(script), "--help"], capture_output=True, text=True,
                             timeout=120)
        self.assertEqual(run.returncode, 0, run.stderr[-400:])
        self.assertIn("--out", run.stdout)
        self.assertIn("--south", run.stdout)


class Notices(unittest.TestCase):
    def test_attribution_text_is_not_double_encoded(self):
        for notice in (bg.COVER_NOTICE, bg.CANOPY_NOTICE):
            self.assertIn("©", notice)
            self.assertNotIn("Â", notice)


class MaskConvention(unittest.TestCase):
    """The dataset-specific quality-mask reading: only for listed tiles whose files match the validated
    hashes, and only with the values the recorded verdict names."""
    def setUp(self):
        import json
        import tempfile
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)/"canopy_mask.json"
        self.digests = {"4/a.tif": "11", "4/a.tif.msk": "22", "4/b.tif": "33", "4/b.tif.msk": "44"}
        self.doc = {"format": "worldforge-canopy-mask-convention", "version": 1, "dataset": "test",
                    "valid_values": [0],
                    "tiles": {"4/a.tif": {"mask": "4/a.tif.msk", "raster_sha256": "11", "mask_sha256": "22",
                                          "verdict": "zero_valid", "check_sha256": "ff"}}}
        self.write = lambda: self.path.write_text(json.dumps(self.doc), encoding="utf-8")
        self.write()

    def test_listed_tile_gives_the_configured_values(self):
        values, digest = bg.mask_convention(self.path, self.digests, [("4/a.tif", "4/a.tif.msk")])
        self.assertEqual(values, (0,))
        import hashlib
        self.assertEqual(digest, hashlib.sha256(self.path.read_bytes()).hexdigest())

    def test_tile_not_validated_refused(self):
        with self.assertRaisesRegex(ValueError, "not validated for 4/b.tif"):
            bg.mask_convention(self.path, self.digests, [("4/a.tif", "4/a.tif.msk"), ("4/b.tif", "4/b.tif.msk")])

    def test_changed_files_refused(self):
        for key in ("4/a.tif", "4/a.tif.msk"):
            digests = dict(self.digests, **{key: "99"})
            with self.assertRaisesRegex(ValueError, "differs from the validated"):
                bg.mask_convention(self.path, digests, [("4/a.tif", "4/a.tif.msk")])

    def test_verdict_must_name_the_configured_values(self):
        for verdict in ("gdal_255_valid", "inconclusive"):
            self.doc["tiles"]["4/a.tif"]["verdict"] = verdict
            self.write()
            with self.assertRaisesRegex(ValueError, "verdict"):
                bg.mask_convention(self.path, self.digests, [("4/a.tif", "4/a.tif.msk")])

    def test_malformed_values_refused(self):
        for values in ([], [0, 0], [256], [True], "0"):
            self.doc["valid_values"] = values
            self.write()
            with self.assertRaisesRegex(ValueError, "valid_values"):
                bg.mask_convention(self.path, self.digests, [("4/a.tif", "4/a.tif.msk")])

    def test_repository_configuration_covers_the_northern_tile(self):
        digests = {bg.CHM_KEY: "259a39da37ef656d54bb9ef0d649658d250e50b8eeb5d8b67822915785ecddf8",
                   bg.MASK_KEY: "43a8cc9c09f3da9a4066bddfe03496812ef8127d4853a1835dd5febfb7406f57"}
        values, _ = bg.mask_convention(bg.MASK_CONFIG, digests, [(bg.CHM_KEY, bg.MASK_KEY)])
        self.assertEqual(values, (0,))


class CanopySamples(unittest.TestCase):
    """A 1 m EPSG:3857 canopy raster with nodata, plus a same-grid quality mask."""
    def setUp(self):
        import tempfile
        import pyproj
        import rasterio
        from rasterio.transform import from_origin
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.lonlat = pyproj.Transformer.from_crs(3857, 4326, always_xy=True)
        x0, y0 = 1000000., 7000000.
        self.x0, self.y0 = x0, y0
        width = height = 200
        chm = np.tile(np.arange(width, dtype=np.float32)/10., (height, 1))   # height grows east, 0.1 m per pixel
        chm[:, 100:110] = -1                                                    # nodata strip
        msk = np.full((height, width), 255, dtype=np.uint8)
        msk[:, 160:] = 0                                                        # masked out east of x0+160
        kw = dict(driver="GTiff", width=width, height=height, count=1, crs=3857,
                  transform=from_origin(x0, y0, 1., 1.))
        self.chm, self.msk = root/"chm.tif", root/"chm.tif.msk"
        with rasterio.open(self.chm, "w", dtype="float32", nodata=-1, **kw) as f:
            f.write(chm, 1)
        with rasterio.open(self.msk, "w", dtype="uint8", **kw) as f:
            f.write(msk, 1)

    def cells(self, xs):
        """Cell 'centres' given directly in 3857 metres (identity BNG for the fixture), one row."""
        east = np.array([xs], dtype=float)
        north = np.full(east.shape, self.y0-100.)
        to_lonlat = lambda e, n: self.lonlat.transform(e, n)
        return east, north, to_lonlat

    def test_mean_and_valid_share(self):
        east, north, to_lonlat = self.cells([self.x0+20., self.x0+105., self.x0+160.])
        h, share = bg.canopy_samples(self.chm, self.msk, to_lonlat, east, north, step=10., sub=10,
                                     mask_valid=(255,))
        # Cell 0 samples x0+15.5..x0+24.5 -> pixel columns 15..24, values c/10, mean 1.95.
        self.assertAlmostEqual(h[0, 0], np.arange(15, 25).mean()/10, places=4)
        self.assertEqual(share[0, 0], 1.)
        # Cell 1 covers columns 100..109, all nodata: no valid canopy, explicit NaN.
        self.assertTrue(np.isnan(h[0, 1]))
        self.assertEqual(share[0, 1], 0.)
        # Cell 2 covers columns 155..164: 160..164 masked by the quality mask.
        self.assertAlmostEqual(share[0, 2], .5)
        self.assertAlmostEqual(h[0, 2], np.arange(155, 160).mean()/10, places=4)

    def test_points_outside_the_tile_are_invalid(self):
        # Cell 0 lies west of the tile; cell 1 straddles its west edge (5 of 10 sample columns inside).
        east, north, to_lonlat = self.cells([self.x0-20., self.x0])
        h, share = bg.canopy_samples(self.chm, self.msk, to_lonlat, east, north, step=10., sub=10,
                                     mask_valid=(255,))
        self.assertTrue(np.isnan(h[0, 0]))
        self.assertEqual(share[0, 0], 0.)
        self.assertAlmostEqual(share[0, 1], .5)
        self.assertAlmostEqual(h[0, 1], np.arange(0, 5).mean()/10, places=4)

    def south_tile(self, top, value=7.):
        """A second tile of constant canopy, all valid, whose top edge is at y = top."""
        import rasterio
        from rasterio.transform import from_origin
        kw = dict(driver="GTiff", width=200, height=200, count=1, crs=3857, transform=from_origin(self.x0, top, 1., 1.))
        chm, msk = self.chm.with_name("south.tif"), self.chm.with_name("south.tif.msk")
        with rasterio.open(chm, "w", dtype="float32", nodata=-1, **kw) as f:
            f.write(np.full((200, 200), value, dtype=np.float32), 1)
        with rasterio.open(msk, "w", dtype="uint8", **kw) as f:
            f.write(np.full((200, 200), 255, dtype=np.uint8), 1)
        return chm, msk

    def test_second_tile_serves_points_outside_the_first(self):
        extra = [self.south_tile(self.y0-200.)]
        to_lonlat = lambda e, n: self.lonlat.transform(e, n)
        # Cell 0 straddles the shared edge (5 sample rows in each tile); cell 1 lies in the south tile;
        # cell 2 lies below both tiles.
        east = np.full((3, 1), self.x0+20.)
        north = np.array([[self.y0-200.], [self.y0-300.], [self.y0-420.]])
        h, share = bg.canopy_samples(self.chm, self.msk, to_lonlat, east, north, step=10., sub=10,
                                     mask_valid=(255,), extra=extra)
        self.assertEqual(share[0, 0], 1.)
        self.assertAlmostEqual(h[0, 0], (np.arange(15, 25).mean()/10+7.)/2, places=4)
        self.assertEqual(share[1, 0], 1.)
        self.assertAlmostEqual(h[1, 0], 7., places=4)
        self.assertEqual(share[2, 0], 0.)
        self.assertTrue(np.isnan(h[2, 0]))

    def test_without_extra_tiles_the_south_stays_invalid(self):
        self.south_tile(self.y0-200.)
        to_lonlat = lambda e, n: self.lonlat.transform(e, n)
        h, share = bg.canopy_samples(self.chm, self.msk, to_lonlat, np.array([[self.x0+20.]]),
                                     np.array([[self.y0-300.]]), step=10., sub=10, mask_valid=(255,))
        self.assertEqual(share[0, 0], 0.)

    def test_overlapping_tiles_refused(self):
        extra = [self.south_tile(self.y0-150.)]  # rows y0-150..y0-200 lie in both tiles
        to_lonlat = lambda e, n: self.lonlat.transform(e, n)
        east, north = np.array([[self.x0+20.]]), np.array([[self.y0-175.]])
        with self.assertRaisesRegex(ValueError, "overlap"):
            bg.canopy_samples(self.chm, self.msk, to_lonlat, east, north, step=10., sub=10, mask_valid=(255,),
                              extra=extra)

    def write_sidecar(self, width):
        """The real Meta/WRI .tif.msk: a GDAL mask sidecar with no CRS and no geotransform."""
        import warnings
        import rasterio
        msk = np.full((200, width), 255, dtype=np.uint8)
        msk[:, 160:] = 0
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with rasterio.open(self.msk, "w", driver="GTiff", width=width, height=200, count=1, dtype="uint8") as f:
                f.write(msk, 1)

    def test_ungeoreferenced_sidecar_mask_is_pixel_aligned(self):
        self.write_sidecar(200)
        east, north, to_lonlat = self.cells([self.x0+20., self.x0+160.])
        h, share = bg.canopy_samples(self.chm, self.msk, to_lonlat, east, north, step=10., sub=10,
                                     mask_valid=(255,))
        self.assertEqual(share[0, 0], 1.)
        self.assertAlmostEqual(share[0, 1], .5)
        self.assertAlmostEqual(h[0, 1], np.arange(155, 160).mean()/10, places=4)

    def test_ungeoreferenced_sidecar_of_other_size_refused(self):
        self.write_sidecar(199)
        east, north, to_lonlat = self.cells([self.x0+20.])
        with self.assertRaisesRegex(ValueError, "mask"):
            bg.canopy_samples(self.chm, self.msk, to_lonlat, east, north, step=10., sub=10, mask_valid=(255,))

    def test_mask_grid_must_match(self):
        import rasterio
        from rasterio.transform import from_origin
        with rasterio.open(self.msk, "w", driver="GTiff", width=199, height=200, count=1, dtype="uint8",
                           crs=3857, transform=from_origin(self.x0, self.y0, 1., 1.)) as f:
            f.write(np.zeros((200, 199), dtype=np.uint8), 1)
        east, north, to_lonlat = self.cells([self.x0+20.])
        with self.assertRaisesRegex(ValueError, "mask"):
            bg.canopy_samples(self.chm, self.msk, to_lonlat, east, north, step=10., sub=10, mask_valid=(255,))


if __name__ == "__main__":
    unittest.main(verbosity=2)
