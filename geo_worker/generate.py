"""Generate one development chunk of a geographic world from the local provider cache.

  python -B geo_worker/generate.py --world worlds/castlefield --chunk 0 0 [--force] [--offline]
  python -B geo_worker/generate.py --world worlds/castlefield --order-test 0 0 1 0

Output: <world>/source/chunks/c_<i>_<j>/{chunk.json, conflicts.json, meshes/*.glb} and the shared
tree asset <world>/source/shared/tree_broadleaf.glb.  Generation reads only the cache (and the
world's overrides + published neighbour chunks); `--offline` additionally refuses to fetch
anything and verifies cached digests, and produces byte-identical output on every rerun.
A completed chunk is never overwritten without --force; locked records survive --force.
"""
MAX_EXITS = 60  # leaves room for generated access steps under the 64-point limit
import argparse
import hashlib
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import shapely
import shapely.ops

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import buildings as bmod   # noqa: E402
import roads as rmod       # noqa: E402
import terrain as tmod     # noqa: E402
import vegetation as vmod  # noqa: E402
import water as wmod       # noqa: E402
from common import (GENERATOR, MaterialTable, canonical, chunk_of, partition_by_chunk, rnd,  # noqa: E402
                    sha256_bytes, split_polyline_on_grid, stable_id, yaw_from_direction, yaw_quaternion)
from grid import bounds as tile_bounds  # noqa: E402

TREE_SOURCE = "asset/tree_broadleaf_v1"
TREE_ASSET = stable_id("bobbinmill", TREE_SOURCE, "asset")
TREE_GLB = "shared/tree_broadleaf.glb"


class Plans:
    """Global, chunk-independent plans derived from the cache (computed once per run)."""

    def __init__(self, src, world, geo, materials):
        self.src, self.world, self.geo, self.mt = src, world, geo, materials
        cm = world["chunk_m"]
        self.chunk_m = cm
        self.cell_m = world["cell_m"]
        self.pieces = rmod.build_pieces(src, cm)
        area = geo.get("_area_xy")
        self.bodies = wmod.plan(src, area)
        self.hm = tmod.HeightModel(src, self.pieces, self.bodies)
        self.classes = tmod.SurfaceClasses(src)
        self.buildings = []
        for f in src.of("building"):
            b = bmod.plan(f, src.dtm, src.dsm)
            if b is not None:
                self.buildings.append(b)
        foot = shapely.union_all([b.footprint for b in self.buildings]) if self.buildings else None
        ground = [shapely.LineString(r.xy).buffer(r.footprint_half()) for r in self.pieces if r.mode == "ground"]
        self.ground_roads = shapely.union_all(ground) if ground else None
        wat = shapely.union_all([w.polygon for w in self.bodies]) if self.bodies else None
        self.water_union = wat
        self.trees = vmod.plan(src, foot, self.ground_roads, wat)
        self.rail_ground = sum(1 for f in src.of("segment") if f.props.get("subtype") == "rail")
        obstacles = [g for g in (self.ground_roads, wat) if g is not None]
        self.obstacles = shapely.union_all(obstacles) if obstacles else None


def load_materials():
    p = ROOT / "assets/starter_materials.json"
    return MaterialTable(json.loads(p.read_text(encoding="utf-8")) if p.exists() else None), p.exists()


def _write_glb(out_dir, rel_name, data):
    path = out_dir / rel_name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return sha256_bytes(data)


def _finish(rec):
    rec = dict(rec)
    rec.pop("hash", None)
    rec["hash"] = sha256_bytes(canonical(rec).encode())
    return rec


def _mesh_record(kind, provider, source_id, part_prefix, mb, origin, out_dir, chunk_dir_rel, meta,
                 collision="mesh", cast_shadow=True):
    data, names = mb.glb()
    aid = stable_id(provider, source_id, part_prefix + "asset")
    pid = stable_id(provider, source_id, part_prefix + "placement")
    rel = f"meshes/{aid}.glb"
    digest = _write_glb(out_dir, rel, data)
    lo, hi = mb.bounds()
    return _finish({
        "id": pid, "kind": kind,
        "source": {"provider": provider, "id": source_id, "part": part_prefix.rstrip("/") or "main"},
        "asset": {"id": aid, "glb": f"{chunk_dir_rel}/{rel}", "materials": names, "collision": collision,
                  "lod": None, "cast_shadow": cast_shadow, "sha256": digest},
        "placement": {"id": pid, "asset": aid, "position_m": rnd(list(origin), 4),
                      "rotation_xyzw": [0.0, 0.0, 0.0, 1.0], "scale": 1.0},
        "bounds_m": rnd(list(lo) + list(hi), 3),
        "meta": meta})


MODES = ("full", "blockout", "reference", "terrain")
# V1.4 brief §11: what each generation mode produces (spawn and terrain always; water surfaces are runtime data).
MODE_CONTENT = {
    "full": {"road_meshes", "road_features", "buildings", "water_walls", "water", "trees"},
    "blockout": {"road_meshes", "road_features", "blockout_buildings", "water_walls", "water", "references"},
    "reference": {"water", "references"},
    "terrain": {"water"},
}


