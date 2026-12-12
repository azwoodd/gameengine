"""Read-only inspection of the verified Meta/WRI canopy objects (item 4) over the Loweswater window.

  python -I -B tools/worldforge_bake/inspect_canopy.py      (under scripts/guard.py)

Prints CRS, dtype, nodata and tags of the canopy raster, and of its quality mask. The mask is a GDAL
.msk sidecar with no CRS or transform, pixel-aligned with the raster, so it is read through the
raster's pixel windows. Also prints mask value counts and canopy statistics per mask value over
the analysis window (every 8th pixel), the Holme Wood window at full resolution, and the GeoJSON
property keys. Use it to find bake_ground.DATE_KEY (the footprint property holding the imagery date).
Which mask values mean valid is decided per tile by validate_canopy_mask.py and recorded in
canopy_mask.json, not here.
"""
import json
import sys
import warnings
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import pyproj
import rasterio
import rasterio.errors
from rasterio.enums import Resampling
from rasterio.windows import Window, from_bounds

import loweswater as lw

warnings.simplefilter("ignore", rasterio.errors.NotGeoreferencedWarning)
hashes = lw.verified_inputs(lw.acquisition.ROOT, {"4"})
print("verified", json.dumps(hashes))
base = lw.acquisition.ROOT/"4"
tr = lw.projection()
lons, lats = zip(*lw.corners(tr, lw.ANALYSIS))
with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_PAM_ENABLED="NO", GDAL_NUM_THREADS="1"):
    with rasterio.open(base/"031311031.tif", driver="GTiff") as chm, \
         rasterio.open(base/"031311031.tif.msk", driver="GTiff") as msk:
        for name, src in (("031311031.tif", chm), ("031311031.tif.msk", msk)):
            print(name, "crs", src.crs, "transform", tuple(src.transform)[:6], "count", src.count, "dtypes",
                  src.dtypes, "nodata", src.nodata, "size", src.width, src.height, "overviews", src.overviews(1),
                  "compress", src.compression, "tags", {k: v[:160] for k, v in src.tags().items()})
        mapper = pyproj.Transformer.from_crs(4326, chm.crs, always_xy=True, allow_ballpark=False)
        x, y = mapper.transform(lons, lats)
        win = from_bounds(min(x), min(y), max(x), max(y), transform=chm.transform).round_offsets().round_lengths()
        inside = win.intersection(Window(0, 0, chm.width, chm.height))
        print("analysis window", win, "inside the tile", inside)
        shape = (int(inside.height)//8, int(inside.width)//8)
        c = chm.read(1, window=inside, out_shape=shape, resampling=Resampling.nearest)
        m = msk.read(1, window=inside, out_shape=shape, resampling=Resampling.nearest)
        print("  mask value counts (every 8th pixel)", Counter(m.ravel().tolist()).most_common(8))
        full = Counter()
        for r0 in range(int(inside.row_off), int(inside.row_off+inside.height), 512):
            band = Window(inside.col_off, r0, inside.width, min(512, int(inside.row_off+inside.height)-r0))
            values, counts = np.unique(msk.read(1, window=band), return_counts=True)
            full.update(dict(zip(values.tolist(), counts.tolist())))
        print("  mask value counts (every pixel)", sorted(full.items()))
        for v in sorted(set(m.ravel().tolist())):
            sel = c[m == v]
            print(f"  canopy where mask={v}: n {sel.size}, p50/p90/p99 {np.percentile(sel, [50, 90, 99]).tolist()}, "
                  f"zero share {round(float((sel == 0).mean()), 3)}")
        # A 1 km x 1 km window over Holme Wood (BNG about 312300, 521200) at full resolution.
        hx, hy = mapper.transform(*tr.transform([311800, 312800], [520700, 521700]))
        hw = from_bounds(min(hx), min(hy), max(hx), max(hy), transform=chm.transform).round_offsets().round_lengths()
        hc, hm = chm.read(1, window=hw), msk.read(1, window=hw)
        print("holme window", hw, "mask counts", Counter(hm.ravel().tolist()).most_common(6),
              "canopy p50/p90/p99", np.percentile(hc, [50, 90, 99]).tolist(),
              "share >= 3 m", round(float((hc >= 3).mean()), 3))
doc = json.loads((base/"031311031.geojson").read_bytes())
feats = doc.get("features", [])
print("geojson keys", list(doc)[:8], "crs", doc.get("crs"), "features", len(feats))
pts = np.asarray([p[:2] for f in feats for ring in (f["geometry"]["coordinates"] if f["geometry"]["type"] == "Polygon"
                  else [r for poly in f["geometry"]["coordinates"] for r in poly]) for p in ring], dtype=np.float64)
print("  coordinate bounds x", pts[:, 0].min(), pts[:, 0].max(), "y", pts[:, 1].min(), pts[:, 1].max(),
      "(lon/lat if within +-180/+-90)")
if feats:
    print("  first properties", feats[0].get("properties"), "geometry", feats[0]["geometry"]["type"])
    keys = Counter(k for f in feats for k in (f.get("properties") or {}))
    print("  property keys", keys.most_common(20))
    for k, _ in keys.most_common(8):
        vals = [f["properties"].get(k) for f in feats if f.get("properties")]
        print("   ", k, "distinct", len({str(v) for v in vals}), "examples", sorted({str(v) for v in vals})[:6])
