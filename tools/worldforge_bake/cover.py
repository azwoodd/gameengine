"""WP4 point sampling of large rasters and per-cell aggregation on the analysis grid.

Rasters are read in bounded row bands, never whole. A point takes the value of the pixel that
contains it (no interpolation), so categorical classes stay categorical. Nodata is reported per
point and never filled. Callers decide what an unsupported sample means.
"""
import numpy as np
import pyproj
from rasterio.windows import Window


def _to_source(src, lon, lat):
    if src.crs is None:
        raise ValueError("raster has no CRS")
    if src.crs.to_epsg() == 4326:
        return lon, lat
    mapper = pyproj.Transformer.from_crs(4326, src.crs, always_xy=True, allow_ballpark=False)
    return mapper.transform(lon, lat, errcheck=True)


def sample_points(src, lon, lat, *, band_rows=512, max_window=1 << 25, outside="error", grid=None):
    """Value and validity of the containing pixel at each WGS84 point. By default all points must be
    inside; with outside="invalid" a point beyond the raster is reported invalid (value 0).
    grid: a reference raster whose CRS and transform locate the pixels, for an ungeoreferenced src of
    exactly the same size (a GDAL .msk sidecar); values are still read from src."""
    ref = src if grid is None else grid
    if grid is not None and (grid.width, grid.height) != (src.width, src.height):
        raise ValueError("grid reference differs in size from the sampled raster")
    t = ref.transform
    if src.count != 1 or t.b != 0 or t.d != 0 or t.a <= 0 or t.e >= 0:
        raise ValueError("expected a single-band north-up raster")
    if band_rows < 1:
        raise ValueError("band_rows must be positive")
    if outside not in ("error", "invalid"):
        raise ValueError("outside must be 'error' or 'invalid'")
    lon, lat = np.broadcast_arrays(np.asarray(lon, dtype=np.float64), np.asarray(lat, dtype=np.float64))
    if not (np.isfinite(lon).all() and np.isfinite(lat).all()):
        raise ValueError("points must be finite")
    x, y = (np.asarray(v, dtype=np.float64) for v in _to_source(ref, lon.ravel(), lat.ravel()))
    col = np.floor((x - t.c) / t.a).astype(np.int64)
    row = np.floor((y - t.f) / t.e).astype(np.int64)
    inside = (col >= 0) & (row >= 0) & (col < src.width) & (row < src.height)
    if outside == "error" and not inside.all():
        raise ValueError("sample point outside raster")
    values = np.zeros(col.shape, dtype=src.dtypes[0])
    valid = np.zeros(col.shape, dtype=bool)
    band = row // band_rows
    for b in np.unique(band[inside]):
        sel = np.flatnonzero(inside & (band == b))
        r0 = int(b) * band_rows
        height = min(band_rows, src.height - r0)
        c0, c1 = int(col[sel].min()), int(col[sel].max()) + 1
        if (c1 - c0) * height > max_window:
            raise ValueError("sampling window too large; use smaller row bands")
        data = src.read(1, window=Window(c0, r0, c1 - c0, height), masked=True)
        r, c = row[sel] - r0, col[sel] - c0
        values[sel] = np.ma.getdata(data)[r, c]
        valid[sel] = ~np.ma.getmaskarray(data)[r, c]
    return values.reshape(lon.shape), valid.reshape(lon.shape)


def cell_points(east, north, *, step, sub):
    """sub x sub sample positions inside each cell, rows from north to south, columns west to east."""
    east, north = np.asarray(east, dtype=np.float64), np.asarray(north, dtype=np.float64)
    if east.shape != north.shape or not isinstance(sub, int) or sub < 1 or not step > 0:
        raise ValueError("expected matching cell centres, a positive step and sub >= 1")
    offset = ((np.arange(sub) + .5) / sub - .5) * step
    de = np.tile(offset, sub)
    dn = np.repeat(-offset, sub)
    return east[..., None] + de, north[..., None] + dn


def class_fractions(values, valid, groups, *, known=None):
    """Share of each cell's samples (last axis) in each named class group. Any nodata sample fails."""
    values, valid = np.asarray(values), np.asarray(valid, dtype=bool)
    if values.shape != valid.shape or values.ndim < 1 or values.shape[-1] < 1:
        raise ValueError("expected matching sample arrays")
    if not valid.all():
        raise ValueError("nodata sample inside an analysis cell")
    if known is not None and not np.isin(values, known).all():
        raise ValueError("unknown class code in samples")
    k = values.shape[-1]
    return {name: np.isin(values, codes).sum(axis=-1) / k for name, codes in groups.items()}


def mean_valid(values, valid):
    """Mean over valid samples (NaN where none) and the valid share of each cell's samples."""
    values, valid = np.asarray(values, dtype=np.float64), np.asarray(valid, dtype=bool)
    if values.shape != valid.shape or values.ndim < 1 or values.shape[-1] < 1:
        raise ValueError("expected matching sample arrays")
    if not np.isfinite(values[valid]).all():
        raise ValueError("a valid sample must be finite")
    count = valid.sum(axis=-1)
    total = np.where(valid, values, 0.).sum(axis=-1)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = np.where(count > 0, total / np.maximum(count, 1), np.nan)
    return mean, count / values.shape[-1]