def generate_chunk(world_dir, plans, chunk, out, materials_present, mode="full", references=False):
    """Generate records for `chunk`, writing meshes under directory `out` (paths recorded as
    chunks/c_<i>_<j>/meshes/... relative to the manifest directory).

    V1.4 generation modes (MODE_CONTENT): full (V1.3 output, byte-identical unless `references`), blockout (simple
    building volumes, road ribbons, water walls, references), reference (terrain, water surfaces and reference
    records only), terrain (measured terrain, water surfaces). Reference records ("kind": "reference") are lines
    and outlines for the author - road and rail centrelines, building footprints, water edges, bridge and tunnel
    spans - never published (no placement, no feature list)."""
    content = set(MODE_CONTENT[mode]) | ({"references"} if references else set())
    world, geo, src, mt = plans.world, plans.geo, plans.src, plans.mt
    i, j = chunk
    cm, cell_m = plans.chunk_m, plans.cell_m
    tb = tile_bounds(world, i, j)
    x0, y0 = i * cm, j * cm
    box = shapely.box(x0, y0, x0 + cm, y0 + cm)
    rel = f"chunks/c_{i}_{j}"
    out.mkdir(parents=True, exist_ok=True)
    records = []
    report = {"counts": {}, "terrain": {}, "estimates": [], "manual_review": [], "uncertain": [], "seams": {}}

    # ---------------- terrain (one mesh per runtime cell) ----------------
    per = cm // cell_m
    seam = {}
    for ci in range(i * per, (i + 1) * per):
        for cj in range(j * per, (j + 1) * per):
            mb, edges, stats = tmod.cell_mesh(plans.hm, plans.classes, mt, (ci, cj), cell_m,
                                              geo.get("terrain_spacing_m", 1.0))
            origin = [ci * cell_m + cell_m / 2, cj * cell_m + cell_m / 2, 0.0]
            conf = "high" if stats["dtm_missing_fraction"] == 0 else "low"
            meta = {"confidence": conf, "height_source": "EA LIDAR Composite DTM 2022 1 m (bilinear), roads "
                    "blended, water polygons cut to estimated bed", **stats}
            records.append(_mesh_record("terrain", "ea", f"terrain/{ci}/{cj}", "", mb, origin, out, rel, meta,
                                        cast_shadow=False))
            report["terrain"][f"{ci},{cj}"] = stats
            # chunk-boundary seam samples (absolute grid keys -> float32 z bits)
            if ci == i * per:
                seam.setdefault("west", []).append((cj, edges["west"]))
            if ci == (i + 1) * per - 1:
                seam.setdefault("east", []).append((cj, edges["east"]))
            if cj == j * per:
                seam.setdefault("south", []).append((ci, edges["south"]))
            if cj == (j + 1) * per - 1:
                seam.setdefault("north", []).append((ci, edges["north"]))
    for side, parts in seam.items():
        z = np.concatenate([e for _, e in sorted(parts, key=lambda t: t[0])]).astype("<f4")
        report["seams"][side] = {"samples": int(len(z)), "sha256_f32": sha256_bytes(z.tobytes()),
                                 "min": rnd(float(z.min()), 3), "max": rnd(float(z.max()), 3)}

    # ---------------- roads ----------------
    road_feats = 0
    boundary_vertices = []
    for r in (plans.pieces if content & {"road_meshes", "road_features"} else []):
        runs = [idx for c, idx in partition_by_chunk(r.verts, cm) if c == (i, j)]
        for n, idx in enumerate(runs):
            part = f"run/{i}/{j}/{n}/"
            xy = r.xy[idx]
            zz = r.z[idx] + r.offset + (rmod.KERB_H if r.sidewalk else 0.0)
            origin = [float(np.round(xy[:, 0].mean())), float(np.round(xy[:, 1].mean())),
                      float(np.round(zz.mean(), 2))]
            from common import MeshBuilder
            mb = MeshBuilder(mt, origin)
            piers = []
            if r.mode == "ground":
                rmod.ribbon_mesh(mb, r, idx)
            elif r.mode == "elevated":
                piers = rmod.deck_mesh(mb, r, idx, src, plans.obstacles)
            est = [k for k, v in (("width_m", r.width_estimated), ("lanes", r.lanes_estimated)) if v]
            meta = {"mode": r.mode, "class": r.cls, "z_method": r.z_method, "width_estimated": r.width_estimated,
                    "pavement_generated": list(r.pavement), "material": r.material, **r.flags}
            if piers:
                meta["piers"] = piers
            if not mb.empty() and "road_meshes" in content:
                kind = "road" if r.mode == "ground" else "bridge"
                records.append(_mesh_record(kind, "overture", r.sid, part, mb, origin, out, rel, meta,
                                            cast_shadow=(r.mode != "ground")))
                if "manual_review" in r.flags:
                    report["manual_review"].append({"id": records[-1]["id"], "source": r.sid, "name": r.name,
                                                    "reason": r.flags["manual_review"]})
            if r.subtype != "road" or "road_features" not in content:
                continue
            pts = [[float(a), float(b), float(c)] for (a, b), c in zip(xy, zz)]
            fid = stable_id("overture", r.sid, part + "feature")
            segp = r.segment.props
            feat = {"id": fid, "kind": r.cls, "name": r.name, "lanes": int(r.lanes), "oneway": bool(r.oneway),
                    "width_m": rnd(r.width, 2), "layer": int(r.level), "points_m": rnd(pts, 3),
                    "source": {"provider": "overture", "dataset": "transportation/segment",
                               "id": r.segment.id, "piece": r.sid, "mode": r.mode,
                               "connectors": [c.get("connector_id") for c in segp.get("connectors") or []],
                               "osm": [s.get("record_id") for s in segp.get("sources") or []],
                               "estimated": est, "driving_side": geo.get("driving_side", "left"),
                               "split_at_chunk_boundary": [idx[0] != 0, idx[-1] != len(r.verts) - 1]}}
            records.append(_finish({"id": fid, "kind": "road_feature", "feature_list": "roads", "feature": feat,
                                    "source": {"provider": "overture", "id": r.sid, "part": part + "feature"},
                                    "bounds_m": rnd([float(xy[:, 0].min()), float(xy[:, 1].min()), float(zz.min()),
                                                     float(xy[:, 0].max()), float(xy[:, 1].max()), float(zz.max())], 3),
                                    "meta": {"confidence": "medium" if not est else "low"}}))
            road_feats += 1
            for end, k in ((0, idx[0]), (1, idx[-1])):
                if r.verts[k][4] == "grid":
                    boundary_vertices.append({"piece": r.sid, "vertex": rnd([r.verts[k][0], r.verts[k][1],
                                                                            float(zz[0 if end == 0 else -1])], 6)})
    report["seams"]["road_boundary_vertices"] = sorted(boundary_vertices, key=lambda v: (v["piece"], v["vertex"]))

    # ---------------- buildings (owned by footprint centroid, half-open) ----------------
    nb = 0
    for b in (plans.buildings if content & {"buildings", "blockout_buildings"} else []):
        if chunk_of(b.centroid[0], b.centroid[1], cm) != (i, j):
            continue
        origin = [round(b.centroid[0], 2), round(b.centroid[1], 2), round(b.ground_min - 0.3, 2)]
        mb = bmod.mesh(b, mt, origin) if "buildings" in content else bmod.blockout_mesh(b, mt, origin)
        if mb.empty():
            continue
        name = (b.feature.props.get("names") or {}).get("primary")
        meta = {"name": name, "height_m": rnd(b.height, 2), "height_method": b.method, "confidence": b.confidence,
                "dsm_minus_dtm_m": rnd(b.dsm_height, 2) if b.dsm_height is not None else None,
                "roof": b.roof, "wall_material": b.wall_mat, "floors": b.floors,
                "class": b.feature.props.get("class"), "subtype": b.feature.props.get("subtype"),
                "sources": [s.get("dataset") for s in b.feature.props.get("sources") or []],
                "note": "procedural massing from footprint + estimated height; not an exact reconstruction",
                **b.flags}
        if "buildings" not in content:
            meta["note"] = "blockout volume: footprint x estimated height, flat top; replace with authored buildings"
            meta["blockout"] = True
        records.append(_mesh_record("building", "overture", b.feature.id, "", mb, origin, out, rel, meta))
        nb += 1
        if "uncertain" in b.flags or b.confidence in ("none",):
            report["uncertain"].append({"id": records[-1]["id"], "name": name, "reason": b.flags.get(
                "uncertain", f"height by {b.method}")})

    # ---------------- water ----------------
    nw = 0
    exits_by_body = {}
    wall_chunks = {}
    for wb in (plans.bodies if "water_walls" in content else []):
        if not wb.polygon.intersects(box):
            continue
        sid = f"{wb.feature.id}/{wb.part}"
        from common import MeshBuilder
        rings = [wb.polygon.exterior] + list(wb.polygon.interiors)
        mbw = None
        ex = []
        for ri, ring in enumerate(rings):
            verts = split_polyline_on_grid(np.asarray(ring.coords), cm, max_step=2.0)
            for c, idx in partition_by_chunk(verts, cm):
                if c != (i, j):
                    continue
                if mbw is None:
                    cen = wb.polygon.intersection(box).centroid
                    worigin = [float(np.round(cen.x)), float(np.round(cen.y)), float(np.round(wb.surface_z, 2))]
                    mbw = MeshBuilder(mt, worigin)
                ex += wmod.wall_and_exits(mbw, wb, verts, idx, src.dtm, ri > 0)
        exits_by_body[sid] = ex
        if mbw is not None and not mbw.empty():
            meta = {"confidence": "low", "note": "canal wall from mapped water edge; height from DTM bank, "
                    "base at estimated bed", "surface_z_m": wb.surface_z, "bottom_z_m": wb.bottom_z}
            records.append(_mesh_record("water_wall", "overture", sid, f"wall/{i}/{j}/", mbw, worigin, out, rel, meta))
            wall_chunks[sid] = records[-1]["id"]
    for wb in plans.bodies:
        if not wb.polygon.intersects(box):
            continue
        sid = f"{wb.feature.id}/{wb.part}"
        for n, (ring, tol) in enumerate(wmod.feature_polygon(wb.polygon, box)):
            fid = stable_id("overture", sid, f"water/{i}/{j}/{n}")
            rp = shapely.Polygon(ring)
            ex = [e for e in exits_by_body.get(sid, []) if rp.distance(shapely.Point(e[0], e[1])) < 2.0]
            if len(ex) > MAX_EXITS:  # contract limit (ASSET_CONTRACT_V1): keep an even spread
                ex = [ex[round(k * (len(ex) - 1) / (MAX_EXITS - 1))] for k in range(MAX_EXITS)]
            feat = {"id": fid, "polygon_m": rnd(ring.tolist(), 3), "surface_z_m": wb.surface_z,
                    "bottom_z_m": wb.bottom_z, "exits": ex}
            records.append(_finish({"id": fid, "kind": "water", "feature_list": "water", "feature": feat,
                                    "source": {"provider": "overture", "id": sid, "part": f"water/{i}/{j}/{n}"},
                                    "bounds_m": rnd(list(rp.bounds[:2]) + [wb.bottom_z] + list(rp.bounds[2:]) +
                                                    [wb.surface_z], 3),
                                    "meta": {"name": (wb.feature.props.get("names") or {}).get("primary"),
                                             "class": wb.feature.props.get("class"), "body": wb.body,
                                             "level_method": wb.level_method, "edge_samples": wb.edge_samples,
                                             "simplify_tolerance_m": tol, "confidence": "low", **wb.flags}}))
            nw += 1

    # ---------------- trees (one shared asset) ----------------
    nt = 0
    for t in (plans.trees if "trees" in content else []):
        if chunk_of(t["x"], t["y"], cm) != (i, j):
            continue
        z, _ = plans.hm(np.array([t["x"]]), np.array([t["y"]]))
        pid = stable_id(t["provider"], t["source_id"], "placement")
        records.append(_finish({"id": pid, "kind": "tree", "source": {"provider": t["provider"], "id": t["source_id"],
                                                                     "part": "placement"},
                                "asset": {"id": TREE_ASSET, "shared": TREE_GLB},
                                "placement": {"id": pid, "asset": TREE_ASSET,
                                              "position_m": rnd([t["x"], t["y"], float(z[0])], 3),
                                              "rotation_xyzw": yaw_quaternion(t["yaw_deg"]), "scale": t["scale"]},
                                "bounds_m": rnd([t["x"] - 3, t["y"] - 3, float(z[0]), t["x"] + 3, t["y"] + 3,
                                                 float(z[0]) + 8 * t["scale"]], 3),
                                "meta": {"procedural": t["procedural"], "scale_method": t["scale_method"],
                                         "confidence": "low" if t["procedural"] else "medium"}}))
        nt += 1

    # ---------------- V1.4 reference records (never published) ----------------
    if "references" in content:
        _references(plans, box, records, i, j)

    # ---------------- spawn + swim exit steps ----------------
    spawn_chunk = tuple(geo.get("spawn_chunk", [0, 0]))
    if (i, j) == spawn_chunk:
        _spawn_and_steps(plans, box, records, out, rel, report, i, j)

    report["counts"] = {"terrain_cells": per * per, "buildings": nb,
                        "road_pieces": sum(1 for r in records if r["kind"] == "road"),
                        "bridges": sum(1 for r in records if r["kind"] == "bridge"),
                        "road_features": road_feats, "water_features": nw,
                        "water_walls": sum(1 for r in records if r["kind"] == "water_wall"),
                        "trees": nt, "trees_procedural": sum(1 for r in records if r["kind"] == "tree"
                                                             and r["meta"]["procedural"]),
                        "spawns": sum(1 for r in records if r["kind"] == "spawn"),
                        "steps": sum(1 for r in records if r["kind"] == "steps")}
    if references or mode != "full":    # V1.4 counts (absent from V1.3-identical full output)
        report["counts"]["references"] = sum(1 for r in records if r["kind"] == "reference")
    report["estimates"] = [
        "road widths/lanes from class defaults where width_rules/lanes absent (per road source.estimated)",
        f"pavements {rmod.PAVEMENT_W} m, kerb {rmod.KERB_H} m generated for urban classes unless a mapped sidewalk runs alongside",
        "building heights: height tag -> levels x 3.2 m -> DSM-DTM median -> 10 m default (per building height_method)",
        "roof shapes: flat unless gabled/hipped tagged on a near-rectangular footprint; 35 deg pitch",
        "window strips are procedural, not surveyed",
        f"water depth {wmod.DEPTH} m default; water level from DTM edge samples (10th percentile)",
        "bridge decks from DSM along centreline; piers are placeholders; viaducts flagged for manual review",
        "ground-level railways not generated; tree heights scaled from DSM-DTM where available"]
    report["coverage"] = _coverage(plans, box)
    report["not_generated"] = {"rail_segments_in_cache_all_levels": plans.rail_ground,
                               "rail_note": "ground-level rail pieces skipped; elevated rail built as simplified viaduct decks",
                               "tunnel_pieces_without_mesh": sum(1 for r in plans.pieces if r.mode == "underground")}
    report["materials_source"] = "assets/starter_materials.json" if materials_present else "constant colours (starter file absent)"
    return records, report


