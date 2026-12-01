"""LiDAR building heights for footprints imported in Blender (V1.3, brief §9: DSM-assisted height estimation).

    python -B geo_worker/osm_heights.py --world worlds/manchester --in footprints.json --out heights.json

footprints.json: {"footprints": [{"id": "...", "points": [[x, y], ...]}]} in the world's authoring frame (metres
east/north of origin_e/origin_n). For each footprint, the same estimate chunk generation uses
(geo_worker/buildings.py): the median first-return DSM height of the pixel centres more than 1 m inside the
footprint, minus the median DTM ground along its outline; at least 8 DSM samples. Reads only the EA rasters
listed in data/cache/ea/index.json (offline, windowed over the footprints). Output:
{"heights": {id: {"dsm_height", "ground_min", "ground_med", "samples"} | {"error"}}, "source": ...}.
Heights are relative to the ground; ground values are in the world's vertical frame (metres above H0).
"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import shapely

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from h0 import mosaic  # noqa: E402
from sources import Raster  # noqa: E402

MIN_SAMPLES = 8
INSET_M = 1.0


def estimate(poly, dtm, dsm):
    """(dsm_height or None, ground_min, ground_med, samples) for one shapely polygon (authoring frame)."""
    ring = shapely.segmentize(poly.exterior, 1.0)
    coords = np.asarray(ring.coords)
    gv = dtm.bilinear(coords[:, 0], coords[:, 1])
    gv = gv[np.isfinite(gv)]
    if len(gv) == 0:
        return None, None, None, 0
    gmin, gmed = float(gv.min()), float(np.median(gv))
    inner = poly.buffer(-INSET_M)
    vals = dsm.centres_in(inner) if not inner.is_empty else np.zeros(0)
    if len(vals) < MIN_SAMPLES:
        return None, gmin, gmed, int(len(vals))
    return float(np.median(vals) - gmed), gmin, gmed, int(len(vals))


def load(world, box_frame, cache_root, world_dir=None):
    """DTM and DSM Rasters (authoring frame, heights above H0) covering box_frame (x0, y0, x1, y1)."""
    e0, n0, h0 = world["origin_e"], world["origin_n"], world["h0"]
    import geocache
    index = geocache.ea_index(world_dir, cache_root)
    pad = 4.0
    box = (np.floor(box_frame[0] - pad) + e0, np.floor(box_frame[1] - pad) + n0,
           np.ceil(box_frame[2] + pad) + e0, np.ceil(box_frame[3] + pad) + n0)
    out = {}
    for role in ("dtm", "dsm"):
        prod = index["products"].get(role)
        if not prod:
            raise SystemExit(f"no EA {role.upper()} in data/cache/ea/index.json: run Acquire Geographic Data")
        arr, transform = mosaic([ROOT / t["geotiff"] for t in prod["tiles"]], box)
        out[role] = Raster(np.asarray(arr, dtype=np.float64) - h0, transform.c - e0, transform.f - n0, transform.a)
    return out["dtm"], out["dsm"]


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--world", required=True)
    p.add_argument("--in", dest="inp", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--cache", default=None)
    a = p.parse_args(argv)
    world = json.loads((Path(a.world) / "world.json").read_text(encoding="utf-8"))
    if world.get("h0") is None:
        raise SystemExit("world.json h0 is null")
    feet = json.loads(Path(a.inp).read_text(encoding="utf-8"))["footprints"]
    polys = {}
    for f in feet:
        try:
            poly = shapely.make_valid(shapely.Polygon(f["points"]))
        except (ValueError, TypeError):
            continue
        if poly.geom_type == "MultiPolygon":
            poly = max(poly.geoms, key=lambda g: g.area)
        if poly.geom_type == "Polygon" and poly.area >= 2.0:
            polys[str(f["id"])] = poly
    result = {"heights": {}, "source": "EA LIDAR Composite DTM + First Return DSM (data/cache/ea), "
                                       "median DSM > 1 m inside minus median DTM on the outline"}
    if polys:
        bounds = np.array([g.bounds for g in polys.values()])
        dtm, dsm = load(world, (bounds[:, 0].min(), bounds[:, 1].min(), bounds[:, 2].max(), bounds[:, 3].max()),
                        Path(a.cache) if a.cache else ROOT / "data/cache", world_dir=a.world)
        for fid, poly in polys.items():
            h, gmin, gmed, n = estimate(poly, dtm, dsm)
            if gmin is None:
                result["heights"][fid] = {"error": "outside the LiDAR coverage"}
                continue
            result["heights"][fid] = {"dsm_height": None if h is None else round(h, 2), "ground_min": round(gmin, 3),
                                      "ground_med": round(gmed, 3), "samples": n}
    Path(a.out).write_text(json.dumps(result, indent=1), encoding="utf-8", newline="\n")
    print(json.dumps({"footprints": len(feet), "estimated": sum(1 for v in result["heights"].values()
                                                                  if v.get("dsm_height") is not None)}))


if __name__ == "__main__":
    main()
