# SPDX-License-Identifier: GPL-3.0-or-later
"""Modular infrastructure asset contract (V1.4 brief §14). Pure Python (no bpy): tests/test_infra_contract.py.

  data/infrastructure/dimensions.json   dimension source register (value, unit, category, verification status,
                                         sources) - never present an unverified value as a standard
  data/infrastructure/profiles/*.json   component profiles: what to model (frame, dimensions fixed/adjustable,
                                         cross-section, connectors, material slots, UVs, collision, LODs,
                                         permitted transformations, placement) - schemas/infrastructure_profile.v1
  registered assets                      what the user modelled, measured by WorldBuilder against a profile -
                                         schemas/infrastructure_asset.v1

Frame (verified against WorldBuilder's export): metres, Blender +Z up, +Y forward along linear components, +X
across. WorldBuilder exports glTF (+Y up, -Z forward of Blender +Y), so assets are authored in Blender axes only.
"""
import json
import math
from pathlib import Path

from . import schema

PROFILE_SCHEMA = "infrastructure_profile.v1.schema.json"
ASSET_SCHEMA = "infrastructure_asset.v1.schema.json"
CONNECTOR_PREFIX = "CONN_"         # connector empties in templates and user assets: CONN_<name>
COLLISION_PREFIX = "COL_"          # collision proxy child: COL_<anything>
LOD_PREFIX = "LOD"                 # LOD children: LOD1_<name>, LOD2_<name>
PROFILE_CURVE = "PROFILE"          # cross-section curve child for sweeps
DIM_TOLERANCE = 0.01               # 1 cm on fixed dimensions (or 2 %, whichever is larger)


def data_dir(engine_dir):
    return Path(engine_dir) / "data" / "infrastructure"


def load_register(engine_dir):
    doc = json.loads((data_dir(engine_dir) / "dimensions.json").read_text(encoding="utf-8"))
    return doc, {d["key"]: d for d in doc["dimensions"]}


def load_profiles(engine_dir):
    out = {}
    folder = data_dir(engine_dir) / "profiles"
    for p in sorted(folder.glob("*.json")):
        prof = json.loads(p.read_text(encoding="utf-8"))
        out[prof.get("id", p.stem)] = prof
    return out


def _unit(v):
    return math.isclose(math.sqrt(sum(c * c for c in v)), 1.0, abs_tol=1e-3)


def register_problems(doc):
    """Problems in the register itself: unknown categories/statuses/sources, duplicate keys."""
    problems, seen = [], set()
    cats, stats, srcs = set(doc.get("categories", {})), set(doc.get("statuses", {})), set(doc.get("sources", {}))
    for d in doc.get("dimensions", []):
        k = d.get("key")
        if k in seen:
            problems.append(f"register: duplicate key {k}")
        seen.add(k)
        if d.get("category") not in cats:
            problems.append(f"register {k}: unknown category {d.get('category')}")
        if d.get("status") not in stats:
            problems.append(f"register {k}: unknown status {d.get('status')}")
        for s in d.get("sources", []):
            if s not in srcs:
                problems.append(f"register {k}: unknown source {s}")
        if d.get("category") == "verified_standard" and d.get("status") == "unverified":
            problems.append(f"register {k}: a 'verified_standard' entry cannot be 'unverified'")
    return problems


def _ref_values(entry):
    v = entry.get("value")
    if isinstance(v, (int, float)):
        return [float(v)]
    if isinstance(v, list):
        return [float(x) for x in v if isinstance(x, (int, float))]
    if isinstance(v, dict):
        return [float(x) for x in v.values() if isinstance(x, (int, float))]
    return []


