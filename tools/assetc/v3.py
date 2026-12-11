"""Source manifest version 2 -> revision index version 3 (docs/ASSET_CONTRACT_V1.md sections 2 and 3).

* compile_source: validates a v2 manifest and compiles materials (DDS), assets (MSH2 + COL1) and features.
* snapshot_index / apply_packet: build the next v3 index from a full snapshot or a v2 delta/transaction packet.
* validate_index: structure, limits and every reference of a v3 index.
* verify_objects: loads and semantically validates every object a v3 index reaches, by its declared role.
revision.py owns locking, the expected-parent check, storage and pointer replacement.
"""
import copy
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import uuid

from assetc import basis, bounded, cell, compile_placement, distinct, envelope, require, safe, unwrap
from assetc import validate_geo1
from payloads import SRGB_FORMATS, validate_col1, validate_dds, validate_msh2
from toolchain import CompileError, Context

REPO = Path(__file__).resolve().parents[2]
SOURCE_SCHEMA = json.loads((REPO/"schemas/source.v2.schema.json").read_text(encoding="utf-8"))
REVISION_SCHEMA = json.loads((REPO/"schemas/revision.v3.schema.json").read_text(encoding="utf-8"))
FEATURE_LISTS = ("spawns", "water", "interiors", "doors", "vehicles", "roads")
OBJECT_LIMIT = 64 << 20          # maximum object (envelope payload) size, version 3
INDEX_LIMIT = 64 << 20           # maximum v3 revision index size
SOURCE_LIMIT = 64 << 20          # maximum v2 source manifest / v2 delta packet size
TOTAL_LIMIT = 8 << 30            # aggregate bytes verified per v3 revision (resource guard, not in the contract)
VEHICLE_DEFINITION_LIMIT = 64 << 10
MAX_TRANSACTION_OPERATIONS = 4096
TEXTURE_ROLES = {"base": SRGB_FORMATS, "normal": {83}, "orm": {98}, "splat": {98}}


# ---- JSON Schema subset ---------------------------------------------------------------------------------
TYPES = {"object": (dict,), "array": (list,), "string": (str,), "integer": (int,), "number": (int, float),
         "boolean": (bool,), "null": (type(None),)}


def check(value, schema, where="$"):
    """Validate the JSON Schema subset used by schemas/*.v2/v3: type (incl. lists), const, enum, properties,
    required, additionalProperties (false/true/schema), propertyNames, maxProperties, items, min/maxItems,
    minimum/maximum, exclusiveMinimum/Maximum, min/maxLength, pattern, format uuid."""
    def fail(message):
        raise ValueError(f"{where}: {message}")
    kinds = schema.get("type")
    if kinds is not None:
        kinds = [kinds] if isinstance(kinds, str) else kinds
        ok = any(type(value) in TYPES[k] and not (k in ("integer", "number") and type(value) is bool)
                 for k in kinds)
        if not ok:
            fail(f"expected {'/'.join(kinds)}")
        if value is None:
            return
    if "const" in schema and not (type(value) is type(schema["const"]) and value == schema["const"]):
        fail("constant mismatch")
    if "enum" in schema and value not in schema["enum"]:
        fail(f"must be one of {schema['enum']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if not math.isfinite(value):
            fail("nonfinite number")
        if value < schema.get("minimum", -math.inf) or value > schema.get("maximum", math.inf):
            fail("numeric range")
        if "exclusiveMinimum" in schema and not value > schema["exclusiveMinimum"]:
            fail("numeric range")
        if "exclusiveMaximum" in schema and not value < schema["exclusiveMaximum"]:
            fail("numeric range")
    if isinstance(value, str):
        if not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 1 << 20):
            fail("string length")
        if "pattern" in schema:
            if not re.fullmatch(schema["pattern"], value):
                fail("string pattern")
        if schema.get("format") == "uuid":
            canonical(value, where)
    if isinstance(value, dict):
        props = schema.get("properties", {})
        missing = set(schema.get("required", [])) - value.keys()
        if missing:
            fail(f"missing fields {sorted(missing)}")
        if len(value) > schema.get("maxProperties", 1 << 20):
            fail("too many properties")
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            if "propertyNames" in schema:
                check(key, schema["propertyNames"], f"{where}.{key}")
            if key in props:
                check(item, props[key], f"{where}.{key}")
            elif extra is False:
                fail(f"unexpected field {key!r}")
            elif isinstance(extra, dict):
                check(item, extra, f"{where}.{key}")
    if isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", 1 << 20):
            fail("array length")
        if "items" in schema:
            for i, item in enumerate(value):
                check(item, schema["items"], f"{where}[{i}]")


