"""Guarded integration checks using small synthetic rasters and the real C++ lattice."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import rasterio
from rasterio.transform import from_origin

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ground
import loweswater as lw
import pack


class Region(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def raster(self, name, height, datum, delta=.002, crs=4326, tags=None):
        n = round(.32/delta)
        path = self.root/name
        with rasterio.open(path, "w", driver="GTiff", width=n, height=n, count=1, dtype="float32",
                           crs=crs, nodata=-9999., transform=from_origin(-3.52, 54.72, delta, delta)) as f:
            f.write(np.full((n, n), height, dtype="float32"), 1)
            if tags:
                f.update_tags(**tags)
        return lw.geographic_window(path, (-3.43, 54.53, -3.29, 54.62), datum)

    def test_corners_blend_and_addressing(self):
        tr = lw.projection()
        lon, lat = tr.transform(*lw.ANALYSIS_CENTRE)
        self.assertAlmostEqual(lon, -3.35985858, places=6)
        self.assertAlmostEqual(lat, 54.57835509, places=6)
        self.assertLessEqual(np.linalg.norm(np.subtract(lw.CENTRE, lw.ANALYSIS_CENTRE)), 500)
        keys = lw.keys_for(args.exe, tr)
        self.assertTrue(500 < len(keys) <= 1024)
        for x, y in lw.corners(tr, lw.PLAY+lw.BAND):
            self.assertIn(pack.locate(args.exe, y, x), keys)
        e, n = lw.CENTRE
        dx = np.array([-1501, -1500, -1250, -1000, 0, 1000, 1250, 1500, 1501])
        expected = [0, 0, 32768, 65535, 65535, 65535, 32768, 0, 0]
        np.testing.assert_array_equal(lw.blend_u16(e+dx, n), expected)
        np.testing.assert_array_equal(lw.blend_u16(e, n+dx), expected)
        self.assertEqual(lw.blend_u16(e+1250, n-1250), 16384)

    def test_reject_wrong_datum_or_support(self):
        for xml in [b"<x>EGM96</x>", b"<x/>", b"<x><h>EGM2008</h><h>EGM96</h></x>",
                    b"<!DOCTYPE root><root>EGM2008</root>"]:
            with self.assertRaises(ValueError):
                lw.check_vertical(xml)
        xml = (b'<r xmlns:g="http://www.opengis.net/gml"><ref>vertical: "WGS 84 Geoid EGM08"</ref>'
               b'<g:VerticalCRS g:id="ogp-crs-3855"><g:VerticalDatum><g:name>EGM2008 geoid</g:name>'
               b'</g:VerticalDatum></g:VerticalCRS></r>')
        self.assertEqual(lw.check_vertical(xml)["vertical_crs"], 3855)
        for invalid in (xml.replace(b"3855", b"5773"), xml.replace(b"EGM08", b"EGM96")):
            with self.assertRaisesRegex(ValueError, "vertical"):
                lw.check_vertical(invalid)
        with self.assertRaisesRegex(ValueError, "CRS"):
            self.raster("wrong.tif", 10, lw.H, crs=3857)
        with self.assertRaisesRegex(ValueError, "geoid metadata"):
            self.raster("wrong-geoid.tif", 10, lw.N)
        window = self.raster("empty.tif", -9999., lw.H)
        with self.assertRaisesRegex(ValueError, "nodata"):
            window.sample(-3.36, 54.58)

    def test_southern_approval_depends_on_verified_footprint(self):
        src = self.root/"4"/"031311031.tif"
        src.parent.mkdir()
        self.assertEqual(sum(s.size for s in lw.acquisition.southern_sources()), 257776506)
        self.assertFalse(any("031311033" in s.url for s in lw.acquisition.sources()))
        with self.assertRaises(FileNotFoundError):
            lw.canopy_footprint(self.root)
        with patch.object(lw, "verified_inputs", return_value={"4/031311031.tif": "test"}):
            for rows, expected in [(200, False), (75, True)]:
                with rasterio.open(src, "w", driver="GTiff", width=300, height=rows,
                                   crs=4326, transform=from_origin(-3.5, 54.65, .001, .001),
                                   count=1, dtype="uint8", nodata=0) as f:
                    f.write(np.zeros((rows, 300), dtype="uint8"), 1)
                report = lw.canopy_footprint(self.root)
                self.assertEqual(report["analysis_south"] > 0, expected)
                self.assertEqual(report["play_south"] > 0, expected)
                self.assertEqual(report["play_total"], 10000)
                self.assertEqual(report["analysis_total"], 176400)

    def test_identity_role_and_digest_before_use(self):
        with self.assertRaisesRegex(ValueError, "validation"):
            lw.verified_inputs(self.root, {"5"})
        raw = b"II*\0example"
        src = lw.acquisition.Source("1", "https://example.invalid/test.tif", len(raw), "tiff")
        path = self.root/src.key
        path.parent.mkdir()
        path.write_bytes(raw)
        meta = dict(role="production", url=src.url, bytes=len(raw), dataset="1", sha256=pack.digest(raw))
        def save():
            (self.root/"manifest.json").write_bytes(pack.encode({"version": 1, "files": {src.key: meta}}))
        with patch.object(lw.acquisition, "sources", return_value=[src]):
            save()
            self.assertEqual(lw.verified_inputs(self.root, {"1"}), {src.key: meta["sha256"]})
            meta["role"] = "validation"
            save()
            with self.assertRaisesRegex(ValueError, "identity"):
                lw.verified_inputs(self.root, {"1"})
            meta["role"] = "production"
            save()
            path.write_bytes(raw[:-1]+b"X")
            with self.assertRaisesRegex(ValueError, "digest"):
                lw.verified_inputs(self.root, {"1"})

    def test_southern_objects_verified_only_on_request(self):
        raw = b"II*\0canopy"
        north = lw.acquisition.Source("4", "https://example.invalid/031311031.tif", len(raw), "tiff")
        south = lw.acquisition.Source("4", "https://example.invalid/031311033.tif", len(raw), "tiff")
        files = {}
        for src in (north, south):
            path = self.root/src.key
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(raw)
            files[src.key] = dict(role="production", url=src.url, bytes=len(raw), dataset="4",
                                  sha256=pack.digest(raw))
        def save():
            (self.root/"manifest.json").write_bytes(pack.encode({"version": 1, "files": files}))
        save()
        with patch.object(lw.acquisition, "sources", return_value=[north]), \
                patch.object(lw.acquisition, "southern_sources", return_value=[south]):
            self.assertEqual(set(lw.verified_inputs(self.root, {"4"})), {north.key})
            self.assertEqual(set(lw.verified_inputs(self.root, {"4"}, south=True)), {north.key, south.key})
            with self.assertRaisesRegex(ValueError, "south"):
                lw.verified_inputs(self.root, {"1"}, south=True)
            del files[south.key]
            save()
            with self.assertRaisesRegex(ValueError, "identity"):
                lw.verified_inputs(self.root, {"4"}, south=True)

    def test_preview_repeat_and_seams(self):
        tr = lw.projection()
        h = self.raster("dem.tif", 101.125, lw.H)
        tags = {"TYPE": "VERTICAL_OFFSET_GEOGRAPHIC_TO_VERTICAL",
                "TIFFTAG_IMAGEDESCRIPTION": "WGS 84 to EGM2008 height"}
        n = self.raster("geoid.tif", 49.25, lw.N, delta=.008, tags=tags)
        lon, lat = tr.transform(lw.CENTRE[0]+1250, lw.CENTRE[1])
        face, i, j = pack.tile_parts(pack.locate(args.exe, lat, lon))
        keys = [pack.tile_id(face, i+dx, j+dy) for dx in (0, 1) for dy in (0, 1)]
        a, b = self.root/"one", self.root/"two"
        sha = lw.write_surface(a, args.exe, tr, keys, h, n, {"fixture": True})
        self.assertEqual(sha, lw.write_surface(b, args.exe, tr, keys[::-1], h, n, {"fixture": True}))
        for file in a.iterdir():
            self.assertEqual(file.read_bytes(), (b/file.name).read_bytes())
        manifest = json.loads((a/"manifest.json").read_bytes())
        self.assertEqual(manifest["purpose"], "surface-preview")
        self.assertEqual(pack.digest((a/"manifest.json").read_bytes()), sha)
        for name, fields in manifest["tiles"].items():
            for key, ext in [("height", ".i32"), ("blend", ".u16")]:
                self.assertEqual(pack.digest((a/(name+ext)).read_bytes()), fields[key])
            heights = np.fromfile(a/(name+".i32"), dtype="<i4")
            np.testing.assert_array_equal(heights, np.full(pack.COUNT, 150375))
        def weights(key):
            return np.fromfile(a/f"{key:016x}.u16", dtype="<u2").reshape(pack.SIDE, pack.SIDE)
        w = weights(keys[0])
        self.assertLess(w.min(), w.max())
        np.testing.assert_array_equal(w[:, -1], weights(keys[2])[:, 0])
        np.testing.assert_array_equal(w[-1], weights(keys[1])[0])
        with self.assertRaisesRegex(ValueError, "fixture"):
            list(pack.read_fixture(a, sha))
        print("Blend-band preview SHA256", sha)

    def test_conflicting_blend_never_published(self):
        out = self.root/"bad"
        keys = [pack.tile_id(4, i, 101) for i in (120, 121)]
        values = iter([0, 1])
        def evaluate(data):
            return bytes(pack.HEIGHTS.size), bytes([next(values), 0])*pack.COUNT
        with self.assertRaisesRegex(ValueError, "shared"):
            pack.write_tiles(out, args.exe, keys, evaluate, {}, purpose="surface-preview")
        self.assertFalse((out/"manifest.json").exists())

    def test_ground_pack_lowered_by_correction_and_repeatable(self):
        tr = lw.projection()
        h = self.raster("dem.tif", 101.125, lw.H)
        tags = {"TYPE": "VERTICAL_OFFSET_GEOGRAPHIC_TO_VERTICAL",
                "TIFFTAG_IMAGEDESCRIPTION": "WGS 84 to EGM2008 height"}
        n = self.raster("geoid.tif", 49.25, lw.N, delta=.008, tags=tags)
        lon, lat = tr.transform(lw.CENTRE[0]+1250, lw.CENTRE[1])
        face, i, j = pack.tile_parts(pack.locate(args.exe, lat, lon))
        keys = [pack.tile_id(face, i+dx, j+dy) for dx in (0, 1) for dy in (0, 1)]
        grid = np.full((ground.CELLS, ground.CELLS), 2.)
        evidence = {"fixture": True, "notices": ["Fixture notice"]}
        record = {"alpha": .5, "alpha_status": "fixture"}
        a, b = self.root/"g1", self.root/"g2"
        sha = ground.write_ground(a, args.exe, tr, keys, h, n, grid, evidence, record)
        self.assertEqual(sha, ground.write_ground(b, args.exe, tr, keys[::-1], h, n, grid, evidence, record))
        for file in a.iterdir():
            self.assertEqual(file.read_bytes(), (b/file.name).read_bytes())
        manifest = json.loads((a/"manifest.json").read_bytes())
        self.assertEqual(manifest["purpose"], "production")
        canopy_record, = manifest["source"]["corrections"]
        self.assertEqual((canopy_record["name"], canopy_record["alpha"]), ("canopy", .5))
        self.assertEqual(canopy_record["grid"]["sha256"], pack.digest(grid.astype("<f8").tobytes()))
        for name in manifest["tiles"]:
            heights = np.fromfile(a/(name+".i32"), dtype="<i4")
            np.testing.assert_array_equal(heights, np.full(pack.COUNT, 150375-2000))
        for bad in (grid[:-1], -grid, np.full_like(grid, np.nan)):
            with self.assertRaisesRegex(ValueError, "correction"):
                ground.write_ground(self.root/"bad", args.exe, tr, keys, h, n, bad, evidence, record)
        self.assertFalse((self.root/"bad").exists())

    def test_production_pack_needs_notices_and_corrections(self):
        """The runtime accepts only "production" packs. A plain DSM must never be labelled one."""
        keys = [pack.tile_id(4, i, 101) for i in (120, 121)]
        def evaluate(data):
            return bytes(pack.HEIGHTS.size), bytes(pack.COUNT*2)
        bad = [{}, {"inputs": {"notices": []}, "corrections": ["canopy"]},
               {"inputs": {"notices": ["N", ""]}, "corrections": ["canopy"]},
               {"inputs": {"notices": ["N"]}, "corrections": []}]
        for n, recipe in enumerate(bad):
            out = self.root/f"bad{n}"
            with self.assertRaisesRegex(ValueError, "production"):
                pack.write_tiles(out, args.exe, keys, evaluate, recipe, purpose="production")
            self.assertFalse(out.exists())
        out = self.root/"good"
        recipe = {"inputs": {"notices": ["N"]}, "corrections": ["canopy"]}
        sha = pack.write_tiles(out, args.exe, keys, evaluate, recipe, purpose="production")
        raw = (out/"manifest.json").read_bytes()
        manifest = json.loads(raw)
        self.assertEqual(pack.digest(raw), sha)
        self.assertEqual(manifest["purpose"], "production")
        self.assertEqual(manifest["fields"], {"height": {"type": "int32-le", "unit": "mm", "nodata": None},
                                              "blend": {"type": "uint16-le", "unit": "1/65535", "nodata": None}})
        self.assertEqual(sorted(manifest["tiles"]), [f"{k:016x}" for k in sorted(keys)])
        for name, fields in manifest["tiles"].items():
            self.assertEqual(set(fields), {"height", "blend"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    args = parser.parse_args()
    unittest.main(argv=[sys.argv[0]], verbosity=2)
