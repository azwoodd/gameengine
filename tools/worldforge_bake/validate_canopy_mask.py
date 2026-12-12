"""Empirical check of how a Meta/WRI canopy tile's quality-mask sidecar (.tif.msk) should be read.

  python -I -B tools/worldforge_bake/validate_canopy_mask.py --tile 031311031
      --out D:/WorldForge/tests/<new>.json        (under scripts/guard.py)

Two readings are tested against ESA WorldCover 2021, a map made independently of the canopy data:
  zero_valid      0 marks a valid canopy pixel (what the item 4 inspection suggested);
  gdal_255_valid  GDAL's convention (RFC 15): 0 marks no data, 255 marks valid.
A reading is supported only when the pixels it calls valid behave like canopy-height data at known
woodland (WorldCover 10), open ground (30 grassland, 40 cropland, 60 bare or sparse) and water (80):
they must cover those places, woods must be tall, open ground and water low, and woods clearly
taller than open ground. The criteria below were fixed before any real tile was assessed. Each tile
is assessed on its own. EA LiDAR is not used: items 5 and 6 are not acquired.

Read-only. The result goes to tools/worldforge_bake/canopy_mask.json only by a reviewed commit.
"""
import argparse
from contextlib import ExitStack
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # run as a script under python -I
import numpy as np
import pyproj
import rasterio
from rasterio.windows import Window, from_bounds, intersect

import bake_ground as bg

COVER_CODES = (10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 100)
COVER_LABELS = tuple(str(c) for c in COVER_CODES) + ("none", "unknown")
MASK_LABELS = ("0", "255", "other")
_COVER = np.full(256, len(COVER_CODES)+1, dtype=np.int64)   # any other code: "unknown"
_COVER[0] = len(COVER_CODES)                                 # beyond the cover map or its nodata: "none"
for _i, _c in enumerate(COVER_CODES):
    _COVER[_c] = _i
_MASK = np.full(256, 2, dtype=np.int64)
_MASK[0], _MASK[255] = 0, 1

GROUPS = {"woodland": (10,), "open": (30, 40, 60), "water": (80,)}
READINGS = bg.MASK_READINGS
# Fixed before the first real tile was assessed (2026-12-12). Canopy heights are whole metres.
CRITERIA = {"min_samples": 1000,            # valid samples needed in each group
            "coverage_min": .9,             # valid share of each group's samples
            "woodland_ge_3m_min": .4,       # share of woodland samples with canopy >= 3 m
            "open_ge_3m_max": .15,          # the same share on open ground
            "woodland_to_open_min": 4.,     # woodland share >= 4 x the open-ground share
            "water_p50_max_m": 1}           # median canopy over water


def empty_counts():
    """Sample counts by mask value (0, 255, other), WorldCover class and canopy metre (0..255)."""
    return np.zeros((len(MASK_LABELS), len(COVER_LABELS), 256), dtype=np.int64)


def mask_bin(value):
    return int(_MASK[value])


def cover_bin(code):
    return int(_COVER[code])


def tabulate(chm, mask, cover, counts):
    """Add samples (equal-shaped uint8 arrays: canopy metres, mask value, cover code) to counts."""
    arrays = [np.asarray(a) for a in (chm, mask, cover)]
    for name, a in zip(("canopy", "mask", "cover"), arrays):
        if a.dtype != np.uint8:
            raise ValueError(f"{name} samples must be uint8 (canopy in whole metres)")
    if not arrays[0].shape == arrays[1].shape == arrays[2].shape:
        raise ValueError("sample arrays differ in shape")
    chm, mask, cover = (a.ravel() for a in arrays)
    key = (_MASK[mask]*len(COVER_LABELS) + _COVER[cover])*256 + chm
    counts += np.bincount(key, minlength=counts.size).reshape(counts.shape)
    return counts


