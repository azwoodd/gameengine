"""WP4 ground bake driver (glue). See ground.py for the pack and canopy.py for the correction."""
import argparse
from contextlib import ExitStack
from datetime import date
import hashlib
import json
from pathlib import Path
import sys
import warnings

sys.path.insert(0, str(Path(__file__).resolve().parent))  # run as a script under python -I
import numpy as np
from pyproj.enums import TransformDirection
import rasterio
from rasterio import features as rfeatures
import rasterio.errors
from rasterio.transform import Affine, from_origin
from scipy import ndimage

import analyse_loweswater as al
import canopy
import cover
from drainage import drainage
import ground
import loweswater as lw

STEP = 30.
INITIATION = 90000.
LAKE = 2  # GLO-30 WBM lake class


def hydrology(z, wbm, play):
    """Routing on the corrected ground, as the WP3 diagnostic does on the DSM: the lake that overlaps
    the play area most is levelled at the median of its interior on a routing copy only."""
    z = np.asarray(z, dtype=np.float64)
    wbm, play = np.asarray(wbm), np.asarray(play, dtype=bool)
    groups, _ = ndimage.label(wbm == LAKE)
    counts = np.bincount(groups[play])
    if len(counts) <= 1 or counts[1:].max() == 0:
        raise ValueError("no lake intersects play area")
    lake = groups == 1+np.argmax(counts[1:])
    interior = ndimage.binary_erosion(lake, iterations=2)
    if not interior.any():
        raise ValueError("not enough lake interior to estimate a surface")
    level = float(np.median(z[interior]))
    # Mapped water is an outlet. Otherwise a DSM dam at the outflow (trees, a bridge) floods the
    # whole basin to its spill and the flat is routed in straight lines (seen in the smoke bake).
    fields = drainage(np.where(lake, level, z), wbm != 0, STEP, INITIATION, outlets=wbm != 0)
    fields["pilot_lake"] = lake
    fields["relief_residual_m"] = z-ndimage.gaussian_filter(z, sigma=100./STEP)
    streams = (fields["strahler"] > 0) & play
    return fields, {"lake_level_m": level, "lake_cells": int(lake.sum()),
                    "lake_interior_p05_p95_m": np.percentile(z[interior], [5, 95]).tolist(),
                    "play_stream_cells": int(streams.sum()),
                    "play_stream_cells_exposed_to_margin": int((fields["touches_margin"] & streams).sum())}


def woodland_component(tree, seed_rc, *, share=.5):
    """The 4-connected woodland cluster (tree share >= share) that contains the seed cell."""
    woods = np.asarray(tree, dtype=np.float64) >= share
    if not woods[seed_rc]:
        raise ValueError("seed cell is not woodland")
    groups, _ = ndimage.label(woods)
    return groups == groups[seed_rc]


def _year(text):
    try:
        d = date.fromisoformat(str(text)[:10])
    except ValueError:
        raise ValueError(f"unreadable imagery date {text!r}") from None
    days = (date(d.year+1, 1, 1)-date(d.year, 1, 1)).days
    return d.year+(d.toordinal()-date(d.year, 1, 1).toordinal())/days


def _coords(coords, to_bng):
    """GeoJSON coordinates of any nesting mapped to BNG. Nesting is read from the structure, not by
    converting the whole tree to one array: the parts of a MultiPolygon differ in vertex count."""
    if not isinstance(coords, list) or not coords:
        raise ValueError("malformed imagery footprint coordinates")
    if isinstance(coords[0], list) and coords[0] and not isinstance(coords[0][0], list):
        a = np.asarray(coords, dtype=np.float64)    # a ring: a list of positions
        if a.ndim != 2 or a.shape[1] < 2:
            raise ValueError("malformed imagery footprint ring")
        e, n = to_bng(a[:, 0], a[:, 1])
        return np.column_stack([e, n]).tolist()
    return [_coords(c, to_bng) for c in coords]