def _coverage(plans, box):
    """Source coverage inside the chunk: raster gaps and footprint completeness vs LIDAR."""
    src = plans.src
    out = {}
    dt = src.dtm.centres_in(box)
    out["dtm_samples"] = int(len(dt))
    h, w = src.dtm.data.shape
    x0, y0, x1, y1 = box.bounds
    cc = np.arange(w)
    rr = np.arange(h)
    xs = src.dtm.x0 + (cc + 0.5)
    ys = src.dtm.y1 - (rr + 0.5)
    mc = (xs >= x0) & (xs < x1)
    mr = (ys >= y0) & (ys < y1)
    dtm = src.dtm.data[np.ix_(mr, mc)]
    out["dtm_nodata_percent"] = round(float(np.isnan(dtm).mean() * 100), 4)
    if src.dsm is not None:
        dsm = src.dsm.data[np.ix_(mr, mc)]
        out["dsm_nodata_percent"] = round(float(np.isnan(dsm).mean() * 100), 4)
        elevated = (dsm - dtm) > 3.0
        X, Y = np.meshgrid(xs[mc], ys[mr])
        foot = shapely.union_all([b.footprint for b in plans.buildings]) if plans.buildings else None
        inf = shapely.contains_xy(foot, X, Y) if foot is not None else np.zeros_like(elevated)
        out["lidar_elevated_percent"] = round(float(elevated.mean() * 100), 2)
        out["building_footprint_percent"] = round(float(inf.mean() * 100), 2)
        out["elevated_without_footprint_percent"] = round(float((elevated & ~inf).mean() * 100), 2)
        out["footprint_not_elevated_percent"] = round(float((inf & ~elevated).mean() * 100), 2)
        out["note"] = ("elevated = first-return DSM - DTM > 3 m; elevated area without a footprint includes "
                       "trees, viaducts, vehicles and unmapped buildings")
    return out


