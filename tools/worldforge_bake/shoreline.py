"""Read-only shoreline diagnostic on the pinned production analysis. Validation only.

  python -I -B tools/worldforge_bake/shoreline.py --exe build/windows/engine/forge/worldforge_lattice.exe
      --out D:/WorldForge/tests/<new folder>

Along three bank transects (steep, gentle, crossing a terrain tile edge) it reports every `spacing`
metres, never finer than 4 m: signed distance to the mapped lake edge (positive on land), height above
the lake in the bake's own vertical datum, slope, wetness, a mask confidence and the sample spacing.
It reads the analysis and the lattice bridge only. Nothing it writes is a bake input, a mask, texture
or weight for the game, or a water depth: the terrain has no surveyed lake bed. The M2 stream result
and its target are not touched.
"""
import argparse
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import sys

import numpy as np
from scipy import ndimage

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from canopy import interpolate_grid  # the pack's clamped cardinal cubic

# The pinned southern C bake and the nature pilot's world anchor (scripts/worldforge/prepare_nature.py).
ANALYSIS = "c2a6956be8e043de13130d10c21a508094719648e217acf7b8218a56a7abef16"
SOURCE = Path(r"D:\WorldForge\tests\m2-ground-south-C\analysis")
TESTS = Path(r"D:\WorldForge\tests")
ANCHOR = (54.57750791559553, -3.351243678446849)
FIELDS = ("pilot_lake", "ground_orthometric_m", "slope_deg", "wetness_index", "water_share", "water_body_mask", "play")

MIN_SPACING_M = 4.      # the pilot's visual grid; finer resampling of a 30 m analysis adds nothing
BANK_M = 60.            # bank slope: mean analysis slope on land within this distance of the shore
TILE_NEAR_M = 8.        # a tile edge this close to the shore makes a tile-crossing transect
SEPARATION_M = 150.     # the tile transect stays this far from the steep and gentle ones
S_FROM, S_TO = -84., 120.
CONTINUOUS = (("ground_orthometric_m", "ground"), ("slope_deg", "slope"), ("wetness_index", "wetness"))
COLUMNS = ("transect", "index", "s_m", "bng_e", "bng_n", "local_x", "local_z", "tile", "spacing_m", "mask",
           "shore_distance_m", "height_above_lake_m", "slope_deg", "wetness_index", "water_share",
           "confidence", "confidence_position", "confidence_agreement", "missing")


class Grid:
    """The 30 m analysis grid: cell centres from `origin` (the NW centre), rows south, columns east."""

    def __init__(self, *, lake, ground, slope, wetness, water_share, other_water, play, origin, step, lake_level_m):
        self.lake = np.asarray(lake, dtype=bool)
        if self.lake.ndim != 2 or min(self.lake.shape) < 4:
            raise ValueError("expected a 2-D grid of at least 4x4 cells")
        self.ground, self.slope, self.wetness, self.water_share = (
            np.asarray(a, dtype=np.float64) for a in (ground, slope, wetness, water_share))
        self.other_water, self.play = np.asarray(other_water, dtype=bool), np.asarray(play, dtype=bool)
        for a in (self.ground, self.slope, self.wetness, self.water_share, self.other_water, self.play):
            if a.shape != self.lake.shape:
                raise ValueError("every field must share the lake grid")
        share = self.water_share[np.isfinite(self.water_share)]
        if ((share < 0) | (share > 1)).any():
            raise ValueError("water_share must be a fraction")
        if not self.lake.any() or self.lake.all():
            raise ValueError("expected both lake and land cells")
        self.step, self.lake_level_m = float(step), float(lake_level_m)
        self.origin = (float(origin[0]), float(origin[1]))
        if not (self.step > 0 and math.isfinite(self.step) and math.isfinite(self.lake_level_m) and
                all(map(math.isfinite, self.origin))):
            raise ValueError("invalid grid geometry or lake level")
        rows, cols = self.lake.shape
        self.west, self.north = self.origin[0]-self.step/2, self.origin[1]+self.step/2
        self.east, self.south = self.west+cols*self.step, self.north-rows*self.step
        # A land point's nearest lake point lies on a lake cell; a lake point's nearest land point lies
        # on a land cell that touches the lake (its segment to the point stays inside the lake).
        rim = ndimage.binary_dilation(self.lake, structure=np.ones((3, 3), bool)) & ~self.lake
        self.lake_boxes, self.rim_boxes = self._boxes(self.lake), self._boxes(rim)

    def _boxes(self, mask):
        r, c = np.nonzero(mask)
        w, n = self.west+c*self.step, self.north-r*self.step
        return np.stack([w, n-self.step, w+self.step, n], axis=1)

    def cell(self, east, north):
        """(row, column, inside) of the cell containing each point; edges belong to the east/south cell."""
        ok = np.isfinite(east) & np.isfinite(north)
        c = np.floor(np.where(ok, (east-self.west)/self.step, -1)).astype(np.int64)
        r = np.floor(np.where(ok, (self.north-north)/self.step, -1)).astype(np.int64)
        rows, cols = self.lake.shape
        inside = ok & (r >= 0) & (r < rows) & (c >= 0) & (c < cols)
        return np.where(inside, r, 0), np.where(inside, c, 0), inside


