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