def _ref_lines(geom):
    """Coordinate arrays of the lines / rings in a clipped geometry."""
    if geom.is_empty:
        return []
    if geom.geom_type in ("LineString", "LinearRing"):
        return [np.asarray(geom.coords)]
    if geom.geom_type == "Polygon":
        return [np.asarray(geom.exterior.coords)] + [np.asarray(r.coords) for r in geom.interiors]
    return [a for g in getattr(geom, "geoms", []) for a in _ref_lines(g)]


def _reference(records, provider, sid, part, category, pts_xy, z, closed, attrs):
    pts = [[float(x), float(y), float(zz)] for (x, y), zz in zip(pts_xy[:, :2], z)]
    if len(pts) < 2:
        return
    xs, ys, zs = zip(*pts)
    rid = stable_id(provider, sid, part)
    records.append(_finish({"id": rid, "kind": "reference", "category": category,
                            "reference": {"points_m": rnd(pts, 3), "closed": closed, "attrs": attrs},
                            "source": {"provider": provider, "id": sid, "part": part},
                            "bounds_m": rnd([min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)], 3),
                            "meta": {"note": "reference only: guides authoring, never published"}}))


def _references(plans, box, records, i, j):
    """Road and rail centrelines, bridge/tunnel spans, building footprints and water edges clipped to the chunk
    (V1.4 brief §11 reference layout). Heights from the terrain model (roads: their profile)."""
    cm = plans.chunk_m
    for r in plans.pieces:
        if r.subtype != "road":
            continue
        for n, idx in enumerate(idx for c, idx in partition_by_chunk(r.verts, cm) if c == (i, j)):
            category = {"ground": "road_centreline", "elevated": "bridge", "underground": "tunnel"}.get(r.mode,
                                                                                                         "road_centreline")
            _reference(records, "overture", r.sid, f"ref/{i}/{j}/{n}", category, r.xy[idx],
                       r.z[idx] + r.offset, False, {"class": r.cls, "name": r.name, "width_m": rnd(r.width, 2),
                                                    "lanes": int(r.lanes), "oneway": bool(r.oneway),
                                                    "layer": int(r.level), "mode": r.mode})
    for f in plans.src.of("segment"):          # every railway, including ground level (not generated as meshes)
        if f.props.get("subtype") != "rail" or f.geom.geom_type != "LineString":
            continue
        clipped = f.geom.intersection(box)
        for n, xy in enumerate(_ref_lines(clipped)):
            z, _ = plans.hm(xy[:, 0], xy[:, 1])
            _reference(records, "overture", f.id, f"ref/rail/{i}/{j}/{n}", "rail_centreline", xy, z, False,
                       {"class": f.props.get("class"), "name": (f.props.get("names") or {}).get("primary")})
    for b in plans.buildings:
        if chunk_of(b.centroid[0], b.centroid[1], cm) != (i, j):
            continue
        for n, ring in enumerate(_ref_lines(b.footprint)):
            _reference(records, "overture", b.feature.id, f"ref/footprint/{n}", "building_footprint", ring,
                       np.full(len(ring), b.ground_med), True,
                       {"height_m": rnd(b.height, 2), "height_method": b.method, "roof": b.roof,
                        "floors": b.floors, "name": (b.feature.props.get("names") or {}).get("primary")})
    for wb in plans.bodies:
        if not wb.polygon.intersects(box):
            continue
        for n, ring in enumerate(_ref_lines(wb.polygon.intersection(box))):
            _reference(records, "overture", f"{wb.feature.id}/{wb.part}", f"ref/water/{i}/{j}/{n}", "water_edge",
                       ring, np.full(len(ring), wb.surface_z), True,
                       {"name": (wb.feature.props.get("names") or {}).get("primary"),
                        "class": wb.feature.props.get("class"), "surface_z_m": wb.surface_z})