def profile_problems(prof, register):
    """Schema errors plus contract rules: register references exist, fixed dimensions agree with their register
    value, connector directions are unit vectors and names unique, cross-section slots match segments and name
    known material slots, stretch axes are not applied to fixed sizes."""
    pid = prof.get("id", "?")
    problems = [f"{pid}: {e}" for e in schema.errors(prof, schema.load(PROFILE_SCHEMA))]
    if problems:
        return problems
    for name, d in prof["dimensions"].items():
        ref = d.get("ref")
        if ref is not None and ref not in register:
            problems.append(f"{pid}: dimension {name} refers to unknown register key {ref}")
            continue
        if d.get("fixed") and ref and isinstance(d.get("value"), (int, float)):
            vals = _ref_values(register[ref])
            if vals and not any(abs(d["value"] - v) <= max(DIM_TOLERANCE * 0.1, 0.02 * abs(v)) for v in vals):
                problems.append(f"{pid}: fixed dimension {name} = {d['value']} does not match register {ref} {vals}")
        if "range" in d and d.get("value") is not None and not d["range"][0] <= d["value"] <= d["range"][1]:
            problems.append(f"{pid}: dimension {name} = {d['value']} outside its range {d['range']}")
    names = [c["name"] for c in prof["connectors"]]
    if len(names) != len(set(names)):
        problems.append(f"{pid}: duplicate connector names")
    for c in prof["connectors"]:
        if not _unit(c["forward"]) or not _unit(c["up"]):
            problems.append(f"{pid}: connector {c['name']} forward/up must be unit vectors")
    slots = {s["name"] for s in prof["material_slots"]}
    cs = prof.get("cross_section")
    if cs:
        segs = len(cs["points"]) - (0 if cs["closed"] else 1)
        if len(cs["slots"]) != segs:
            problems.append(f"{pid}: cross_section has {segs} segments but {len(cs['slots'])} slot names")
        for s in set(cs["slots"]) - slots:
            problems.append(f"{pid}: cross_section uses unknown material slot {s}")
    if prof["kind"] in ("sweep", "deformable_section") and not cs:
        problems.append(f"{pid}: a {prof['kind']} needs a cross_section")
    fixed_axes = {"length": "y", "width": "x", "height": "z", "depth": "z", "thickness": "z"}
    for name, d in prof["dimensions"].items():
        ax = d.get("axis") or fixed_axes.get(name)
        if d.get("fixed") and ax and ax in prof["transforms"]["stretch"] and prof["kind"] == "rigid_module":
            problems.append(f"{pid}: fixed {name} but the {ax} axis may be stretched")
    return problems


# ---- registered assets ---------------------------------------------------------------------------------------
def measured_size(points):
    """(size, min, max) of points [(x, y, z)]."""
    if not points:
        return [0.0, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]
    lo = [min(p[k] for p in points) for k in range(3)]
    hi = [max(p[k] for p in points) for k in range(3)]
    return [round(hi[k] - lo[k], 5) for k in range(3)], [round(v, 5) for v in lo], [round(v, 5) for v in hi]


EXPECTED_AXIS = {"length": 1, "width": 0, "height": 2, "depth": 2, "thickness": 2, "size": None}


