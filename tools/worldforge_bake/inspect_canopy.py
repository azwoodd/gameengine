"""Read-only inspection of the verified Meta/WRI canopy objects (item 4) over the Loweswater window.

  python -I -B tools/worldforge_bake/inspect_canopy.py      (under scripts/guard.py)

Prints CRS, dtype, nodata, tags and mask flags of the canopy raster and its quality mask, the
analysis window in raster pixels, value statistics in a 1 km window over Holme Wood, and the
GeoJSON property keys. Use it to set bake_ground.MASK_VALID (the mask values that mean valid)
and bake_ground.DATE_KEY (the footprint property holding the imagery date) before a bake.
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import pyproj
import rasterio
from rasterio.windows import from_bounds

import loweswater as lw

hashes = lw.verified_inputs(lw.acquisition.ROOT, {"4"})
print("verified", json.dumps(hashes))
base = lw.acquisition.ROOT/"4"
tr = lw.projection()
lons, lats = zip(*lw.corners(tr, lw.ANALYSIS))
for name in ("031311031.tif", "031311031.tif.msk"):
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_PAM_ENABLED="NO", GDAL_NUM_THREADS="1"):
        with rasterio.open(base/name, driver="GTiff") as src:
            print(name, "crs", src.crs, "count", src.count, "dtypes", src.dtypes, "nodata", src.nodata,
                  "size", src.width, src.height, "res", src.res, "bounds", tuple(src.bounds),
                  "blocks", src.block_shapes, "overviews", src.overviews(1), "compress", src.compression,
                  "units", src.units, "scales", src.scales, "offsets", src.offsets)
            print("  tags", {k: v[:160] for k, v in src.tags().items()})
            print("  mask flags", src.mask_flag_enums)
            mapper = pyproj.Transformer.from_crs(4326, src.crs, always_xy=True, allow_ballpark=False)
            x, y = mapper.transform(lons, lats)
            win = from_bounds(min(x), min(y), max(x), max(y), transform=src.transform).round_offsets().round_lengths()
            print("  analysis window", win, "pixels", win.width*win.height)
            # A 1 km x 1 km sample over Holme Wood (BNG about 312300, 521200) at full resolution.
            hx, hy = mapper.transform(*tr.transform([311800, 312800], [520700, 521700]))
            hw = from_bounds(min(hx), min(hy), max(hx), max(hy), transform=src.transform).round_offsets().round_lengths()
            data = src.read(1, window=hw, masked=True)
            vals = np.ma.compressed(data)
            print("  holme window", hw, "masked share", float(np.ma.getmaskarray(data).mean()),
                  "min/max", (vals.min(), vals.max()) if vals.size else None,
                  "percentiles 50/90/99", np.percentile(vals, [50, 90, 99]).tolist() if vals.size else None,
                  "distinct", len(np.unique(vals)) if vals.size else 0)
            if src.dtypes[0] == "uint8":
                print("  value counts (top 12)", Counter(vals.tolist()).most_common(12))
doc = json.loads((base/"031311031.geojson").read_bytes())
feats = doc.get("features", [])
print("geojson keys", list(doc)[:8], "crs", doc.get("crs"), "features", len(feats))
if feats:
    print("  first properties", feats[0].get("properties"), "geometry", feats[0]["geometry"]["type"])
    keys = Counter(k for f in feats for k in (f.get("properties") or {}))
    print("  property keys", keys.most_common(20))
    for k, _ in keys.most_common(8):
        vals = [f["properties"].get(k) for f in feats if f.get("properties")]
        print("   ", k, "distinct", len({str(v) for v in vals}), "examples", sorted({str(v) for v in vals})[:6])