def _nearest(boxes, east, north):
    qe = np.clip(east[:, None], boxes[None, :, 0], boxes[None, :, 2])
    qn = np.clip(north[:, None], boxes[None, :, 1], boxes[None, :, 3])
    d2 = (qe-east[:, None])**2+(qn-north[:, None])**2
    k = np.argmin(d2, axis=1)
    i = np.arange(len(east))
    return np.sqrt(d2[i, k]), qe[i, k], qn[i, k]


def _field(grid, a, east, north):
    """Interpolated values, NaN where the 4x4 support is incomplete (`short`) or holds nodata (`bad`)."""
    rows, cols = a.shape
    u, v = (east-grid.origin[0])/grid.step, (grid.origin[1]-north)/grid.step
    ok = np.isfinite(u) & np.isfinite(v) & (u >= 1) & (u < cols-2) & (v >= 1) & (v < rows-2)
    out = np.full(east.shape, np.nan)
    bad = np.zeros(east.shape, bool)
    idx = np.nonzero(ok)[0]
    if len(idx):
        i, j = np.floor(u[idx]).astype(np.int64), np.floor(v[idx]).astype(np.int64)
        finite = np.ones(len(idx), bool)
        for y in range(4):
            for x in range(4):
                finite &= np.isfinite(a[j+y-1, i+x-1])
        good = idx[finite]
        if len(good):
            out[good] = interpolate_grid(a, grid.origin[0], grid.origin[1], grid.step, east[good], north[good])
        bad[idx[~finite]] = True
    return out, ~ok, bad


def _num(v):
    v = float(v)
    return v if math.isfinite(v) else None