def _spawn_and_steps(plans, box, records, out, rel, report, i, j):
    cm = plans.chunk_m
    best = None
    wat = plans.water_union
    if wat is None:
        report["spawn_note"] = "no water in spawn chunk"
    for r in plans.pieces:
        if r.mode != "ground" or r.cls not in ("footway", "path", "pedestrian", "cycleway") or wat is None:
            continue
        for k, v in enumerate(r.verts):
            if chunk_of(v[0], v[1], cm) != (i, j):
                continue
            pt = shapely.Point(v[0], v[1])
            d = wat.distance(pt)
            if 1.5 <= d <= 8.0:
                wb = min(plans.bodies, key=lambda w: (w.polygon.distance(pt), w.feature.id))
                hab = float(r.z[k] + r.offset) - wb.surface_z      # height above the water surface
                if hab < 0.2:
                    continue
                key = (round(hab + 0.1 * abs(d - 3.0), 6), r.sid, k)
                if best is None or key < best[0]:
                    best = (key, r, k)
    if best is None:
        report["spawn_note"] = "no towpath/footway within 8 m of water in spawn chunk; no spawn generated"
        return
    _, r, k = best
    x, y = float(r.xy[k, 0]), float(r.xy[k, 1])
    z = float(r.z[k] + r.offset + (rmod.KERB_H if r.sidewalk else 0.0))
    q = shapely.ops.nearest_points(wat, shapely.Point(x, y))[0]
    yaw = yaw_from_direction(q.x - x, q.y - y)
    sid = "spawn/castlefield/main"
    fid = stable_id("bobbinmill", sid, "spawn")
    records.append(_finish({"id": fid, "kind": "spawn", "feature_list": "spawns",
                            "feature": {"id": fid, "position_m": rnd([x, y, z], 3), "yaw_deg": rnd(yaw, 2)},
                            "source": {"provider": "bobbinmill", "id": sid, "part": "spawn"},
                            "bounds_m": rnd([x, y, z, x, y, z], 3),
                            "meta": {"on": r.sid, "path_name": r.name, "path_class": r.cls,
                                     "distance_to_water_m": rnd(wat.distance(shapely.Point(x, y)), 2),
                                     "facing": "nearest water edge"}}))
    # swim exits: if no natural exit in this chunk's water features, add one flight of steps near spawn
    has_exit = any(rec["kind"] == "water" and rec["feature"]["exits"] for rec in records)
    if has_exit:
        report["swim_exits"] = "natural low-bank exits present"
        return
    sp = shapely.Point(x, y)
    cands = [wb for wb in plans.bodies if wb.polygon.intersects(box)]
    if not cands:
        return
    wb = min(cands, key=lambda w: (w.polygon.exterior.distance(sp), w.feature.id))
    ring = wb.polygon.exterior
    s0 = ring.project(sp)
    p0 = ring.interpolate(s0)
    p1 = ring.interpolate(min(s0 + 0.5, ring.length))
    along = np.array([p1.x - p0.x, p1.y - p0.y])
    along /= np.linalg.norm(along)
    into = np.array([-along[1], along[0]])   # CCW exterior: water on the left
    probe = shapely.Point(p0.x + into[0] * 1.5, p0.y + into[1] * 1.5)
    if not wb.polygon.contains(probe):
        into = -into
    bank = plans.src.dtm.bilinear([p0.x - into[0]], [p0.y - into[1]])[0]
    bank = float(bank) if np.isfinite(bank) else wb.surface_z + 0.5
    bank = max(bank, wb.surface_z + 0.2)
    start = np.array([p0.x, p0.y]) - along * 1.5
    from common import MeshBuilder
    origin = [float(np.round(p0.x)), float(np.round(p0.y)), float(np.round(wb.bottom_z, 2))]
    mb = MeshBuilder(plans.mt, origin)
    exit_pt, nsteps = wmod.steps_mesh(mb, wb, start, along, into, bank)
    sid = f"swim-steps/{wb.feature.id}/{wb.part}"
    records.append(_mesh_record("steps", "bobbinmill", sid, "", mb, origin, out, rel,
                                {"confidence": "none", "note": "generated access steps (not mapped) so swimmers "
                                 "can leave the canal near the spawn", "steps": nsteps, "exit": exit_pt}))
    for rec in records:
        if rec["kind"] == "water" and rec["source"]["id"] == f"{wb.feature.id}/{wb.part}":
            if shapely.Polygon(rec["feature"]["polygon_m"]).distance(shapely.Point(exit_pt[:2])) < 3.0:
                rec["feature"]["exits"] = rec["feature"]["exits"] + [exit_pt]
                rec.update(_finish(rec))
                break
    report["swim_exits"] = f"no natural exit; generated {nsteps} steps, exit {exit_pt}"


