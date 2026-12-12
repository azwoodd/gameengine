"""Validation only: model stream length within a tolerance of OS Open Rivers. Never a bake input.

  python tools/worldforge_bake/validate_streams.py --analysis D:/WorldForge/tests/<bake>/analysis
      --rivers D:/WorldForge/downloads/m2/9/oprvrs_gpkg_gb.zip --work D:/WorldForge/tests/<fresh>

The GeoPackage is read with the standard library (sqlite3 + WKB). The model network is each stream
cell joined to its D8 receptor. Lengths are sampled every `step` metres and counted inside the play
square only. The M2 target is model length within 30 m of OS >= 90 %; the reverse share is reported.
"""
import argparse
import json
from pathlib import Path
import sqlite3
import struct
import sys
import zipfile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from drainage import D8

ENVELOPE = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}


def _wkb_lines(blob, offset=0):
    order = "<" if blob[offset] == 1 else ">"
    (kind,) = struct.unpack_from(order+"I", blob, offset+1)
    offset += 5
    if kind & 0x20000000:                       # EWKB SRID
        offset += 4
    z = bool(kind & 0x80000000) or (kind % 10000)//1000 in (1, 3)
    m = bool(kind & 0x40000000) or (kind % 10000)//1000 in (2, 3)
    base = (kind & 0x0FFFFFFF) % 1000
    dims = 2+z+m
    if base == 2:
        (n,) = struct.unpack_from(order+"I", blob, offset)
        offset += 4
        pts = np.frombuffer(blob, dtype=order+"f8", count=n*dims, offset=offset).reshape(n, dims)[:, :2]
        return [pts.astype(np.float64)], offset+8*n*dims
    if base == 5:
        (count,) = struct.unpack_from(order+"I", blob, offset)
        offset += 4
        lines = []
        for _ in range(count):
            part, offset = _wkb_lines(blob, offset)
            lines += part
        return lines, offset
    raise ValueError("expected line geometry in the rivers table")


def read_lines(path, table, *, bbox, exclude_forms=()):
    """LineStrings (x, y) from a GeoPackage table whose extent meets bbox (minx, miny, maxx, maxy)."""
    if not table.replace("_", "").isalnum():
        raise ValueError("unexpected table name")
    con = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)
    try:
        (column,) = con.execute("SELECT column_name FROM gpkg_geometry_columns WHERE table_name = ?",
                                (table,)).fetchone()
        if not column.replace("_", "").isalnum():
            raise ValueError("unexpected geometry column")
        rows = con.execute(f'SELECT form, "{column}" FROM "{table}"' if exclude_forms else
                           f'SELECT NULL, "{column}" FROM "{table}"')
        out = []
        for form, blob in rows:
            if blob is None or form in exclude_forms:
                continue
            blob = bytes(blob)
            if blob[:2] != b"GP":
                raise ValueError("not a GeoPackage geometry")
            flags = blob[3]
            if flags & 0b10000:
                continue                         # empty geometry
            size = ENVELOPE.get((flags >> 1) & 0b111)
            if size is None:
                raise ValueError("unknown GeoPackage envelope")
            if size:
                order = "<" if flags & 1 else ">"
                minx, maxx, miny, maxy = struct.unpack_from(order+"4d", blob, 8)
                if maxx < bbox[0] or minx > bbox[2] or maxy < bbox[1] or miny > bbox[3]:
                    continue
            lines, _ = _wkb_lines(blob, 8+size)
            for pts in lines:
                if (pts[:, 0].max() >= bbox[0] and pts[:, 0].min() <= bbox[2] and
                        pts[:, 1].max() >= bbox[1] and pts[:, 1].min() <= bbox[3]):
                    out.append(pts)
        return out
    finally:
        con.close()


def _samples(lines, step):
    pts, weights = [], []
    for line in lines:
        for a, b in zip(line[:-1], line[1:]):
            length = float(np.hypot(*(b-a)))
            if length == 0:
                continue
            n = int(np.ceil(length/step))
            t = (np.arange(n)+.5)/n
            pts.append(a+np.outer(t, b-a))
            weights.append(np.full(n, length/n))
    if not pts:
        return np.zeros((0, 2)), np.zeros(0)
    return np.concatenate(pts), np.concatenate(weights)


def _distance(points, lines, chunk=4096):
    segs = [(a, b) for line in lines for a, b in zip(line[:-1], line[1:])]
    if not segs:
        return np.full(len(points), np.inf)
    a = np.array([s[0] for s in segs])
    d = np.array([s[1] for s in segs])-a
    dd = np.maximum((d*d).sum(axis=1), 1e-12)
    out = np.empty(len(points))
    for i in range(0, len(points), chunk):
        p = points[i:i+chunk, None, :]
        t = np.clip(((p-a)*d).sum(axis=2)/dd, 0., 1.)
        out[i:i+chunk] = np.sqrt((((a+t[..., None]*d)-p)**2).sum(axis=2)).min(axis=1)
    return out


