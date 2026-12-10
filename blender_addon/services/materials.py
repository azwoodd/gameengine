# SPDX-License-Identifier: GPL-3.0-or-later
"""Starter material library (assets/starter_materials.json) and custom PBR texture sets -> source v2 material
records. Pure Python (no bpy). Texture files are hard-linked or copied under the world's source/ folder because
manifest paths must be relative to the manifest directory (assetc.safe: no '..', no symbolic links)."""
import json
import os
from pathlib import Path
import shutil

from .common import SURFACES, material_id, read_json, sha256_file

# Mirrors geo_worker/common.py and geo_worker/assemble.py so records match geo-generated manifests exactly.
LIBRARY_ORDER = ["brick", "sandstone", "slate", "cobble", "asphalt", "concrete", "pavement", "metal",
                 "grass", "soil", "wood", "glass", "stone", "water_edge"]
FALLBACK_COLOURS = {
    "brick": [0.55, 0.27, 0.2, 1], "sandstone": [0.72, 0.6, 0.45, 1], "slate": [0.25, 0.27, 0.3, 1],
    "cobble": [0.42, 0.4, 0.38, 1], "asphalt": [0.18, 0.18, 0.19, 1], "concrete": [0.6, 0.6, 0.58, 1],
    "pavement": [0.55, 0.54, 0.52, 1], "metal": [0.35, 0.36, 0.38, 1], "grass": [0.25, 0.4, 0.15, 1],
    "soil": [0.35, 0.27, 0.2, 1], "wood": [0.45, 0.32, 0.2, 1], "glass": [0.85, 0.9, 0.9, 0.25],
    "stone": [0.5, 0.47, 0.42, 1], "water_edge": [0.16, 0.15, 0.13, 1], "foliage": [0.07, 0.15, 0.045, 1],
    "lamp_glow": [1.0, 0.85, 0.6, 1], "window_lit": [0.85, 0.65, 0.38, 1],
}
SURFACE_FALLBACK = {"sandstone": "stone", "slate": "stone", "pavement": "concrete"}
ROLES = (("base", "base"), ("normal", "normal"), ("orm", "arm"), ("ao", "ao"), ("roughness", "roughness"),
         ("metallic", "metallic"))
IMAGE_MAGIC = {b"\x89PNG": ".png", b"\xff\xd8\xff": ".jpg", b"DDS ": ".dds"}   # V1.4: DDS compiled by bobbin_texc v3


def image_kind(path):
    try:
        with open(path, "rb") as f:
            head = f.read(4)
    except OSError:
        return None
    for magic, ext in IMAGE_MAGIC.items():
        if head.startswith(magic):
            return ext
    return None


def link_or_copy(src, dst):
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        if dst.stat().st_size == Path(src).stat().st_size and sha256_file(dst) == sha256_file(src):
            return
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        shutil.copyfile(src, dst)


def library(engine_dir):
    """name -> starter library entry (empty when the engine has no assets/starter_materials.json)."""
    if not engine_dir:
        return {}
    doc = read_json(Path(engine_dir) / "assets" / "starter_materials.json", {}) or {}
    return {m["name"]: m for m in doc.get("materials", []) if isinstance(m, dict) and "name" in m}


def library_names(engine_dir):
    names = list(library(engine_dir))
    return names or list(LIBRARY_ORDER)


def variation_of(settings):
    """V1.4 Phase T.7: the material's `variation` record from its WorldBuilder settings, or None when all amounts
    are zero (the record then stays byte-identical to V1.4 records without variation)."""
    amounts = {k: round(min(max(float(getattr(settings, "var_" + k, 0.0)), 0.0), 1.0), 6)
               for k in ("macro", "wear", "damp", "detail")}
    if not any(amounts.values()):
        return None
    return dict(amounts, scale_m=round(min(max(float(getattr(settings, "var_scale", 12.0)), 0.5), 500.0), 6),
                seed=int(getattr(settings, "var_seed", 0)) & 0xFFFF)


def window_of(settings):
    """V1.5: the material's `window` record (native interior-mapped Window material), or None when off."""
    if not getattr(settings, "window", False):
        return None
    clamp = lambda v, lo, hi: round(min(max(float(v), lo), hi), 6)
    out = {"type": str(getattr(settings, "window_type", "residential")),
            "room_depth_m": clamp(getattr(settings, "window_depth", 4.5), 1.0, 20.0),
            "room_width_m": clamp(getattr(settings, "window_width", 3.6), 1.0, 20.0),
            "room_height_m": clamp(getattr(settings, "window_height", 2.8), 2.0, 8.0),
            "lit_fraction": clamp(getattr(settings, "window_lit", 0.55), 0.0, 1.0),
            "seed": int(getattr(settings, "window_seed", 0)) & 0xFFFF,
           "mapping": str(getattr(settings, "window_mapping", "uv"))}
    if getattr(settings, "window_picture", False):     # the Base Color image on a half-sphere behind the glass
        out["picture"] = {"columns": int(settings.window_columns), "rows": int(settings.window_rows),
                          "depth": clamp(settings.window_curve, 0.1, 1.5),
                          "projection": str(settings.window_projection)}
    return out


