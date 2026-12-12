"""Guarded WP3 regional diagnostic. Surface-derived hydrology, before canopy correction."""
import argparse
from pathlib import Path
import sys

import numpy as np
import rasterio
from rasterio.windows import Window
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).resolve().parent))
import loweswater as lw
import pack
from drainage import drainage

STEP = 30
INITIATION = 90000.


def nearest(path, lon, lat):
    """Categorical pixel lookup at projected grid centres, no interpolation."""
    with rasterio.open(path, driver="GTiff") as src:
        if src.crs is None or src.crs.to_epsg() != 4326 or src.count != 1:
            raise ValueError("unexpected water mask")
        x, y = (~src.transform)*(lon, lat)
        i, j = np.floor(x).astype(int), np.floor(y).astype(int)
        left, top = int(i.min()), int(j.min())
        w, h = int(i.max())+1-left, int(j.max())+1-top
        if min(left, top) < 0 or left+w > src.width or top+h > src.height or w*h > 1024**2:
            raise ValueError("incomplete mask support")
        values = src.read(1, window=Window(left, top, w, h), masked=True)[j-top, i-left]
        if np.ma.is_masked(values) or not np.isin(values, (0, 1, 2, 3)).all():
            raise ValueError("unknown water category")
        return values.data


def regional(root):
    tr = lw.projection()
    surface, geoid, inputs = lw.load_sources(root, tr)
    offsets = np.arange(-lw.ANALYSIS+STEP/2, lw.ANALYSIS, STEP)
    east, north = np.meshgrid(lw.ANALYSIS_CENTRE[0]+offsets, lw.ANALYSIS_CENTRE[1]-offsets)
    lon, lat = tr.transform(east, north, errcheck=True)
    z = surface.sample(lon, lat)
    wbm = nearest(next(root/key for key in inputs["sha256"] if key.endswith("_WBM.tif")), lon, lat)
    play = (np.abs(east-lw.CENTRE[0]) <= lw.PLAY) & (np.abs(north-lw.CENTRE[1]) <= lw.PLAY)
    # The lake which overlaps the pilot most. A different lake can be larger in the outer window.
    groups, _ = ndimage.label(wbm == 2)
    counts = np.bincount(groups[play])
    if len(counts) <= 1:
        raise ValueError("no lake intersects play area")
    lake = groups == 1+np.argmax(counts[1:])
    interior = ndimage.binary_erosion(lake, iterations=2)
    if not interior.any():
        raise ValueError("not enough lake interior to estimate a surface")
    level = float(np.median(z[interior]))
    # Keep the DSM intact. Remove resampling ripples from the lake on the routing copy only.
    routed = np.where(lake, level, z)
    fields = drainage(routed, wbm != 0, STEP, INITIATION)
    fields.update(dsm_orthometric_m=z, geoid_m=geoid.sample(lon, lat), water_body_mask=wbm,
                  pilot_lake=lake, play=play)
    fields["relief_residual_m"] = z-ndimage.gaussian_filter(z, sigma=100./STEP)
    streams = (fields["strahler"] > 0) & play
    summary = {"lake_level_egm2008_m": level, "lake_interior_p05_p95_m": np.percentile(z[interior], [5,95]).tolist(),
               "lake_cells": int(lake.sum()), "play_lake_cells": int((play & lake).sum()),
               "lake_centre_bounds_bng_m": [float(east[lake].min()), float(north[lake].min()),
                                            float(east[lake].max()), float(north[lake].max())],
               "play_stream_cells": int(streams.sum()),
               "play_stream_cells_exposed_to_margin": int((fields["touches_margin"] & streams).sum()),
               "play_dsm_min_max_m": [float(z[play].min()), float(z[play].max())]}
    return fields, {"format": "worldforge-analysis", "version": 1, "purpose": "surface-diagnostic",
                    "inputs": inputs, "crs": "EPSG:27700", "transform_to_wgs84": tr.definition,
                    "extent": [308000, 517000, 316400, 525400], "spacing_m": STEP,
                    "play_centre": lw.CENTRE, "play_half_size_m": lw.PLAY,
                    "layout": "row-major cell centres from NW, columns east, rows south",
                    "routing": "priority flood, D8 clockwise from N=0, 255 outlet, grid-edge outlets",
                    "initiation_m2": INITIATION, "summary": summary}


def write_analysis(out, fields, record, nodata=None):
    out.mkdir(exist_ok=False)
    missing = {"flow_d8": 255, "aspect_deg": "NaN", "height_above_drainage_m": "NaN", **(nodata or {})}
    descriptions = {}
    for name, array in sorted(fields.items()):
        if array.shape != (280, 280) or array.dtype.hasobject:
            raise ValueError("unexpected field shape or dtype")
        array = array.astype(array.dtype.newbyteorder("<"), copy=False)
        payload = array.tobytes()
        with (out/(name+".bin")).open("xb") as f:
            f.write(payload)
        descriptions[name] = {"dtype": array.dtype.str, "shape": array.shape, "sha256": pack.digest(payload),
                              "nodata": missing.get(name)}
    data = pack.encode(dict(record, fields=descriptions))
    temp = out/"manifest.tmp"
    temp.write_bytes(data)
    temp.rename(out/"manifest.json")
    return pack.digest(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    out = parser.parse_args().out.resolve()
    if out.exists() or not out.is_relative_to(Path(r"D:\WorldForge\tests").resolve(strict=True)):
        parser.error("expected a new diagnostic folder under D:\\WorldForge\\tests")
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_PAM_ENABLED="NO",
                      GDAL_NUM_THREADS="1", GDAL_CACHEMAX=32*1024**2):
        fields, record = regional(lw.acquisition.ROOT)
        print(record["summary"])
        print("Regional analysis SHA256", write_analysis(out, fields, record))
