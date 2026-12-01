"""Bounded fixture compiler. Mesh-only subset of GLB 2, output OWPK/GEO1."""
import argparse
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath
import re
import struct
import sys
import uuid

HEADER = struct.Struct("<4sHHIIQQ32s")
MAX_BYTES = 8 << 20

def require(test, message):
    if not test:
        raise ValueError(message)

def bounded(path, limit=MAX_BYTES):
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, "fixture file limit")
    return data

def distinct(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON key")
    return result

def safe(root, name):
    require(isinstance(name, str) and len(name) <= 240, "path length")
    parts = name.split("/")
    for part in parts:
        require(re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", part)
                and not part.endswith(".") and not PureWindowsPath(part).is_reserved(),
                "unsafe relative path")
    cursor = root.resolve(strict=True)
    for part in parts:
        cursor /= part
        require(not cursor.is_symlink() and not getattr(cursor, "is_junction", lambda: False)(),
                "link in input path")
    require(cursor.resolve(strict=True).is_relative_to(root.resolve()), "path escapes root")
    return cursor

def vec(value, length):
    require(isinstance(value, list) and len(value) == length and
            all(type(v) in (float, int) and math.isfinite(v) for v in value), "invalid vector")
    return value

def basis(v):
    return [v[0], v[2], -v[1]]

def cell(pos, size):
    require(len(pos) == 3 and all(type(x) in (int,float) and -2_000_000_000 <= x <= 2_000_000_000
                                  for x in pos), "position outside supported world")
    require(type(size) in (int,float) and 1 <= size <= 10000, "invalid cell dimension")
    return [math.floor(pos[0]/size), math.floor(-pos[2]/size)]

def envelope(payload):
    return HEADER.pack(b"OWPK", 1, 0, 64, 0, 64, len(payload),
                       hashlib.sha256(payload).digest()) + payload

def unwrap(data, limit=MAX_BYTES):
    require(len(data) >= 64, "short envelope")
    magic, major, minor, size, flags, offset, length, digest = HEADER.unpack_from(data)
    require((magic, major, minor, size, flags, offset) == (b"OWPK", 1, 0, 64, 0, 64),
            "unsupported envelope")
    require(length == len(data)-offset and length <= limit, "payload range")
    payload = data[offset:]
    require(hashlib.sha256(payload).digest() == digest, "payload digest")
    return payload

GEO1_MAX_VERTICES = 65536
GEO1_MAX_INDICES = 65536

def validate_geo1(payload):
    """Semantic GEO1 check matching engine/main.cpp. A matching digest is not proof of a valid mesh."""
    payload = bytes(payload)
    require(len(payload) >= 12 and payload[:4] == b"GEO1", "GEO1 magic")
    points, count = struct.unpack_from("<II", payload, 4)
    require(0 < points <= GEO1_MAX_VERTICES and 0 < count <= GEO1_MAX_INDICES, "GEO1 count limit")
    require(count % 3 == 0, "GEO1 triangle-list topology")
    # Counts are bounded above, so these products cannot overflow; compare exact lengths.
    require(len(payload) == 12 + 12*points + 4*count, "GEO1 payload length")
    require(all(math.isfinite(x) for x in struct.unpack_from(f"<{3*points}f", payload, 12)),
            "GEO1 nonfinite vertex")
    indices = struct.unpack_from(f"<{count}I", payload, 12 + 12*points)
    require(max(indices) < points, "GEO1 index range")
    return points, count

# Validators for each compiled payload type, keyed by its four-byte magic.
# Extend this table when a new production asset type is introduced.
PAYLOAD_VALIDATORS = {b"GEO1": validate_geo1}

# V1 production payloads (docs/ASSET_CONTRACT_V1.md section 1) live in payloads.py.
try:
    from . import payloads as _payloads
except ImportError:  # loaded as a top-level module with tools/assetc on sys.path
    import payloads as _payloads
PAYLOAD_VALIDATORS.update({b"MSH2": _payloads.validate_msh2, b"COL1": _payloads.validate_col1,
                           b"DDS ": _payloads.validate_dds})

def validate_payload(payload):
    validator = PAYLOAD_VALIDATORS.get(bytes(payload[:4]))
    require(validator is not None, "unknown compiled payload type")
    return validator(payload)

def read_mesh(path):
    data = bounded(path)
    require(len(data) >= 28 and struct.unpack_from("<4sII", data) ==
            (b"glTF", 2, len(data)), "GLB header")
    offset = 12
    chunks = []
    while offset < len(data):
        n, tag = struct.unpack_from("<I4s", data, offset)
        offset += 8
        require(n % 4 == 0 and n <= len(data)-offset and len(chunks)<2, "GLB range")
        chunks.append((tag, data[offset:offset+n]))
        offset += n
    require([tag for tag, _ in chunks] == [b"JSON", b"BIN\0"], "GLB chunks")
    meta = json.loads(chunks[0][1], object_pairs_hook=distinct)
    scene_index = meta.get("scene",0)
    require(type(scene_index) is int and scene_index == 0 and len(meta.get("scenes",[])) == 1 and
            meta["scenes"][0].get("nodes") == [0] and type(meta["scenes"][0]["nodes"][0]) is int,
            "expected a single scene containing node zero")
    require(not any(meta.get(k) for k in ("extensionsUsed","extensionsRequired","skins","animations")),
            "extensions, skins and animations are unsupported")
    def check_extensions(value):
        if isinstance(value,dict):
            require(not value.get("extensions"), "extension semantics unsupported")
            for k,v in value.items():
                if k != "extras":
                    check_extensions(v)
        elif isinstance(value,list):
            for item in value:
                check_extensions(item)
    check_extensions(meta)
    require(all("uri" not in image for image in meta.get("images",[])), "external image unsupported")
    blob = chunks[1][1]
    require(meta["asset"]["version"] == "2.0" and len(meta["buffers"]) == 1 and
            "uri" not in meta["buffers"][0] and not meta.get("extensionsRequired"), "GLB profile")
    declared = meta["buffers"][0]["byteLength"]
    require(type(declared) is int and declared > 0 and 0 <= len(blob)-declared <= 3, "GLB buffer length")
    nodes = meta.get("nodes", [])
    require(len(nodes) == 1 and type(nodes[0].get("mesh")) is int and nodes[0]["mesh"] == 0 and
            not ({"matrix","translation","rotation","scale","skin","children","weights","camera"} & nodes[0].keys()),
            "fixture expects one identity mesh node")
    require(len(meta["meshes"]) == 1 and len(meta["meshes"][0]["primitives"]) == 1, "one primitive required")
    prim = meta["meshes"][0]["primitives"][0]
    require("weights" not in meta["meshes"][0] and "targets" not in prim, "morph targets unsupported")
    require("POSITION" in prim["attributes"] and set(prim["attributes"]) <=
            {"POSITION","NORMAL","TANGENT","TEXCOORD_0","TEXCOORD_1","COLOR_0"},
            "unsupported vertex attributes or missing POSITION")
    if "material" in prim:
        require(type(prim["material"]) is int and 0 <= prim["material"] < len(meta.get("materials",[])),
                "invalid material reference")
    require(prim.get("mode",4) == 4, "triangles required")
    def accessor(index, shape, types):
        require(type(index) is int and 0 <= index < len(meta["accessors"]), "accessor index")
        a = meta["accessors"][index]
        vi = a["bufferView"]
        require(type(vi) is int and 0 <= vi < len(meta["bufferViews"]), "view index")
        v = meta["bufferViews"][vi]
        require(a["type"] == shape and a["componentType"] in types and
                "sparse" not in a and not a.get("normalized") and v["buffer"] == 0, "accessor profile")
        fmt = struct.Struct(types[a["componentType"]])
        count, start, size = a["count"], v.get("byteOffset",0), v["byteLength"]
        local, stride = a.get("byteOffset",0), v.get("byteStride",fmt.size)
        component = {5121:1,5123:2,5125:4,5126:4}[a["componentType"]]
        require(all(type(n) is int for n in (local,stride,count,start,size)) and
                local % component == 0 and (start+local) % component == 0 and
                ("byteStride" not in v or (shape != "SCALAR" and stride % 4 == 0 and 4 <= stride <= 252)),
                "accessor alignment or stride")
        require(0 < count <= 65536 and 0 <= start <= declared and 0 <= size <= declared-start
                and 0 <= local and stride >= fmt.size and
                local+(count-1)*stride+fmt.size <= size, "accessor range")
        return [fmt.unpack_from(blob,start+local+i*stride) for i in range(count)]
    points = accessor(prim["attributes"]["POSITION"], "VEC3", {5126:"<3f"})
    indices = [i for i, in accessor(prim["indices"], "SCALAR", {5123:"<H",5125:"<I",5121:"<B"})]
    require(len(indices)%3 == 0 and max(indices)<len(points), "triangle indices")
    require(all(math.isfinite(x) for p in points for x in p), "nonfinite GLB")
    return points, indices

def shape(value, schema):
    """Exact subset used by source.schema.json. Reject fields outside the contract."""
    if "const" in schema:
        require(type(value) is type(schema["const"]) and value == schema["const"], "constant")
    kind = schema.get("type")
    types = {"object":(dict,), "array":(list,), "string":(str,), "integer":(int,),
             "number":(int,float), "boolean":(bool,)}
    if kind:
        require(type(value) in types[kind], f"expected {kind}")
    if kind == "object":
        props = schema["properties"]
        require(set(schema["required"]) <= value.keys() and value.keys() <= props.keys(),"object fields")
        for k,v in value.items():
            shape(v,props[k])
    if kind == "array":
        require(schema.get("minItems",0)<=len(value)<=schema.get("maxItems",65536),"array length")
        for item in value:
            shape(item,schema["items"])
    if kind in ("integer","number"):
        require(math.isfinite(value) and schema.get("minimum",-math.inf)<=value<=schema.get("maximum",math.inf),"numeric range")
    if schema.get("format") == "uuid":
        require(str(uuid.UUID(value)) == value,"canonical UUID")

def compile_mesh(path):
    points, indices = read_mesh(path)
    mesh = struct.pack("<4sII",b"GEO1",len(points),len(indices))
    mesh += b"".join(struct.pack("<3f",*p) for p in points)
    mesh += b"".join(struct.pack("<I",i) for i in indices)
    validate_geo1(mesh)
    return mesh

def compile_placement(p, cell_m):
    q = p["rotation_xyzw"]
    require(abs(sum(x*x for x in q)-1)<1e-5,"unit quaternion")
    pos = basis(p["position_m"])
    return dict(id=p["id"],asset=p["asset"],runtime_m=pos,
                rotation_xyzw=basis(q)+[q[3]],scale=p["scale"],owner_cell=cell(pos,cell_m))

def compile_fixture(path, *, src=None):
    if src is None:
        src = json.loads(bounded(path), object_pairs_hook=distinct)
    schema = Path(__file__).resolve().parents[2]/"schemas/source.schema.json"
    shape(src,json.loads(schema.read_text(encoding="utf-8")))
    ids = set()
    for entry in [src,*src["assets"],*src["placements"]]:
        require(entry["id"] not in ids,"duplicate id")
        ids.add(entry["id"])
    assets = {}
    total_bytes = 0
    for asset in src["assets"]:
        source = safe(path.parent,asset["glb"])
        total_bytes += source.stat().st_size
        require(total_bytes <= MAX_BYTES, "aggregate fixture budget")
        assets[asset["id"]] = compile_mesh(source)
    records = []
    for p in src["placements"]:
        require(p["asset"] in assets,"missing asset")
        records.append(compile_placement(p,src["cell_m"]))
    return assets, records

def main():
    ap = argparse.ArgumentParser()
    cmd = ap.add_subparsers(dest="action",required=True)
    for action in ("inspect","compile"):
        op = cmd.add_parser(action)
        op.add_argument("source",type=Path)
        if action == "compile":
            op.add_argument("output",type=Path)
    for action in ("inspect-v2","compile-v2"):
        op = cmd.add_parser(action, help="version-2 source manifest -> MSH2/COL1/DDS objects + v3 index")
        op.add_argument("source",type=Path)
        if action == "compile-v2":
            op.add_argument("output",type=Path)
        op.add_argument("--tools-dir",type=Path,help="directory holding bobbin_meshtool/bobbin_texc")
        op.add_argument("--cache-dir",type=Path,help="texture cache directory")
    args = ap.parse_args()
    if args.action.endswith("-v2"):
        try:
            from . import v3 as _v3
        except ImportError:
            import v3 as _v3
        return _v3.cli_compile(args)
    try:
        assets, placements = compile_fixture(args.source)
        blobs = {key:envelope(value) for key,value in assets.items()}
        index = {key:hashlib.sha256(value).hexdigest()+".mesh" for key,value in blobs.items()}
        result = dict(version=1,assets=index,placements=placements,
                      profile="geometry only: positions and triangle indices; shading data excluded")
        if args.action == "compile":
            # Output is private scratch staging. Existing directories are never reused.
            args.output.mkdir(exist_ok=False)
            for key, value in blobs.items():
                (args.output/index[key]).write_bytes(value)
            (args.output/"index.json").write_text(json.dumps(result,indent=2),encoding="utf8")
        print(json.dumps(result))
        return 0
    except (OSError, ValueError, KeyError, TypeError, IndexError, OverflowError,
            RecursionError, struct.error) as error:
        print(json.dumps({"error":"invalid_input_or_staging","detail":str(error)}))
        return 1

if __name__ == "__main__":
    sys.exit(main())