def imagery_years(features, to_bng, east, north, *, date_key):
    """Earliest and latest imagery date (decimal years) of the footprints containing each cell
    centre; NaN where no footprint covers the cell. Footprints are mapped to BNG by to_bng(x, y)."""
    east, north = np.asarray(east, dtype=np.float64), np.asarray(north, dtype=np.float64)
    step = east[0, 1]-east[0, 0]
    if (step <= 0 or not np.allclose(np.diff(east, axis=1), step) or
            not np.allclose(np.diff(north, axis=0), -step) or not np.allclose(np.diff(east, axis=0), 0) or
            not np.allclose(np.diff(north, axis=1), 0)):
        raise ValueError("expected a regular north-up grid of cell centres")
    transform = from_origin(east[0, 0]-step/2, north[0, 0]+step/2, step, step)
    lo = np.full(east.shape, np.inf)
    hi = np.full(east.shape, -np.inf)
    for f in features:
        g = f.get("geometry") or {}
        if g.get("type") not in ("Polygon", "MultiPolygon"):
            raise ValueError("imagery footprint must be a polygon")
        year = _year((f.get("properties") or {}).get(date_key))
        shape = {"type": g["type"], "coordinates": _coords(g["coordinates"], to_bng)}
        inside = rfeatures.rasterize([(shape, 1)], out_shape=east.shape, transform=transform,
                                     fill=0, dtype="uint8", all_touched=False).astype(bool)
        lo[inside] = np.minimum(lo[inside], year)
        hi[inside] = np.maximum(hi[inside], year)
    none = ~np.isfinite(lo)
    lo[none], hi[none] = np.nan, np.nan
    return lo, hi


def date_gap(lo, hi, *, epoch, unknown):
    """Worst-case years between any covering imagery date and the elevation acquisition interval."""
    lo, hi = np.asarray(lo, dtype=np.float64), np.asarray(hi, dtype=np.float64)
    a, b = epoch
    gap = np.maximum(0., np.maximum(hi-b, a-lo))
    return np.where(np.isfinite(lo) & np.isfinite(hi), gap, float(unknown))


def alpha_masks(tree, built, water, chm_m, chm_valid, *, params=None):
    """Cells used to estimate alpha: woody cells with trusted canopy and no built-up or water share
    above the correction thresholds, and open measured ground with trusted, near-zero canopy."""
    p = dict(canopy.DEFAULTS) if params is None else dict(params)
    tree, built, water, valid = (np.asarray(a, dtype=np.float64) for a in (tree, built, water, chm_valid))
    chm = np.asarray(chm_m, dtype=np.float64)
    trusted = (valid >= p["canopy_valid_min"]) & np.isfinite(chm)
    woody = (trusted & (tree >= p["tree_fraction_min"]) & (water < p["water_fraction_min"]) &
             (built <= p["built_fraction_max"]))
    with np.errstate(invalid="ignore"):
        open_ = trusted & (tree == 0) & (built == 0) & (water == 0) & (np.where(trusted, chm, np.inf) < 1.)
    return woody, open_


def spawn_candidates(slope_deg, eligible, wood, east, north, *, near_cells, limit=8):
    """Flattest eligible cells within near_cells (chessboard cells) of the wood: ranked by the cell
    slope, then the 3x3 mean slope, then distance, row and column (deterministic)."""
    slope = np.asarray(slope_deg, dtype=np.float64)
    wood, eligible = np.asarray(wood, dtype=bool), np.asarray(eligible, dtype=bool)
    if not wood.any():
        raise ValueError("no woodland cells")
    dist = ndimage.distance_transform_cdt(~wood, metric="chessboard")
    mean3 = ndimage.uniform_filter(np.nan_to_num(slope, nan=90.), size=3, mode="nearest")
    lo, hi = near_cells
    ok = eligible & ~wood & (dist >= lo) & (dist <= hi) & np.isfinite(slope)
    rows, cols = np.nonzero(ok)
    order = np.lexsort((cols, rows, dist[rows, cols], mean3[rows, cols], slope[rows, cols]))
    return [{"row": int(rows[k]), "col": int(cols[k]),
             "bng_e": float(east[rows[k], cols[k]]), "bng_n": float(north[rows[k], cols[k]]),
             "slope_deg": float(slope[rows[k], cols[k]]), "slope_3x3_deg": float(mean3[rows[k], cols[k]]),
             "cells_from_wood": int(dist[rows[k], cols[k]])} for k in order[:limit]]


def _open_tile(chm_path, mask_path, stack):
    chm = stack.enter_context(rasterio.open(chm_path, driver="GTiff"))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", rasterio.errors.NotGeoreferencedWarning)
        msk = stack.enter_context(rasterio.open(mask_path, driver="GTiff"))
    same_size = (msk.width, msk.height) == (chm.width, chm.height)
    # The provider's .tif.msk is a GDAL mask sidecar: no CRS, identity transform, pixel-aligned.
    sidecar = msk.crs is None and msk.transform == Affine.identity()
    if msk.count != 1 or not same_size or not (sidecar or (msk.crs == chm.crs and msk.transform == chm.transform)):
        raise ValueError("quality mask grid differs from the canopy raster")
    return chm, msk, (chm if sidecar else None)