def canonical(value, where="$"):
    try:
        ok = isinstance(value, str) and str(uuid.UUID(value)) == value
    except ValueError:
        ok = False
    if not ok:
        raise ValueError(f"{where}: canonical UUID required")
    return value


def bounded_json(value, depth=0):
    """Free-form JSON (vehicle definitions, road extras): finite numbers, short strings, depth <= 16."""
    require(depth <= 16, "nested JSON too deep")
    if isinstance(value, dict):
        for k, v in value.items():
            require(isinstance(k, str) and len(k) <= 128, "JSON key")
            bounded_json(v, depth + 1)
    elif isinstance(value, list):
        require(len(value) <= 65536, "JSON array length")
        for v in value:
            bounded_json(v, depth + 1)
    elif isinstance(value, str):
        require(len(value) <= 4096, "JSON string length")
    elif isinstance(value, float):
        require(math.isfinite(value), "nonfinite JSON number")
    else:
        require(value is None or type(value) in (bool, int), "JSON value type")


def zero(x):
    return x + 0.0  # normalise -0.0


def runtime(point):
    return [zero(v) for v in basis(point)]


# ---- features -------------------------------------------------------------------------------------------
FEATURE_SOURCE = SOURCE_SCHEMA["properties"]["features"]["properties"]


def compile_feature(name, value, root):
    require(name in FEATURE_LISTS, f"unknown feature list {name!r}")
    check(value, FEATURE_SOURCE[name]["items"], f"features.{name}")
    if name == "spawns":
        return {"id": value["id"], "position_m": runtime(value["position_m"]), "yaw_deg": value["yaw_deg"]}
    if name == "water":
        out = {"id": value["id"], "polygon_m": [[zero(x), zero(-y)] for x, y in value["polygon_m"]],
               "surface_y_m": value["surface_z_m"], "bottom_y_m": value["bottom_z_m"]}
        if "exits" in value:
            out["exits_m"] = [runtime(p) for p in value["exits"]]
        return out
    if name in ("interiors", "doors"):
        return copy.deepcopy(value)  # already in the placement/shell-local runtime frame
    if name == "vehicles":
        data = bounded(safe(root, value["definition"]), VEHICLE_DEFINITION_LIMIT)
        try:
            definition = json.loads(data, object_pairs_hook=distinct)
        except (ValueError, UnicodeDecodeError) as error:
            raise ValueError(f"vehicle definition JSON: {error}") from error
        require(isinstance(definition, dict) and definition, "vehicle definition must be a non-empty JSON object")
        bounded_json(definition)
        return {"id": value["id"], "definition": definition, "position_m": runtime(value["position_m"]),
                "yaw_deg": value["yaw_deg"]}
    road = copy.deepcopy(value)
    bounded_json(road)
    road["points_m"] = [runtime(p) for p in value["points_m"]]
    return road


# ---- materials and assets -------------------------------------------------------------------------------
def store_payload(payloads, payload):
    require(len(payload) <= OBJECT_LIMIT, "compiled object exceeds 64 MiB")
    data = envelope(payload)
    key = hashlib.sha256(data).hexdigest()
    payloads[key] = data
    return key


def with_subject(kind, value, fn):
    """Run fn(); a failure names the asset/material it concerns (message prefix + exception.subject) so the
    publisher can point at the Blender object (V1.3 brief §14). Cancellation passes through unchanged."""
    from toolchain import Cancelled
    try:
        return fn()
    except Cancelled:
        raise
    except Exception as error:  # noqa: BLE001 - re-raised with context
        ident = value.get("id") if isinstance(value, dict) else None
        if getattr(error, "subject", None) is None:
            name = value.get("name") if isinstance(value, dict) and kind == "material" else None
            label = f"{kind} {ident}" + (f" ({name})" if name else "")
            error.args = (f"{label}: {error.args[0] if error.args else error}",) + tuple(error.args[1:])
            error.subject = {"kind": kind, "id": ident, "name": name}
        raise


def preflight_asset(root, value):
    from mesh2 import preflight
    check(value, SOURCE_SCHEMA["properties"]["assets"]["items"], f"asset {value.get('id')}")
    preflight(safe(root, value["glb"]), value)


def compile_material_record(ctx, root, value, payloads):
    return with_subject("material", value, lambda: _compile_material_record(ctx, root, value, payloads))