def window_library_record(record, window):
    """A library record turned into a Window material: its own deterministic id/name (the shared record is
    unchanged), opaque (the glass is shaded, not blended)."""
    import hashlib
    import uuid
    key = json.dumps(window, sort_keys=True, separators=(",", ":"))
    out = dict(record)
    out["id"] = str(uuid.uuid5(uuid.UUID(record["id"]), "window:" + key))
    out["name"] = f"{record['name']}_window{hashlib.sha256(key.encode()).hexdigest()[:6]}"
    out["window"] = dict(window)
    out["alpha"] = "opaque"
    return out


def varied_library_record(record, variation):
    """A starter-library record with surface variation: a deterministic id and name of its own (uuid5 of the
    library id and the parameters), so the shared library record used elsewhere (geo-generated chunks, other
    materials) is unchanged."""
    import hashlib
    import uuid
    key = json.dumps(variation, sort_keys=True, separators=(",", ":"))
    out = dict(record)
    out["id"] = str(uuid.uuid5(uuid.UUID(record["id"]), "variation:" + key))
    out["name"] = f"{record['name']}_var{hashlib.sha256(key.encode()).hexdigest()[:6]}"
    out["variation"] = dict(variation)
    return out


def library_record(name, engine_dir, source_dir, notes=None, stage=True):
    """Same record as geo_worker/assemble.py materials() for `name`. stage=True links textures into source/tex."""
    notes = [] if notes is None else notes
    entry = library(engine_dir).get(name)
    tex = {"base": None, "normal": None, "orm": None, "ao": None, "roughness": None, "metallic": None}
    if entry:
        const = entry.get("constants", {})
        files = entry.get("files", {})
        for role, key in ROLES:
            if files.get(key):
                src = Path(engine_dir) / files[key]
                if not src.exists():
                    notes.append(f"{name}: {files[key]} missing; constant used")
                    continue
                rel = f"tex/{name}/{src.name}"
                if stage:
                    link_or_copy(src, Path(source_dir) / rel)
                tex[role] = rel
        surface = entry.get("surface") if entry.get("surface") in SURFACES else SURFACE_FALLBACK.get(name, "default")
        record = {"id": material_id(name), "name": name, "base_color": const.get("base_color", [1, 1, 1, 1]),
                  "metallic": const.get("metallic", 0.0), "roughness": const.get("roughness", 1.0),
                  "alpha": entry.get("alpha", "opaque"), "alpha_cutoff": 0.5, "surface": surface,
                  "max_size": entry.get("runtime_max_size") or 1024, "textures": tex}
        if const.get("emissive"):  # V1.2 ADR-021: glows at night (lamps, lit windows)
            record["emissive"] = const["emissive"]
        return record
    if name not in FALLBACK_COLOURS:
        raise KeyError(f"{name!r} is not a starter library material")
    notes.append(f"{name}: not in starter_materials.json; constant colour")
    surface = name if name in SURFACES else SURFACE_FALLBACK.get(name, "default")
    col = FALLBACK_COLOURS[name]
    return {"id": material_id(name), "name": name, "base_color": col, "metallic": 1.0 if name == "metal" else 0.0,
            "roughness": 0.9, "alpha": "blend" if col[3] < 1 else "opaque", "alpha_cutoff": 0.5,
            "surface": surface, "max_size": 1024, "textures": tex}


def stage_texture(path, source_dir):
    """Content-addressed copy of a custom texture under source/worldbuilder/tex/. Returns the relative path."""
    ext = image_kind(path)
    if ext is None:
        raise ValueError(f"{path}: not a PNG, JPEG or DDS file")
    digest = sha256_file(path)
    rel = f"worldbuilder/tex/{digest[:24]}{ext}"
    link_or_copy(path, Path(source_dir) / rel)
    return rel


def custom_record(mid, name, base_color, metallic, roughness, alpha, alpha_cutoff, surface, max_size, images,
                  source_dir):
    """Material record for a custom PBR texture set. images: role -> absolute file path (base, normal, orm,
    ao, roughness, metallic; missing roles use the constants)."""
    tex = {"base": None, "normal": None, "orm": None, "ao": None, "roughness": None, "metallic": None}
    for role, path in images.items():
        tex[role] = stage_texture(path, source_dir)
    safe_name = "".join(c if c.isalnum() or c in "_-." else "_" for c in name)[:128] or "material"
    return {"id": mid, "name": safe_name, "base_color": [round(min(max(float(c), 0.0), 1.0), 6) for c in base_color],
            "metallic": round(min(max(float(metallic), 0.0), 1.0), 6),
            "roughness": round(min(max(float(roughness), 0.0), 1.0), 6), "alpha": alpha,
            "alpha_cutoff": round(float(alpha_cutoff), 6), "surface": surface, "max_size": int(max_size),
            "textures": tex}
