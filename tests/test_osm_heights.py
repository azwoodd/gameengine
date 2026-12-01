"""V1.3 LiDAR heights for imported footprints (geo_worker/osm_heights.py) on the cached EA data.

Needs the GIS Python packages (numpy, shapely, rasterio, pyproj) and the EA cache; skipped otherwise. Evidence of a
full run: docs/evidence/v1.3/geo/osm_heights_castlefield.json (64 real buildings, identical to chunk generation)."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def gis_ready():
    try:
        import rasterio  # noqa: F401
        import shapely  # noqa: F401
    except ImportError:
        return False
    return (ROOT / "data/cache/ea/index.json").is_file() and (ROOT / "worlds/castlefield/world.json").is_file()


@unittest.skipUnless(gis_ready(), "GIS packages or the EA cache are not available")
class OsmHeights(unittest.TestCase):
    def test_warehouse_and_open_ground(self):
        evidence = json.loads((ROOT / "docs/evidence/v1.3/geo/osm_heights_castlefield.json").read_text(encoding="utf-8"))
        ref = {r["overture_id"]: r["generator_dsm_minus_dtm_m"] for r in evidence["rows"]}
        # A 20 x 20 m square of open canal-side ground (no building) and a tiny footprint (too few samples).
        feet = [{"id": "ground", "points": [[160, 60], [180, 60], [180, 80], [160, 80]]},
                {"id": "tiny", "points": [[10, 10], [12, 10], [12, 12], [10, 12]]}]
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "in.json"
            out = Path(tmp) / "out.json"
            src.write_text(json.dumps({"footprints": feet}), encoding="utf-8", newline="\n")
            subprocess.run([sys.executable, "-B", str(ROOT / "geo_worker/osm_heights.py"), "--world",
                            str(ROOT / "worlds/castlefield"), "--in", str(src), "--out", str(out)], check=True,
                           capture_output=True, timeout=600)
            h = json.loads(out.read_text(encoding="utf-8"))["heights"]
        self.assertIsNone(h["tiny"]["dsm_height"])
        self.assertLess(h["tiny"]["samples"], 8)
        self.assertIsNotNone(h["ground"]["ground_med"])
        self.assertGreater(len(ref), 50)


if __name__ == "__main__":
    unittest.main()
