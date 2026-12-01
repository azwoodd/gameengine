# SPDX-License-Identifier: GPL-3.0-or-later
"""Material browser (V1.3, brief §10.2). Pure Python (no bpy): tests/test_material_browser.py.

  * categories, search and filtering over the starter library, the project's own materials and the user's
    texture libraries (folders of PBR sets: Poly Haven, ambientCG, Quixel-style names, or anything that marks the
    map with a role word);
  * PBR set discovery: files grouped into sets by name prefix, each file's role from its name (base, normal,
    ARM/ORM, AO, roughness, metallic), conventions that would render wrongly reported (DirectX normals, gloss
    instead of roughness), resolution variants picked consistently;
  * texture diagnostics: missing files, unsupported or unreadable images (PNG/JPEG headers are parsed), size above
    the material's maximum, maps of one set with different sizes;
  * shared-material management: materials that are the same definition under different names (Brick, Brick.001)
    found by a signature, so they can be merged.
"""
import os
from pathlib import Path
import re
import struct

CATEGORIES = (("ALL", "All", "Every material"),
              ("GROUND", "Ground & nature", "Grass, soil, gravel, rock, planting, banks"),
              ("ROAD", "Roads & paving", "Asphalt, concrete, pavements, setts"),
              ("BUILDING", "Buildings", "Walls, roofs, timber, glass, metal"),
              ("LIGHT", "Lights", "Emissive materials"),
              ("CUSTOM", "Custom", "The project's own and imported materials"))
LIBRARY_CATEGORY = {
    "grass": "GROUND", "soil": "GROUND", "gravel": "GROUND", "rock": "GROUND", "foliage": "GROUND",
    "water_edge": "GROUND",
    "asphalt": "ROAD", "concrete": "ROAD", "pavement": "ROAD", "cobble": "ROAD",
    "brick": "BUILDING", "sandstone": "BUILDING", "slate": "BUILDING", "wood": "BUILDING", "glass": "BUILDING",
    "metal": "BUILDING", "stone": "BUILDING",
    "lamp_glow": "LIGHT", "window_lit": "LIGHT",
}
IMAGE_EXTS = {".png", ".jpg", ".jpeg"}
CONVERT_EXTS = {".tif", ".tiff", ".tga", ".bmp", ".exr", ".webp", ".hdr"}   # Blender converts these to PNG on publish
# Role words, most specific first. Matched as whole tokens at the end of the file stem (after the set prefix).
ROLE_WORDS = [
    ("normal_dx", ("nor_dx", "normal_dx", "normaldx", "nrm_dx")),
    ("normal", ("nor_gl", "normal_gl", "normalgl", "nrm_gl", "normal", "nrm", "nor", "norm")),
    ("orm", ("arm", "orm")),
    ("base", ("diff", "diffuse", "albedo", "basecolor", "base_color", "basecolour", "color", "colour", "col", "base")),
    ("ao", ("ao", "ambientocclusion", "ambient_occlusion", "occlusion", "occ")),
    ("roughness", ("rough", "roughness", "rgh")),
    ("metallic", ("metal", "metallic", "metalness", "mtl")),
    ("gloss", ("gloss", "glossiness")),
    ("ignored", ("disp", "displacement", "height", "bump", "spec", "specular", "opacity", "mask", "translucency",
                 "preview", "sss", "emission", "emissive", "cavity", "idmap")),
]
RES_TOKEN = re.compile(r"^(\d+)k$")
NOISE_TOKENS = {"jpg", "png", "exr", "tif", "tiff", "gl", "dx", "lq", "hq"}


def category_of(name, entry=None):
    if entry and entry.get("category") in {c[0] for c in CATEGORIES}:
        return entry["category"]
    return LIBRARY_CATEGORY.get(name, "CUSTOM")


def matches(text, *fields):
    """Every word of `text` appears (case-insensitively) in one of `fields`."""
    words = [w for w in (text or "").lower().split() if w]
    hay = " ".join(str(f or "") for f in fields).lower()
    return all(w in hay for w in words)