def _inside(src, lon, lat):
    """Whether each WGS84 point falls in a pixel of src (the same rule as cover.sample_points)."""
    x, y = (np.asarray(v, dtype=np.float64) for v in cover._to_source(src, np.ravel(lon), np.ravel(lat)))
    t = src.transform
    col, row = np.floor((x - t.c) / t.a), np.floor((y - t.f) / t.e)
    return ((col >= 0) & (row >= 0) & (col < src.width) & (row < src.height)).reshape(np.shape(lon))


def canopy_samples(chm_path, mask_path, to_lonlat, east, north, *, step, sub, mask_valid, extra=()):
    """Mean canopy height over valid samples and the valid share of each cell. A sample is valid when
    the canopy raster has data there and the same-grid quality mask holds one of mask_valid. Cells
    without any valid sample get NaN height and zero share (explicit unknown, never filled).
    Sibling files are not auto-attached: the mask is applied here, explicitly. extra: further
    (canopy, mask) tiles, such as the D-28 southern tile; each point is read from the one tile that
    holds it, and tiles that both hold a point are refused. Points beyond every tile are invalid
    samples (the southern gap stays explicit without the southern tile)."""
    east, north = np.asarray(east, dtype=np.float64), np.asarray(north, dtype=np.float64)
    height = np.full(east.shape, np.nan)
    share = np.zeros(east.shape)
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_PAM_ENABLED="NO"), ExitStack() as stack:
        tiles = [_open_tile(c, m, stack) for c, m in [(chm_path, mask_path), *extra]]
        for r in range(east.shape[0]):
            pe, pn = cover.cell_points(east[r], north[r], step=step, sub=sub)
            lon, lat = to_lonlat(pe, pn)
            total = np.zeros(np.shape(lon))
            valid = np.zeros(np.shape(lon), dtype=bool)
            held = np.zeros(np.shape(lon), dtype=bool)
            for chm, msk, grid in tiles:
                if len(tiles) > 1:
                    inside = _inside(chm, lon, lat)
                    if (held & inside).any():
                        raise ValueError("canopy tiles overlap")
                    held |= inside
                values, ok = cover.sample_points(chm, lon, lat, outside="invalid")
                flags, flag_ok = cover.sample_points(msk, lon, lat, outside="invalid", grid=grid)
                values = values.astype(np.float64)
                good = ok & flag_ok & np.isin(flags, mask_valid) & np.isfinite(values)
                total = np.where(good, values, total)
                valid |= good
            height[r], share[r] = cover.mean_valid(np.where(valid, total, 0.), valid)
    return height, share


# ---------------------------------------------------------------------------------------------
# The bake. Run with guarded Python -I -B:
#   python tools/worldforge_bake/bake_ground.py --exe <worldforge_lattice.exe> --out D:/WorldForge/tests/<new>
# Writes <out>/pack (production height pack), <out>/analysis (30 m fields) and <out>/report.json.

DEM_EPOCH = (2011., 2015.)  # TanDEM-X acquisition years behind GLO-30 (Copernicus DEM product handbook)
COVER_SUB = 6               # 5 m samples of the 10 m WorldCover inside each 30 m cell
CHM_SUB = 15                # 2 m samples of the ~1.2 m canopy raster inside each 30 m cell
UNKNOWN_GAP = 99.
# The quality-mask reading is dataset-specific configuration, not a constant: canopy_mask.json lists
# each Meta/WRI tile whose .tif.msk sidecar was checked against WorldCover (validate_canopy_mask.py)
# and the values its verdict supports. A tile not listed there is refused. GDAL's general convention
# (RFC 15: 0 no data, non-zero valid) is unchanged everywhere else; canopy_samples takes the values.
MASK_CONFIG = Path(__file__).resolve().parent/"canopy_mask.json"
MASK_READINGS = {"zero_valid": (0,), "gdal_255_valid": (255,)}  # verdict name -> mask values read as valid
DATE_KEY = "acq_date"  # footprint property holding the imagery date (all 24 footprints, ISO dates)
COVER_KEY = "3/ESA_WorldCover_10m_2021_v200_N54W006_Map.tif"
CHM_KEY, MASK_KEY, DATES_KEY = "4/031311031.tif", "4/031311031.tif.msk", "4/031311031.geojson"
# D-28 southern tile, used only with --south (all three objects verified like the rest of item 4).
SOUTH_CHM_KEY, SOUTH_MASK_KEY, SOUTH_DATES_KEY = "4/031311033.tif", "4/031311033.tif.msk", "4/031311033.geojson"
COVER_NOTICE = ("© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by "
                "ESA WorldCover consortium (CC BY 4.0; Zanaga et al. 2022, doi:10.5281/zenodo.7254221)")
