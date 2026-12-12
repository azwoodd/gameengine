"""WorldForge M2 Loweswater views: one actual engine frame each of shore, smooth, rolling and steep
ground, chosen from the bake's analysis fields. One guarded engine process at a time.

  python -B scripts/worldforge/m2_loweswater_views.py --pack D:/WorldForge/tests/<bake>/pack
      --analysis D:/WorldForge/tests/<bake>/analysis --anchor LAT LON --backend d3d11
      --out D:/WorldForge/tests/m2-views-<stamp>

Spots are picked deterministically inside the play square and within --radius of the anchor:
  shore    land within 2 cells of the pilot lake, slope < 10 deg, looking at the nearest lake cell;
  smooth   slope < 3 deg and every neighbour < 4 deg, >= 3 cells from water, looking downhill;
  rolling  slope 6-14 deg, >= 3 cells from water, looking uphill;
  steep    a viewpoint below 15 deg within 3-6 cells of ground >= 25 deg, looking at it.
BNG cell centres map to WGS84 with the bake's pinned OSGB36 transform, then to the engine frame
(+X east, +Y up, -Z north) through ENU at the anchor. The owner approves visual quality.
"""
import argparse
import json
import math
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "worldforge_bake"))
sys.path.insert(0, str(ROOT / "scripts" / "worldforge"))
import loweswater as lw  # noqa: E402  (pinned projection)
import m2_loweswater_runs as runs  # noqa: E402

TESTS = Path(r"D:\WorldForge\tests")
A, F = 6378137.0, 1 / 298.257223563
E2 = F * (2 - F)


def ecef(lat, lon):
    lat, lon = math.radians(lat), math.radians(lon)
    n = A / math.sqrt(1 - E2 * math.sin(lat) ** 2)
    return np.array([n * math.cos(lat) * math.cos(lon), n * math.cos(lat) * math.sin(lon), n * (1 - E2) * math.sin(lat)])


def local_xz(anchor, lat, lon):
    """Engine local x (east) and z (south) of a point on the ellipsoid, relative to the anchor."""
    d = ecef(lat, lon) - ecef(*anchor)
    p, l = math.radians(anchor[0]), math.radians(anchor[1])
    e = -math.sin(l) * d[0] + math.cos(l) * d[1]
    n = -math.sin(p) * math.cos(l) * d[0] - math.sin(p) * math.sin(l) * d[1] + math.cos(p) * d[2]
    return e, -n


def load(analysis):
    manifest = json.loads((analysis / "manifest.json").read_text(encoding="utf-8"))
    fields = {}
    for name in ("slope_deg", "aspect_deg", "water_body_mask", "pilot_lake", "play"):
        f = manifest["fields"][name]
        fields[name] = np.fromfile(analysis / (name + ".bin"), dtype=f["dtype"]).reshape(f["shape"])
    x0, y0, x1, y1 = manifest["extent"]
    s = manifest["spacing_m"]
    east, north = np.meshgrid(np.arange(x0 + s / 2, x1, s), np.arange(y1 - s / 2, y0, -s))
    return manifest, fields, east, north


def pick_spots(fields, east, north, anchor_bng, radius):
    slope, aspect = fields["slope_deg"], fields["aspect_deg"]
    water = (fields["water_body_mask"] != 0) | fields["pilot_lake"].astype(bool)
    land = ~water & fields["play"].astype(bool)
    dist = np.hypot(east - anchor_bng[0], north - anchor_bng[1])
    near = land & (dist <= radius)
    to_water = ndimage.distance_transform_cdt(~water, metric="chessboard")
    neighbour_max = ndimage.maximum_filter(slope, size=3, mode="nearest")
    steep = land & (slope >= 25)
    to_steep = ndimage.distance_transform_cdt(~steep, metric="chessboard") if steep.any() else np.full(slope.shape, 999)

    def first(mask, min_dist=0.):
        rows, cols = np.nonzero(mask & (dist >= min_dist))
        if not len(rows):
            return None
        k = np.lexsort((cols, rows, dist[rows, cols]))[0]
        return int(rows[k]), int(cols[k])

    def toward(rc, target):
        r, c = rc
        tr_, tc = np.nonzero(target)
        k = int(np.argmin((tr_ - r) ** 2 + (tc - c) ** 2))
        bearing = math.degrees(math.atan2(east[tr_[k], tc[k]] - east[r, c], north[tr_[k], tc[k]] - north[r, c]))
        return bearing

    spots = {}
    rc = first(near & (to_water <= 2) & (slope < 10))
    if rc:
        spots["shore"] = (rc, toward(rc, water))
    rc = first(near & (slope < 3) & (neighbour_max < 4) & (to_water >= 3), 150.)
    if rc:
        spots["smooth"] = (rc, float(aspect[rc]) if np.isfinite(aspect[rc]) else 0.)
    rc = first(near & (slope >= 6) & (slope <= 14) & (to_water >= 3), 150.)
    if rc:
        spots["rolling"] = (rc, (float(aspect[rc]) + 180.) % 360. if np.isfinite(aspect[rc]) else 0.)
    rc = first(near & (slope < 15) & (to_steep >= 3) & (to_steep <= 6))
    if rc:
        spots["steep"] = (rc, toward(rc, steep))
    out = {}
    for name, ((r, c), bearing) in spots.items():
        out[name] = {"row": r, "col": c, "bng_e": float(east[r, c]), "bng_n": float(north[r, c]),
                     "slope_deg": float(slope[r, c]), "bearing_deg": round(bearing % 360., 2)}
    return out


