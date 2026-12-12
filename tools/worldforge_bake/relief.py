"""M2 section 8.2 terrain classes and the baked side of the section 8.4 relief metrics. Analysis only.

Nothing here changes heights. The classes are a data layer (for materials, any later reconstruction and
gameplay analysis); the lattice metrics describe the baked surface so the EA LiDAR side can be added
when items 5 and 6 exist. Every rule uses only global inputs: GLO-30 derivatives, WorldCover, canopy
height and the derived hydrology.
"""
import numpy as np
from scipy import ndimage

CLASSES = ("water", "channel", "lake_shore", "wet", "rocky", "woodland", "steep", "valley_floor", "rolling")
# Thresholds from M2_PROPOSAL section 8.2 where it gives them (3 deg, 20-35 deg, canopy 3 m, WorldCover
# 60 and 90); the rest are first values, reported with a sensitivity sweep, not tuned against LiDAR.
RULES = {"water_share": .5, "wetland_share": .5, "wet_index": 12., "flat_deg": 3., "valley_hand_m": 5.,
         "steep_deg": 20., "repose_deg": 35., "bare_share": .5, "canopy_m": 3., "tree_share": .5,
         "build_deg": 5., "build_hand_m": 2.}
# Highest priority first where rules overlap; a cell matching none is "rolling".
PRIORITY = ("water", "channel", "lake_shore", "wet", "rocky", "woodland", "steep", "valley_floor")
EIGHT = np.ones((3, 3), bool)


def classify(f, *, initiation_m2, rules=RULES):
    """Class code per cell (index into CLASSES) and the analysis-only construction-suitable mask.
    f holds 2-D arrays: slope_deg, height_above_drainage_m, canopy_height_m (NaN = unknown), tree_share,
    water_share, water_body (bool), bare_share, wetland_share, wetness_index, contributing_area_m2."""
    slope, hand = f["slope_deg"], f["height_above_drainage_m"]
    water = np.asarray(f["water_body"], bool) | (f["water_share"] >= rules["water_share"])
    land = ~water
    stream = land & (f["contributing_area_m2"] >= initiation_m2)
    channel = land & ndimage.binary_dilation(stream, EIGHT)           # the channel and its banks
    shore = land & ndimage.binary_dilation(water, EIGHT)
    wet = land & ((f["wetland_share"] >= rules["wetland_share"]) |
                  ((f["wetness_index"] >= rules["wet_index"]) & (slope < rules["flat_deg"])))
    rocky = land & ((slope > rules["repose_deg"]) |
                    ((slope >= rules["steep_deg"]) & (f["bare_share"] >= rules["bare_share"])))
    canopy = np.nan_to_num(f["canopy_height_m"], nan=0.)
    wood = land & ((canopy > rules["canopy_m"]) | (f["tree_share"] >= rules["tree_share"]))
    steep = land & (slope >= rules["steep_deg"])
    valley = land & (slope < rules["flat_deg"]) & (hand < rules["valley_hand_m"])
    masks = {"water": water, "channel": channel, "lake_shore": shore, "wet": wet, "rocky": rocky,
             "woodland": wood, "steep": steep, "valley_floor": valley}
    code = np.full(np.shape(slope), CLASSES.index("rolling"), np.uint8)
    for name in reversed(PRIORITY):
        code[masks[name]] = CLASSES.index(name)
    build = (land & (slope < rules["build_deg"]) & (hand >= rules["build_hand_m"]) &
             ~wet & ~channel & ~shore & ~rocky)
    return code, build


def class_weights(code, *, spacing, sigma_m):
    """One weight grid per class: the class indicator smoothed by a Gaussian, summing to 1 in every cell.
    The largest change between adjacent cells is at most erf(spacing/(2*sqrt(2)*sigma)), so on a 30 m
    grid sigma_m = 40 keeps every transition at least 72.6 m wide even where two edges meet."""
    s = sigma_m/spacing
    w = np.stack([ndimage.gaussian_filter((code == k).astype(np.float64), s, mode="nearest")
                  for k in range(len(CLASSES))])
    return w/w.sum(axis=0)