def filter_items(items, text="", category="ALL"):
    """items: dicts with name, category and optional provider/use/source. Returns them in order of name."""
    out = [i for i in items if (category == "ALL" or i.get("category") == category) and
           matches(text, i.get("name"), i.get("provider"), i.get("title"), i.get("use"), i.get("source"),
                   i.get("category"))]
    return sorted(out, key=lambda i: (i.get("source", ""), i["name"].lower()))


def library_items(library):
    """Browser items for the starter library {name: entry}."""
    items = []
    for name, entry in library.items():
        files = entry.get("files") or {}
        items.append({"name": name, "source": "library", "category": category_of(name, entry),
                      "provider": entry.get("provider") or "constant colour", "use": entry.get("use", ""),
                      "title": entry.get("provider_name", ""),
                      "licence": entry.get("licence"), "tile_m": entry.get("tile_m"),
                      "max_size": entry.get("runtime_max_size"), "thumbnail": files.get("base")})
    return items


# ---- PBR set discovery -------------------------------------------------------------------------------------
def _tokens(stem):
    return [t for t in re.split(r"[\s_\-.]+", stem.lower()) if t]


def classify(filename):
    """(prefix, role, resolution k or None) for one texture file name, or None when no role word is found."""
    stem = Path(filename).stem
    tokens = _tokens(stem)
    res = None
    clean = []
    for t in tokens:
        m = RES_TOKEN.match(t)
        if m:
            res = int(m.group(1))
        elif t not in NOISE_TOKENS or t in ("gl", "dx"):
            clean.append(t)
    # Try the longest role phrase at the end of the token list (role words may span tokens: "nor_gl").
    for n in (3, 2, 1):
        if len(clean) < n:
            continue
        tail = "_".join(clean[-n:])
        for role, words in ROLE_WORDS:
            if tail in words or tail.replace("_", "") in words:
                prefix = "_".join(clean[:-n])
                return prefix, role, res
    return None