# ------------------------------------------------------------------ overrides

def load_overrides(world_dir):
    p = Path(world_dir) / "source/overrides.json"
    if not p.exists():
        return {"version": 1, "locks": [], "deletions": [], "replacements": [], "additions": []}
    o = json.loads(p.read_text(encoding="utf-8"))
    if o.get("version") != 1:
        raise SystemExit("overrides.json: unsupported version")
    for k in ("locks", "deletions", "replacements", "additions"):
        o.setdefault(k, [])
    return o


def _merge(dst, patch):
    for k, v in patch.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _merge(dst[k], v)
        else:
            dst[k] = v


def _position_of(rec):
    if "placement" in rec:
        return rec["placement"]["position_m"]
    f = rec["feature"]
    if "position_m" in f:
        return f["position_m"]
    pts = f.get("points_m") or f.get("polygon_m")
    # Interiors and doors have no position of their own: they are world-level manual additions that
    # assemble.py passes through, so no chunk owns them.
    return pts[0] if pts else None


def apply_overrides(records, overrides, chunk, chunk_m, previous, prev_dir, out_dir, neighbours):
    conflicts, applied = [], []
    by_id = {r["id"]: r for r in records}
    lock_ids = {l["id"]: l for l in overrides["locks"]}
    # locks: keep the previously published record and its mesh bytes verbatim
    for lid, lock in sorted(lock_ids.items()):
        old = (previous or {}).get(lid)
        new = by_id.get(lid)
        if old is None:
            if new is not None:
                conflicts.append({"id": lid, "type": "lock_without_published_record",
                                  "detail": "locked id generated here but no previously published record; keeping generated"})
            continue
        if lock.get("record_hash") and lock["record_hash"] != old["hash"]:
            conflicts.append({"id": lid, "type": "locked_record_changed_since_lock",
                              "detail": f"published hash {old['hash']} != lock {lock['record_hash']}"})
        if new is None:
            conflicts.append({"id": lid, "type": "locked_source_disappeared",
                              "detail": "source feature no longer generates this record; locked record retained"})
        elif new["hash"] != old["hash"]:
            conflicts.append({"id": lid, "type": "regenerated_differs_lock_retained",
                              "detail": f"new {new['hash'][:12]} vs locked {old['hash'][:12]}"})
        rec = json.loads(json.dumps(old))
        rec.setdefault("meta", {})["locked"] = True
        if "asset" in rec and "glb" in rec["asset"]:
            name = rec["asset"]["glb"].split("/", 2)[2]
            data = (prev_dir / name).read_bytes()
            (out_dir / name).parent.mkdir(parents=True, exist_ok=True)
            (out_dir / name).write_bytes(data)
        by_id[lid] = rec
        applied.append({"id": lid, "op": "lock"})
    for rep in overrides["replacements"]:
        rec = by_id.get(rep["id"])
        if rec is None or rep["id"] in lock_ids:
            continue
        for key in ("placement", "feature"):
            if key in rep and key in rec:
                _merge(rec[key], rep[key])
        rec.setdefault("meta", {})["overridden"] = rep.get("reason", True)
        by_id[rep["id"]] = _finish(rec)
        applied.append({"id": rep["id"], "op": "replace"})
    for d in overrides["deletions"]:
        if d["id"] in by_id:
            del by_id[d["id"]]
            applied.append({"id": d["id"], "op": "delete"})
    for add in overrides["additions"]:
        rec = json.loads(json.dumps(add))
        pos = _position_of(rec)
        if pos is None or chunk_of(pos[0], pos[1], chunk_m) != tuple(chunk):
            continue
        rec.setdefault("meta", {})["manual"] = True
        rec.setdefault("kind", "manual")
        by_id[rec["id"]] = _finish(rec)
        applied.append({"id": rec["id"], "op": "add"})
    # border overrides of already-published neighbours
    x0, y0 = chunk[0] * chunk_m, chunk[1] * chunk_m
    for ncoord, ndoc in sorted(neighbours.items()):
        for nrec in ndoc["records"]:
            if not nrec.get("meta", {}).get("locked") and nrec["id"] not in lock_ids:
                continue
            b = nrec.get("bounds_m")
            if b and b[0] < x0 + chunk_m and b[3] > x0 and b[1] < y0 + chunk_m and b[4] > y0:
                conflicts.append({"id": nrec["id"], "type": "locked_neighbour_record_crosses_chunk",
                                  "neighbour": list(ncoord), "detail": "review: locked record of a published "
                                  "neighbour extends into this chunk"})
            if nrec.get("feature_list") == "roads":
                piece = nrec["feature"]["source"]["piece"]
                for rec in by_id.values():
                    if rec.get("feature_list") == "roads" and rec["feature"]["source"]["piece"] == piece:
                        pts, npts = rec["feature"]["points_m"], nrec["feature"]["points_m"]
                        for k in (0, -1):
                            for nk in (0, -1):
                                a, bb = pts[k], npts[nk]
                                if math.dist(a[:2], bb[:2]) < 0.5 and a != bb:
                                    conflicts.append({"id": rec["id"], "type": "border_vertex_snapped_to_locked_neighbour",
                                                      "neighbour": list(ncoord), "from": a, "to": bb})
                                    pts[k] = list(bb)
                                    by_id[rec["id"]] = _finish(rec)
    return sorted(by_id.values(), key=lambda r: r["id"]), conflicts, applied