def transition_width_m(weights, spacing):
    """1 / the largest weight change per metre between adjacent cells: a straight boundary blended over
    w metres scores about w."""
    g = 0.
    for w in weights:
        dx = np.diff(w, axis=1)[:-1, :]/spacing
        dy = np.diff(w, axis=0)[:, :-1]/spacing
        g = max(g, float(np.hypot(dx, dy).max()))
    return float("inf") if g == 0 else 1./g


def patches(code, *, small_cells):
    """Connected patches (8-neighbour) per class, and the cells in patches smaller than small_cells."""
    out = {}
    for k, name in enumerate(CLASSES):
        lab, n = ndimage.label(code == k, structure=EIGHT)
        if not n:
            continue
        sizes = np.bincount(lab.ravel())[1:]
        out[name] = {"patches": int(n), "cells": int(sizes.sum()), "largest": int(sizes.max()),
                     "cells_in_small_patches": int(sizes[sizes < small_cells].sum())}
    return out


def tri(z):
    """Terrain ruggedness: mean absolute height difference to the 8 neighbours (m); NaN on the edge."""
    z = np.asarray(z, dtype=np.float64)
    out = np.full(z.shape, np.nan)
    c = z[1:-1, 1:-1]
    acc = np.zeros_like(c)
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if dr or dc:
                acc += np.abs(z[1+dr:z.shape[0]-1+dr, 1+dc:z.shape[1]-1+dc]-c)
    out[1:-1, 1:-1] = acc/8.
    return out


def summary(v):
    v = np.asarray(v, dtype=np.float64)
    v = v[np.isfinite(v)]
    if not v.size:
        return None
    p = np.percentile(v, [10, 50, 90, 95, 99])
    return {"n": int(v.size), "mean": float(v.mean()), "rms": float(np.sqrt(np.mean(v*v))), "p10": float(p[0]),
            "p50": float(p[1]), "p90": float(p[2]), "p95": float(p[3]), "p99": float(p[4]), "max": float(v.max())}


def class_stats(code, values, *, spacing, within=None):
    """Per present class: cells, area and a summary of each named value grid."""
    out = {}
    for k, name in enumerate(CLASSES):
        m = code == k
        if within is not None:
            m = m & within
        n = int(m.sum())
        if n:
            out[name] = {"cells": n, "area_ha": n*spacing**2/1e4, **{f: summary(v[m]) for f, v in values.items()}}
    return out


def _chord(p, k, axis):
    a = [slice(None)]*2
    b = [slice(None)]*2
    a[axis], b[axis] = slice(k, None), slice(None, -k)
    return tuple(a), tuple(b), np.linalg.norm(p[tuple(a)]-p[tuple(b)], axis=-1)


def slopes(h, xyz, scale_m):
    """Height change per metre over about scale_m along each lattice axis (axis 1 = i, axis 0 = j),
    using forward differences and the exact chord between the two surface points."""
    out = []
    for axis in (1, 0):
        d = float(np.nanmedian(np.linalg.norm(np.diff(xyz, axis=axis), axis=-1)))
        k = max(1, int(round(scale_m/d)))
        a, b, dist = _chord(xyz, k, axis)
        out.append((h[a]-h[b])/dist)
    return tuple(out)


def walkability(h, xyz):
    """Change of slope per metre between successive lattice steps along each axis (1/m)."""
    out = []
    for axis in (1, 0):
        a, b, dist = _chord(xyz, 1, axis)
        g = (h[a]-h[b])/dist
        a2, b2, _ = _chord(g[..., None], 1, axis)
        mid = (dist[a2]+dist[b2])/2.
        out.append(np.abs(g[a2]-g[b2])/mid)
    return tuple(out)


def lowpass_residual(h, *, spacing, cutoff_m):
    """Height minus a Gaussian low-pass whose half-power wavelength is cutoff_m, and the mask of samples
    far enough from the grid edge (more than the filter's 4-sigma reach) to be unaffected by it."""
    sigma = cutoff_m*np.sqrt(np.log(2.)/4.)/np.pi/spacing    # exp(-2 pi^2 s^2 / L^2) = 1/sqrt(2) at L
    low = ndimage.gaussian_filter(h, sigma, mode="nearest", truncate=4.)
    m = int(np.ceil(4.*sigma))+1
    ok = np.zeros(h.shape, bool)
    ok[m:-m, m:-m] = True
    return h-low, ok & np.isfinite(h)


