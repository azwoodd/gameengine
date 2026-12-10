"""Merge completed chunks into the world's source manifest (version 2, docs/ASSET_CONTRACT_V1.md s.2).

  python -B geo_worker/assemble.py --world worlds/castlefield

Reads <world>/source/chunks/c_*_*/chunk.json (status complete; overrides were applied at
generation time and are re-checked here), <world>/source/shared/assets.json and
assets/starter_materials.json, links/copies textures into <world>/source/tex/<material>/ and writes
<world>/source/manifest.json.  Refuses to publish if the provenance gate fails.
"""
import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

from common import FALLBACK_COLOURS, MATERIALS, material_id, stable_id  # noqa: E402

SURFACES = {"window", "default", "asphalt", "concrete", "cobble", "grass", "soil", "wood", "metal", "brick", "glass",
            "stone", "water_edge"}
SURFACE_FALLBACK = {"sandstone": "stone", "slate": "stone", "pavement": "concrete"}
SEGMENT = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*")


def safe_rel(root, rel):
    """Mirror of tools/assetc/assetc.py safe(): relative, no '..', no links, inside root."""
    parts = rel.split("/")
    if len(rel) > 240 or not all(SEGMENT.fullmatch(p) and not p.endswith(".") for p in parts):
        raise SystemExit(f"unsafe manifest path {rel!r}")
    cur = Path(root).resolve()
    for p in parts:
        cur = cur / p
        if cur.is_symlink():
            raise SystemExit(f"link in manifest path {rel!r}")
    if not cur.resolve().is_relative_to(Path(root).resolve()) or not cur.exists():
        raise SystemExit(f"manifest path {rel!r} missing or escapes {root}")


