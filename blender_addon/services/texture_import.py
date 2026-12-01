# SPDX-License-Identifier: GPL-3.0-or-later
"""Texture folder import (V1.4 Phase T). Pure Python (no bpy): tests/test_texture_import.py.

The import dialog (operators/texture_import.py) lists every texture file of a folder - PNG, JPEG, DDS and the
formats Blender converts - with its suggested role from a naming profile (texture_naming), lets the user change
roles, channels, inversion and multipliers, and creates one material per set. This module holds the parts that do
not need Blender:

  entries_for      folder -> per-file rows (role, colour space, DDS header facts, problems), capped at `limit`
  parse_rules      "_s=specular; _h=height" -> custom suffix rules
  mappings         remembered per-folder choices (a JSON file in the user's Blender config folder), so a library
                   is classified once and re-imported the same way; keyed by the file name, never by content
  material_specs   included rows grouped by set -> {"name", "files": {role: map spec}, "flip_green", problems,
                   notes}; roles the runtime material cannot use are kept visible and reported, never guessed

Sources are referenced in place: nothing here renames, converts or writes next to the user's textures.
"""
import json
import os
from pathlib import Path

try:
    from . import texture_naming as TN
except ImportError:                                  # loaded by file path (tests)
    import importlib.util as _ilu
    _spec = _ilu.spec_from_file_location("wb_texture_naming", Path(__file__).with_name("texture_naming.py"))
    TN = _ilu.module_from_spec(_spec)
    _spec.loader.exec_module(TN)

LIMIT = 4000                 # files listed per scan (resource limit; thumbnails are made only for visible rows)
CHANNELS = ("L", "R", "G", "B", "A")
SCALAR_ROLES = {"roughness", "metallic", "ao", "gloss"}
UNUSED = {"specular": "specular maps are not part of the runtime's metal/roughness material: leave it unused, or "
                      "if its channels hold gloss or roughness, assign that role",
          "height": "height maps are not used by the runtime material",
          "mask": "material masks are not used by the runtime material",
          "decal": "decal textures are placed as decals, not as material maps",
          "detail_normal": "detail normals are not used by the runtime material yet",
          "opacity": "a separate opacity map is not used: the runtime reads alpha from the base colour's alpha "
                     "channel (use a base colour DDS with alpha)",
          "emission": "emission maps are not used: set an emissive strength on the material instead",
          "unassigned": None}
FORMAT_ORDER = (".dds", ".png", ".jpg", ".jpeg")


def parse_rules(text):
    """'_s=specular; _h = height' -> [{"suffix": "_s", "role": "specular"}, ...]; unknown roles -> unassigned."""
    rules = []
    for part in (text or "").replace(",", ";").split(";"):
        if "=" not in part:
            continue
        suf, role = (p.strip() for p in part.split("=", 1))
        if suf:
            rules.append({"suffix": suf, "role": role if role in TN.ROLES else "unassigned"})
    return rules


def entries_for(folder, profile="auto", rules=None, recursive=False, limit=LIMIT):
    """(rows, truncated). One row per texture file under `folder`, sorted by set then name."""
    folder = Path(folder)
    if not folder.is_dir():
        return [], False
    exts = TN.IMAGE_EXTS | TN.CONVERT_EXTS
    files = []
    walker = os.walk(folder) if recursive else [(str(folder), [], sorted(os.listdir(folder)))]
    truncated = False
    for root, dirs, names in walker:
        dirs.sort()
        for f in sorted(names):
            if Path(f).suffix.lower() in exts and (Path(root) / f).is_file():
                if len(files) >= limit:
                    truncated = True
                    break
                files.append(Path(root) / f)
        if truncated:
            break
    rows = []
    for p in files:
        c = TN.classify(p.name, profile, rules) or {"set": p.stem, "role": "unassigned", "note": None,
                                                     "directx": False}
        row = {"path": str(p), "name": p.name, "set": c["set"], "role": c["role"], "note": c["note"] or "",
               "include": True, "channel": "L", "invert": False, "scale": 1.0,
               "convention": "DIRECTX" if c["directx"] else "OPENGL", "format": p.suffix[1:].upper(),
               "width": 0, "height": 0, "mips": 1, "alpha": "", "channels": 0, "problem": ""}
        if p.suffix.lower() == ".dds":
            try:
                info = TN.dds_info(p)
            except OSError as error:
                info, row["problem"] = None, f"unreadable: {error}"
            if info is None:
                row["problem"] = row["problem"] or "not a DDS file (no 'DDS ' header)"
            else:
                row.update(format="DDS " + str(info["format"]), width=info["width"], height=info["height"],
                           mips=info["mips"], alpha={True: "yes", False: "no", "maybe": "1-bit?"}[info["alpha"]],
                           channels=info["channels"])
                if not info["supported"]:
                    row["problem"] = info["problem"]
        elif p.suffix.lower() in TN.CONVERT_EXTS:
            row["note"] = (row["note"] + "; " if row["note"] else "") + "converted to PNG when publishing"
        row["layout"] = suggest_normal_layout(row)
        if row["layout"] == "bc3":                  # a BC3 normal: look at the data (DXT5nm or a plain RGB normal)
            try:
                guess = TN.bc3_normal_layout(p)
            except OSError:
                guess = None
            row["layout"] = guess or "rgb"
            if guess == "ag":
                row["note"] = (row["note"] + "; " if row["note"] else "") + "DXT5nm normal (X in alpha, Y in green)"
            elif guess is None:
                row["note"] = (row["note"] + "; " if row["note"] else "") + \
                    "BC3 normal: RGB or DXT5nm could not be told apart - check with View A / B and set the channels"
        rows.append(row)
    rows.sort(key=lambda r: (r["set"].lower(), r["name"].lower()))
    return rows, truncated