def spectral_slope(h, spacing, *, band_m, bins=12):
    """Log-log slope of the radially averaged power spectrum between the wavelengths band_m, after
    removing a best-fit plane and applying a Hann window. Steeper than about -6 is at the window's
    leakage limit, so such values mean "almost no power at these wavelengths"."""
    n0, n1 = h.shape
    y, x = np.mgrid[0:n0, 0:n1]
    A = np.column_stack([np.ones(h.size), x.ravel(), y.ravel()])
    coef, *_ = np.linalg.lstsq(A, h.ravel(), rcond=None)
    r = h-(A@coef).reshape(h.shape)
    p = np.abs(np.fft.fft2(r*np.outer(np.hanning(n0), np.hanning(n1))))**2
    k = np.hypot(*np.meshgrid(np.fft.fftfreq(n1, spacing), np.fft.fftfreq(n0, spacing)))
    lo, hi = 1./band_m[1], 1./band_m[0]
    sel = (k >= lo) & (k <= hi)
    edges = np.logspace(np.log10(lo), np.log10(hi), bins+1)
    idx = np.clip(np.digitize(k[sel], edges), 1, bins)
    ks, ps = [], []
    for b in range(1, bins+1):
        m = idx == b
        if m.any():
            ks.append(k[sel][m].mean())
            ps.append(p[sel][m].mean())
    return float(np.polyfit(np.log10(ks), np.log10(np.maximum(ps, 1e-300)), 1)[0])


def _ij(keys):
    keys = np.asarray(keys, dtype=np.uint64)
    face = keys >> np.uint64(61)
    level = (keys >> np.uint64(56)) & np.uint64(31)
    if keys.size == 0 or np.any(level != 23):
        raise ValueError("expected level-23 lattice samples")
    i = ((keys >> np.uint64(28)) & np.uint64((1 << 28)-1)).astype(np.int64)
    j = (keys & np.uint64((1 << 28)-1)).astype(np.int64)
    return int(face[0]), face, i, j


def extent(key_batches):
    """Origin (i0, j0) and grid shape (rows j, columns i) covering every batch of sample keys."""
    faces, lo, hi = set(), [np.inf, np.inf], [-np.inf, -np.inf]
    for keys in key_batches:
        f0, face, i, j = _ij(keys)
        faces.update(np.unique(face).tolist())
        lo = [min(lo[0], i.min()), min(lo[1], j.min())]
        hi = [max(hi[0], i.max()), max(hi[1], j.max())]
    if len(faces) != 1:
        raise ValueError("lattice samples span more than one cube face")
    return (int(lo[0]), int(lo[1])), (int(hi[1]-lo[1]+1), int(hi[0]-lo[0]+1))


def place(grid, origin, keys, values):
    """Write one batch of samples into grid (row j - j0, column i - i0). A sample already placed (a shared
    tile border) must carry exactly the same value, or the batch is refused."""
    _, _, i, j = _ij(keys)
    values = np.asarray(values, dtype=grid.dtype)
    if len(values) != len(i):
        raise ValueError("one value per sample")
    r, c = j-origin[1], i-origin[0]
    old = grid[r, c]
    seen = ~np.isnan(old) if old.ndim == 1 else ~np.isnan(old).any(axis=-1)
    if not np.array_equal(old[seen], values[seen]):
        raise ValueError("a repeated lattice sample carries different values")
    grid[r, c] = values
    if not np.array_equal(grid[r, c], values):
        raise ValueError("a repeated lattice sample carries different values")


def mosaic(keys, values):
    """Place level-23 lattice samples on one grid by their canonical (i, j): row j - j0, column i - i0.
    Values may carry trailing dimensions. Repeated keys (tile borders) must carry identical values."""
    values = np.asarray(values, dtype=np.float64)
    origin, shape = extent([keys])
    grid = np.full(shape + values.shape[1:], np.nan)
    place(grid, origin, keys, values)
    return grid, origin