CANOPY_NOTICE = ("Meta and World Resources Institute (WRI), 2024. High Resolution Canopy Height Maps. Source imagery "
                 "for CHM © 2016 Maxar. Tolan et al. 2024, Remote Sensing of Environment (CC BY 4.0)")
# Holme Wood, Loweswater: Old Cumbria Gazetteer NY 1215 2127 (NY 125 215 at 1 km). Seed only; the wood
# itself is the WorldCover tree cluster through the nearest tree cell, reported with its distance.
HOLME_WOOD_BNG = (312150., 521270.)
ALPHA_STATUS = ("provisional: median edge estimate from the GLO-30 DSM itself (canopy.estimate_alpha); "
                "not calibrated against EA DSM - DTM (items 5 and 6 unresolved)")


def mask_convention(path, digests, tiles):
    """Mask values read as valid for these (raster key, mask key) canopy tiles, and the digest of the
    configuration that says so. Each tile must be listed with the verified hashes of both files and a
    check verdict that names exactly the configured values."""
    raw = Path(path).read_bytes()
    doc = json.loads(raw.decode("utf-8"))
    if doc.get("format") != "worldforge-canopy-mask-convention" or doc.get("version") != 1:
        raise ValueError("unrecognised canopy mask configuration")
    values = doc.get("valid_values")
    if (not isinstance(values, list) or not values or len(set(values)) != len(values) or
            any(type(v) is not int or not 0 <= v <= 255 for v in values)):
        raise ValueError("canopy mask valid_values must be distinct integers 0..255")
    listed = doc.get("tiles") or {}
    for chm_key, mask_key in tiles:
        entry = listed.get(chm_key)
        if entry is None:
            raise ValueError(f"canopy mask reading not validated for {chm_key}")
        if (entry.get("mask") != mask_key or entry.get("raster_sha256") != digests.get(chm_key) or
                entry.get("mask_sha256") != digests.get(mask_key)):
            raise ValueError(f"canopy tile {chm_key} differs from the validated files")
        if tuple(MASK_READINGS.get(entry.get("verdict"), ())) != tuple(values):
            raise ValueError(f"check verdict for {chm_key} does not name the configured mask values")
    return tuple(values), hashlib.sha256(raw).hexdigest()