def sample(grid, east, north, to_local):
    """One record per point. Missing values are None and named in `missing`, never filled."""
    east, north = np.broadcast_arrays(np.atleast_1d(np.asarray(east, np.float64)),
                                      np.atleast_1d(np.asarray(north, np.float64)))
    east, north = east.ravel().copy(), north.ravel().copy()
    r, c, inside = grid.cell(east, north)
    lake = inside & grid.lake[r, c]
    x, z = (np.asarray(v, np.float64) for v in to_local(east, north))
    distance = np.full(east.shape, np.nan)
    beyond = np.zeros(east.shape, bool)
    for in_lake, boxes in ((False, grid.lake_boxes), (True, grid.rim_boxes)):
        sel = np.nonzero(inside & (lake == in_lake))[0]
        if not len(sel):
            continue
        d, qe, qn = _nearest(boxes, east[sel], north[sel])
        margin = np.minimum.reduce([east[sel]-grid.west, grid.east-east[sel], north[sel]-grid.south,
                                    grid.north-north[sel]])
        qx, qz = (np.asarray(v, np.float64) for v in to_local(qe, qn))
        local = np.hypot(x[sel]-qx, z[sel]-qz)
        distance[sel] = np.where(d > margin, np.nan, -local if in_lake else local)
        beyond[sel] = d > margin
    fields = {name: _field(grid, getattr(grid, attr), east, north) for name, attr in CONTINUOUS}
    share = np.where(inside, grid.water_share[r, c], np.nan)
    out = []
    for k in range(len(east)):
        row = {"bng_e": float(east[k]), "bng_n": float(north[k]), "local_x": _num(x[k]), "local_z": _num(z[k])}
        if not inside[k]:
            row.update(mask=None, shore_distance_m=None, height_above_lake_m=None, slope_deg=None,
                       wetness_index=None, water_share=None, confidence=None, confidence_position=None,
                       confidence_agreement=None, missing=["outside_grid"])
            out.append(row)
            continue
        missing = ["shore_beyond_grid"] if beyond[k] else []
        values = {}
        for name, (v, short, bad) in fields.items():
            values[name] = _num(v[k])
            if short[k]:
                missing.append(name+":incomplete_support")
            elif bad[k]:
                missing.append(name+":nodata")
        d, ws = _num(distance[k]), _num(share[k])
        if ws is None:
            missing.append("water_share:nodata")
        position = agreement = confidence = None
        if d is not None and ws is not None:
            position = min(1., abs(d)/(grid.step/2))
            agreement = ws if lake[k] else 1.-ws
            confidence = min(position, agreement)
        ground = values["ground_orthometric_m"]
        row.update(mask="lake" if lake[k] else "land", shore_distance_m=d,
                   height_above_lake_m=None if ground is None else ground-grid.lake_level_m,
                   slope_deg=values["slope_deg"], wetness_index=values["wetness_index"], water_share=ws,
                   confidence=confidence, confidence_position=position, confidence_agreement=agreement,
                   missing=missing)
        out.append(row)
    return out


def transect(grid, origin, direction, s_from, s_to, spacing, to_local, locate=None):
    """Samples at origin + s * direction for s = s_from, s_from + spacing, ... <= s_to (BNG metres)."""
    spacing = float(spacing)
    if not (math.isfinite(spacing) and spacing >= MIN_SPACING_M):
        raise ValueError(f"sample spacing {spacing!r} m is not finite or is below the 4 m resampling limit")
    de, dn = (float(v) for v in direction)
    norm = math.hypot(de, dn)
    if not (math.isfinite(norm) and norm > 0):
        raise ValueError("transect direction must be a finite nonzero vector")
    de, dn = de/norm, dn/norm
    s_from, s_to = float(s_from), float(s_to)
    if not (math.isfinite(s_from) and math.isfinite(s_to) and s_to >= s_from):
        raise ValueError("invalid transect range")
    s = s_from+spacing*np.arange(int(math.floor((s_to-s_from)/spacing+1e-9))+1)
    east, north = origin[0]+s*de, origin[1]+s*dn
    rows = []
    for k, rec in enumerate(sample(grid, east, north, to_local)):
        prev = rows[-1] if rows else None
        gap = None
        if prev is not None and None not in (prev["local_x"], rec["local_x"]):
            gap = math.hypot(rec["local_x"]-prev["local_x"], rec["local_z"]-prev["local_z"])
        tile = None if locate is None else int(locate(float(east[k]), float(north[k])))
        rows.append({"s_m": float(s[k]), **rec, "tile": tile, "spacing_m": gap})
    return rows