def _compile_material_record(ctx, root, value, payloads):
    from textures import compile_material
    check(value, SOURCE_SCHEMA["properties"]["materials"]["items"], f"material {value.get('id')}")
    record, textures = compile_material(ctx, root, value)
    record["textures"] = {role: store_payload(payloads, textures[role]) if role in textures else None
                          for role in ("base", "normal", "orm")}
    if "splat" in textures:  # V1.3 ADR-024: only terrain records carry it (older records unchanged)
        record["textures"]["splat"] = store_payload(payloads, textures["splat"])
    return record


def compile_asset_record(ctx, root, value, materials, payloads):
    return with_subject("asset", value, lambda: _compile_asset_record(ctx, root, value, materials, payloads))


def _compile_asset_record(ctx, root, value, materials, payloads):
    from mesh2 import compile_asset
    check(value, SOURCE_SCHEMA["properties"]["assets"]["items"], f"asset {value.get('id')}")
    for m in value["materials"]:
        require(m in materials, f"asset {value['id']} references unknown material {m}")
    surface = materials[value["materials"][0]]["surface"]
    msh2, col1, report = compile_asset(ctx, safe(root, value["glb"]), value, surface)
    info = validate_msh2(msh2)
    lo, hi = info["aabb"]
    record = {"mesh": store_payload(payloads, msh2),
              "collision": store_payload(payloads, col1) if col1 is not None else None,
              "materials": list(value["materials"]), "cast_shadow": value["cast_shadow"],
              "bounds": [*lo, *hi], "streaming": value.get("streaming", "cell")}
    if value.get("base_terrain", False):
        record["base_terrain"] = True
    if value.get("water_surface", False):
        record["water_surface"] = True
    if value.get("covers"):
        record["covers"] = value["covers"]
    ctx.emit("asset", id=value["id"], lods=len(info["lod_table"]), cache=report.get("cache"),
             stopped=report.get("stopped"))
    return record


def compile_source(ctx, path, document):
    """Compile a validated v2 manifest. Returns (parts, payloads{digest: envelope bytes})."""
    check(document, SOURCE_SCHEMA)
    root = path.parent
    payloads, materials, assets = {}, {}, {}
    for value in document["assets"]:  # V1.3: mesh problems first, before minutes of texture compression
        ctx.checkpoint(f"preflight {value['id']}")
        with_subject("asset", value, lambda value=value: preflight_asset(root, value))
    ctx.emit("stage", stage="preflight passed")
    for value in document["materials"]:
        ctx.checkpoint(f"material {value['id']}")
        require(value["id"] not in materials, "duplicate material id")
        materials[value["id"]] = compile_material_record(ctx, root, value, payloads)
    for value in document["assets"]:
        ctx.checkpoint(f"asset {value['id']}")
        require(value["id"] not in assets, "duplicate asset id")
        assets[value["id"]] = compile_asset_record(ctx, root, value, materials, payloads)
    ctx.checkpoint("placements")
    placements = [compile_placement(p, document["cell_m"]) for p in document["placements"]]
    features = {name: [compile_feature(name, v, root) for v in document.get("features", {}).get(name, [])]
                for name in FEATURE_LISTS}
    parts = {"assets": assets, "materials": materials, "placements": placements,
             "collections": copy.deepcopy(document.get("collections", {})), "features": features}
    return parts, payloads