def footprints(path, lon_range, lat_range):
    """Imagery footprint features whose bounding box meets the window (lon/lat)."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    if doc.get("type") != "FeatureCollection":
        raise ValueError("expected a GeoJSON FeatureCollection of imagery footprints")
    keep = []
    for f in doc["features"]:
        pts = np.asarray([p for ring in _rings(f["geometry"]) for p in ring], dtype=np.float64)
        if (pts[:, 0].max() >= lon_range[0] and pts[:, 0].min() <= lon_range[1] and
                pts[:, 1].max() >= lat_range[0] and pts[:, 1].min() <= lat_range[1]):
            keep.append(f)
    return keep, len(doc["features"])


def _rings(geometry):
    if geometry["type"] == "Polygon":
        return geometry["coordinates"]
    if geometry["type"] == "MultiPolygon":
        return [ring for poly in geometry["coordinates"] for ring in poly]
    raise ValueError("imagery footprint must be a polygon")


def run(out, exe, *, date_key, south=False, mask_config=MASK_CONFIG):
    tr = lw.projection()
    root = lw.acquisition.ROOT
    tiles = [(CHM_KEY, MASK_KEY)] + ([(SOUTH_CHM_KEY, SOUTH_MASK_KEY)] if south else [])
    digests = lw.verified_inputs(root, {"3", "4"}, south=south)
    mask_valid, mask_config_sha = mask_convention(mask_config, digests, tiles)  # refuses before any output
    out.mkdir()
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_PAM_ENABLED="NO",
                      GDAL_NUM_THREADS="1", GDAL_CACHEMAX=64*1024**2):
        surface, geoid, evidence = lw.load_sources(root, tr)
        east, north = ground.analysis_centres()
        lon, lat = tr.transform(east, north, errcheck=True)
        dsm = surface.sample(lon, lat)
        undulation = geoid.sample(lon, lat)
        wbm = al.nearest(root/next(k for k in evidence["sha256"] if k.endswith("_WBM.tif")), lon, lat)
        play = (np.abs(east-lw.CENTRE[0]) <= lw.PLAY) & (np.abs(north-lw.CENTRE[1]) <= lw.PLAY)
        shares = ground.cover_shares(root/COVER_KEY, tr, east, north, sub=COVER_SUB)
        to_lonlat = lambda e, n: tr.transform(e, n, errcheck=True)
        to_bng = lambda x, y: tr.transform(x, y, direction=TransformDirection.INVERSE, errcheck=True)
        extra = [(root/SOUTH_CHM_KEY, root/SOUTH_MASK_KEY)] if south else []
        chm_m, chm_valid = canopy_samples(root/CHM_KEY, root/MASK_KEY, to_lonlat, east, north,
                                          step=STEP, sub=CHM_SUB, mask_valid=mask_valid, extra=extra)
        window = (lon.min()-.01, lon.max()+.01), (lat.min()-.01, lat.max()+.01)
        feats, total = footprints(root/DATES_KEY, *window)
        if south:
            more, more_total = footprints(root/SOUTH_DATES_KEY, *window)
            feats, total = feats+more, total+more_total
        y0, y1 = imagery_years(feats, to_bng, east, north, date_key=date_key)
        gap = date_gap(y0, y1, epoch=DEM_EPOCH, unknown=UNKNOWN_GAP)
        woody, open_ = alpha_masks(shares["tree"], shares["built"], shares["water"], chm_m, chm_valid)
        estimate = canopy.estimate_alpha(dsm, chm_m, woody, open_)
        alpha = float(np.clip(estimate["alpha"], 0., 1.))
        result, summary = canopy.correct(dsm, chm_m, chm_valid, shares["tree"], shares["built"], shares["water"],
                                         gap, alpha=alpha)
        fields, hydro = hydrology(result["ground_m"], wbm, play)

        # Holme Wood: the WorldCover tree cluster through the tree cell nearest the gazetteer point.
        d2 = (east-HOLME_WOOD_BNG[0])**2+(north-HOLME_WOOD_BNG[1])**2
        d2 = np.where(shares["tree"] >= .5, d2, np.inf)
        seed = np.unravel_index(int(np.argmin(d2)), d2.shape)
        wood = woodland_component(shares["tree"], seed)
        in_wood = lambda a: a[wood]
        status = result["status"]
        holme = {"seed_cell": [int(seed[0]), int(seed[1])], "seed_distance_m": float(np.sqrt(d2[seed])),
                 "cells": int(wood.sum()), "area_ha": float(wood.sum()*STEP*STEP/1e4),
                 "bng_bounds_m": [float(east[wood].min()), float(north[wood].min()),
                                  float(east[wood].max()), float(north[wood].max())],
                 "tree_share_mean": float(in_wood(shares["tree"]).mean()),
                 "canopy_valid_share_mean": float(in_wood(chm_valid).mean()),
                 "canopy_height_m_p10_p50_p90": np.nanpercentile(in_wood(chm_m), [10, 50, 90]).tolist()
                 if np.isfinite(in_wood(chm_m)).any() else None,
                 "imagery_years": sorted({round(float(v), 2) for v in in_wood(y0) if np.isfinite(v)} |
                                         {round(float(v), 2) for v in in_wood(y1) if np.isfinite(v)}),
                 "status_cells": {k: int((in_wood(status) == v).sum()) for k, v in
                                  (("measured", canopy.MEASURED), ("corrected", canopy.CORRECTED),
                                   ("unknown", canopy.UNKNOWN))},
                 "correction_m_mean_corrected": float(in_wood(result["correction_m"])[in_wood(status) == canopy.CORRECTED].mean())
                 if (in_wood(status) == canopy.CORRECTED).any() else 0.}

        # Spawn: flattest measured land in the play area, 1-5 cells from the wood, off water and streams.
        near_lake = ndimage.binary_dilation(fields["pilot_lake"] | (wbm != 0), iterations=3)
        eligible = (play & (status == canopy.MEASURED) & ~near_lake & (fields["strahler"] == 0) &
                    (shares["built"] == 0))
        picks = spawn_candidates(fields["slope_deg"], eligible, wood, east, north, near_cells=(1, 5))
        for p in picks:
            p["lon"], p["lat"] = (float(v) for v in tr.transform(p["bng_e"], p["bng_n"], errcheck=True))

        fields.update(dsm_orthometric_m=dsm, ground_orthometric_m=result["ground_m"], geoid_m=undulation,
                      canopy_correction_m=result["correction_m"], canopy_status=status,
                      canopy_unknown_reason=result["unknown_reason"], canopy_height_m=chm_m,
                      canopy_valid_share=chm_valid, tree_share=shares["tree"], built_share=shares["built"],
                      water_share=shares["water"], imagery_year_min=y0, imagery_year_max=y1,
                      water_body_mask=wbm, play=play, holme_wood=wood)
        canopy_inputs = {"sha256": digests, "cover_samples_per_cell": COVER_SUB**2,
                         "canopy_samples_per_cell": CHM_SUB**2, "mask_valid_values": list(mask_valid),
                         "mask_convention_sha256": mask_config_sha,
                         "imagery_date_property": date_key, "elevation_epoch_years": list(DEM_EPOCH),
                         "unknown_date_gap_years": UNKNOWN_GAP, "footprints_in_window": len(feats),
                         "footprints_in_file": total}
        if south:  # recorded only for the two-tile bake, so the one-tile record stays byte-identical
            canopy_inputs["canopy_tiles"] = [[CHM_KEY, MASK_KEY, DATES_KEY],
                                             [SOUTH_CHM_KEY, SOUTH_MASK_KEY, SOUTH_DATES_KEY]]
        record = {"format": "worldforge-analysis", "version": 1, "purpose": "ground-analysis",
                  "inputs": dict(evidence, canopy=canopy_inputs), "crs": "EPSG:27700",
                  "transform_to_wgs84": tr.definition, "extent": [308000, 517000, 316400, 525400],
                  "spacing_m": STEP, "play_centre": lw.CENTRE, "play_half_size_m": lw.PLAY,
                  "layout": "row-major cell centres from NW, columns east, rows south",
                  "routing": "priority flood on corrected ground, mapped water and grid edge as outlets, "
                             "D8 clockwise from N=0, 255 outlet",
                  "initiation_m2": INITIATION, "canopy": dict(summary, alpha_estimate=estimate, alpha_status=ALPHA_STATUS),
                  "hydrology": hydro, "holme_wood": holme, "spawn_candidates": picks}
        nodata = {"canopy_height_m": "NaN", "imagery_year_min": "NaN", "imagery_year_max": "NaN"}
        analysis_sha = al.write_analysis(out/"analysis", fields, record, nodata=nodata)

        notices = list(evidence["notices"])+[COVER_NOTICE, CANOPY_NOTICE]
        pack_evidence = dict(evidence, notices=notices, sha256=dict(evidence["sha256"], **digests))
        correction_record = {"alpha": alpha, "alpha_status": ALPHA_STATUS, "alpha_estimate": estimate,
                             "parameters": summary["parameters"], "cells": summary["cells"],
                             "unknown_reasons": summary["unknown_reasons"], "canopy_inputs": canopy_inputs,
                             "analysis_manifest_sha256": analysis_sha}
        keys = lw.keys_for(exe, tr)
        pack_sha = ground.write_ground(out/"pack", exe, tr, keys, surface, geoid, result["correction_m"],
                                       pack_evidence, correction_record)
    report = {"pack_manifest_sha256": pack_sha, "pack_tiles": len(keys), "analysis_manifest_sha256": analysis_sha,
              "alpha": alpha, "alpha_estimate": estimate, "canopy": summary, "hydrology": hydro,
              "holme_wood": holme, "spawn_candidates": picks, "notices": notices}
    (out/"report.json").write_text(json.dumps(report, indent=1, sort_keys=True)+"\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--south", action="store_true",
                    help="also use the verified D-28 southern canopy tile 031311033; its mask reading must be "
                         "validated on its own and listed in canopy_mask.json")
    a = ap.parse_args()
    out = a.out.resolve()
    if out.exists() or not out.is_relative_to(Path(r"D:\WorldForge\tests").resolve(strict=True)):
        ap.error("use a fresh directory under D:\\WorldForge\\tests")
    rep = run(out, a.exe, date_key=DATE_KEY, south=a.south)
    print(json.dumps({k: rep[k] for k in ("pack_manifest_sha256", "pack_tiles", "analysis_manifest_sha256",
                                          "alpha")}, indent=1))