def summarise(rows):
    crossings, tiles = [], []
    lipschitz, height_step = 0., 0.
    for a, b in zip(rows, rows[1:]):
        da, db = a["shore_distance_m"], b["shore_distance_m"]
        if a["mask"] and b["mask"] and a["mask"] != b["mask"]:
            if da is not None and db is not None and da != db:
                at = a["s_m"]+(b["s_m"]-a["s_m"])*da/(da-db)
            else:
                at = (a["s_m"]+b["s_m"])/2
            crossings.append({"s_m": at, "to": b["mask"]})
        if da is not None and db is not None and b["spacing_m"]:
            lipschitz = max(lipschitz, abs(db-da)/b["spacing_m"])
        if a["height_above_lake_m"] is not None and b["height_above_lake_m"] is not None:
            height_step = max(height_step, abs(b["height_above_lake_m"]-a["height_above_lake_m"]))
        if a["tile"] is not None and b["tile"] is not None and a["tile"] != b["tile"]:
            tiles.append({"s_m": (a["s_m"]+b["s_m"])/2, "from": a["tile"], "to": b["tile"]})
    bank = [r["slope_deg"] for r in rows if r["shore_distance_m"] is not None and r["slope_deg"] is not None
            and 0 < r["shore_distance_m"] <= BANK_M]
    land = [r for r in rows if r["mask"] == "land" and r["shore_distance_m"] is not None]
    near = min(land, key=lambda r: abs(r["shore_distance_m"]-BANK_M), default=None)
    conf = [r["confidence"] for r in rows if r["confidence"] is not None]
    wet = [r["wetness_index"] for r in rows if r["wetness_index"] is not None]
    return {"samples": len(rows), "spacing_m": rows[1]["s_m"]-rows[0]["s_m"] if len(rows) > 1 else None,
            "shore_crossings": crossings, "tile_crossings": tiles,
            "bank_mean_slope_deg": float(np.mean(bank)) if bank else None,
            "height_above_lake_near_60m_inland_m": None if near is None else near["height_above_lake_m"],
            "wetness_index_min_max": [min(wet), max(wet)] if wet else None,
            "confidence_min": min(conf) if conf else None,
            "lipschitz_max": lipschitz, "max_height_step_m": height_step,
            "missing_samples": sum(1 for r in rows if r["missing"])}


def candidates(grid):
    """Play-square land cells beside the lake, off other mapped water, with the direction away from the
    lake along the gradient of the mask smoothed by a one-cell Gaussian. Row-major order."""
    beside = ndimage.binary_dilation(grid.lake, structure=ndimage.generate_binary_structure(2, 1)) & ~grid.lake
    smooth = ndimage.gaussian_filter(grid.lake.astype(np.float64), sigma=1., mode="nearest")
    rows, cols = grid.lake.shape
    out = []
    for r, c in zip(*np.nonzero(beside & grid.play & ~grid.other_water)):
        if not (0 < r < rows-1 and 0 < c < cols-1):
            continue
        ge = (smooth[r, c+1]-smooth[r, c-1])/(2*grid.step)
        gn = (smooth[r-1, c]-smooth[r+1, c])/(2*grid.step)
        norm = math.hypot(ge, gn)
        if norm > 0:
            out.append((int(r), int(c), -ge/norm, -gn/norm))
    return out


def _usable(grid, rows):
    """Complete, starts in the lake, ends on land, one crossing, inside play, off other mapped water."""
    if any(r["missing"] for r in rows):
        return False
    masks = [r["mask"] for r in rows]
    if masks[0] != "lake" or masks[-1] != "land" or sum(a != b for a, b in zip(masks, masks[1:])) != 1:
        return False
    r, c, inside = grid.cell(np.array([x["bng_e"] for x in rows]), np.array([x["bng_n"] for x in rows]))
    return bool(inside.all() and grid.play[r, c].all() and not grid.other_water[r, c].any())