SHOT_AT, DURATION = 19.5, 21


def route(x, z, yaw):
    """Travel once the world has spawned (route A checks at 8 s; route E allows 12 s per jump), face the
    feature again after landing, check the ground, then the screenshot at SHOT_AT."""
    return {"description": "M2 Loweswater view: travel, face the feature, settle, screenshot",
            "steps": [{"t0": 8.0, "action": f"travel {x:.2f} {z:.2f}", "t1": 8.3},
                      {"t0": 9.0, "action": f"yaw {yaw:.2f}", "t1": 9.3},
                      {"t0": 17.0, "action": f"yaw {yaw:.2f}", "t1": 17.3},
                      {"t0": 18.0, "action": "wf expect_player_on_ground 0.3", "t1": 18.3},
                      {"t0": 18.4, "action": "wf expect_consistent", "t1": 18.7}]}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pack", type=Path, required=True)
    ap.add_argument("--analysis", type=Path, required=True)
    ap.add_argument("--anchor", type=float, nargs=2, metavar=("LAT", "LON"), required=True)
    ap.add_argument("--backend", default="d3d11", choices=["d3d11", "d3d12"])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--radius", type=float, default=900.)
    a = ap.parse_args()
    out = a.out.resolve() / a.backend
    if not out.is_relative_to(TESTS.resolve()) or out.exists():
        ap.error("use a fresh output folder under D:\\WorldForge\\tests")
    tr = lw.projection()
    from pyproj.enums import TransformDirection
    anchor_bng = tr.transform(a.anchor[1], a.anchor[0], direction=TransformDirection.INVERSE, errcheck=True)
    _, fields, east, north = load(a.analysis.resolve())
    spots = pick_spots(fields, east, north, anchor_bng, a.radius)
    out.mkdir(parents=True)
    world = out / "world"
    runs.make_world(world, a.pack.resolve(), a.anchor)
    (out / "routes").mkdir()
    summary = {"backend": a.backend, "anchor": a.anchor, "anchor_bng": list(anchor_bng), "views": {}}
    for name, s in spots.items():
        lon, lat = tr.transform(s["bng_e"], s["bng_n"], errcheck=True)
        x, z = local_xz(a.anchor, lat, lon)
        yaw = -s["bearing_deg"]  # engine yaw: degrees, 0 = north, counter-clockwise positive
        path = out / "routes" / f"view_{name}.json"
        path.write_text(json.dumps(route(x, z, yaw), indent=1), encoding="utf-8")
        stem = out / f"{name}-{a.backend}"
        shot = out / f"{name}-{a.backend}.png"
        args = [sys.executable, "-B", str(ROOT / "scripts" / "guard.py"), "--timeout", "300", "--memory-mib", "1536",
                "--cpu-percent", "50", "--", str(runs.EXE), "--worldforge", str(world), "--backend", a.backend,
                "--width", "1600", "--height", "900", "--script", str(path), "--duration", str(DURATION),
                "--screenshot", str(shot), "--screenshot-at", str(SHOT_AT), "--report", str(stem), "--log", f"{stem}.log"]
        t0 = time.time()
        with open(f"{stem}.guard.log", "wb") as g:
            code = subprocess.call(args, cwd=ROOT, stdout=g, stderr=subprocess.STDOUT)
        rep = json.loads(Path(f"{stem}.json").read_text(encoding="utf-8")) if Path(f"{stem}.json").exists() else {}
        final = (rep.get("final") or {}).get("position")
        ground = (rep.get("worldforge") or {}).get("ground_under_player") or {}
        summary["views"][name] = dict(s, local_x=round(x, 2), local_z=round(z, 2), yaw_deg=round(yaw, 2), exit=code,
                                      seconds=round(time.time() - t0), screenshot=str(shot) if shot.exists() else None,
                                      script_failed=rep.get("script_failed"), final_position=final,
                                      landed_error_m=math.hypot(final[0] - x, final[2] - z) if final else None,
                                      ground_holes=ground.get("holes"), max_penetration_m=ground.get("max_penetration_m"))
        print(f"{name}: exit {code}, screenshot {'yes' if shot.exists() else 'no'}", flush=True)
    missing = sorted({"shore", "smooth", "rolling", "steep"} - set(summary["views"]))
    bad = [n for n, v in summary["views"].items() if v["exit"] != 0 or not v["screenshot"] or v["script_failed"]
           or v["landed_error_m"] is None or v["landed_error_m"] > 1. or v["ground_holes"]]
    summary["missing_kinds"] = missing
    summary["result"] = "PASS" if not missing and not bad else "FAIL"
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps({"result": summary["result"], "missing": missing, "bad": bad}))
    return 0 if summary["result"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
