"""V1.5 derived, read-only geographic preview; never publishes or changes a source world.

Build 8/12/16 km extents from an existing geographic cache. Missing coverage stays missing.
One 1 km tile is sampled at a time; no full-resolution city raster or detailed mesh is loaded.
Output is disposable and revision-bound, for BobbinMill --studio --geo-preview OUT/index.json.
"""
import argparse
from contextlib import ExitStack
import hashlib
import json
import math
from pathlib import Path
import time

import numpy as np
from sources import Raster

TILE_M, GRID_N = 1000, 32
STEP = TILE_M / GRID_N


def read_json(path, limit=64 << 20):
    if path.stat().st_size > limit:
        raise ValueError(f"Input exceeds {limit} bytes: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def cache_path(root, relative):
    parts = Path(relative).parts
    if parts[:2] != ("data", "cache") or ".." in parts:
        raise ValueError("Expected a data/cache relative source path")
    result = root.joinpath(*parts[2:]).resolve()
    if not result.is_relative_to(root.resolve()):
        raise ValueError("Cache path escapes cache root")
    return result


class CachedTerrain:
    def __init__(self, stack, paths, world):
        import rasterio
        self.world = world
        self.datasets = [stack.enter_context(rasterio.open(p)) for p in paths]
        for ds in self.datasets:
            if ds.crs.to_epsg() != 27700 or ds.res != (1.0, 1.0) or ds.transform.b or ds.transform.d:
                raise ValueError("Preview requires north-up EPSG:27700, 1 m EA source terrain")

    def sample(self, x, y):
        from rasterio.windows import Window, from_bounds
        x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        result = np.full(x.shape, np.nan)
        e, n = x + self.world["origin_e"], y + self.world["origin_n"]
        for ds in self.datasets:
            b = ds.bounds
            valid = (e > b.left) & (e < b.right) & (n > b.bottom) & (n < b.top)
            if not valid.any():
                continue
            box = (max(b.left, e[valid].min() - 2), max(b.bottom, n[valid].min() - 2),
                   min(b.right, e[valid].max() + 2), min(b.top, n[valid].max() + 2))
            win = from_bounds(*box, transform=ds.transform)
            # Expand to integral source pixels so the same point has the same neighbours in every tile.
            c, r = math.floor(win.col_off), math.floor(win.row_off)
            win = Window(c, r, math.ceil(win.col_off + win.width) - c, math.ceil(win.row_off + win.height) - r)
            values = ds.read(1, window=win, masked=True).astype(np.float64).filled(np.nan)
            if min(values.shape) < 2:
                continue
            wt = ds.window_transform(win)
            raster = Raster(values - self.world["h0"], wt.c - self.world["origin_e"], wt.f - self.world["origin_n"])
            sampled = raster.bilinear(x, y)
            result = np.where(np.isfinite(result), result, sampled)
        return result


def make_tile(sample, x0, y0, protected, cell_m):
    # One-sample apron gives matching central-difference normals across tile boundaries.
    axis = np.arange(-1, GRID_N + 2) * STEP
    x, y = np.meshgrid(x0 + axis, y0 + axis)
    h = np.round(sample(x, y), 4)
    core = h[1:-1, 1:-1]
    quads = np.isfinite(core[:-1, :-1]) & np.isfinite(core[:-1, 1:]) & np.isfinite(core[1:, :-1]) & np.isfinite(core[1:, 1:])
    known = int(quads.sum())
    # Conservative rectangle intersection, not centre-only: protects non-grid-aligned authored cells too.
    for row in range(GRID_N):
        for col in range(GRID_N):
            xa, ya = x0 + col * STEP, y0 + row * STEP
            cells = ((cx, cy) for cx in range(math.floor(xa / cell_m), math.ceil((xa + STEP) / cell_m))
                     for cy in range(math.floor(ya / cell_m), math.ceil((ya + STEP) / cell_m)))
            if any(c in protected for c in cells):
                quads[row, col] = False
    return {"version": 1, "x0": x0, "y0": y0, "n": GRID_N, "step": STEP,
            "heights": [float(v) if np.isfinite(v) else None for v in h.ravel()],
            "quads": quads.astype(int).ravel().tolist(), "lines": [],
            "known_quads": known, "drawn_quads": int(quads.sum())}


def vectors(world_dir, cache, world, geo, sources):
    import shapely
    from shapely.geometry import shape
    from pyproj import Transformer
    transform = Transformer.from_crs(4326, 27700, always_xy=True)
    dx, dy = geo.get("vector_alignment_offset_m", [0, 0])
    features, records = [], []
    kinds = {"transportation-segment": "road", "base-water": "water", "buildings-building": "building"}
    for dataset, kind in kinds.items():
        relative = sources.get("overture", {}).get("datasets", {}).get(dataset)
        folder = cache_path(cache, relative) if relative else cache / "overture" / geo["overture_release"] / dataset
        path = folder / "features.geojson"
        if not path.is_file():
            records.append({"dataset": dataset, "missing": True})
            continue
        selection = read_json(folder / "selection.json")
        raw = path.read_bytes() if path.stat().st_size <= 64 << 20 else b""
        digest = hashlib.sha256(raw).hexdigest()
        if not raw or digest != selection["features_sha256"]:
            raise ValueError(f"Vector cache digest mismatch or oversized input: {dataset}")
        records.append({"dataset": dataset, "sha256": digest, "coverage_wgs84": selection.get("bbox_wgs84"),
                        "licence": "See source selection.json and per-feature attribution", "selection": selection})
        def local(coords):
            e, n = transform.transform(coords[:, 0], coords[:, 1])
            return np.stack([np.asarray(e) - world["origin_e"] + dx, np.asarray(n) - world["origin_n"] + dy], axis=1)
        for f in json.loads(raw)["features"]:
            if kind == "water" and f["properties"].get("subtype") == "physical":
                continue
            g = shapely.transform(shape(f["geometry"]), local)
            if not g.is_valid:
                g = shapely.make_valid(g)
            if g.geom_type in ("Polygon", "MultiPolygon"):
                g = g.boundary
            g = g.simplify(3.0, preserve_topology=True)
            k = "rail" if kind == "road" and f["properties"].get("subtype") == "rail" else kind
            features.append((g, k))
    return features, records


def protected_area(protected, cell_m):
    import shapely
    return shapely.union_all([shapely.box(cx * cell_m, cy * cell_m, (cx + 1) * cell_m, (cy + 1) * cell_m)
                              for cx, cy in protected]) if protected else None


def add_lines(tile, features, tree, sample, protected=None):
    import shapely
    box = shapely.box(tile["x0"], tile["y0"], tile["x0"] + TILE_M, tile["y0"] + TILE_M)
    # Reference lines never cross published (detailed) owner cells: Studio draws the real world there.
    clip = box.difference(protected) if protected is not None else box
    def lines(geom):
        if geom.geom_type == "LineString":
            yield list(geom.coords)
        elif hasattr(geom, "geoms"):
            for part in geom.geoms:
                yield from lines(part)
    dropped = 0
    for i in sorted(tree.query(box)):
        geom, kind = features[int(i)]
        for points in lines(geom.intersection(clip)):
            if len(points) < 2:
                continue
            p = np.asarray(points)[:, :2]
            z = sample(p[:, 0], p[:, 1])
            for a, b, za, zb in zip(p[:-1], p[1:], z[:-1], z[1:]):
                if not (np.isfinite(za) and np.isfinite(zb)):
                    continue
                if len(tile["lines"]) >= 4096:
                    dropped += 1
                    continue
                tile["lines"].append([kind, *np.round([a[0], a[1], za + .5, b[0], b[1], zb + .5], 3).tolist()])
    tile["omitted_segments"] = dropped


def build(world_dir, cache, out, size_km):
    import shapely
    start = time.perf_counter()
    world_dir, cache, out = world_dir.resolve(), cache.resolve(), out.resolve()
    if out.is_relative_to(world_dir) or out.is_relative_to(cache) or out.exists():
        raise ValueError("Choose a new output directory outside the source world and cache")
    world = read_json(world_dir / "world.json")
    if world["crs"] != "EPSG:27700" or world.get("h0") is None:
        raise ValueError("A fixed EPSG:27700 origin and vertical datum are required")
    sources, geo = read_json(world_dir / "geo_sources.json"), read_json(world_dir / "geo.json")
    head = (world_dir / "store/active").read_text().strip()
    if len(head) != 64 or any(c not in "0123456789abcdef" for c in head):
        raise ValueError("Invalid active revision")
    rev_path = world_dir / "store/revisions" / head
    if rev_path.stat().st_size > 64 << 20:
        raise ValueError("Revision exceeds index budget")
    raw = rev_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != head:
        raise ValueError("Revision digest mismatch")
    rev = json.loads(raw)
    if rev["world"] != world["id"]:
        raise ValueError("Source world/revision mismatch")
    protected = {tuple(p["owner_cell"]) for p in rev["placements"]}
    tiles = sources["ea"]["products"]["dtm"]["tiles"]
    paths = [cache_path(cache, t["geotiff"]) for t in tiles]
    # Streaming hash verification, no raster-sized byte string.
    for path, t in zip(paths, tiles):
        with path.open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        if digest != t["members"][path.name]:
            raise ValueError(f"Terrain cache digest mismatch: {path.name}")
    feats, provenance = vectors(world_dir, cache, world, geo, sources)
    tree = shapely.STRtree([f[0] for f in feats])
    protected_poly = protected_area(protected, rev["cell_m"])
    index = {"version": 1, "world": world, "revision": head, "size_km": size_km, "tile_m": TILE_M,
             "protected_owner_cells": sorted(protected), "tiles": [], "sources": {"terrain": tiles, "vectors": provenance},
             "limitations": ["Uncovered terrain is omitted, never zero-filled", "No physics or publishing",
                             "Vector lines follow measured ground, not engineered bridge/road elevations",
                             "Buildings are footprint outlines, not detailed geometry",
                             "Existing published owner cells excluded from coarse terrain",
                             "Source geographic alignment and vertical datum retained"]}
    out.mkdir(parents=True)
    with ExitStack() as stack:
        terrain = CachedTerrain(stack, paths, world)
        for y in range(-size_km // 2, size_km // 2):
            for x in range(-size_km // 2, size_km // 2):
                tile = make_tile(terrain.sample, x * TILE_M, y * TILE_M, protected, rev["cell_m"])
                if tile["known_quads"]:
                    add_lines(tile, feats, tree, terrain.sample, protected_poly)
                raw = json.dumps(tile, separators=(",", ":"), allow_nan=False).encode()
                digest = hashlib.sha256(raw).hexdigest()
                (out / f"{digest}.json").write_bytes(raw)
                index["tiles"].append({"x0": tile["x0"], "y0": tile["y0"], "digest": digest,
                                       "known_quads": tile["known_quads"], "drawn_quads": tile["drawn_quads"],
                                       "segments": len(tile["lines"]), "omitted_segments": tile.get("omitted_segments", 0)})
    known = sum(t["known_quads"] for t in index["tiles"])
    index["coverage_fraction"] = known / (len(index["tiles"]) * GRID_N**2)
    # Index last: interrupted builds cannot be mistaken for a finished preview.
    (out / "index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    return {"size_km": size_km, "tiles": len(index["tiles"]), "coverage_fraction": index["coverage_fraction"],
            "segments": sum(t["segments"] for t in index["tiles"]), "elapsed_s": round(time.perf_counter() - start, 3),
            "bytes": sum(p.stat().st_size for p in out.iterdir()), "revision": head}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--world", type=Path, required=True)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--size-km", type=int, choices=(8, 12, 16), default=8)
    args = p.parse_args()
    print(json.dumps(build(args.world, args.cache, args.out, args.size_km)))
