"""Coverage-aware geographic cache (V1.4, brief §8). Standard library only.

Three layers, each with its own identity:

  immutable sources    data/cache/ea/<product>-<year>-1m-<tile>.zip (+ extracted rasters ea/<role>/<file>) and the
                       Overture file listing/probe per release+dataset. Shared by every project; never rewritten.
  coverage extracts    data/cache/overture/<release>/<theme>-<type>/extracts/<key>/{features.geojson,selection.json}
                       key = sha256(provider, release, dataset, bbox, crs, extractor version). Reused by another
                       project only when its bbox CONTAINS the requested area; never overwritten (--refresh makes a
                       new extract).
  project metadata     <world>/geo_sources.json: which EA tiles and which Overture extracts THIS project uses.
                       Generation, H0, provenance and LiDAR heights read it, so projects cannot disturb each other.

V1.3 projects have no geo_sources.json: they keep reading the V1.3 layout (data/cache/ea/index.json and
data/cache/overture/<release>/<theme>-<type>/), unchanged, so Castlefield's outputs stay byte-identical. `adopt`
records a V1.3 project's current cache in geo_sources.json after checking the files cover its area.
"""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "cache"
SOURCES = "geo_sources.json"
EXTRACTOR_VERSION = 1


def progress(stage, dataset=None, done=None, total=None, unit=None, bytes_=None, message=None):
    """One machine-readable progress event on stderr (WorldBuilder shows stage, dataset, counts and bytes; total
    None = unknown, not stalled)."""
    ev = {"stage": stage}
    for k, v in (("dataset", dataset), ("done", done), ("total", total), ("unit", unit), ("bytes", bytes_),
                 ("message", message)):
        if v is not None:
            ev[k] = v
    print(json.dumps({"progress": ev}), file=sys.stderr, flush=True)


def write_json_atomic(path, doc):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".geo-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(doc, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def rel(path):
    """Repository-relative POSIX path (stored in project files)."""
    return Path(path).resolve().relative_to(ROOT.resolve()).as_posix()


# ---- project sources -------------------------------------------------------------------------------------------
def read_sources(world_dir):
    p = Path(world_dir) / SOURCES
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None


def update_sources(world_dir, section, value):
    doc = read_sources(world_dir) or {"version": 1}
    doc[section] = value
    write_json_atomic(Path(world_dir) / SOURCES, doc)
    return doc


def ea_index(world_dir, cache_root=None):
    """The EA product/tile index this project uses (V1.3 index.json format)."""
    doc = read_sources(world_dir) if world_dir else None
    if doc and "ea" in doc:
        return doc["ea"]
    legacy = Path(cache_root or CACHE) / "ea" / "index.json"
    if not legacy.is_file():
        raise SystemExit("no EA LiDAR recorded for this world: run Acquire Geographic Data")
    return json.loads(legacy.read_text(encoding="utf-8"))


def overture_dirs(world_dir, geo, cache_root=None):
    """{"<theme>-<type>": directory holding features.geojson + selection.json} for this project."""
    doc = read_sources(world_dir)
    if doc and "overture" in doc:
        return {k: ROOT / v for k, v in sorted(doc["overture"]["datasets"].items())}
    root = Path(cache_root or CACHE) / "overture" / geo["overture_release"]
    return {d.name: d for d in sorted(root.iterdir()) if (d / "selection.json").is_file()} if root.is_dir() else {}


# ---- coverage extracts ----------------------------------------------------------------------------------------
def extract_key(provider, release, dataset, bbox, crs="OGC:CRS84", version=EXTRACTOR_VERSION):
    canon = json.dumps({"provider": provider, "release": release, "dataset": dataset,
                        "bbox": [round(float(v), 7) for v in bbox], "crs": crs, "extractor": version},
                       sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:20]


def covers(outer, inner, eps=1e-9):
    return (outer[0] <= inner[0] + eps and outer[1] <= inner[1] + eps and outer[2] >= inner[2] - eps
            and outer[3] >= inner[3] - eps)


def find_extract(dataset_dir, bbox):
    """Smallest existing extract (new layout or a V1.3 extract) whose bbox contains `bbox`, else None. Only
    extracts whose features file still matches its recorded digest are offered."""
    from_dirs = []
    base = Path(dataset_dir)
    if (base / "selection.json").is_file():
        from_dirs.append(base)                      # V1.3 extract (release/dataset level)
    ex = base / "extracts"
    if ex.is_dir():
        from_dirs += sorted(d for d in ex.iterdir() if (d / "selection.json").is_file())
    best = None
    for d in from_dirs:
        try:
            sel = json.loads((d / "selection.json").read_text(encoding="utf-8"))
        except ValueError:
            continue
        bb = sel.get("bbox_wgs84")
        if not bb or not covers(bb, bbox) or not (d / "features.geojson").is_file():
            continue
        if sel.get("features_sha256") and sha256_file(d / "features.geojson") != sel["features_sha256"]:
            continue                                # tampered or interrupted: never reused
        area = (bb[2] - bb[0]) * (bb[3] - bb[1])
        if best is None or area < best[0]:
            best = (area, d)
    return best[1] if best else None


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def raster_covers(index, box):
    """Problems (empty = fine): every EA product must have tiles whose union covers `box` (EPSG:27700)."""
    problems = []
    for role, prod in sorted(index.get("products", {}).items()):
        tiles = prod.get("tiles", [])
        if not tiles:
            problems.append(f"EA {role}: no tiles")
            continue
        # EA 5 km tiles from their labels are not stored; use the coverage recorded at acquisition if present
        cov = [t.get("bounds_bng") for t in tiles if t.get("bounds_bng")]
        if not cov:
            continue                                # V1.3 records: coverage checked by h0.py's missing fraction
        # Split the requested box at every tile edge inside it; every resulting cell must lie in some tile.
        xs = sorted({box[0], box[2]} | {v for c in cov for v in (c[0], c[2]) if box[0] < v < box[2]})
        ys = sorted({box[1], box[3]} | {v for c in cov for v in (c[1], c[3]) if box[1] < v < box[3]})
        for i in range(len(xs) - 1):
            for j in range(len(ys) - 1):
                cx, cy = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
                if not any(c[0] <= cx <= c[2] and c[1] <= cy <= c[3] for c in cov):
                    problems.append(f"EA {role}: no tile covers ({cx:.0f}, {cy:.0f})")
        u = (min(c[0] for c in cov), min(c[1] for c in cov), max(c[2] for c in cov), max(c[3] for c in cov))
        if not covers(u, box, eps=1e-6):
            problems.append(f"EA {role}: tiles cover {[round(v) for v in u]}, the area needs {[round(v) for v in box]}")
    return problems