# ------------------------------------------------------------------ driver

def setup(world_dir, offline):
    from acquire import load_world, acquisition_bounds
    from provenance import validate, required_contexts
    world, geo = load_world(world_dir)
    prov_path = Path(world_dir) / "provenance.json"
    if not prov_path.exists():
        raise SystemExit("provenance.json missing: run geo_worker/provenance.py build")
    bad = validate(json.loads(prov_path.read_text(encoding="utf-8")), required_contexts(world_dir), check_files=offline)
    if bad:
        raise SystemExit("publication refused by provenance gate:\n  " + "\n  ".join(bad))
    from sources import load_cached
    src = load_cached(world_dir)
    box = acquisition_bounds(world, geo)
    geo["_area_xy"] = (box[0] - world["origin_e"], box[1] - world["origin_n"],
                       box[2] - world["origin_e"], box[3] - world["origin_n"])
    mt, present = load_materials()
    return Plans(src, world, geo, mt), present


def write_shared(out_root, mt):
    mb = vmod.tree_mesh(mt)
    data, names = mb.glb()
    p = out_root / TREE_GLB
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    meta = {"id": TREE_ASSET, "glb": TREE_GLB, "materials": names, "collision": "none", "lod": None,
            "cast_shadow": True, "sha256": sha256_bytes(data),
            "note": "original low-poly broadleaf tree (bobbin-mill geo_worker), 8 m nominal; collision none "
                    "(V1: trunks are not solid)"}
    (out_root / "shared/assets.json").write_text(json.dumps({"version": 1, "assets": [meta]}, indent=1) + "\n", encoding="utf-8", newline="\n")