def length_within(lines_a, lines_b, *, tol, step, keep=None):
    """(length of A within tol of B, total length of A), sampled every step metres; keep(e, n) limits
    which samples of A count."""
    pts, w = _samples(lines_a, step)
    if keep is not None and len(pts):
        sel = keep(pts[:, 0], pts[:, 1])
        pts, w = pts[sel], w[sel]
    near = _distance(pts, lines_b) <= tol
    return float(w[near].sum()), float(w.sum())


def model_segments(strahler, flow_d8, east, north):
    """Each stream cell joined to its D8 receptor, as two-point lines in BNG."""
    rows, cols = np.nonzero((np.asarray(strahler) > 0) & (np.asarray(flow_d8) != 255))
    out = []
    for r, c in zip(rows, cols):
        dr, dc = D8[int(flow_d8[r, c])]
        y, x = r+dr, c+dc
        if 0 <= y < east.shape[0] and 0 <= x < east.shape[1]:
            out.append(np.array([[east[r, c], north[r, c]], [east[y, x], north[y, x]]], dtype=np.float64))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--analysis", type=Path, required=True)
    ap.add_argument("--rivers", type=Path, required=True)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--tol", type=float, default=30.)
    a = ap.parse_args()
    work = a.work.resolve()
    if work.exists() or not work.is_relative_to(Path(r"D:\WorldForge\tests").resolve(strict=True)):
        ap.error("use a fresh directory under D:\\WorldForge\\tests")
    manifest = json.loads((a.analysis/"manifest.json").read_text(encoding="utf-8"))
    def field(name):
        f = manifest["fields"][name]
        return np.fromfile(a.analysis/(name+".bin"), dtype=f["dtype"]).reshape(f["shape"])
    x0, y0, x1, y1 = manifest["extent"]
    step = manifest["spacing_m"]
    east, north = np.meshgrid(np.arange(x0+step/2, x1, step), np.arange(y1-step/2, y0, -step))
    centre, half = manifest["play_centre"], manifest["play_half_size_m"]
    keep = lambda e, n: (np.abs(e-centre[0]) <= half) & (np.abs(n-centre[1]) <= half)
    model = model_segments(field("strahler"), field("flow_d8"), east, north)
    work.mkdir()
    with zipfile.ZipFile(a.rivers) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".gpkg")]
        if len(names) != 1:
            raise ValueError("expected one GeoPackage in the rivers archive")
        info = z.getinfo(names[0])
        if info.file_size > 2*1024**3:
            raise ValueError("unexpected GeoPackage size")
        target = work/"rivers.gpkg"
        with z.open(info) as src, target.open("xb") as dst:
            while block := src.read(1024**2):
                dst.write(block)
    margin = half+200
    bbox = (centre[0]-margin, centre[1]-margin, centre[0]+margin, centre[1]+margin)
    os_all = read_lines(target, "watercourse_link", bbox=bbox)
    os_rivers = read_lines(target, "watercourse_link", bbox=bbox, exclude_forms=("lake",))
    fwd = length_within(model, os_all, tol=a.tol, step=5., keep=keep)
    rev = length_within(os_rivers, model, tol=a.tol, step=5., keep=keep)
    # Diagnostics only (the result above uses the bake's own network): is disagreement confined to
    # small channels that OS Open Rivers does not map?
    order, flow, area = field("strahler"), field("flow_d8"), field("contributing_area_m2")
    def subset(mask):
        within, total = length_within(model_segments(np.where(mask, order, 0), flow, east, north), os_all,
                                      tol=a.tol, step=5., keep=keep)
        return {"model_length_m": total, "model_within_m": within, "share": within/total if total else None}
    by_order = {f"strahler>={k}": subset(order >= k) for k in (1, 2, 3, 4)}
    by_area = {f"area>={k}km2": subset((order > 0) & (area >= k*1e6)) for k in (.09, .25, .5, 1., 2.)}
    report = {"analysis_manifest": str(a.analysis/"manifest.json"), "purpose": manifest.get("purpose"),
              "tolerance_m": a.tol, "sample_step_m": 5.,
              "model_length_m": fwd[1], "model_within_m": fwd[0],
              "model_share_within": fwd[0]/fwd[1] if fwd[1] else None,
              "os_length_m": rev[1], "os_within_m": rev[0],
              "os_share_within": rev[0]/rev[1] if rev[1] else None,
              "os_links_near_play": len(os_all), "target_model_share": .9,
              "result": "PASS" if fwd[1] and fwd[0]/fwd[1] >= .9 else "FAIL",
              "diagnostics_by_order": by_order, "diagnostics_by_area": by_area}
    (work/"streams_report.json").write_text(json.dumps(report, indent=1)+"\n", encoding="utf-8")
    (work/"rivers.gpkg").unlink()
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
