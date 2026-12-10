# SPDX-License-Identifier: GPL-3.0-or-later
"""Material browser (V1.3, brief §10.2). Pure Python (no bpy): tests/test_material_browser.py.

  * categories, search and filtering over the starter library, the project's own materials and the user's
    texture libraries (folders of PBR sets: Poly Haven, ambientCG, Quixel-style names, or anything that marks the
    map with a role word);
  * PBR set discovery: files grouped into sets by name prefix, each file's role from its name (base, normal,
    ARM/ORM, AO, roughness, metallic), resolution variants picked consistently. V1.4: DDS files and naming
    profiles (texture_naming: standard words, legacy game suffixes, custom rules); DirectX normals import with the
    green flip and gloss maps as inverted roughness instead of being refused;
  * texture diagnostics: missing files, unsupported or unreadable images (PNG/JPEG/DDS headers are parsed), size above
    the material's maximum, maps of one set with different sizes;
  * shared-material management: materials that are the same definition under different names (Brick, Brick.001)
    found by a signature, so they can be merged.
"""
import os
from pathlib import Path
import re
import struct

try:                                            # inside the add-on package
    from . import texture_naming as TN
except ImportError:                             # loaded by file path (tests): the sibling module
    import importlib.util as _ilu
    _spec = _ilu.spec_from_file_location("wb_texture_naming", Path(__file__).with_name("texture_naming.py"))
    TN = _ilu.module_from_spec(_spec)
    _spec.loader.exec_module(TN)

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
    "brick": "BUILDING", "sandstone": "BUILDING", "slate": "BUILDING", "wood": "BUILDING", "glass": "BUILDING", "window": "BUILDING",
    "metal": "BUILDING", "stone": "BUILDING",
    "lamp_glow": "LIGHT", "window_lit": "LIGHT",
}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".dds"}   # V1.4: DDS read directly by Blender and by bobbin_texc v3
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


def scan_folder(folder, preferred_k=2, recursive=True, profile="standard", rules=None):
    """Texture sets under `folder`: [{"name", "folder", "files": {role: path}, "entries": [per file], "flip_green",
    "problems", "notes"}], sorted by name. V1.4: DDS files, naming profiles (texture_naming: standard PBR words,
    legacy game-style suffixes such as _n / _s, custom rules); a set needs a base colour or a normal map (a single
    base-colour texture is a set). Roles are suggestions - the import dialog lets the user change every one."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    walker = os.walk(folder) if recursive else [(str(folder), [], os.listdir(folder))]
    groups = {}
    for root, _dirs, files in walker:
        for f in sorted(files):
            ext = Path(f).suffix.lower()
            if ext not in TN.IMAGE_EXTS | TN.CONVERT_EXTS:
                continue
            c = TN.classify(f, profile, rules)
            if c is None:
                continue
            std = TN.classify_standard(f)
            res = std[2] if std else None
            key = (root, c["set"].lower())
            entry = {"path": str(Path(root) / f), "name": f, "role": c["role"], "note": c["note"],
                     "directx": c["directx"], "res": res, "ext": ext}
            groups.setdefault(key, {"display": c["set"], "entries": []})["entries"].append(entry)
    sets = []
    for (root, _key), g in sorted(groups.items()):
        files, problems, notes = {}, [], []
        flip = False
        by_role = {}
        for e in g["entries"]:
            by_role.setdefault(e["role"], []).append(e)
            if e["note"]:
                notes.append(f"{e['name']}: {e['note']}")
        for role, cands in by_role.items():
            if role in ("unassigned", "height", "specular", "mask"):
                continue                    # shown in the dialog; not used until the user assigns a usable role
            # one resolution for the whole set where possible: the preferred one, else the largest; OpenGL normals
            # before DirectX ones; directly readable formats (PNG/JPEG/DDS) before ones needing conversion
            def rank(e):
                return (e["res"] == preferred_k, e["res"] or 0, not e["directx"], e["ext"] in TN.IMAGE_EXTS,
                        e["ext"] == ".png" if role == "normal" else 0)
            best = max(cands, key=rank)
            files[role] = best["path"]
            if role == "normal":
                flip = best["directx"]
            if best["ext"] in TN.CONVERT_EXTS:
                notes.append(f"{role}: {best['name']} is converted to PNG when publishing")
        if "gloss" in files:
            if "roughness" in files:
                notes.append("gloss map ignored: the set has a roughness map")
                files.pop("gloss")
            else:
                notes.append(f"{Path(files['gloss']).name}: gloss used as roughness = 1 - gloss")
        if "orm" in files and any(r in files for r in ("ao", "roughness", "metallic", "gloss")):
            notes.append("ARM/ORM map used; the separate AO/roughness/metallic maps are ignored")
            for r in ("ao", "roughness", "metallic", "gloss"):
                files.pop(r, None)
        for e in g["entries"]:
            if e["ext"] == ".dds":
                info = TN.dds_info(e["path"])
                if info is None:
                    problems.append(f"{e['name']}: not a DDS file")
                elif not info["supported"]:
                    problems.append(f"{e['name']}: {info['problem']}")
        if "base" not in files and "normal" not in files:
            continue
        sets.append({"name": g["display"] or Path(root).name, "folder": root, "files": files, "entries": g["entries"],
                     "flip_green": flip, "problems": problems, "notes": notes})
    return sorted(sets, key=lambda s: s["name"].lower())


# ---- image diagnostics ---------------------------------------------------------------------------------------
def image_size(path):
    """(width, height) from a PNG, JPEG or DDS header, None for other/unreadable files."""
    try:
        with open(path, "rb") as f:
            head = f.read(32)
            if head[:4] == b"DDS " and len(head) >= 20:
                h, w = struct.unpack_from("<II", head, 12)
                return w, h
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
            problems.append(f"{who}{role} {p.name}: unsupported format (PNG, JPEG or DDS; TIFF/TGA/BMP/EXR/WebP convert)")
            continue
        if ext == ".dds":
            info = TN.dds_info(p)
            if info is None:
                problems.append(f"{who}{role} {p.name}: not a DDS file (no 'DDS ' header)")
                continue
            if not info["supported"]:
                problems.append(f"{who}{role} {p.name}: {info['problem']}")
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
