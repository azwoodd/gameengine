"""M2 relief-class validation of a ground bake (analysis only; nothing is written into the bake).

  python -I -B tools/worldforge_bake/validate_relief.py --bake D:\\WorldForge\\tests\\<bake>
      --exe build\\windows\\engine\\forge\\worldforge_lattice.exe --out D:\\WorldForge\\tests\\<new>.json

Section 8.2: classifies every 30 m analysis cell (relief.CLASSES, rules relief.RULES) from the bake's own
GLO-30, WorldCover, canopy and hydrology layers, plus the WorldCover bare (60) and wetland (90) shares
sampled here from the same verified tile. Reports per-class area and 30 m roughness, patch sizes, and the
width of class blend weights (section 8.2 asks for at least 60 m).
Section 8.4, baked side: on the canonical level-23 lattice of the pack (heights verified against the pack
manifest, positions from the C++ bridge), per class: RMS slope at 2, 5 and 10 m, residual spread after a
30 m low-pass, the 4-30 m power-spectrum slope, and walkability (slope change per metre). The measured
side (EA LiDAR, items 5 and 6) is not acquired, so no ratio, RMSE or canopy bias is computed.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
import rasterio
from pyproj.enums import TransformDirection

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bake_ground as bg  # noqa: E402
import cover  # noqa: E402
import elevation  # noqa: E402
import ground  # noqa: E402
import loweswater as lw  # noqa: E402
import pack  # noqa: E402
import relief  # noqa: E402

FIELDS = ("slope_deg", "height_above_drainage_m", "canopy_height_m", "tree_share", "water_share",
          "water_body_mask", "pilot_lake", "wetness_index", "contributing_area_m2", "relief_residual_m",
          "ground_orthometric_m", "play")
EXTRA_GROUPS = {"bare": (60,), "wetland": (90,)}
BLEND_SIGMA_M = 40.   # worst-case blend width 72.6 m on the 30 m grid (see relief.class_weights)
SCALES_M = (2., 5., 10.)
LOWPASS_M = 30.
BAND_M = (4., 30.)
MAJORITY = .6         # a tile's spectrum is attributed to a class covering at least this share of it


def load_fields(analysis):
    man = json.loads((analysis/"manifest.json").read_text(encoding="utf-8"))
    out = {}
    for name in FIELDS:
        spec = man["fields"][name]
        raw = (analysis/f"{name}.bin").read_bytes()
        if hashlib.sha256(raw).hexdigest() != spec["sha256"]:
            raise ValueError(f"analysis field {name} does not match its manifest")
        out[name] = np.frombuffer(raw, dtype=spec["dtype"]).reshape(spec["shape"])
    return man, out


def cover_extra(tr):
    """WorldCover bare and wetland shares of each analysis cell, from the verified tile."""
    root = lw.acquisition.ROOT
    digests = lw.verified_inputs(root, {"3"})
    east, north = ground.analysis_centres()
    out = {k: np.zeros(east.shape) for k in EXTRA_GROUPS}
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR", GDAL_PAM_ENABLED="NO", GDAL_NUM_THREADS="1"):
        with rasterio.open(root/bg.COVER_KEY, driver="GTiff") as src:
            for r in range(east.shape[0]):
                pe, pn = cover.cell_points(east[r], north[r], step=ground.STEP, sub=bg.COVER_SUB)
                lon, lat = tr.transform(pe, pn, errcheck=True)
                values, valid = cover.sample_points(src, lon, lat)
                shares = cover.class_fractions(values, valid, EXTRA_GROUPS, known=ground.WORLDCOVER)
                for k in out:
                    out[k][r] = shares[k]
    return out, digests[bg.COVER_KEY]


def lattice(pack_dir, exe):
    """Heights (float64 m) and surface positions (float32 ECEF offsets from `centre`) on one grid.
    Two passes over the bridge keep memory to the two grids: extent first, then placement."""
    man = json.loads((pack_dir/"manifest.json").read_text(encoding="utf-8"))
    keys = sorted(int(n, 16) for n in man["tiles"])
    batches, centre = [], None
    for key, data in pack.lattice_blocks(exe, keys):
        s = np.frombuffer(bytes(data), dtype=lw.SAMPLES)
        batches.append(s["key"].copy())
        if centre is None:
            centre = s["xyz"].mean(axis=0)
    origin, shape = relief.extent(batches)
    del batches
    h = np.full(shape, np.nan)
    p = np.full(shape + (3,), np.nan, np.float32)
    for key, data in pack.lattice_blocks(exe, keys):
        name = f"{key:016x}"
        raw = (pack_dir/f"{name}.i32").read_bytes()
        if hashlib.sha256(raw).hexdigest() != man["tiles"][name]["height"]:
            raise ValueError(f"pack tile {name} does not match its manifest")
        s = np.frombuffer(bytes(data), dtype=lw.SAMPLES)
        relief.place(h, origin, s["key"], np.frombuffer(raw, "<i4")/1000.)
        relief.place(p, origin, s["key"], (s["xyz"]-centre).astype(np.float32))
    return man, len(keys), h, p, origin, centre


def class_lookup(xyz, centre, tr, code, extent, spacing):
    """Analysis class of each lattice sample (255 outside the analysis grid)."""
    out = np.full(xyz.shape[:2], 255, np.uint8)
    for r0 in range(0, xyz.shape[0], 256):
        block = xyz[r0:r0+256]
        lon, lat = elevation.lon_lat(block.reshape(-1, 3).astype(np.float64)+centre)
        e, n = tr.transform(lon, lat, direction=TransformDirection.INVERSE, errcheck=True)
        col = np.floor((np.asarray(e)-extent[0])/spacing).astype(np.int64)
        row = np.floor((extent[3]-np.asarray(n))/spacing).astype(np.int64)
        inside = (col >= 0) & (col < code.shape[1]) & (row >= 0) & (row < code.shape[0])
        c = np.full(col.shape, 255, np.uint8)
        c[inside] = code[row[inside], col[inside]]
        out[r0:r0+256] = c.reshape(block.shape[:2])
    return out


def per_class(values):
    """values: list of (array, class array of the same shape). Summary per class name."""
    out = {}
    for k, name in enumerate(relief.CLASSES):
        parts = [v[(c == k) & np.isfinite(v)] for v, c in values]
        v = np.concatenate(parts) if parts else np.empty(0)
        if v.size:
            out[name] = relief.summary(v)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bake", type=Path, required=True)
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    out = a.out.resolve()
    if out.exists() or not out.is_relative_to(Path(r"D:\WorldForge\tests").resolve(strict=True)):
        ap.error("use a fresh report path under D:\\WorldForge\\tests")
    bake = a.bake.resolve(strict=True)
    tr = lw.projection()
    man, f = load_fields(bake/"analysis")
    spacing, extent = float(man["spacing_m"]), man["extent"]
    extra, cover_sha = cover_extra(tr)
    inputs = {"slope_deg": f["slope_deg"], "height_above_drainage_m": f["height_above_drainage_m"],
              "canopy_height_m": f["canopy_height_m"], "tree_share": f["tree_share"], "water_share": f["water_share"],
              "water_body": (f["water_body_mask"] > 0) | (f["pilot_lake"] > 0), "bare_share": extra["bare"],
              "wetland_share": extra["wetland"], "wetness_index": f["wetness_index"],
              "contributing_area_m2": f["contributing_area_m2"]}
    code, build = relief.classify(inputs, initiation_m2=float(man["initiation_m2"]))
    play = f["play"] > 0
    z = f["ground_orthometric_m"]   # canopy-corrected ground, before the hydrological fill
    rough = {"slope_deg": f["slope_deg"], "tri_m": relief.tri(z), "abs_relief_residual_m": np.abs(f["relief_residual_m"]),
             "height_above_drainage_m": f["height_above_drainage_m"], "wetness_index": f["wetness_index"]}
    weights = relief.class_weights(code, spacing=spacing, sigma_m=BLEND_SIGMA_M)
    blend_width = relief.transition_width_m(weights, spacing)
    sensitivity = {}
    for key, values in (("wet_index", (10., 12., 14.)), ("valley_hand_m", (3., 5., 8.)), ("steep_deg", (18., 20., 22.))):
        sensitivity[key] = {}
        for v in values:
            c, _ = relief.classify(inputs, initiation_m2=float(man["initiation_m2"]), rules={**relief.RULES, key: v})
            sensitivity[key][str(v)] = {n: int((c == k).sum()) for k, n in enumerate(relief.CLASSES)}

    del weights
    pman, tiles, h, xyz, origin, centre = lattice(bake/"pack", a.exe)
    cls = class_lookup(xyz, centre, tr, code, extent, spacing)
    d = float(np.nanmedian(np.linalg.norm(np.diff(xyz, axis=1), axis=-1)))
    lat = {"tiles": tiles, "samples": int(np.isfinite(h).sum()), "grid": list(h.shape), "origin_ij": list(origin),
           "spacing_m_median": d}
    slopes = {}
    for s in SCALES_M:
        gi, gj = relief.slopes(h, xyz, s)
        k_i, k_j = h.shape[1]-gi.shape[1], h.shape[0]-gj.shape[0]
        np.abs(gi, out=gi)
        np.abs(gj, out=gj)
        slopes[f"{s:g}m"] = per_class([(gi, cls[:, :-k_i]), (gj, cls[:-k_j, :])])
        del gi, gj
    wi, wj = relief.walkability(h, xyz)
    walk = per_class([(wi, cls[:, 1:-1]), (wj, cls[1:-1, :])])
    resid, ok = relief.lowpass_residual(h, spacing=d, cutoff_m=LOWPASS_M)
    residual = per_class([(np.where(ok, resid, np.nan), cls)])
    spectra = {}
    n = pack.SIDE-1
    for r0 in range(0, h.shape[0]-n, n):
        for c0 in range(0, h.shape[1]-n, n):
            block, bc = h[r0:r0+n, c0:c0+n], cls[r0:r0+n, c0:c0+n]
            if not np.isfinite(block).all():
                continue
            counts = np.bincount(bc.ravel(), minlength=256)
            k = int(counts.argmax())
            name = relief.CLASSES[k] if k < len(relief.CLASSES) and counts[k] >= MAJORITY*bc.size else "mixed"
            spectra.setdefault(name, []).append(relief.spectral_slope(block, d, band_m=BAND_M))
    spectral = {k: {"tiles": len(v), "median": float(np.median(v)), "p10": float(np.percentile(v, 10)),
                    "p90": float(np.percentile(v, 90))} for k, v in spectra.items()}

    report = {
        "format": "worldforge-relief-check", "version": 1, "bake": str(bake),
        "pack_manifest_sha256": hashlib.sha256((bake/"pack"/"manifest.json").read_bytes()).hexdigest(),
        "analysis_manifest_sha256": hashlib.sha256((bake/"analysis"/"manifest.json").read_bytes()).hexdigest(),
        "worldcover_sha256": cover_sha, "reconstruction": pman["source"].get("reconstruction"),
        "rules": relief.RULES, "priority": list(relief.PRIORITY), "classes": list(relief.CLASSES),
        "initiation_m2": man["initiation_m2"], "spacing_m": spacing,
        "areas": {"analysis": relief.class_stats(code, rough, spacing=spacing),
                  "play": relief.class_stats(code, rough, spacing=spacing, within=play)},
        "construction_suitable_cells": {"analysis": int(build.sum()), "play": int((build & play).sum())},
        "patches": relief.patches(code, small_cells=4),
        "blend": {"sigma_m": BLEND_SIGMA_M, "transition_width_m": blend_width,
                  "required_m": 60.},
        "sensitivity_cells": sensitivity,
        "lattice": lat,
        "baked_metrics": {"abs_slope_by_scale": slopes, "walkability_per_m": walk,
                          "residual_after_lowpass_m": {"cutoff_m": LOWPASS_M, "by_class": residual},
                          "spectral_slope": {"band_m": list(BAND_M), "majority": MAJORITY, "by_class": spectral}},
        "measured_side": "BLOCKED: EA LiDAR items 5 and 6 are not acquired; no baked/measured ratio, 60 m RMSE or "
                         "canopy bias is computed",
    }
    data = (json.dumps(report, indent=1) + "\n").encode("utf-8")
    with open(out, "xb") as fh:
        fh.write(data)
    print(json.dumps({"reconstruction": report["reconstruction"], "blend": report["blend"],
                      "play_cells": {k: v["cells"] for k, v in report["areas"]["play"].items()},
                      "analysis_cells": {k: v["cells"] for k, v in report["areas"]["analysis"].items()},
                      "lattice": lat}, indent=1))
    print("report", out, hashlib.sha256(data).hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main())
