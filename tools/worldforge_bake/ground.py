"""WP4 production ground: canopy-corrected ellipsoid heights on the canonical lattice.

h = H(GLO-30 DSM, cubic) + N(EGM2008, cubic) - c, where c is the canopy correction from the
30 m BNG analysis grid (canopy.correct), interpolated by clamped cubic convolution. Cells whose
correction is not supported by data carry c = 0 and stay explicit UNKNOWN in the analysis output.
The lake keeps its measured surface. No reconstruction, no infrastructure, no UK validation data.
"""
import numpy as np
import pyproj
from pyproj.enums import TransformDirection
import rasterio

import canopy
import cover
from elevation import corrected_mm, lon_lat
import loweswater as lw
import pack

STEP = 30.
CELLS = int(round(2*lw.ANALYSIS/STEP))
# Centre of the north-west cell. Rows run south, columns east (as analyse_loweswater).
ORIGIN = (lw.ANALYSIS_CENTRE[0]-lw.ANALYSIS+STEP/2, lw.ANALYSIS_CENTRE[1]+lw.ANALYSIS-STEP/2)


WORLDCOVER = (10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 100)
COVER_GROUPS = {"tree": (10,), "built": (50,), "water": (80,)}


def cover_shares(path, tr, east, north, *, sub=6):
    """Tree, built-up and water shares of each 30 m cell from an ESA WorldCover tile, row by row."""
    east, north = np.asarray(east, dtype=np.float64), np.asarray(north, dtype=np.float64)
    with rasterio.open(path, driver="GTiff") as src:
        if (src.crs is None or src.crs.to_epsg() != 4326 or src.count != 1 or src.dtypes[0] != "uint8" or
                src.nodata != 0):
            raise ValueError("expected an ESA WorldCover tile (EPSG:4326, uint8, nodata 0)")
        out = {k: np.zeros(east.shape) for k in COVER_GROUPS}
        for r in range(east.shape[0]):
            pe, pn = cover.cell_points(east[r], north[r], step=STEP, sub=sub)
            lon, lat = tr.transform(pe, pn, errcheck=True)
            values, valid = cover.sample_points(src, lon, lat)
            shares = cover.class_fractions(values, valid, COVER_GROUPS, known=WORLDCOVER)
            for k in out:
                out[k][r] = shares[k]
    return out


def analysis_centres():
    offsets = np.arange(-lw.ANALYSIS+STEP/2, lw.ANALYSIS, STEP)
    return np.meshgrid(lw.ANALYSIS_CENTRE[0]+offsets, lw.ANALYSIS_CENTRE[1]-offsets)


def write_ground(out, exe, tr, keys, surface, geoid, correction, evidence, record):
    """Publish the production pack. The correction grid digest and parameters enter the manifest."""
    correction = np.asarray(correction, dtype=np.float64)
    if (correction.shape != (CELLS, CELLS) or not np.isfinite(correction).all() or
            (correction < 0).any()):
        raise ValueError("invalid canopy correction grid")
    grid = {"origin_bng_m": list(ORIGIN), "step_m": STEP, "cells": CELLS,
            "layout": "row-major cell centres from NW, columns east, rows south",
            "sha256": pack.digest(correction.astype("<f8").tobytes())}
    recipe = {"recipe": "loweswater-wp4-ground-v1", "inputs": evidence,
              "height": "GLO-30 DSM H + EGM2008 N once, cardinal cubic, minus canopy correction, nearest even mm",
              "corrections": [dict(record, name="canopy", grid=grid,
                                   interpolation="cardinal cubic on the BNG grid, clamped to the local 4x4 range")],
              "reconstruction": False,
              "bng_centre_m": lw.CENTRE, "half_side_m": lw.PLAY, "blend_m": lw.BAND,
              "blend": "product of axis smoothsteps", "projection": tr.definition,
              "versions": {"numpy": np.__version__, "proj": pyproj.proj_version_str,
                           "rasterio": rasterio.__version__, "gdal": rasterio.__gdal_version__}}

    def evaluate(block):
        xyz = np.frombuffer(block, dtype=lw.SAMPLES)["xyz"]
        lon, lat = lon_lat(xyz)
        e, n = tr.transform(lon, lat, direction=TransformDirection.INVERSE, errcheck=True)
        lower = canopy.interpolate_grid(correction, ORIGIN[0], ORIGIN[1], STEP, e, n)
        return corrected_mm(surface, geoid, xyz, lower_m=lower).tobytes(), lw.blend_u16(e, n).tobytes()

    return pack.write_tiles(out, exe, keys, evaluate, recipe, purpose="production")