def _stats(hist):
    n = int(hist.sum())
    if n == 0:
        return {"samples": 0, "mean_m": None, "p50_m": None, "p90_m": None, "share_ge_3m": None, "share_zero": None}
    cum = np.cumsum(hist)
    pct = lambda q: int(np.searchsorted(cum, q*n))
    return {"samples": n, "mean_m": float((hist*np.arange(hist.size)).sum()/n), "p50_m": pct(.5), "p90_m": pct(.9),
            "share_ge_3m": float(hist[3:].sum()/n), "share_zero": float(hist[0]/n)}


def assess(counts, valid_values, criteria=CRITERIA):
    """Whether reading the mask values in valid_values as valid gives canopy-like data."""
    values = tuple(int(v) for v in valid_values)
    if not values or any(v not in (0, 255) for v in values):
        raise ValueError("only mask values 0 and 255 can be read as valid")
    keep = np.zeros(len(MASK_LABELS), dtype=bool)
    keep[[mask_bin(v) for v in values]] = True
    groups = {}
    for name, codes in GROUPS.items():
        bins = [cover_bin(c) for c in codes]
        every = counts[:, bins, :].sum(axis=(0, 1))
        valid = counts[keep][:, bins, :].sum(axis=(0, 1))
        s = _stats(valid)
        total = int(every.sum())
        groups[name] = dict(cover_codes=list(codes), samples=total, valid=s.pop("samples"),
                            coverage=(float(valid.sum()/total) if total else None), **s,
                            excluded=_stats(every-valid))
    c = criteria
    enough = {k: g["valid"] >= c["min_samples"] for k, g in groups.items()}
    w, o, wt = groups["woodland"], groups["open"], groups["water"]
    checks = {f"{k}_samples": enough[k] for k in groups}
    checks.update({f"{k}_coverage": enough[k] and g["coverage"] >= c["coverage_min"] for k, g in groups.items()})
    checks["woodland_canopy"] = enough["woodland"] and w["share_ge_3m"] >= c["woodland_ge_3m_min"]
    checks["open_canopy"] = enough["open"] and o["share_ge_3m"] <= c["open_ge_3m_max"]
    checks["woodland_to_open"] = (enough["woodland"] and enough["open"] and
                                  w["share_ge_3m"] >= c["woodland_to_open_min"]*o["share_ge_3m"])
    checks["water_canopy"] = enough["water"] and wt["p50_m"] <= c["water_p50_max_m"]
    failed = [k for k, ok in checks.items() if not ok]
    return {"valid_values": list(values), "groups": groups, "checks": checks, "failed": failed,
            "supported": not failed}


def compare(counts):
    """Both readings on one set of samples, the verdict and the samples by mask value and class."""
    readings = {name: assess(counts, values) for name, values in READINGS.items()}
    supported = [name for name, r in readings.items() if r["supported"]]
    return {"criteria": CRITERIA, "readings": readings,
            "verdict": supported[0] if len(supported) == 1 else "inconclusive",
            "samples_by_mask_and_cover": {m: {c: int(counts[i, j].sum()) for j, c in enumerate(COVER_LABELS)
                                              if counts[i, j].sum()} for i, m in enumerate(MASK_LABELS)},
            "canopy_by_mask": {m: _stats(counts[i].sum(axis=0)) for i, m in enumerate(MASK_LABELS)}}


