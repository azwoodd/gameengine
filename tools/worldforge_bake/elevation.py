"""WP2 local sampling primitives. Inputs must already be windowed and datum-checked.

Use source halos before sampling. A window may contain unknown data outside the
kernel. Missing support inside any kernel fails explicitly instead of treating
missing elevations as zero. No clipping, drainage conditioning or canopy guesses.
"""
import numpy as np


def lon_lat(surface_xyz):
    """Geodetic degrees from the bridge's h=0 ECEF points only."""
    xyz = np.asarray(surface_xyz, dtype=np.float64)
    if xyz.ndim != 2 or xyz.shape[1] != 3 or not np.isfinite(xyz).all():
        raise ValueError("expected finite ECEF triples")
    x, y, z = xyz.T
    a = 6378137.0
    b = a * (1.0 - 1.0 / 298.257223563)
    rho = np.hypot(x, y)
    if np.any(np.abs(np.hypot(rho/a, z/b)-1) > 1e-9):
        raise ValueError("use the ellipsoid foot point")
    return np.degrees(np.arctan2(y, x)), np.degrees(np.arctan2(z*(a/b)**2, rho))


def _weights(t):
    # Cardinal cubic convolution with tension 1/2. Exact on source samples.
    return (-0.5*t*(1-t)**2, 1-2.5*t*t+1.5*t**3, 0.5*t+2*t*t-1.5*t**3,
            -0.5*t*t*(1-t))


class GeographicWindow:
    """An axis-aligned, continuous raster in lon/lat degrees with corner affine."""
    def __init__(self, values, transform, datum):
        if datum not in ("EGM2008 orthometric m", "EGM2008 undulation m"):
            raise ValueError("unsupported quantity")
        self.datum = datum
        self.data = np.ma.asarray(values, dtype=np.float64).filled(np.nan)
        if self.data.ndim != 2 or min(self.data.shape) < 4:
            raise ValueError("insufficient raster extent")
        if (transform.b != 0 or transform.d != 0 or transform.a <= 0 or transform.e >= 0 or
                not np.isfinite(tuple(transform)).all()):
            raise ValueError("expected north-up geographic grid")
        self.transform = transform

    def sample(self, lon, lat):
        t = self.transform
        lon, lat = np.broadcast_arrays(np.asarray(lon, dtype=float), np.asarray(lat, dtype=float))
        if not np.isfinite(lon).all() or not np.isfinite(lat).all():
            raise ValueError("invalid geographic address")
        # GDAL's geotransform is corner based, even for PixelIsPoint after normalisation.
        u, v = (lon-t.c)/t.a-0.5, (lat-t.f)/t.e-0.5
        if np.any((u < 1) | (u >= self.data.shape[1]-2) | (v < 1) | (v >= self.data.shape[0]-2)):
            raise ValueError("incomplete interpolation halo")
        i, j = np.floor(u).astype(np.int64), np.floor(v).astype(np.int64)
        wx, wy = _weights(u-i), _weights(v-j)
        out = np.zeros_like(u)
        for y in range(4):
            for x in range(4):
                out += self.data[j+y-1, i+x-1] * wx[x] * wy[y]
        if not np.isfinite(out).all():
            raise ValueError("nodata inside interpolation support")
        return out


def corrected_mm(surface, geoid, xyz, *, lower_m=None):
    """Apply h=H+N once. No vertical adjustment is applied to an existing ellipsoid height.
    An optional nonnegative ground correction (metres, per point) is subtracted before rounding."""
    if (surface.datum, geoid.datum) != ("EGM2008 orthometric m", "EGM2008 undulation m"):
        raise ValueError("incorrect height quantities")
    lon, lat = lon_lat(xyz)
    h = surface.sample(lon, lat) + geoid.sample(lon, lat)
    if lower_m is not None:
        lower = np.asarray(lower_m, dtype=np.float64)
        if lower.shape != h.shape or not np.isfinite(lower).all() or (lower < 0).any():
            raise ValueError("invalid ground correction")
        h = h - lower
    mm = np.rint(h*1000)
    if not np.isfinite(mm).all() or np.any((mm < -(2**31)) | (mm >= 2**31)):
        raise ValueError("invalid millimetre heights")
    return mm.astype("<i4")