def asset_findings(asset, prof, uv_layers=1, has_geometry=True):
    """(problems, warnings) for a registered asset measured by WorldBuilder against its profile. Problems block
    registration; warnings are shown with the asset."""
    problems = [f"asset: {e}" for e in schema.errors(asset, schema.load(ASSET_SCHEMA))]
    warnings = []
    if problems:
        return problems, warnings
    if asset["profile"] != prof["id"]:
        problems.append(f"asset is for profile {asset['profile']}, not {prof['id']}")
    if asset["profile_version"] != prof["version"]:
        warnings.append(f"made for profile version {asset['profile_version']}; the profile is version {prof['version']}")
    if not has_geometry:
        problems.append("no geometry")
    size = asset["dimensions"]["size"]
    for name, d in prof["dimensions"].items():
        axis = {"x": 0, "y": 1, "z": 2}[d["axis"]] if d.get("axis") else EXPECTED_AXIS.get(name)
        if not d.get("fixed") or axis is None or not isinstance(d.get("value"), (int, float)):
            continue
        if prof["kind"] in ("sweep",) and axis == 1:
            continue
        got = size[axis]
        tol = max(DIM_TOLERANCE, 0.02 * d["value"])
        if abs(got - d["value"]) > tol:
            problems.append(f"{name} is {got:.3f} m but the profile fixes it at {d['value']:.3f} m "
                            f"(+/- {tol:.3f}); model it at full size, never scaled")
    want = {c["name"] for c in prof["connectors"]}
    have = {c["name"] for c in asset["connectors"]}
    for n in sorted(want - have):
        problems.append(f"connector {n} missing (add an empty named {CONNECTOR_PREFIX}{n})")
    for n in sorted(have - want):
        warnings.append(f"connector {n} is not part of the profile (kept, unused)")
    byname = {c["name"]: c for c in prof["connectors"]}
    for c in asset["connectors"]:
        ref = byname.get(c["name"])
        if ref is None:
            continue
        dot = sum(a * b for a, b in zip(c["forward"], ref["forward"]))
        if dot < 0.95:
            problems.append(f"connector {c['name']} points {c['forward']}, the profile expects {ref['forward']} "
                            "(rotate the empty: its +Y is the connector direction)")
    slots = [s["name"] for s in prof["material_slots"]]
    missing = [s for s in slots if s not in asset["material_slots"]]
    if missing:
        warnings.append(f"material slots {missing} not used (expected {slots}); rename materials or slots to match")
    if uv_layers < 1:
        problems.append("no UV map")
    mode = asset["collision"]["mode"]
    if mode == "proxy" and not asset["collision"].get("proxy"):
        problems.append(f"collision 'proxy' needs a child named {COLLISION_PREFIX}...")
    if prof["collision"]["mode"] != mode:
        warnings.append(f"collision {mode}; the profile suggests {prof['collision']['mode']}")
    if prof["kind"] in ("instance",) and not asset.get("lods"):
        warnings.append("repeated instances should have LODs (children LOD1_..., LOD2_...)")
    return problems, warnings


def library_index_path(library_dir):
    return Path(library_dir) / "infrastructure_library.json"


def load_library(library_dir):
    try:
        doc = json.loads(library_index_path(library_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"version": 1, "assets": []}
    return doc if isinstance(doc, dict) and doc.get("version") == 1 else {"version": 1, "assets": []}


def save_library(library_dir, doc):
    path = library_index_path(library_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=1, sort_keys=True, ensure_ascii=False), encoding="utf-8", newline="\n")
    tmp.replace(path)


def upsert(doc, asset):
    """Insert or update by asset_id (asset_version must not go backwards)."""
    for k, a in enumerate(doc["assets"]):
        if a["asset_id"] == asset["asset_id"]:
            if asset["asset_version"] < a["asset_version"]:
                raise ValueError(f"{asset['name']}: version {asset['asset_version']} is older than the registered "
                                 f"{a['asset_version']}")
            doc["assets"][k] = asset
            return "updated"
    doc["assets"].append(asset)
    return "added"


def filter_assets(assets, text="", family=None, favourites=False, tags=None, size_min=None, size_max=None):
    """Browser filtering: search text over name/profile/tags, family, favourites, tags, dimension bounds."""
    out = []
    t = (text or "").lower()
    for a in assets:
        hay = " ".join([a["name"], a["profile"], a["family"], *a.get("tags", [])]).lower()
        if t and not all(w in hay for w in t.split()):
            continue
        if family and a["family"] != family:
            continue
        if favourites and not a.get("favourite"):
            continue
        if tags and not set(tags) <= set(a.get("tags", [])):
            continue
        size = a["dimensions"]["size"]
        if size_min and any(s < m for s, m in zip(size, size_min) if m is not None):
            continue
        if size_max and any(s > m for s, m in zip(size, size_max) if m is not None):
            continue
        out.append(a)
    return sorted(out, key=lambda a: (not a.get("favourite"), a["family"], a["name"].lower()))