NORMAL_LAYOUTS = ("rgb", "rg", "ag")


def suggest_normal_layout(row):
    """Normal map channel layout suggested from the file: BC5 / RG8 (two channels) -> "rg" (Z rebuilt); a BC3 file
    named as a normal map -> decided from its data (DXT5nm "ag": X in alpha, Y in green; or "rgb"); anything else
    -> "rgb". Only a suggestion:
    the user can change it per file. "bc3" means: look at the data (scan uses texture_naming.bc3_normal_layout)."""
    fmt = str(row.get("format", "")).replace("DDS ", "")
    if row.get("channels") == 2 or fmt in ("BC5", "BC5_SNORM", "RG8"):
        return "rg"
    if row.get("role") == "normal" and fmt in ("BC3", "BC3_SRGB"):
        return "bc3"
    return "rgb"


def colorspace(row):
    return TN.suggested_colorspace(row["role"])


# ---- remembered mappings -----------------------------------------------------------------------------------
KEPT = ("role", "include", "channel", "invert", "scale", "convention", "set", "layout")


def load_mappings(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) and data.get("version") == 1 else {}


def folder_key(folder):
    return os.path.normcase(str(Path(folder).resolve()))


def apply_mappings(rows, mappings, folder):
    """Restore the user's earlier choices for files of this folder (by relative file name). Returns the count."""
    saved = (mappings.get("folders") or {}).get(folder_key(folder)) or {}
    n = 0
    for r in rows:
        m = saved.get(os.path.relpath(r["path"], folder).replace(os.sep, "/"))
        if not isinstance(m, dict):
            continue
        for k in KEPT:
            if k in m and (k != "role" or m[k] in TN.ROLES) and (k != "channel" or m[k] in CHANNELS) and \
                    (k != "layout" or m[k] in NORMAL_LAYOUTS):
                r[k] = m[k]
        n += 1
    return n


def save_mappings(path, rows, folder):
    """Write the folder's current choices (atomic). Other folders' mappings are kept."""
    path = Path(path)
    data = load_mappings(path) or {"version": 1, "folders": {}}
    data.setdefault("folders", {})[folder_key(folder)] = {
        os.path.relpath(r["path"], folder).replace(os.sep, "/"): {k: r[k] for k in KEPT} for r in rows}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8", newline="\n")
    os.replace(tmp, path)


# ---- sets -> materials -------------------------------------------------------------------------------------
def material_specs(rows):
    """Included rows grouped by set name -> [{"name", "folder", "files": {role: spec}, "flip_green", "alpha_from_base",
    "problems", "notes"}]. A set needs a base colour or a normal map."""
    groups = {}
    for r in rows:
        if r["include"]:
            groups.setdefault(r["set"], []).append(r)
    specs = []
    for name, members in sorted(groups.items(), key=lambda kv: kv[0].lower()):
        files, problems, notes, flip, alpha, layout = {}, [], [], False, False, "rgb"
        by_role = {}
        for r in members:
            by_role.setdefault(r["role"], []).append(r)
        for role, rs in sorted(by_role.items()):
            if role in UNUSED:
                for r in rs:
                    if UNUSED[role]:
                        notes.append(f"{r['name']}: {UNUSED[role]}")
                    elif r["note"]:
                        notes.append(f"{r['name']}: {r['note']} (not used)")
                    else:
                        notes.append(f"{r['name']}: no role assigned (not used)")
                continue
            if len(rs) > 1:
                rs = sorted(rs, key=lambda r: FORMAT_ORDER.index(Path(r["name"]).suffix.lower())
                            if Path(r["name"]).suffix.lower() in FORMAT_ORDER else 9)
                notes.append(f"{role}: {len(rs)} files ({', '.join(r['name'] for r in rs)}); using {rs[0]['name']} "
                             "(untick the others to choose)")
            r = rs[0]
            if r["problem"]:
                problems.append(f"{r['name']}: {r['problem']}")
                continue
            if role in SCALAR_ROLES:
                files[role] = {"path": r["path"], "channel": r["channel"], "invert": bool(r["invert"]),
                               "scale": float(r["scale"])}
                if role == "ao" and abs(float(r["scale"]) - 1.0) > 1e-6:
                    notes.append(f"{r['name']}: AO multiplier ignored (occlusion has no factor)")
            else:
                files[role] = r["path"]
            if role == "normal":
                flip = r["convention"] == "DIRECTX"
                layout = r.get("layout", "rgb")
                if layout in ("rg", "ag"):
                    notes.append(f"{r['name']}: two-channel normal map ({layout.upper()}) - Z is rebuilt")
                elif r["channels"] == 2:
                    notes.append(f"{r['name']}: two-channel normal map - Z is rebuilt")
                    layout = "rg"
            if role == "base" and r["alpha"] == "yes":
                alpha = True
        if "gloss" in files:
            if "roughness" in files:
                notes.append("gloss ignored: the set also has a roughness map")
                files.pop("gloss")
            else:
                notes.append("roughness = 1 - gloss")
        if "orm" in files:
            for role in ("ao", "roughness", "metallic", "gloss"):
                if files.pop(role, None):
                    notes.append(f"{role} map ignored: the set has a packed ORM/ARM map")
        if "base" not in files and "normal" not in files:
            if files or problems:
                problems.append("no usable base colour or normal map: assign one, or untick the set")
            else:
                continue                                    # only unused maps: nothing to create, nothing wrong
        specs.append({"name": name, "folder": str(Path(members[0]["path"]).parent), "files": files,
                      "flip_green": flip, "alpha_from_base": alpha, "problems": problems, "notes": notes,
                      "normal_layout": layout})
    return specs
