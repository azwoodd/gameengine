"""WP4 ground bake driver (glue). See ground.py for the pack and canopy.py for the correction."""
from datetime import date

import numpy as np
import rasterio
from rasterio import features as rfeatures
from rasterio.transform import from_origin
from scipy import ndimage

import canopy
import cover
from drainage import drainage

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
    fields = drainage(np.where(lake, level, z), wbm != 0, STEP, INITIATION)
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
    a = np.asarray(coords, dtype=np.float64)
    if a.ndim == 2:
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


def canopy_samples(chm_path, mask_path, to_lonlat, east, north, *, step, sub, mask_valid):
    """Mean canopy height over valid samples and the valid share of each cell. A sample is valid when
    the canopy raster has data there and the same-grid quality mask holds one of mask_valid. Cells
    without any valid sample get NaN height and zero share (explicit unknown, never filled).
    Sibling files are not auto-attached: the mask is applied here, explicitly. Points beyond the tile
    are invalid samples (the D-28 southern gap stays explicit)."""
    east, north = np.asarray(east, dtype=np.float64), np.asarray(north, dtype=np.float64)
    height = np.full(east.shape, np.nan)
    share = np.zeros(east.shape)
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_PAM_ENABLED="NO"):
        with rasterio.open(chm_path, driver="GTiff") as chm, rasterio.open(mask_path, driver="GTiff") as msk:
            if (msk.count != 1 or msk.crs != chm.crs or msk.transform != chm.transform or
                    (msk.width, msk.height) != (chm.width, chm.height)):
                raise ValueError("quality mask grid differs from the canopy raster")
            for r in range(east.shape[0]):
                pe, pn = cover.cell_points(east[r], north[r], step=step, sub=sub)
                lon, lat = to_lonlat(pe, pn)
                values, ok = cover.sample_points(chm, lon, lat, outside="invalid")
                flags, flag_ok = cover.sample_points(msk, lon, lat, outside="invalid")
                values = values.astype(np.float64)
                valid = ok & flag_ok & np.isin(flags, mask_valid) & np.isfinite(values)
                height[r], share[r] = cover.mean_valid(np.where(valid, values, 0.), valid)
    return height, share