def scan_folder(folder, preferred_k=2, recursive=True):
    """PBR sets under `folder`: [{"name", "folder", "files": {role: path}, "problems": [...], "notes": [...]}],
    sorted by name. A set needs a base colour or a normal map."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    walker = os.walk(folder) if recursive else [(str(folder), [], os.listdir(folder))]
    groups = {}
    for root, _dirs, files in walker:
        for f in sorted(files):
            ext = Path(f).suffix.lower()
            if ext not in IMAGE_EXTS | CONVERT_EXTS:
                continue
            c = classify(f)
            if c is None:
                continue
            prefix, role, res = c
            key = (root, prefix)
            groups.setdefault(key, {}).setdefault(role, []).append((res, ext, Path(root) / f))
    sets = []
    for (root, prefix), roles in sorted(groups.items()):
        files, problems, notes = {}, [], []
        for role, cands in roles.items():
            # one resolution for the whole set where possible: the preferred one, else the largest
            def rank(c):
                res, ext, _ = c
                return (res == preferred_k, res or 0, ext in IMAGE_EXTS, ext == ".png" if role.startswith("normal") else 0)
            best = max(cands, key=rank)
            files[role] = str(best[2])
            if best[1] in CONVERT_EXTS:
                notes.append(f"{role}: {Path(best[2]).name} is converted to PNG when publishing")
        if "normal_dx" in files:
            if "normal" not in files:
                problems.append(f"normal map {Path(files['normal_dx']).name} uses the DirectX convention (green "
                                "down): use the OpenGL (_nor_gl / _NormalGL) map of this set")
            files.pop("normal_dx")
        if "gloss" in files:
            if "roughness" not in files:
                problems.append(f"{Path(files['gloss']).name} is a gloss map; Bobbin Mill needs roughness "
                                "(roughness = 1 - gloss): export a roughness map")
            files.pop("gloss")
        files.pop("ignored", None)
        if "orm" in files and any(r in files for r in ("ao", "roughness", "metallic")):
            notes.append("ARM/ORM map used; the separate AO/roughness/metallic maps are ignored")
            for r in ("ao", "roughness", "metallic"):
                files.pop(r, None)
        if "base" not in files and "normal" not in files:
            continue
        name = prefix or Path(root).name
        sets.append({"name": name, "folder": root, "files": files, "problems": problems, "notes": notes})
    return sorted(sets, key=lambda s: s["name"].lower())


# ---- image diagnostics ---------------------------------------------------------------------------------------
def image_size(path):
    """(width, height) from a PNG or JPEG header, None for other/unreadable files."""
    try:
        with open(path, "rb") as f:
            head = f.read(32)
            if head[:8] == b"\x89PNG\r\n\x1a\n" and head[12:16] == b"IHDR":
                return struct.unpack(">II", head[16:24])
            if head[:3] != b"\xff\xd8\xff":
                return None
            f.seek(2)
            while True:
                marker = f.read(2)
                if len(marker) < 2 or marker[0] != 0xFF:
                    return None
                kind = marker[1]
                if kind in (0xD8, 0x01) or 0xD0 <= kind <= 0xD7:
                    continue
                length = struct.unpack(">H", f.read(2))[0]
                if kind in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    data = f.read(5)
                    h, w = struct.unpack(">HH", data[1:5])
                    return w, h
                f.seek(length - 2, 1)
    except (OSError, struct.error):
        return None


def texture_problems(files, max_size=1024, label=""):
    """(problems, notes) for one material's {role: path or None}. Problems block publishing; notes inform."""
    problems, notes = [], []
    sizes = {}
    who = f"{label}: " if label else ""
    for role, path in files.items():
        if not path:
            continue
        p = Path(path)
        if not p.is_file():
            problems.append(f"{who}{role} texture missing: {path}")
            continue
        ext = p.suffix.lower()
        if ext in CONVERT_EXTS:
            notes.append(f"{who}{role} {p.name} is converted to PNG when publishing")
            continue
        if ext not in IMAGE_EXTS:
            problems.append(f"{who}{role} {p.name}: unsupported format (PNG or JPEG; TIFF/TGA/BMP/EXR/WebP convert)")
            continue
        size = image_size(p)
        if size is None:
            problems.append(f"{who}{role} {p.name}: unreadable or damaged image")
            continue
        sizes[role] = size
        if max(size) > max_size:
            notes.append(f"{who}{role} {p.name} is {size[0]}x{size[1]}: compiled down to {max_size} on the longest "
                         "side (Max texture size)")
        if min(size) < 4:
            problems.append(f"{who}{role} {p.name} is {size[0]}x{size[1]}: smaller than one 4x4 block")
    if len(set(sizes.values())) > 1:
        notes.append(f"{who}maps differ in size ({', '.join(f'{r} {w}x{h}' for r, (w, h) in sorted(sizes.items()))}): "
                     "all are resized to the largest")
    return problems, notes


# ---- shared materials ----------------------------------------------------------------------------------------
BASE_NAME = re.compile(r"\.\d{3,}$")


def duplicate_groups(materials):
    """materials: [(name, signature, users)]. Returns [(keep, [duplicates])]: within a signature, the material
    with the plain name (no .001 suffix), else the most used one, is kept."""
    by_sig = {}
    for name, sig, users in materials:
        if sig is None:
            continue
        by_sig.setdefault(sig, []).append((name, users))
    out = []
    for sig, members in sorted(by_sig.items(), key=lambda kv: sorted(m[0] for m in kv[1])):
        if len(members) < 2:
            continue
        keep = min(members, key=lambda m: (BASE_NAME.search(m[0]) is not None, -m[1], m[0]))[0]
        out.append((keep, sorted(m[0] for m in members if m[0] != keep)))
    return out


def variation_name(base, existing):
    """'Brick variation', 'Brick variation 2', ... not in `existing`."""
    root = BASE_NAME.sub("", base) + " variation"
    if root not in existing:
        return root
    k = 2
    while f"{root} {k}" in existing:
        k += 1
    return f"{root} {k}"