def tabulate_window(chm_path, mask_path, cover_path, *, bounds=None, stride=1, band_rows=512, max_window=1 << 26):
    """Counts for every stride-th pixel (rows and columns) of an EPSG:3857 canopy tile, inside bounds
    (left, bottom, right, top in EPSG:3857) if given, where the cover map has a pixel. The mask is
    read pixel for pixel with the canopy (a GDAL .msk sidecar, checked as the bake checks it). The
    cover class is that of the cover pixel containing the canopy pixel centre."""
    if stride < 1 or band_rows < 1:
        raise ValueError("stride and band_rows must be positive")
    counts = empty_counts()
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_PAM_ENABLED="NO"), ExitStack() as stack:
        chm, msk, _ = bg._open_tile(chm_path, mask_path, stack)
        cover = stack.enter_context(rasterio.open(cover_path, driver="GTiff"))
        if chm.crs is None or chm.crs.to_epsg() != 3857 or chm.dtypes[0] != "uint8" or msk.dtypes[0] != "uint8":
            raise ValueError("expected a uint8 EPSG:3857 canopy tile and a uint8 mask")
        if cover.crs is None or cover.crs.to_epsg() != 4326 or cover.count != 1 or cover.dtypes[0] != "uint8":
            raise ValueError("expected a uint8 EPSG:4326 cover map")
        t, ct = chm.transform, cover.transform
        if t.b or t.d or t.a <= 0 or t.e >= 0 or ct.b or ct.d or ct.a <= 0 or ct.e >= 0:
            raise ValueError("expected north-up rasters")
        whole = Window(0, 0, chm.width, chm.height)
        win = whole
        if bounds is not None:
            site = from_bounds(*bounds, transform=t).round_offsets().round_lengths()
            if not intersect(site, whole):
                return counts               # the site lies wholly in another tile: no samples here
            win = site.intersection(whole)
        rows = np.arange(int(win.row_off), int(win.row_off+win.height), stride)
        cols = np.arange(int(win.col_off), int(win.col_off+win.width), stride)
        xs, ys = t.c+(cols+.5)*t.a, t.f+(rows+.5)*t.e
        # Web Mercator is separable: longitude depends on x only, latitude on y only. Checked here.
        to_ll = pyproj.Transformer.from_crs(3857, 4326, always_xy=True)
        lon = np.asarray(to_ll.transform(xs, np.full(xs.shape, ys[0]))[0])
        lat = np.asarray(to_ll.transform(np.full(ys.shape, xs[0]), ys)[1])
        for i, j in ((0, 0), (0, -1), (-1, 0), (-1, -1)):
            lo, la = to_ll.transform(xs[j], ys[i])
            if abs(lo-lon[j]) > 1e-9 or abs(la-lat[i]) > 1e-9:
                raise ValueError("canopy CRS is not separable into longitude and latitude")
        ccol = np.floor((lon-ct.c)/ct.a).astype(np.int64)
        crow = np.floor((lat-ct.f)/ct.e).astype(np.int64)
        okc, okr = (ccol >= 0) & (ccol < cover.width), (crow >= 0) & (crow < cover.height)
        if not okc.any() or not okr.any():
            return counts
        cols, ccol, rows, crow = cols[okc], ccol[okc], rows[okr], crow[okr]
        r0, c0 = int(crow.min()), int(ccol.min())
        cw = Window(c0, r0, int(ccol.max())+1-c0, int(crow.max())+1-r0)
        if cw.width*cw.height > max_window:
            raise ValueError("cover window too large")
        cov = cover.read(1, window=cw)
        ccol, crow = ccol-c0, crow-r0
        lo, hi = int(cols.min()), int(cols.max())+1
        if (hi-lo)*band_rows > max_window:
            raise ValueError("canopy band too large; use fewer band rows")
        band = rows // band_rows
        for b in np.unique(band):
            sel = band == b
            top = int(rows[sel].min())
            w = Window(lo, top, hi-lo, int(rows[sel].max())+1-top)
            pick = np.ix_(rows[sel]-top, cols-lo)
            tabulate(chm.read(1, window=w)[pick], msk.read(1, window=w)[pick], cov[np.ix_(crow[sel], ccol)], counts)
    return counts


# ---------------------------------------------------------------------------------------------
TILES = {"031311031": (bg.CHM_KEY, bg.MASK_KEY), "031311033": (bg.SOUTH_CHM_KEY, bg.SOUTH_MASK_KEY)}
# Holme Wood: bounding box of the WorldCover tree cluster through the gazetteer point, as reported by
# the first real bake (D:/WorldForge/tests/m2-ground-A/report.json, holme_wood.bng_bounds_m).
HOLME_WOOD_BOX = (311765., 520675., 312725., 521935.)