# ---- index validation -----------------------------------------------------------------------------------
def validate_index(index):
    require(isinstance(index, dict) and index.get("version") == 3, "unsupported revision")
    check(index, REVISION_SCHEMA)
    ids = {index["world"]}

    def claim(key, what):
        require(key not in ids, f"duplicate {what} UUID {key}")
        ids.add(key)
    for key in index["materials"]:
        claim(key, "material")
    for key, asset in index["assets"].items():
        claim(key, "asset")
        for m in asset["materials"]:
            require(m in index["materials"], f"asset {key} references missing material {m}")
        b = asset["bounds"]
        require(all(b[i] <= b[i + 3] for i in range(3)), f"asset {key} bounds min greater than max")
    placements = set()
    for p in index["placements"]:
        claim(p["id"], "placement")
        placements.add(p["id"])
        require(p["asset"] in index["assets"], "duplicate placement or missing asset")
        require(abs(sum(x*x for x in p["rotation_xyzw"]) - 1) < 1e-5, "invalid rotation")
        require(p["owner_cell"] == cell(p["runtime_m"], index["cell_m"]), "incorrect owner cell")
    regions = {p["id"] for p in index["placements"] if index["assets"][p["asset"]].get("base_terrain")}
    for key, asset in index["assets"].items():
        require("covers" not in asset or asset["covers"] in regions, f"asset {key} covers a missing base-terrain region")
    owned = set()
    for key, members in index["collections"].items():
        claim(key, "collection")
        for member in members:
            require(member in placements and member not in owned, "unknown or multiply owned placement")
            owned.add(member)
    features = index["features"]
    doors = {d["id"] for d in features["doors"]}
    portals = set()
    for name in FEATURE_LISTS:
        for item in features[name]:
            claim(item["id"], f"feature ({name})")
    for interior in features["interiors"]:
        require(interior["shell"] in placements, f"interior {interior['id']} shell placement missing")
        rooms = set()
        for room in interior["rooms"]:
            claim(room["id"], "room")
            rooms.add(room["id"])
            lo, hi = room["bounds"]
            require(all(a < b for a, b in zip(lo, hi)), f"room {room['id']} bounds")
        for portal in interior["portals"]:
            claim(portal["id"], "portal")
            portals.add(portal["id"])
            ends = {portal["a"], portal["b"]}
            require(ends <= rooms | {"outside"} and portal["a"] != portal["b"], f"portal {portal['id']} rooms")
            require(portal["door"] is None or portal["door"] in doors, f"portal {portal['id']} door missing")
    for door in features["doors"]:
        require(door["placement"] in placements, f"door {door['id']} placement missing")
        require(door["portal"] is None or door["portal"] in portals, f"door {door['id']} portal missing")
    for water in features["water"]:
        require(water["bottom_y_m"] <= water["surface_y_m"], f"water {water['id']} bottom above surface")
    for vehicle in features["vehicles"]:
        bounded_json(vehicle["definition"])
        require(len(json.dumps(vehicle["definition"])) <= VEHICLE_DEFINITION_LIMIT, "vehicle definition size")
        visual = vehicle["definition"].get("visual") if isinstance(vehicle["definition"], dict) else None
        if visual is not None:  # V1.2 ADR-015: authored body/wheel meshes are assets of this revision
            require(isinstance(visual, dict), f"vehicle {vehicle['id']} visual must be an object")
            refs = ([visual["body"]] if "body" in visual else []) + list(visual.get("wheels", []))
            for ref in refs:
                require(isinstance(ref, str) and ref in index["assets"], f"vehicle {vehicle['id']} visual references missing asset {ref}")
            wheels = vehicle["definition"].get("wheels", [])
            require("wheels" not in visual or len(visual["wheels"]) == len(wheels),
                    f"vehicle {vehicle['id']} visual wheels must list one asset per wheel")
    for road in features["roads"]:
        bounded_json(road)
    return index


# ---- object verification --------------------------------------------------------------------------------
def verify_objects(root, index):
    from revision import digest, stored, token
    total = 0
    seen = {}

    def load(key, role):
        nonlocal total
        if key in seen:
            return seen[key]
        path = stored(root, "objects", token(key))
        total += path.stat().st_size
        require(total <= TOTAL_LIMIT, "aggregate revision payload limit")
        data = bounded(path, OBJECT_LIMIT + 64)
        require(digest(data) == key, "object digest mismatch")
        payload = unwrap(data, OBJECT_LIMIT)
        magic = bytes(payload[:4])
        if magic == b"MSH2":
            info = validate_msh2(payload)
        elif magic == b"GEO1":
            validate_geo1(payload)
            n = struct.unpack_from("<I", payload, 4)[0]
            pts = struct.unpack_from(f"<{3*n}f", payload, 12)
            info = {"aabb": [[min(pts[i::3]) for i in range(3)], [max(pts[i::3]) for i in range(3)]], "slots": [0]}
        elif magic == b"COL1":
            info = validate_col1(payload)
        elif magic == b"DDS ":
            info = validate_dds(payload)
        else:
            raise ValueError("unknown compiled payload type")
        seen[key] = (magic, info)
        return seen[key]

    for key, asset in index["assets"].items():
        magic, info = load(asset["mesh"], "mesh")
        require(magic in (b"MSH2", b"GEO1"), f"asset {key} mesh is not MSH2/GEO1")
        lo, hi = info["aabb"]
        require([float(v) for v in (*lo, *hi)] == [float(v) for v in asset["bounds"]],
                f"asset {key} bounds differ from its mesh")
        require(max(info["slots"]) < len(asset["materials"]), f"asset {key} submesh material slot has no material")
        if asset["collision"] is not None:
            require(load(asset["collision"], "collision")[0] == b"COL1", f"asset {key} collision is not COL1")
    for key, material in index["materials"].items():
        terrain = material.get("terrain")
        if terrain:
            require(len(terrain["layers"]) == len(terrain["tile_m"]), f"material {key} terrain: one tile size per layer")
            for layer in terrain["layers"]:
                require(layer in index["materials"] and layer != key and not index["materials"][layer].get("terrain"),
                        f"material {key} terrain layer {layer} is missing or itself a terrain material")
            require(len(terrain["layers"]) == 1 or material["textures"].get("splat"),
                    f"material {key} terrain needs a splat texture for several layers")
        for role, allowed in TEXTURE_ROLES.items():
            ref = material["textures"].get(role)
            if ref is not None:
                magic, info = load(ref, role)
                require(magic == b"DDS ", f"material {key} {role} texture is not DDS")
                require(info["format"] in allowed, f"material {key} {role} texture has the wrong DXGI format")
    return index