def choose(grid, to_local, locate, rank_from, *, s_from, s_to, spacing):
    usable = []
    for r, c, de, dn in candidates(grid):
        centre = (grid.origin[0]+c*grid.step, grid.origin[1]-r*grid.step)
        rows = transect(grid, centre, (de, dn), s_from, s_to, spacing, to_local)
        if _usable(grid, rows):
            s = summarise(rows)
            if s["bank_mean_slope_deg"] is not None:
                usable.append({"cell": [r, c], "origin": list(centre), "direction": [de, dn], "summary": s})
    if len(usable) < 3:
        raise ValueError("fewer than three complete bank transects")
    steep = min(usable, key=lambda t: (-t["summary"]["bank_mean_slope_deg"], t["cell"]))
    gentle = min(usable, key=lambda t: (t["summary"]["bank_mean_slope_deg"], t["cell"]))
    if steep is gentle:
        raise ValueError("the steep and gentle banks coincide")
    apart = [t for t in usable if all(math.dist(t["origin"], o["origin"]) >= SEPARATION_M for o in (steep, gentle))]
    apart.sort(key=lambda t: (math.dist(t["origin"], rank_from), t["cell"]))
    tile = None
    for t in apart:
        s0 = t["summary"]["shore_crossings"][0]["s_m"]
        ends = [(t["origin"][0]+s*t["direction"][0], t["origin"][1]+s*t["direction"][1])
                for s in (s0-TILE_NEAR_M, s0+TILE_NEAR_M)]
        if locate(*ends[0]) != locate(*ends[1]):
            tile = t
            break
    if tile is None:
        raise ValueError("no bank transect crosses a tile edge within 8 m of its shore")
    out = {}
    for name, t in (("steep", steep), ("gentle", gentle), ("tile", tile)):
        rows = transect(grid, t["origin"], t["direction"], s_from, s_to, spacing, to_local, locate)
        out[name] = {"cell": t["cell"], "origin": t["origin"], "direction": t["direction"],
                     "bearing_deg": math.degrees(math.atan2(t["direction"][0], t["direction"][1])) % 360.,
                     "s_range_m": [s_from, s_to], "samples": rows, "summary": summarise(rows)}
    return out