def _mercator_bounds(tr, box):
    """EPSG:3857 bounds of a BNG box (left, bottom, right, top), from its corners and edge midpoints."""
    l, b, r, t = box
    e = np.array([l, r, l, r, (l+r)/2, (l+r)/2, l, r])
    n = np.array([b, b, t, t, b, t, (b+t)/2, (b+t)/2])
    lon, lat = tr.transform(e, n, errcheck=True)
    x, y = pyproj.Transformer.from_crs(4326, 3857, always_xy=True).transform(lon, lat)
    return float(np.min(x)), float(np.min(y)), float(np.max(x)), float(np.max(y))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tile", choices=sorted(TILES), required=True)
    ap.add_argument("--out", type=Path, required=True, help="a new .json file under D:\\WorldForge\\tests")
    ap.add_argument("--stride", type=int, default=4, help="tile-wide sampling step in pixels (sites use 1)")
    a = ap.parse_args()
    out = a.out.resolve()
    if out.exists() or out.suffix != ".json" or not out.is_relative_to(Path(r"D:\WorldForge\tests").resolve(strict=True)):
        ap.error("use a new .json file under D:\\WorldForge\\tests")
    lw = bg.lw
    root = lw.acquisition.ROOT
    digests = lw.verified_inputs(root, {"3", "4"}, south=a.tile == "031311033")
    chm_key, mask_key = TILES[a.tile]
    paths = root/chm_key, root/mask_key, root/bg.COVER_KEY
    tr = lw.projection()
    c, half = lw.ANALYSIS_CENTRE, lw.ANALYSIS
    sites = {"tile": (None, a.stride),
             "analysis_window": ((c[0]-half, c[1]-half, c[0]+half, c[1]+half), 1),
             "play_square": ((lw.CENTRE[0]-lw.PLAY, lw.CENTRE[1]-lw.PLAY, lw.CENTRE[0]+lw.PLAY, lw.CENTRE[1]+lw.PLAY), 1),
             "holme_wood": (HOLME_WOOD_BOX, 1)}
    report = {"format": "worldforge-canopy-mask-check", "version": 1, "tile": a.tile,
              "inputs": {k: digests[k] for k in (chm_key, mask_key, bg.COVER_KEY)},
              "readings": {k: list(v) for k, v in READINGS.items()}, "criteria": CRITERIA,
              "groups": {k: list(v) for k, v in GROUPS.items()},
              "lidar": "not used: EA items 5 and 6 are not acquired", "sites": {}}
    for name, (box, stride) in sites.items():
        bounds = None if box is None else _mercator_bounds(tr, box)
        counts = tabulate_window(*paths, bounds=bounds, stride=stride)
        result = compare(counts) if counts.sum() else {"verdict": "no samples"}
        report["sites"][name] = {"bng_box": box, "mercator_bounds": bounds, "stride": stride,
                                 "samples": int(counts.sum()), **result}
        print(name, int(counts.sum()), result["verdict"], flush=True)
    verdicts = {s["verdict"] for s in report["sites"].values()} - {"no samples"}
    tile_verdict = report["sites"]["tile"]["verdict"]
    others = verdicts - {tile_verdict, "inconclusive"}
    report["verdict"] = tile_verdict if tile_verdict in READINGS and not others else "inconclusive"
    data = (json.dumps(report, indent=1, sort_keys=True)+"\n").encode("utf-8")
    out.write_bytes(data)  # bytes, so the digest printed is the file's own (no CRLF translation)
    print(json.dumps({"verdict": report["verdict"], "out": str(out), "sha256": hashlib.sha256(data).hexdigest()},
                     indent=1))


if __name__ == "__main__":
    main()
