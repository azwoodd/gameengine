"""WP4 canopy correction on the 30 m analysis grid.

GLO-30 is an X-band radar surface model: over woodland it sits part of the way up the canopy.
For woody cells the ground estimate is  ground = DSM - alpha * canopy_height,  where alpha is one
global penetration constant (M2 proposal 8.3). Alpha is a caller argument, never a hidden default:
it stays provisional until it has been calibrated against EA DSM - DTM at Holme Wood.

Nothing is invented. A cell whose correction cannot be trusted keeps its DSM height and is marked
UNKNOWN with explicit reason bits, so later stages and reviewers can see exactly where the
corrected ground is not supported by the data:
  CANOPY_INVALID  woody cover but too few valid canopy-height pixels
  BUILT           enough built-up cover that the DSM includes buildings this model cannot remove
  DATE_GAP        canopy imagery too far from the elevation epoch (felling or growth since)
  OUTLIER         the correction would exceed the plausible bound
Water cells keep the measured surface (the lake level comes from the DSM itself).

Inputs are per-cell aggregates on one grid: canopy_m is the mean height of valid canopy pixels,
canopy_valid and the *_fraction arrays are area fractions in [0, 1], and date_gap_years is
|canopy imagery date - elevation epoch| (pass a large value when the imagery date is unknown).
"""
import numpy as np

MEASURED, CORRECTED, UNKNOWN = 0, 1, 2
CANOPY_INVALID, BUILT, DATE_GAP, OUTLIER = 1, 2, 4, 8
REASONS = {"canopy_invalid": CANOPY_INVALID, "built": BUILT, "date_gap": DATE_GAP, "outlier": OUTLIER}

# Thresholds recorded in every bake manifest. Tuned in WP4; changing one changes the bake.
DEFAULTS = {
    "tree_fraction_min": .5,     # WorldCover class 10 share that makes a cell woody
    "canopy_height_min_m": 3.,   # or valid canopy at least this tall (M2 proposal 8.2 woodland rule)
    "canopy_valid_min": .5,      # share of valid canopy pixels needed to trust the cell mean
    "built_fraction_max": .25,   # built-up share above which the DSM cannot be corrected here
    "water_fraction_min": .5,    # water share that keeps the measured surface
    "date_gap_max_years": 5.,
    "correction_max_m": 30.,
}


def estimate_alpha(dsm, canopy_m, woody, open_ground, *, window=7, min_open=12, min_canopy_m=8., min_cells=30):
    """Penetration fraction from the DSM itself, using global inputs only.

    For each woody cell with tall valid canopy and enough open measured ground inside a window x window
    neighbourhood, fit a plane to the open-ground DSM and take (DSM - plane) / canopy at the cell.
    Returns the median, the interquartile range and the number of cells. Edge canopy is often sparser
    than the interior and one-sided plane fits extrapolate, so this is a provisional estimate to be
    checked against EA DSM - DTM, not a calibration."""
    dsm = np.asarray(dsm, dtype=np.float64)
    chm = np.asarray(canopy_m, dtype=np.float64)
    woody, open_ground = np.asarray(woody, dtype=bool), np.asarray(open_ground, dtype=bool)
    if len({dsm.shape, chm.shape, woody.shape, open_ground.shape}) != 1 or dsm.ndim != 2:
        raise ValueError("alpha inputs must share one 2-D grid")
    if window < 3 or window % 2 == 0:
        raise ValueError("window must be odd and at least 3")
    h = window//2
    yy, xx = np.mgrid[-h:h+1, -h:h+1]
    with np.errstate(invalid="ignore"):
        tall = woody & np.isfinite(chm) & (chm >= min_canopy_m)
    rows, cols = dsm.shape
    ratios = []
    for r, c in zip(*np.nonzero(tall)):
        if r < h or c < h or r >= rows-h or c >= cols-h:
            continue
        sel = open_ground[r-h:r+h+1, c-h:c+h+1]
        n = int(sel.sum())
        if n < min_open:
            continue
        z = dsm[r-h:r+h+1, c-h:c+h+1][sel]
        if not np.isfinite(z).all():
            continue
        a = np.column_stack([np.ones(n), xx[sel], yy[sel]])
        coef, _, rank, _ = np.linalg.lstsq(a, z, rcond=None)
        if rank < 3:
            continue
        ratios.append((dsm[r, c]-coef[0])/chm[r, c])
    if len(ratios) < min_cells:
        raise ValueError(f"too few woodland edge cells to estimate alpha ({len(ratios)})")
    q = np.percentile(ratios, [25, 50, 75])
    return {"alpha": float(q[1]), "iqr": [float(q[0]), float(q[2])], "cells": len(ratios),
            "method": "median of (DSM - plane through open-ground DSM in the window) / canopy at woody cells",
            "window_cells": window, "min_open": min_open, "min_canopy_m": min_canopy_m}