def load_analysis(directory, expected_sha):
    """The pinned analysis fields as a Grid, after checking the manifest and every field digest."""
    directory = Path(directory)
    raw = (directory/"manifest.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha:
        raise ValueError("analysis manifest does not match the pinned digest")
    manifest = json.loads(raw)
    x0, y0, x1, y1 = (float(v) for v in manifest["extent"])
    step = float(manifest["spacing_m"])
    shape = (int(round((y1-y0)/step)), int(round((x1-x0)/step)))
    arrays, digests = {}, {}
    for name in FIELDS:
        spec = manifest["fields"][name]
        data = (directory/(name+".bin")).read_bytes()
        if hashlib.sha256(data).hexdigest() != spec["sha256"]:
            raise ValueError(f"{name} does not match its manifest digest")
        dtype = np.dtype(spec["dtype"])
        if tuple(spec["shape"]) != shape or len(data) != dtype.itemsize*shape[0]*shape[1]:
            raise ValueError(f"{name} does not cover the analysis extent")
        arrays[name], digests[name] = np.frombuffer(data, dtype=dtype).reshape(shape), spec["sha256"]
    lake = arrays["pilot_lake"].astype(bool)
    grid = Grid(lake=lake, ground=arrays["ground_orthometric_m"], slope=arrays["slope_deg"],
                wetness=arrays["wetness_index"], water_share=arrays["water_share"],
                other_water=(arrays["water_body_mask"] != 0) & ~lake, play=arrays["play"].astype(bool),
                origin=(x0+step/2, y1-step/2), step=step, lake_level_m=manifest["hydrology"]["lake_level_m"])
    return grid, digests


def fresh_output(out, root):
    out, root = Path(out).resolve(), Path(root).resolve(strict=True)
    if out == root or out.exists() or not out.is_relative_to(root):
        raise ValueError(f"expected a new folder under {root}")
    return out


def _portable(obj, key=None):
    """Tile keys are unsigned 64-bit: write them as 16 hex digits, as the pack names its tiles."""
    if isinstance(obj, dict):
        return {k: _portable(v, k) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_portable(v) for v in obj]
    if key in ("tile", "from", "to") and isinstance(obj, int) and not isinstance(obj, bool):
        return f"{obj:016x}"
    return obj


def _cell(v):
    if v is None:
        return ""
    if isinstance(v, list):
        return ";".join(v)
    if isinstance(v, float):
        return f"{v:.6f}"
    return str(v)


def write_outputs(out, record, transects):
    out = Path(out)
    out.mkdir(exist_ok=False)
    doc = json.dumps(_portable(dict(record, transects=transects)), indent=1, allow_nan=False)+"\n"
    table = io.StringIO()
    w = csv.writer(table, lineterminator="\n")
    w.writerow(COLUMNS)
    for name, t in transects.items():
        for k, row in enumerate(t["samples"]):
            row = _portable(row)
            w.writerow([name, k]+[_cell(row[c]) for c in COLUMNS[2:]])
    digests = {}
    for fname, text in (("shoreline.json", doc), ("shoreline.csv", table.getvalue())):
        data = text.encode("utf-8")
        with (out/fname).open("xb") as f:
            f.write(data)
        digests[fname] = hashlib.sha256(data).hexdigest()
    return digests


def verify(chosen):
    """Self-checks on the real transects, reported in the output and the exit code."""
    s = {k: t["summary"] for k, t in chosen.items()}
    gaps = [r["spacing_m"] for t in chosen.values() for r in t["samples"][1:]]
    tile = s["tile"]
    shore = tile["shore_crossings"][0]["s_m"] if tile["shore_crossings"] else None
    return {"three_transects": list(chosen) == ["steep", "gentle", "tile"],
            "no_missing_samples": all(v["missing_samples"] == 0 for v in s.values()),
            "one_shore_crossing_lake_to_land": all([c["to"] for c in v["shore_crossings"]] == ["land"] for v in s.values()),
            "distance_continuous_lipschitz_le_1": all(v["lipschitz_max"] <= 1.+1e-6 for v in s.values()),
            "local_spacing_ge_4m": all(g is not None and g >= MIN_SPACING_M for g in gaps),
            "tile_edge_within_8m_of_shore": shore is not None and any(
                abs(c["s_m"]-shore) <= TILE_NEAR_M for c in tile["tile_crossings"]),
            "steep_bank_steeper_than_gentle": s["steep"]["bank_mean_slope_deg"] > s["gentle"]["bank_mean_slope_deg"]}


METHODS = {
    "shore_distance_m": "Exact distance to the boundary of the union of 30 m pilot_lake cells, each cell a square. "
                        "The nearest boundary point is found on the BNG grid and the separation is measured in local "
                        "metres. Positive on land, negative in the lake. Null where a nearer shore could lie outside "
                        "the analysis grid.",
    "height_above_lake_m": "ground_orthometric_m by the pack's clamped cardinal cubic (canopy.interpolate_grid) minus "
                           "hydrology.lake_level_m. Both are EGM2008 orthometric metres. Over the lake this is the "
                           "measured water surface, not a depth: the terrain has no surveyed lake bed.",
    "slope_deg": "The analysis slope field, same interpolation.",
    "wetness_index": "The analysis wetness index field, same interpolation.",
    "water_share": "WorldCover permanent-water share of the containing cell, independent of the GLO-30 water body "
                   "mask behind pilot_lake.",
    "confidence": "min(position, agreement). position = min(1, |shore_distance_m| / 15 m), half a 30 m cell; "
                  "agreement = water_share in lake cells and 1 - water_share on land. A diagnostic score, not a "
                  "probability.",
    "spacing_m": "Local distance to the previous sample. The requested spacing is in BNG metres and may not be "
                 "below 4 m.",
    "tile": "The level-16 canonical tile containing the sample, from worldforge_lattice.exe locate, 16 hex digits.",
    "selection": "Candidates are play-square land cells 4-adjacent to the lake and off other mapped water. Each "
                 "transect passes through the cell centre, pointing away from the lake along the gradient of the "
                 "lake mask smoothed by a one-cell Gaussian. It must have no missing value, start in the lake, end "
                 "on land, cross the shore once and stay in the play square off other mapped water. Steep and gentle "
                 "have the largest and smallest mean slope_deg on land within 60 m of the shore. The tile transect "
                 "is the remaining one nearest the anchor, at least 150 m from both, whose tile changes between "
                 "8 m either side of its shore crossing.",
}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--analysis", type=Path, default=SOURCE)
    ap.add_argument("--exe", type=Path, required=True, help="worldforge_lattice.exe")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--spacing", type=float, default=MIN_SPACING_M)
    a = ap.parse_args()
    try:
        out = fresh_output(a.out, TESTS)
    except ValueError as e:
        ap.error(str(e))
    exe = a.exe.resolve(strict=True)
    import loweswater as lw                       # pinned projection; puts scripts/worldforge on the path
    import m2_loweswater_views as views
    import pack
    from pyproj.enums import TransformDirection

    grid, digests = load_analysis(a.analysis, ANALYSIS)
    tr = lw.projection()

    def to_local(east, north):
        lon, lat = tr.transform(np.atleast_1d(east), np.atleast_1d(north), errcheck=True)
        xz = np.array([views.local_xz(ANCHOR, float(p), float(q)) for p, q in zip(lat, lon)]).reshape(-1, 2)
        return xz[:, 0], xz[:, 1]

    def locate(east, north):
        lon, lat = tr.transform(east, north, errcheck=True)
        return pack.locate(exe, float(lat), float(lon))

    anchor = tr.transform(ANCHOR[1], ANCHOR[0], direction=TransformDirection.INVERSE, errcheck=True)
    chosen = choose(grid, to_local, locate, anchor, s_from=S_FROM, s_to=S_TO, spacing=a.spacing)
    checks = verify(chosen)
    record = {"format": "worldforge-shoreline-diagnostic", "version": 1,
              "purpose": "validation only: never a bake input, game mask, texture, visual weight or water depth",
              "analysis": str(a.analysis.resolve()), "analysis_manifest_sha256": ANALYSIS, "field_sha256": digests,
              "crs": "EPSG:27700", "projection": tr.definition,
              "anchor_lat_lon_deg": list(ANCHOR), "anchor_bng_m": [float(v) for v in anchor],
              "local_axes": "x east, z south, metres on the anchor's tangent plane (m2_loweswater_views.local_xz)",
              "lake_level_m": grid.lake_level_m,
              "vertical_datum": "EGM2008 orthometric metres for ground_orthometric_m and lake_level_m",
              "spacing_m": a.spacing, "min_spacing_m": MIN_SPACING_M, "s_range_m": [S_FROM, S_TO],
              "lattice_bridge_sha256": hashlib.sha256(exe.read_bytes()).hexdigest(),
              "methods": METHODS, "checks": checks}
    files = write_outputs(out, record, chosen)
    for name, t in chosen.items():
        s = t["summary"]
        print(name, "cell", t["cell"], "bearing %.1f" % t["bearing_deg"], "bank slope %.2f deg" % s["bank_mean_slope_deg"],
              "shore at s = %.2f m" % s["shore_crossings"][0]["s_m"], "tiles", len(s["tile_crossings"]),
              "lipschitz %.6f" % s["lipschitz_max"], "confidence min %.3f" % s["confidence_min"])
    print("checks", json.dumps(checks))
    for name, sha in files.items():
        print(name, sha)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
