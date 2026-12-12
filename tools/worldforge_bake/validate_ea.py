"""M2, validation only. Read the *published* lattice and compare matched locations.
No UK validation input, transform or mask is called by the baker or the game.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import pyproj
import rasterio
from rasterio.windows import Window
from scipy import ndimage as ndi

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"scripts"/"worldforge"))
import fetch_ea_validation as ea
import validate_relief as vr
from validate_relief import lw, elevation, relief

# 2 km play square, plus a filter halo, sampled in OS national grid metres.
WEST, TOP, SIZE = 311200, 522550, 2200


def validation_grids(root, records):
    pyproj.network.set_network_enabled(False)
    grids = {}
    for s in ea.acq.sources():
        if s.dataset not in ("7", "8"):
            continue
        r, path = records[s.key], root/s.key
        if path.resolve(strict=True) != path or r["role"] != "validation" or r["url"] != s.url:
            raise ValueError("wrong validation grid")
        with path.open("rb") as f:
            if ea.acq.checked_bytes(f, s) != r["sha256"]:
                raise ValueError("changed validation grid")
        grids[s.dataset] = path.as_posix()
    # The PROJ grids are OSGB36 -> ETRS89 and ellipsoid minus ODN, respectively.
    deg = "+proj=pipeline +step +proj=unitconvert +xy_in=deg +xy_out=rad "
    bng = pyproj.Transformer.from_pipeline(deg + "+step +inv +proj=hgridshift +grids=" + grids["8"] +
           " +step +proj=tmerc +lat_0=49 +lon_0=-2 +k=0.9996012717 +x_0=400000 +y_0=-100000 +ellps=airy")
    geoid = pyproj.Transformer.from_pipeline(deg + "+step +proj=vgridshift +multiplier=1 +grids=" + grids["7"] +
                                            " +step +proj=unitconvert +xy_in=rad +xy_out=deg")
    return bng, geoid


def sample_ea(a, e, n):
    return ndi.map_coordinates(a, [TOP-.5-np.asarray(n), np.asarray(e)-WEST-.5], order=1, mode="constant", cval=np.nan)


def linear_mask(z):
    """Screen narrow ridges and incisions persisting along one of four directions.
    Conservative proxy for walls, ditches and cuttings. Also rejects some natural ridges."""
    bad = ~np.isfinite(z)
    for width in (2, 5):
        for dy, dx in [(1, 0), (0, 1), (1, 1), (1, -1)]:
            def shift(y, x):
                return np.roll(z, (y, x), (0, 1))
            contrast = z - .5*(shift(dy*width, dx*width)+shift(-dy*width, -dx*width))
            along = np.abs(z - .5*(shift(dx*3, -dy*3)+shift(-dx*3, dy*3)))
            bad |= (np.abs(contrast) > .12*width) & (np.abs(contrast) > 3*along)
    return ndi.maximum_filter(bad, size=5)


def paired(a, b):
    ok = np.isfinite(a) & np.isfinite(b)
    if not ok.any():
        return {"count": 0}
    x, y = a[ok].astype(float), b[ok].astype(float)
    rms = lambda v: float(np.sqrt(np.mean(v*v)))
    ratio = rms(x)/rms(y) if rms(y) > 1e-9 else None
    return dict(count=x.size, baked_rms=rms(x), ea_rms=rms(y), ratio=ratio,
                in_band=None if ratio is None else .6 <= ratio <= 1.5)


def bias(err):
    v = err[np.isfinite(err)]
    if not v.size:
        return {"count": 0}
    return dict(count=v.size, mean_m=float(np.mean(v)), rmse_m=float(np.sqrt(np.mean(v*v))),
                median_m=float(np.median(v)), p95_abs_m=float(np.percentile(np.abs(v), 95)))


def canopy(man, f, tr, bng, geoid, dtm, dsm):
    # Aggregate EA first return and terrain over the same 30 m support as the analysis.
    e, n = vr.ground.analysis_centres()
    r, c = np.where(f["play"])
    east, north = e[r, c], n[r, c]
    lon, lat = tr.transform(east, north, errcheck=True)
    x, y = bng.transform(lon, lat, errcheck=True)
    und = geoid.transform(lon, lat, np.zeros_like(x), errcheck=True)[2]
    a = np.arange(-14.5, 15, 1)
    h, canopy_h = [], []
    for begin in range(0, len(r), 192):
        sl = slice(begin, begin+192)
        args = np.broadcast_arrays(x[sl, None, None]+a[None, :, None], y[sl, None, None]+a[None, None, :])
        floor = sample_ea(dtm, *args)
        surface = sample_ea(dsm, *args)
        h.append(np.mean(floor, axis=(1, 2)))
        canopy_h.append(np.mean(np.maximum(0, surface-floor), axis=(1, 2)))
    ch = np.concatenate(canopy_h)
    z = np.concatenate(h)+und
    raw = f["dsm_orthometric_m"][r, c]+f["geoid_m"][r, c]-z
    after = f["ground_orthometric_m"][r, c]+f["geoid_m"][r, c]-z
    meta = f["canopy_height_m"][r, c]
    wood = f["holme_wood"][r, c] & (f["canopy_correction_m"][r, c] > 0)
    # Predeclare a contiguous west/east split. Do not fit or promote per-class constants.
    west = east < 312245.
    valid = wood & np.isfinite(raw+ch+meta) & (ch >= 5.) & (meta >= 5.)
    fit = valid & west
    hold = valid & ~west
    if fit.sum() < 30 or hold.sum() < 30:
        raise ValueError("insufficient independent Holme Wood coverage")
    alpha = float(np.clip(np.median(raw[fit]/ch[fit]), 0., 1.))
    return dict(current_alpha=man["canopy"]["alpha"], west_cells=int(fit.sum()), candidate_alpha=alpha,
                holme_uncorrected=bias(raw[wood]), holme_corrected=bias(after[wood]),
                meta_minus_ea=bias((meta-ch)[wood]), east_uncorrected=bias(raw[hold]),
                east_current=bias(after[hold]), east_candidate=bias((raw-alpha*meta)[hold]),
                lake_interior=bias(after[ndi.binary_erosion(f["pilot_lake"], iterations=2)[r, c]]))


def compare(h, xyz, ref, cls, good, play):
    spacing = float(np.median(np.linalg.norm(np.diff(xyz, axis=1), axis=-1)))
    land = play & (cls != 0)
    # No feature exclusions in the headline accuracy metric.
    residual, ok = relief.lowpass_residual(h-ref, spacing=spacing, cutoff_m=60.)
    err = h-ref-residual
    score = bias(err[play & ok])
    score["pass"] = score.get("rmse_m", np.inf) <= 4.
    result = dict(play_samples=int(play.sum()), lowpass60=score, land60=bias(err[land & ok]),
                  raw=bias((h-ref)[play]), rejected_land_samples=int((land & ~good).sum()),
                  class_metrics={})
    # Every paired metric uses the same support on both surfaces.
    good = good & land & np.isfinite(h+ref)
    for k, name in enumerate(relief.CLASSES[1:], 1):
        result["class_metrics"][name] = {"lowpass60": bias(err[(cls == k) & play & ok])}

    def record(name, arrays):
        for k, entry in enumerate(result["class_metrics"].values(), 1):
            av, bv = [], []
            for a, b, mask, codes in arrays:
                m = mask & (codes == k)
                av.append(a[m])
                bv.append(b[m])
            entry[name] = paired(np.concatenate(av), np.concatenate(bv))

    for step in vr.SCALES_M:
        a, b = relief.slopes(h, xyz, step), relief.slopes(ref, xyz, step)
        rows = []
        for axis, x, y in zip((1, 0), a, b):
            count = h.shape[axis]-x.shape[axis]
            sl = np.s_[:x.shape[0], :x.shape[1]]
            clean = ndi.minimum_filter1d(good, count+1, axis=axis, origin=-((count+1)//2))
            rows.append((x, y, clean[sl], cls[sl]))
        record(f"slope{step:g}", rows)
    rows = []
    for axis, x, y in zip((1, 0), relief.walkability(h, xyz), relief.walkability(ref, xyz)):
        s = np.s_[:, 1:-1] if axis else np.s_[1:-1, :]
        rows.append((x, y, ndi.minimum_filter1d(good, 3, axis=axis)[s], cls[s]))
    record("walkability", rows)
    a, _ = relief.lowpass_residual(h, spacing=spacing, cutoff_m=30.)
    b, _ = relief.lowpass_residual(ref, spacing=spacing, cutoff_m=30.)
    clean = ndi.gaussian_filter(good.astype(np.float32), 4./spacing) >= .98
    record("residual30", [(a, b, good & clean & ok, cls)])
    # Windowed spectra require contiguous clean support. Evaluate overlapping windows
    # every 16 samples so rare clean patches aren't discarded by a tile boundary.
    spectra = {k: [] for k in range(1, len(relief.CLASSES))}
    size = 48
    for i in range(0, h.shape[0]-size+1, 16):
        for j in range(0, h.shape[1]-size+1, 16):
            s = np.s_[i:i+size, j:j+size]
            if not good[s].all():
                continue
            counts = np.bincount(cls[s].ravel())
            k = int(np.argmax(counts))
            if counts[k] >= .6*size*size:
                spectra[k].append([relief.spectral_slope(z[s], spacing, band_m=(4., 30.)) for z in (h, ref)])
    for k, vals in spectra.items():
        stat = dict(patches=len(vals))
        if vals:
            x, y = np.median(vals, axis=0)
            ratio = float(x/y) if abs(y) > 1e-9 else None
            stat.update(baked=float(x), ea=float(y), ratio=ratio, in_band=None if ratio is None else .6 <= ratio <= 1.5)
        result["class_metrics"][relief.CLASSES[k]]["spectrum"] = stat
    return result


def run(bake, exe):
    root = ea.acq.ROOT.resolve(strict=True)
    files = json.loads((root/"manifest.json").read_bytes())["files"]
    paths = {key: ea.verify(root, key, files[key]) for key in ea.SOURCES}
    bng, geoid = validation_grids(root, files)
    tr = lw.projection()
    man, f = vr.load_fields(bake/"analysis")
    for name in ("holme_wood", "built_share", "geoid_m", "dsm_orthometric_m", "canopy_correction_m"):
        spec = man["fields"][name]
        raw = (bake/"analysis"/(name+".bin")).read_bytes()
        if hashlib.sha256(raw).hexdigest() != spec["sha256"]:
            raise ValueError(name)
        f[name] = np.frombuffer(raw, spec["dtype"]).reshape(spec["shape"])
    extra, _ = vr.cover_extra(tr)
    code, _ = relief.classify(dict(f, water_body=(f["pilot_lake"] | (f["water_body_mask"] > 0)),
                                   bare_share=extra["bare"], wetland_share=extra["wetland"]),
                              initiation_m2=man["initiation_m2"])
    # NY12sw contains the whole play square plus filter margins. Never count southern
    # out-of-play pixels towards play accuracy. Report coverage of both deliveries.
    data, coverage = {}, {}
    for key, path in paths.items():
        with rasterio.open(path, driver="GTiff") as src:
            coverage[key] = dict(sha256=files[key]["sha256"], bounds=list(src.bounds))
            if src.bounds.bottom == 520000:
                win = Window(WEST-310000, 525000-TOP, SIZE, SIZE)
                data[key[0]] = src.read(1, window=win, masked=True).filled(np.nan)
    woods = canopy(man, f, tr, bng, geoid, data["5"], data.pop("6"))
    _, _, h, xyz, _, centre = vr.lattice(bake/"pack", exe)
    # Crop before allocating the paired statistics. Recover national-grid coordinates
    # from canonical h=0 ECEF, keeping production and validation transformations separate.
    cls = vr.class_lookup(xyz, centre, tr, code, man["extent"], man["spacing_m"])
    cover = vr.class_lookup(xyz, centre, tr, (f["built_share"] > 0).astype("u1"), man["extent"], 30.)
    ref = np.full(h.shape, np.nan, np.float32)
    play = np.zeros(h.shape, bool)
    for start in range(0, len(h), 96):
        sl = slice(start, start+96)
        ll = elevation.lon_lat(xyz[sl].reshape(-1, 3).astype(float)+centre)
        east, north = bng.transform(*ll, errcheck=True)
        und = geoid.transform(*ll, np.zeros_like(east), errcheck=True)[2]
        if np.any((und < 45.) | (und > 65.)):
            raise ValueError("unexpected OSGM15 separation")
        ref[sl] = (sample_ea(data["5"], east, north)+und).reshape(h[sl].shape)
        play[sl] = ((np.abs(east-lw.CENTRE[0]) < lw.PLAY) &
                    (np.abs(north-lw.CENTRE[1]) < lw.PLAY)).reshape(h[sl].shape)
    del data
    r, c = np.where(play)
    sl = np.s_[r.min()-50:r.max()+51, c.min()-50:c.max()+51]
    del r, c
    h, xyz, ref, cls, cover, play = [v[sl].copy() for v in (h, xyz, ref, cls, cover, play)]
    mask = linear_mask(ref) | (cover != 0)
    scores = compare(h, xyz, ref, cls, ~mask, play)
    if scores["lowpass60"]["count"] < .95*scores["play_samples"]:
        scores["lowpass60"]["pass"] = False
    return dict(format="worldforge-ea-validation", version=1, validation_only=True,
                hashes={k: hashlib.sha256((bake/k/"manifest.json").read_bytes()).hexdigest()
                        for k in ("pack", "analysis")},
                grids={k: v["sha256"] for k, v in files.items() if k.startswith(("7/", "8/"))},
                sources=coverage, canopy=woods, **scores)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for name in ("bake", "exe", "out"):
        ap.add_argument("--"+name, type=Path, required=True)
    args = ap.parse_args()
    out = args.out.resolve()
    if not out.is_relative_to(Path(r"D:\WorldForge\tests").resolve(strict=True)) or out.exists():
        ap.error("fresh report under tests required")
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_PAM_ENABLED="NO", GDAL_CACHEMAX=32 << 20):
        report = run(args.bake, args.exe)
    raw = json.dumps(report, indent=2, allow_nan=False).encode()
    with out.open("xb") as dst:
        dst.write(raw)
    print(out, hashlib.sha256(raw).hexdigest(), report["lowpass60"], report["canopy"])
