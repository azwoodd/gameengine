"""Measure the horizontal offset between Overture vectors and the EA LIDAR rasters.

pyproj cannot use the OSTN15 grid in this environment (cdn.proj.org is blocked), so WGS84 ->
EPSG:27700 uses a Helmert transformation with metre-level error; OSM/ML footprints traced from
imagery also carry systematic shifts.  This command measures one translation for the whole world
by maximising the intersection-over-union between building footprints and the LIDAR
"elevated" mask (first-return DSM - DTM > 3 m) over the acquisition area, and records it in
<world>/geo.json as vector_alignment_offset_m with its evidence.  Generation then applies that
recorded constant, so chunks never disagree.

  python -B geo_worker/calibrate.py --world worlds/castlefield [--write]
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))


def iou_search(footprints, dtm, dsm, coarse=6.0, step=0.5, fine=0.25):
    import shapely
    elevated = (dsm.data - dtm.data) > 3.0
    h, w = dtm.data.shape
    cc, rr = np.meshgrid(np.arange(w), np.arange(h))
    xs = dtm.x0 + (cc + 0.5) * dtm.res
    ys = dtm.y1 - (rr + 0.5) * dtm.res
    union = shapely.union_all(footprints)
    shapely.prepare(union)

    def score(dx, dy):
        m = shapely.contains_xy(union, xs - dx, ys - dy)
        return float((m & elevated).sum() / max((m | elevated).sum(), 1))

    grid = np.arange(-coarse, coarse + 1e-9, step)
    results = sorted(((score(dx, dy), float(dx), float(dy)) for dx in grid for dy in grid),
                     key=lambda r: (-r[0], abs(r[1]) + abs(r[2]), r[1], r[2]))
    best = results[0]
    fine_grid = np.arange(-step, step + 1e-9, fine)
    refined = sorted(((score(best[1] + a, best[2] + b), best[1] + float(a), best[2] + float(b))
                      for a in fine_grid for b in fine_grid),
                     key=lambda r: (-r[0], abs(r[1]) + abs(r[2]), r[1], r[2]))
    return refined[0], score(0.0, 0.0)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--world", default="worlds/castlefield")
    p.add_argument("--write", action="store_true")
    args = p.parse_args(argv)
    from sources import load_cached
    geo_path = Path(args.world) / "geo.json"
    geo = json.loads(geo_path.read_text(encoding="utf-8"))
    saved = geo.pop("vector_alignment_offset_m", None)
    geo_path.write_text(json.dumps(geo, indent=2) + "\n", encoding="utf-8", newline="\n")
    try:
        src = load_cached(args.world)
    finally:
        if saved is not None:
            geo["vector_alignment_offset_m"] = saved
            geo_path.write_text(json.dumps(geo, indent=2) + "\n", encoding="utf-8", newline="\n")
    feet = [f.geom for f in src.of("building") if not f.props.get("is_underground")]
    (best, dx, dy), zero = iou_search(feet, src.dtm, src.dsm)
    evidence = {"method": "grid search maximising IoU(building footprints, DSM-DTM>3 m) over the acquisition "
                          "area; coarse +-6 m at 0.5 m, refined at 0.25 m",
                "buildings": len(feet), "iou_at_zero": round(zero, 4), "iou_at_offset": round(best, 4)}
    print(json.dumps({"offset_m": [dx, dy], **evidence}))
    if args.write:
        geo["vector_alignment_offset_m"] = [dx, dy]
        geo["vector_alignment_evidence"] = evidence
        geo_path.write_text(json.dumps(geo, indent=2) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