def interpolate_grid(grid, east0, north0, step, east, north):
    """Cardinal cubic convolution of a north-up cell-centre grid (row 0 at north0, column 0 at east0),
    clamped to the range of each point's 4x4 support. Exact at nodes and on planes; no new extremes."""
    from elevation import _weights  # the same kernel the DSM uses
    g = np.asarray(grid, dtype=np.float64)
    if g.ndim != 2 or min(g.shape) < 4 or not step > 0:
        raise ValueError("expected a 2-D grid of at least 4x4 cells and a positive step")
    east, north = np.broadcast_arrays(np.asarray(east, dtype=np.float64), np.asarray(north, dtype=np.float64))
    u, v = (east-east0)/step, (north0-north)/step
    if not (np.isfinite(u).all() and np.isfinite(v).all()) or np.any(
            (u < 1) | (u >= g.shape[1]-2) | (v < 1) | (v >= g.shape[0]-2)):
        raise ValueError("incomplete interpolation halo")
    i, j = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
    wx, wy = _weights(u-i), _weights(v-j)
    out = np.zeros(u.shape)
    lo = np.full(u.shape, np.inf)
    hi = np.full(u.shape, -np.inf)
    for y in range(4):
        for x in range(4):
            s = g[j+y-1, i+x-1]
            out += s*wx[x]*wy[y]
            lo, hi = np.minimum(lo, s), np.maximum(hi, s)
    if not (np.isfinite(out).all() and np.isfinite(lo).all() and np.isfinite(hi).all()):
        raise ValueError("nodata inside interpolation support")
    return np.clip(out, lo, hi)


def _fraction(name, a):
    if not (np.isfinite(a).all() and (a >= 0).all() and (a <= 1).all()):
        raise ValueError(f"{name} must be a finite fraction in [0, 1]")


def correct(dsm_m, canopy_m, canopy_valid, tree_fraction, built_fraction, water_fraction, date_gap_years,
            *, alpha, params=None):
    """Return ({ground_m, correction_m, status, unknown_reason}, summary). Inputs are not modified."""
    p = dict(DEFAULTS) if params is None else dict(params)
    if set(p) != set(DEFAULTS):
        raise ValueError("canopy parameters must name exactly the recorded thresholds")
    if not (np.isfinite(alpha) and 0 <= alpha <= 1):
        raise ValueError("alpha must be a penetration fraction in [0, 1]")
    arrays = [np.array(a, dtype=np.float64, order="C") for a in
              (dsm_m, canopy_m, canopy_valid, tree_fraction, built_fraction, water_fraction, date_gap_years)]
    if len({a.shape for a in arrays}) != 1:
        raise ValueError("all canopy inputs must share one grid")
    dsm, chm, valid, tree, built, water, gap = arrays
    if not np.isfinite(dsm).all():
        raise ValueError("DSM must be finite everywhere")
    for name, a in (("canopy_valid", valid), ("tree_fraction", tree), ("built_fraction", built),
                    ("water_fraction", water)):
        _fraction(name, a)
    if not (np.isfinite(gap).all() and (gap >= 0).all()):
        raise ValueError("date_gap_years must be finite and nonnegative")
    trusted = valid >= p["canopy_valid_min"]
    if not (np.isfinite(chm[trusted]).all() and (chm[trusted] >= 0).all()):
        raise ValueError("a valid canopy height must be a nonnegative number")

    water_cell = water >= p["water_fraction_min"]
    woody = ~water_cell & ((tree >= p["tree_fraction_min"]) |
                           (trusted & (np.where(trusted, chm, 0.) >= p["canopy_height_min_m"])))
    correction = np.where(woody & trusted, alpha*np.where(trusted, chm, 0.), 0.)
    reason = np.zeros(dsm.shape, dtype=np.uint8)
    reason |= np.where(built > p["built_fraction_max"], BUILT, 0).astype(np.uint8)
    reason |= np.where(woody & ~trusted, CANOPY_INVALID, 0).astype(np.uint8)
    reason |= np.where(woody & (gap > p["date_gap_max_years"]), DATE_GAP, 0).astype(np.uint8)
    reason |= np.where(woody & trusted & (correction > p["correction_max_m"]), OUTLIER, 0).astype(np.uint8)
    status = np.where(reason != 0, UNKNOWN, np.where(woody, CORRECTED, MEASURED)).astype(np.uint8)
    correction = np.where(status == CORRECTED, correction, 0.)
    corrected = status == CORRECTED
    summary = {
        "alpha": float(alpha),
        "parameters": p,
        "cells": {"measured": int((status == MEASURED).sum()), "corrected": int(corrected.sum()),
                  "unknown": int((status == UNKNOWN).sum())},
        "unknown_reasons": {k: int(((reason & bit) != 0).sum()) for k, bit in REASONS.items()},
        "correction_m": {"max": float(correction.max()) if correction.size else 0.,
                         "mean_corrected": float(correction[corrected].mean()) if corrected.any() else 0.},
    }
    return {"ground_m": dsm-correction, "correction_m": correction, "status": status,
            "unknown_reason": reason}, summary
