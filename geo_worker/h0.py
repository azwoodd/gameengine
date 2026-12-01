"""Fix a new geographic world's vertical datum H0 from the acquired DTM and report data quality (V1.3, brief §8).

    python -B geo_worker/h0.py --world worlds/manchester [--force]

H0 = the minimum DTM height (metres above Ordnance Datum Newlyn) over the world's acquisition area, rounded down to
0.5 m, so every terrain height in the world is >= 0. It is written to world.json only while geo.json says
"h0_pending": true - once a world has content its H0 never changes (docs/COORDINATE_SYSTEM.md: never reset per tile)
- unless --force.

Also reported (JSON on stdout), so nothing is silently assumed:
  * the DTM/DSM tiles covering the area, missing-data fraction (no-data cells, e.g. unsurveyed land) per product;
  * whether the area reaches outside the surveyed tiles;
  * the WGS84 -> EPSG:27700 transformation pyproj will use for OSM/Overture vectors: the OSTN15 grid when its file
    is installed (centimetre-level), otherwise a Helmert fallback (metre-level) - the latter is flagged.
"""
import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))


def transformation_report():
    try:
        from pyproj.transformer import TransformerGroup
    except ImportError:
        return {"available": False, "note": "pyproj not installed in the GIS Python"}
    group = TransformerGroup(4326, 27700, always_xy=True)
    best = group.transformers[0] if group.transformers else None
    grid_missing = bool(group.unavailable_operations) and (
        best is None or "OSTN15" not in (best.description or ""))
    return {"available": best is not None, "used": best.description if best else None,
            "accuracy_m": getattr(best, "accuracy", None) if best else None,
            "ostn15": bool(best and "OSTN15" in (best.description or "")),
            "fallback": grid_missing,
            "note": ("OSTN15 grid in use" if best and "OSTN15" in (best.description or "") else
                     "OSTN15 grid file not installed (uk_os_OSTN15_NTv2_OSGBtoETRS.tif from cdn.proj.org or "
                     "`projsync --file uk_os_OSTN15_NTv2_OSGBtoETRS.tif`): Helmert fallback, metre-level accuracy; "
                     "vector alignment uses the world's calibrated offset")}


def mosaic(paths, box):
    """Windowed read of one product over `box` (E, N min/max), merged across 5 km tiles (V1.3: V1.2 refused
    multi-tile areas). Returns (masked array, transform)."""
    import numpy as np
    import rasterio
    from rasterio.merge import merge
    sources = [rasterio.open(p) for p in paths]
    try:
        for ds in sources:
            if ds.crs.to_epsg() != 27700:
                raise SystemExit(f"{ds.name}: expected EPSG:27700")
        data, transform = merge(sources, bounds=box, res=(1.0, 1.0), nodata=np.nan, dtype="float64")
        return data[0], transform
    finally:
        for ds in sources:
            ds.close()


def main(argv=None):
    import numpy as np
    p = argparse.ArgumentParser()
    p.add_argument("--world", required=True)
    p.add_argument("--force", action="store_true", help="reset H0 even if the world is not pending")
    a = p.parse_args(argv)
    world_dir = Path(a.world)
    world = json.loads((world_dir / "world.json").read_text(encoding="utf-8"))
    geo = json.loads((world_dir / "geo.json").read_text(encoding="utf-8"))
    from acquire import acquisition_bounds
    box = acquisition_bounds(world, geo)
    index = json.loads((ROOT / "data/cache/ea/index.json").read_text(encoding="utf-8"))
    report = {"box_bng": box, "products": {}, "transformation": transformation_report()}
    dtm_min = None
    for role in ("dtm", "dsm"):
        prod = index["products"].get(role)
        if not prod:
            report["products"][role] = {"missing": True}
            continue
        paths = [ROOT / t["geotiff"] for t in prod["tiles"]]
        arr, _ = mosaic(paths, box)
        missing = float(np.isnan(arr).mean())
        stats = {"tiles": [t["tile_label"] for t in prod["tiles"]], "year": prod["year"],
                 "missing_fraction": round(missing, 6)}
        if missing < 1.0:
            stats["min"] = round(float(np.nanmin(arr)), 3)
            stats["max"] = round(float(np.nanmax(arr)), 3)
        if missing > 0:
            stats["warning"] = ("no-data cells inside the area (unsurveyed, outside the tiles, or water): terrain "
                                "there is estimated or flat - check before relying on it")
        report["products"][role] = stats
        if role == "dtm" and missing < 1.0:
            dtm_min = stats["min"]
    if dtm_min is None:
        raise SystemExit("no DTM heights in the area: cannot fix H0")
    h0 = math.floor(dtm_min * 2) / 2
    report["h0_candidate"] = h0
    if geo.get("h0_pending") or a.force:
        world["h0"] = h0
        (world_dir / "world.json").write_text(json.dumps(world, indent=2) + "\n", encoding="utf-8", newline="\n")
        geo["h0_pending"] = False
        geo["h0_reason"] = (f"Minimum of the EA DTM {report['products']['dtm']['year']} over the acquisition area: "
                            f"{dtm_min} m ODN, rounded down to 0.5 m -> H0 = {h0} m (geo_worker/h0.py)")
        geo["transformation"] = report["transformation"]
        (world_dir / "geo.json").write_text(json.dumps(geo, indent=2) + "\n", encoding="utf-8", newline="\n")
        report["h0_written"] = h0
    else:
        report["h0_kept"] = world["h0"]
    print(json.dumps(report))


if __name__ == "__main__":
    main()