def _link_or_copy(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        if dst.stat().st_size == src.stat().st_size and dst.read_bytes() == src.read_bytes():
            return
        dst.unlink()
    try:
        os.link(src, dst)      # hard link: no extra disk space, not a symlink (passes assetc.safe)
    except OSError:
        shutil.copyfile(src, dst)


def materials(source_dir):
    starter_path = ROOT / "assets/starter_materials.json"
    starter = {m["name"]: m for m in json.loads(starter_path.read_text(encoding="utf-8"))["materials"]} if starter_path.exists() else {}
    out, notes = [], []
    for name in MATERIALS:
        m = starter.get(name)
        tex = {"base": None, "normal": None, "orm": None, "ao": None, "roughness": None, "metallic": None}
        if m:
            const = m.get("constants", {})
            files = m.get("files", {})
            for role, key in (("base", "base"), ("normal", "normal"), ("orm", "arm"), ("ao", "ao"),
                              ("roughness", "roughness"), ("metallic", "metallic")):
                if files.get(key):
                    src = ROOT / files[key]
                    if not src.exists():
                        notes.append(f"{name}: {files[key]} missing; constant used")
                        continue
                    rel = f"tex/{name}/{src.name}"
                    _link_or_copy(src, source_dir / rel)
                    tex[role] = rel
            surface = m.get("surface") if m.get("surface") in SURFACES else SURFACE_FALLBACK.get(name, "default")
            entry = {"id": material_id(name), "name": name, "base_color": const.get("base_color", [1, 1, 1, 1]),
                     "metallic": const.get("metallic", 0.0), "roughness": const.get("roughness", 1.0),
                     "alpha": m.get("alpha", "opaque"), "alpha_cutoff": 0.5, "surface": surface,
                     "max_size": m.get("runtime_max_size") or 1024, "textures": tex}
            if const.get("emissive"):  # V1.2 ADR-021 (optional; absent for every V1 library material)
                entry["emissive"] = const["emissive"]
        else:
            notes.append(f"{name}: not in starter_materials.json; constant colour")
            surface = name if name in SURFACES else SURFACE_FALLBACK.get(name, "default")
            col = FALLBACK_COLOURS[name]
            entry = {"id": material_id(name), "name": name, "base_color": col, "metallic": 1.0 if name == "metal" else 0.0,
                     "roughness": 0.9, "alpha": "blend" if col[3] < 1 else "opaque", "alpha_cutoff": 0.5,
                     "surface": surface, "max_size": 1024, "textures": tex}
        out.append(entry)
    return out, notes


def assemble(world_dir):
    world_dir = Path(world_dir)
    from provenance import validate, required_contexts
    bad = validate(json.loads((world_dir / "provenance.json").read_text(encoding="utf-8")), required_contexts(world_dir))
    if bad:
        raise SystemExit("publication refused by provenance gate:\n  " + "\n  ".join(bad))
    world = json.loads((world_dir / "world.json").read_text(encoding="utf-8"))
    src_dir = world_dir / "source"
    mats, notes = materials(src_dir)
    mat_ids = {m["name"]: m["id"] for m in mats}
    shared = {a["id"]: a for a in json.loads((src_dir / "shared/assets.json").read_text(encoding="utf-8"))["assets"]} \
        if (src_dir / "shared/assets.json").exists() else {}
    overrides = json.loads((src_dir / "overrides.json").read_text(encoding="utf-8")) if (src_dir / "overrides.json").exists() else {}
    deleted = {d["id"] for d in overrides.get("deletions", [])}
    assets, placements, collections = {}, [], {}
    feats = {k: [] for k in ("spawns", "water", "interiors", "doors", "vehicles", "roads")}
    chunks = []
    for d in sorted(src_dir.glob("chunks/c_*_*")):
        doc_path = d / "chunk.json"
        if not doc_path.exists():
            continue
        doc = json.loads(doc_path.read_text(encoding="utf-8"))
        if doc.get("status") != "complete" or doc.get("world") != world["id"]:
            continue
        i, j = doc["chunk"]
        chunks.append([i, j])
        coll = stable_id("bobbinmill", f"collection/{world['id']}/chunk/{i}/{j}", "collection")
        members = []
        for rec in doc["records"]:
            if rec["id"] in deleted:
                continue
            if "placement" in rec:
                a = rec["asset"]
                if "glb" in a:
                    safe_rel(src_dir, a["glb"])
                    assets[a["id"]] = {"id": a["id"], "glb": a["glb"], "materials": [mat_ids[n] for n in a["materials"]],
                                       "collision": a["collision"], "lod": a.get("lod"),
                                       "cast_shadow": a.get("cast_shadow", True)}
                else:
                    s = shared[a["id"]]
                    safe_rel(src_dir, s["glb"])
                    assets[a["id"]] = {"id": s["id"], "glb": s["glb"], "materials": [mat_ids[n] for n in s["materials"]],
                                       "collision": s["collision"], "lod": s.get("lod"), "cast_shadow": s["cast_shadow"]}
                pl = rec["placement"]
                placements.append({"id": pl["id"], "asset": pl["asset"], "position_m": pl["position_m"],
                                   "rotation_xyzw": pl["rotation_xyzw"], "scale": pl["scale"]})
                members.append(pl["id"])
            elif "feature_list" in rec:
                feats[rec["feature_list"]].append(rec["feature"])
        collections[coll] = sorted(members)
    # Manual additions (overrides.json) that no generated chunk carries yet are passed through
    # here, so a manual edit does not require regenerating chunks. Feature additions without a
    # position (interiors, doors) can only take this path. Placements join their chunk's collection.
    carried = {p["id"] for p in placements} | {f["id"] for lst in feats.values() for f in lst}
    for add in overrides.get("additions", []):
        if add["id"] in carried or add["id"] in deleted:
            continue
        if "placement" in add:
            a, pl = add["asset"], add["placement"]
            safe_rel(src_dir, a["glb"])
            assets[a["id"]] = {"id": a["id"], "glb": a["glb"], "materials": [mat_ids[n] for n in a["materials"]],
                               "collision": a["collision"], "lod": a.get("lod"), "cast_shadow": a.get("cast_shadow", True)}
            placements.append({"id": pl["id"], "asset": pl["asset"], "position_m": pl["position_m"],
                               "rotation_xyzw": pl["rotation_xyzw"], "scale": pl["scale"]})
            ci, cj = (int(v // world["chunk_m"]) for v in pl["position_m"][:2])
            coll = stable_id("bobbinmill", f"collection/{world['id']}/chunk/{ci}/{cj}", "collection")
            collections[coll] = sorted(collections.get(coll, []) + [pl["id"]])
        elif "feature_list" in add:
            feats[add["feature_list"]].append(add["feature"])
    ids =[world["id"]] + [m["id"] for m in mats] + list(assets) + [p["id"] for p in placements] + list(collections) \
        + [f["id"] for lst in feats.values() for f in lst]
    dup = sorted({x for x in ids if ids.count(x) > 1}) if len(ids) != len(set(ids)) else []
    if dup:
        raise SystemExit(f"duplicate ids across manifest: {dup[:10]}")
    for w in feats["water"]:
        if not 3 <= len(w["polygon_m"]) <= 256:
            raise SystemExit(f"water feature {w['id']} has {len(w['polygon_m'])} points")
    manifest = {"version": 2, "id": world["id"], "cell_m": world["cell_m"], "materials": mats,
                "assets": sorted(assets.values(), key=lambda a: a["id"]),
                "placements": sorted(placements, key=lambda p: p["id"]),
                "collections": dict(sorted(collections.items())),
                "features": {k: sorted(v, key=lambda f: f["id"]) for k, v in feats.items()}}
    (src_dir / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return {"chunks": chunks, "materials": len(mats), "assets": len(assets), "placements": len(placements),
            "collections": len(collections), "features": {k: len(v) for k, v in feats.items()},
            "texture_notes": notes}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--world", default=str(ROOT / "worlds/castlefield"))
    a = p.parse_args(argv)
    print(json.dumps(assemble(a.world), indent=1))


if __name__ == "__main__":
    main()