def run_chunk(world_dir, plans, present, chunk, force=False, out_root=None, mode="full", references=False):
    out_root = Path(out_root or Path(world_dir) / "source")
    i, j = chunk
    final = out_root / f"chunks/c_{i}_{j}"
    prev = None
    if (final / "chunk.json").exists():
        doc = json.loads((final / "chunk.json").read_text(encoding="utf-8"))
        if doc.get("status") == "complete" and not force:
            raise SystemExit(f"chunk ({i},{j}) is complete; refusing to overwrite without --force")
        prev = {r["id"]: r for r in doc["records"]}
    tmp = out_root / f"chunks/.c_{i}_{j}.tmp"
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    write_shared(out_root, plans.mt)
    # generate into tmp, but record paths relative to the final directory
    records, report = generate_chunk(world_dir, plans, chunk, tmp, present, mode, references)
    neighbours = {}
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        p = out_root / f"chunks/c_{i + dx}_{j + dy}/chunk.json"
        if p.exists():
            neighbours[(i + dx, j + dy)] = json.loads(p.read_text(encoding="utf-8"))
    overrides = load_overrides(world_dir) if out_root == Path(world_dir) / "source" else \
        load_overrides(out_root.parent)
    records, conflicts, applied = apply_overrides(records, overrides, chunk, plans.chunk_m, prev, final, tmp,
                                                  neighbours)
    # drop meshes of deleted records
    keep = {r["asset"]["glb"].split("/", 2)[2] for r in records if "asset" in r and "glb" in r["asset"]}
    for f in sorted((tmp / "meshes").glob("*.glb")) if (tmp / "meshes").exists() else []:
        if f"meshes/{f.name}" not in keep:
            f.unlink()
    tb = tile_bounds(plans.world, i, j)
    doc = {"version": 1, "world": plans.world["id"], "chunk": [i, j], "status": "complete",
           "generator": GENERATOR, "crs": plans.world["crs"], "h0": plans.world["h0"],
           "bounds_bng": tb["bounds"], "context_bng": tb["context"], "ownership": "half-open",
           "frame": "authoring: x=E-origin_e, y=N-origin_n, z=height-H0 (m); GLB meshes glTF Y-up",
           "inputs": dict(sorted(plans.src.inputs.items())),
           "vector_alignment_offset_m": plans.geo.get("vector_alignment_offset_m"),
           "overrides_applied": applied, "report": report, "records": records}
    if mode != "full" or references:    # V1.4: absent for V1.3-identical full output
        doc["mode"] = mode
        doc["references"] = bool(references or "references" in MODE_CONTENT[mode])
    (tmp / "chunk.json").write_text(json.dumps(doc, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    (tmp / "conflicts.json").write_text(json.dumps({"chunk": [i, j], "conflicts": conflicts}, indent=1) + "\n", encoding="utf-8", newline="\n")
    old = out_root / f"chunks/.c_{i}_{j}.old"
    if old.exists():
        shutil.rmtree(old)
    if final.exists():
        final.rename(old)
    tmp.rename(final)
    if old.exists():
        shutil.rmtree(old)
    return doc, conflicts


def tree_digest(root):
    out = {}
    for p in sorted(Path(root).rglob("*")):
        if p.is_file():
            out[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def order_test(world_dir, a, b, offline=True):
    """AC-19: generate A then B and B then A from the same cache in fresh directories; compare."""
    results = {}
    with tempfile.TemporaryDirectory(prefix="bobbin-order-") as td:
        for label, order in (("AB", (a, b)), ("BA", (b, a))):
            root = Path(td) / label / "source"
            root.mkdir(parents=True)
            ov = Path(world_dir) / "source/overrides.json"
            if ov.exists():
                shutil.copy(ov, root / "overrides.json")
            plans, present = setup(world_dir, offline)   # fresh plans per order
            for c in order:
                run_chunk(world_dir, plans, present, c, out_root=root)
            results[label] = tree_digest(root)
            docs = {tuple(c): json.loads((root / f"chunks/c_{c[0]}_{c[1]}/chunk.json").read_text(encoding="utf-8")) for c in (a, b)}
            results[label + "_docs"] = docs
    ab, ba = results["AB"], results["BA"]
    same_files = ab == ba
    diffs = sorted(k for k in set(ab) | set(ba) if ab.get(k) != ba.get(k))
    da, db = results["AB_docs"][tuple(a)], results["AB_docs"][tuple(b)]
    seam = {}
    if b[0] == a[0] + 1 and b[1] == a[1]:
        seam["terrain_east_west_equal"] = da["report"]["seams"]["east"]["sha256_f32"] == db["report"]["seams"]["west"]["sha256_f32"]
    elif b[0] == a[0] - 1 and b[1] == a[1]:
        seam["terrain_east_west_equal"] = db["report"]["seams"]["east"]["sha256_f32"] == da["report"]["seams"]["west"]["sha256_f32"]
    va = {(v["piece"], tuple(v["vertex"][:2])) for v in da["report"]["seams"]["road_boundary_vertices"]}
    vb = {(v["piece"], tuple(v["vertex"][:2])) for v in db["report"]["seams"]["road_boundary_vertices"]}
    shared = va & vb
    seam["road_split_vertices_shared"] = len(shared)
    seam["road_split_vertices_only_one_side_on_shared_edge"] = sorted(
        str(v) for v in (va ^ vb) if abs(v[1][0] - max(a[0], b[0]) * 250) < 1e-9)
    ids_a = {r["id"] for r in da["records"]}
    ids_b = {r["id"] for r in db["records"]}
    seam["duplicate_ids_across_chunks"] = sorted(ids_a & ids_b)
    return {"identical_outputs": same_files, "differing_files": diffs, "files": len(ab), **seam}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--world", default=str(ROOT / "worlds/castlefield"))
    p.add_argument("--chunk", nargs=2, type=int, action="append", metavar=("I", "J"))
    p.add_argument("--force", action="store_true", help="regenerate a completed chunk (locks preserved)")
    p.add_argument("--offline", action="store_true", help="never fetch; verify cache digests")
    p.add_argument("--order-test", nargs=4, type=int, metavar=("AI", "AJ", "BI", "BJ"))
    p.add_argument("--mode", choices=MODES, default="full",
                   help="V1.4: full (V1.3 procedural detail), blockout (simple volumes), reference (terrain + "
                        "reference lines), terrain (terrain only)")
    p.add_argument("--references", action="store_true", help="V1.4: add reference records in full mode")
    a = p.parse_args(argv)
    if a.order_test:
        res = order_test(a.world, tuple(a.order_test[:2]), tuple(a.order_test[2:]), a.offline)
        print(json.dumps(res, indent=1))
        ok = res["identical_outputs"] and res.get("terrain_east_west_equal", True) and not res["duplicate_ids_across_chunks"] \
            and not res["road_split_vertices_only_one_side_on_shared_edge"]
        return 0 if ok else 1
    if not a.chunk:
        p.error("--chunk I J required")
    plans, present = setup(a.world, a.offline)
    for c in a.chunk:
        doc, conflicts = run_chunk(a.world, plans, present, tuple(c), force=a.force, mode=a.mode,
                                   references=a.references)
        print(json.dumps({"chunk": c, "mode": a.mode, "counts": doc["report"]["counts"], "conflicts": len(conflicts),
                          "records": len(doc["records"])}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