# ---- publishing -----------------------------------------------------------------------------------------
def snapshot_index(parts, document, prior, expected):
    if prior is not None:
        require(set(prior["assets"]) <= parts["assets"].keys() and
                {p["id"] for p in prior["placements"]} <= {p["id"] for p in parts["placements"]},
                "full source omits existing IDs; use explicit deletion")
        if prior["version"] >= 2:
            require(prior["world"] == document["id"] and prior["cell_m"] == document["cell_m"],
                    "world identity or grid changed")
            require(set(prior["collections"]) <= parts["collections"].keys(),
                    "full source omits existing IDs; use explicit deletion")
        if prior["version"] == 3:
            require(set(prior["materials"]) <= parts["materials"].keys(),
                    "full source omits existing IDs; use explicit deletion")
            for name in FEATURE_LISTS:
                require({f["id"] for f in prior["features"][name]} <= {f["id"] for f in parts["features"][name]},
                        "full source omits existing IDs; use explicit deletion")
    index = {"version": 3, "parent": expected, "world": document["id"], "cell_m": document["cell_m"], **parts}
    return validate_index(index)


DELTA_FIELDS = {"asset": {"value"}, "material": {"value"}, "placement": {"value"},
                "collection": {"id", "attach", "detach"}, "feature": {"list", "value"}, "delete": {"type", "id"}}


def apply_operation(ctx, index, op, root, payloads):
    require(isinstance(op, dict), "delta operation must be an object")
    kind = op.get("kind")
    require(kind in DELTA_FIELDS and set(op) == {"kind"} | DELTA_FIELDS[kind], "unsupported delta operation or fields")
    ctx.checkpoint(f"{kind} operation")
    if kind == "asset":
        value = op["value"]
        require(isinstance(value, dict), "asset value")
        index["assets"][canonical(value.get("id"))] = compile_asset_record(ctx, root, value, index["materials"], payloads)
    elif kind == "material":
        value = op["value"]
        require(isinstance(value, dict), "material value")
        index["materials"][canonical(value.get("id"))] = compile_material_record(ctx, root, value, payloads)
    elif kind == "placement":
        value = op["value"]
        check(value, SOURCE_SCHEMA["properties"]["placements"]["items"], "placement")
        record = compile_placement(value, index["cell_m"])
        items = index["placements"]
        position = next((i for i, p in enumerate(items) if p["id"] == record["id"]), None)
        if position is None:
            items.append(record)
        else:
            items[position] = record
    elif kind == "collection":
        key = canonical(op["id"])
        attach, detach = op["attach"], op["detach"]
        for members in (attach, detach):
            require(type(members) is list and len(members) <= 262144 and
                    len({canonical(i) for i in members}) == len(members), "invalid member list")
        members = set(index["collections"].get(key, []))
        require(set(detach) <= members and not (set(detach) & set(attach)), "invalid detach")
        index["collections"][key] = sorted((members - set(detach)) | set(attach))
    elif kind == "feature":
        name = op["list"]
        require(name in FEATURE_LISTS, f"unknown feature list {name!r}")
        record = compile_feature(name, op["value"], root)
        items = index["features"][name]
        position = next((i for i, f in enumerate(items) if f["id"] == record["id"]), None)
        if position is None:
            items.append(record)
        else:
            items[position] = record
    else:
        target, key = op["type"], canonical(op["id"])
        if target == "asset":
            require(key in index["assets"], "delete: unknown asset")
            del index["assets"][key]
        elif target == "material":
            require(key in index["materials"], "delete: unknown material")
            del index["materials"][key]
        elif target == "placement":
            require(any(p["id"] == key for p in index["placements"]), "delete: unknown placement")
            index["placements"] = [p for p in index["placements"] if p["id"] != key]
            for members in index["collections"].values():
                if key in members:
                    members.remove(key)
        elif target == "collection":
            require(key in index["collections"], "delete: unknown collection")
            require(not index["collections"][key], "detach placements before deleting a collection")
            del index["collections"][key]
        elif isinstance(target, str) and target.startswith("feature:") and target[8:] in FEATURE_LISTS:
            items = index["features"][target[8:]]
            require(any(f["id"] == key for f in items), "delete: unknown feature")
            index["features"][target[8:]] = [f for f in items if f["id"] != key]
        else:
            raise ValueError("unsupported deletion type")


def apply_packet(ctx, prior, expected, packet, root):
    """Apply a version-2 delta packet (single operation or transaction) to a copy of the prior v3 index."""
    require(prior is not None and prior["version"] == 3,
            "version-2 delta packets need an active version-3 revision; publish a version-2 source first")
    require(isinstance(packet, dict) and packet.get("version") == 2 and packet.get("world") == prior["world"],
            "delta version/world mismatch")
    index = copy.deepcopy(prior)
    index["parent"] = expected
    payloads = {}
    common = {"version", "world"}
    if packet.get("kind") == "transaction":
        require(set(packet) == common | {"kind", "operations"}, "unsupported delta operation or fields")
        operations = packet["operations"]
        require(isinstance(operations, list) and 1 <= len(operations) <= MAX_TRANSACTION_OPERATIONS,
                "transaction operation count")
        for op in operations:
            require(isinstance(op, dict) and op.get("kind") != "transaction", "nested transactions are unsupported")
        for op in operations:  # V1.3: mesh preflight before any texture compile
            if op.get("kind") == "asset" and isinstance(op.get("value"), dict):
                ctx.checkpoint("preflight")
                with_subject("asset", op["value"], lambda v=op["value"]: preflight_asset(root, v))
        for op in operations:
            apply_operation(ctx, index, op, root, payloads)
    else:
        apply_operation(ctx, index, {k: v for k, v in packet.items() if k not in common}, root, payloads)
    # Validated once, as a whole; revision.py selects it atomically or not at all.
    return validate_index(index), payloads


def read_document(path):
    data = bounded(path, SOURCE_LIMIT)
    try:
        return json.loads(data, object_pairs_hook=distinct), len(data)
    except (ValueError, UnicodeDecodeError) as error:
        raise ValueError(f"{path.name}: invalid JSON: {error}") from error


# ---- assetc compile-v2 / inspect-v2 ---------------------------------------------------------------------
def cli_compile(args):
    from toolchain import Cancelled
    try:
        ctx = Context(tools=args.tools_dir, cache=args.cache_dir)
        if args.action == "compile-v2":
            require(not args.output.exists(), "staging directory already exists; it is never reused")
        document, _ = read_document(args.source)
        require(isinstance(document, dict) and document.get("version") == 2, "expected a version-2 source manifest")
        parts, payloads = compile_source(ctx, args.source, document)
        index = snapshot_index(parts, document, None, "none")
        raw = json.dumps(index, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        require(len(raw) <= INDEX_LIMIT, "revision index limit")
        if args.action == "compile-v2":
            args.output.mkdir(exist_ok=False)  # private staging; existing directories are never reused
            (args.output/"objects").mkdir()
            for key, data in payloads.items():
                (args.output/"objects"/key).write_bytes(data)
            (args.output/"index.json").write_bytes(raw)
        print(json.dumps({"version": 3, "objects": len(payloads), "assets": len(index["assets"]),
                          "materials": len(index["materials"]), "placements": len(index["placements"]),
                          "stats": ctx.stats}))
        return 0
    except CompileError as error:
        print(json.dumps({"error": "compile_failure", "detail": str(error)}))
        return 6
    except Cancelled as error:
        print(json.dumps({"error": "cancelled", "detail": str(error)}))
        return 5
    except OSError as error:
        print(json.dumps({"error": "io_failure", "detail": str(error)}))
        return 6
    except (ValueError, KeyError, TypeError, IndexError, OverflowError, RecursionError) as error:
        print(json.dumps({"error": "invalid_input_or_staging", "detail": str(error)}))
        return 1
