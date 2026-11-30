"""Shaded GLB profile -> MSH2 (with LODs via bobbin_meshtool) and COL1 collision.

GLB profile (V1 shaded): the GEO1 scene rules (one scene, one identity mesh node, one mesh, no skins, morphs,
animation, cameras, sparse or compressed data, embedded buffer and images only), extended to several
triangle-list primitives with NORMAL/TANGENT/TEXCOORD_0. KHR_materials_* and KHR_texture_transform may appear in
extensionsUsed and inside materials; they are ignored. No extension may be required.
"""
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import tempfile

import numpy as np

from assetc import bounded, distinct, require
from payloads import (COL1_CONVEX_POINTS, COL1_MAX_MESH_INDICES, COL1_MAX_MESH_VERTICES, DEGENERATE_TWICE_AREA_M2,
                      MSH2_MAX_INDICES, MSH2_MAX_SUBMESHES, MSH2_MAX_VERTICES, SURFACES, msh2_length,
                      triangle_twice_areas, validate_col1, validate_msh2)
from toolchain import COMPILER_VERSION, CompileError, cache_key, run_tool, tool_identity

GLB_LIMIT = 256 << 20
MAX_PRIMITIVES = 256
IGNORABLE_EXTENSION = re.compile(r"KHR_materials_[a-z_]+|KHR_texture_transform")
COMPONENT = {5120: ("i1", 1), 5121: ("u1", 1), 5122: ("i2", 2), 5123: ("u2", 2), 5125: ("u4", 4), 5126: ("f4", 4)}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


# ---- GLB reader --------------------------------------------------------------------------------------
def _check_extensions(meta):
    require(not meta.get("extensionsRequired"), "required glTF extensions are unsupported")
    used = meta.get("extensionsUsed", [])
    require(isinstance(used, list) and all(isinstance(e, str) and IGNORABLE_EXTENSION.fullmatch(e) for e in used),
            "unsupported glTF extension in extensionsUsed")

    def walk(value, in_material):
        if isinstance(value, dict):
            ext = value.get("extensions")
            if ext:
                require(in_material and isinstance(ext, dict) and all(IGNORABLE_EXTENSION.fullmatch(k) for k in ext),
                        "extension semantics unsupported outside materials")
            for key, item in value.items():
                if key not in ("extras", "extensions"):
                    walk(item, in_material)
        elif isinstance(value, list):
            for item in value:
                walk(item, in_material)

    for key, value in meta.items():
        if key not in ("extensionsUsed", "extensionsRequired", "extras"):
            walk(value, key == "materials")


def read_glb2(path):
    """Return a list of primitives: dict(material, positions, normals, tangents, uv, indices) as numpy arrays."""
    data = bounded(path, GLB_LIMIT)
    require(len(data) >= 28 and struct.unpack_from("<4sII", data) == (b"glTF", 2, len(data)), "GLB header")
    offset, chunks = 12, []
    while offset < len(data):
        require(len(data) - offset >= 8, "GLB range")
        n, tag = struct.unpack_from("<I4s", data, offset)
        offset += 8
        require(n % 4 == 0 and n <= len(data) - offset and len(chunks) < 2, "GLB range")
        chunks.append((tag, data[offset:offset + n]))
        offset += n
    require([tag for tag, _ in chunks] == [b"JSON", b"BIN\0"], "GLB chunks")
    try:
        meta = json.loads(chunks[0][1], object_pairs_hook=distinct)
    except (ValueError, UnicodeDecodeError) as error:
        raise ValueError(f"GLB JSON: {error}") from error
    require(isinstance(meta, dict), "GLB JSON root")
    blob = chunks[1][1]
    require(isinstance(meta.get("asset"), dict) and meta["asset"].get("version") == "2.0", "GLB profile")
    require(meta.get("scene", 0) == 0 and type(meta.get("scene", 0)) is int and len(meta.get("scenes", [])) == 1
            and meta["scenes"][0].get("nodes") == [0], "expected a single scene containing node zero")
    require(not any(meta.get(k) for k in ("skins", "animations")), "skins and animations are unsupported")
    _check_extensions(meta)
    require(all("uri" not in image for image in meta.get("images", [])), "external image unsupported")
    buffers = meta.get("buffers")
    require(isinstance(buffers, list) and len(buffers) == 1 and isinstance(buffers[0], dict)
            and "uri" not in buffers[0], "GLB profile: one embedded buffer")
    declared = buffers[0].get("byteLength")
    require(type(declared) is int and declared > 0 and 0 <= len(blob) - declared <= 3, "GLB buffer length")
    nodes = meta.get("nodes", [])
    require(len(nodes) == 1 and isinstance(nodes[0], dict) and type(nodes[0].get("mesh")) is int
            and nodes[0]["mesh"] == 0 and not ({"matrix", "translation", "rotation", "scale", "skin", "children",
                                                 "weights", "camera"} & nodes[0].keys()),
            "expected one identity mesh node")
    meshes = meta.get("meshes")
    require(isinstance(meshes, list) and len(meshes) == 1 and "weights" not in meshes[0], "one mesh, no morph weights")
    prims = meshes[0].get("primitives")
    require(isinstance(prims, list) and 1 <= len(prims) <= MAX_PRIMITIVES, "primitive count")
    materials = meta.get("materials", [])
    accessors, views = meta.get("accessors", []), meta.get("bufferViews", [])

    def accessor(index, shapes, types, *, normalized=False, indices=False):
        require(type(index) is int and 0 <= index < len(accessors), "accessor index")
        a = accessors[index]
        vi = a.get("bufferView")
        require(type(vi) is int and 0 <= vi < len(views), "view index")
        v = views[vi]
        require(a.get("type") in shapes and a.get("componentType") in types and "sparse" not in a
                and bool(a.get("normalized", False)) == normalized and v.get("buffer") == 0, "accessor profile")
        dtype, size = COMPONENT[a["componentType"]]
        width = WIDTH[a["type"]]
        count, start, length = a.get("count"), v.get("byteOffset", 0), v.get("byteLength")
        local = a.get("byteOffset", 0)
        element = size*width
        stride = v.get("byteStride", element)
        require(all(type(x) is int for x in (local, stride, count, start, length)), "accessor fields")
        require(local % size == 0 and (start + local) % size == 0 and
                ("byteStride" not in v or (not indices and stride % 4 == 0 and 4 <= stride <= 252)),
                "accessor alignment or stride")
        limit = MSH2_MAX_INDICES if indices else MSH2_MAX_VERTICES
        require(0 < count <= limit and 0 <= start <= declared and 0 <= length <= declared - start and local >= 0
                and stride >= element and local + (count - 1)*stride + element <= length, "accessor range")
        raw = np.ndarray((count, width), dtype=np.dtype(dtype).newbyteorder("<"), buffer=blob,
                         offset=start + local, strides=(stride, size))
        return np.array(raw)  # copy out of the GLB buffer

    out = []
    for prim in prims:
        require(isinstance(prim, dict) and "targets" not in prim, "morph targets unsupported")
        require(prim.get("mode", 4) == 4, "triangles required")
        attributes = prim.get("attributes")
        require(isinstance(attributes, dict) and "POSITION" in attributes, "missing POSITION")
        extra = sorted(set(attributes) - {"POSITION", "NORMAL", "TANGENT", "TEXCOORD_0", "TEXCOORD_1", "COLOR_0"})
        # Name the attributes (V1.2 said only "unsupported vertex attributes"). Extra UV sets are not dropped
        # here: which one a material samples is decided in WorldBuilder, which bakes it into TEXCOORD_0 (V1.3).
        require(not extra, f"unsupported vertex attributes {', '.join(extra)} (the runtime mesh has one UV set; "
                "re-publish with WorldBuilder V1.3, which exports only the UV map each material uses)")
        material = prim.get("material")
        if material is not None:
            require(type(material) is int and 0 <= material < len(materials), "invalid material reference")
        positions = accessor(attributes["POSITION"], {"VEC3"}, {5126}).astype(np.float32)
        n = len(positions)
        normals = tangents = uv = None
        if "NORMAL" in attributes:
            normals = accessor(attributes["NORMAL"], {"VEC3"}, {5126})
        if "TANGENT" in attributes:
            tangents = accessor(attributes["TANGENT"], {"VEC4"}, {5126})
        if "TEXCOORD_0" in attributes:
            index = attributes["TEXCOORD_0"]
            require(type(index) is int and 0 <= index < len(accessors), "accessor index")
            ctype = accessors[index].get("componentType")
            if ctype == 5126:
                uv = accessor(index, {"VEC2"}, {5126})
            else:
                uv = accessor(index, {"VEC2"}, {5121, 5123}, normalized=True)
                uv = uv.astype(np.float64)/(255.0 if ctype == 5121 else 65535.0)
        for name, arr in (("NORMAL", normals), ("TANGENT", tangents), ("TEXCOORD_0", uv)):
            require(arr is None or len(arr) == n, f"{name} count differs from POSITION")
        if "indices" in prim:
            idx = accessor(prim["indices"], {"SCALAR"}, {5121, 5123, 5125}, indices=True).reshape(-1)
            idx = idx.astype(np.int64)
        else:
            idx = np.arange(n, dtype=np.int64)
        require(len(idx) % 3 == 0 and len(idx) > 0 and int(idx.max()) < n, "triangle indices")
        for name, arr in (("POSITION", positions), ("NORMAL", normals), ("TANGENT", tangents), ("TEXCOORD_0", uv)):
            require(arr is None or bool(np.isfinite(arr).all()), f"nonfinite GLB {name}")
        out.append(dict(material=material if material is not None else 0, positions=positions, normals=normals,
                        tangents=tangents, uv=uv, indices=idx))
    return out, len(materials)


# ---- vertex attribute generation ---------------------------------------------------------------------
def _orthogonal(n):
    """Any unit vector orthogonal to each row of n."""
    axis = np.where(np.abs(n[:, 0:1]) < 0.9, np.array([[1.0, 0, 0]]), np.array([[0, 1.0, 0]]))
    t = np.cross(n, axis)
    return t/np.linalg.norm(t, axis=1, keepdims=True)


def smooth_normals(positions, triangles):
    """Area-weighted normals accumulated over vertices that share a position (smooth across UV seams)."""
    p = positions.astype(np.float64)
    _, weld = np.unique(p, axis=0, return_inverse=True)
    weld = weld.reshape(-1)
    face = np.cross(p[triangles[:, 1]] - p[triangles[:, 0]], p[triangles[:, 2]] - p[triangles[:, 0]])
    acc = np.zeros((weld.max() + 1, 3))
    for k in range(3):
        np.add.at(acc, weld[triangles[:, k]], face)
    n = acc[weld]
    length = np.linalg.norm(n, axis=1, keepdims=True)
    up = np.tile([0.0, 1.0, 0.0], (len(n), 1))
    return np.where(length > 1e-20, n/np.maximum(length, 1e-300), up)


def generate_tangents(positions, normals, uv, triangles):
    """Per-triangle accumulation + Gram-Schmidt. Convention (lead, MSH2): T = direction of increasing u;
    w chosen so that B = w * cross(N, T) points towards decreasing v (image up for glTF UVs)."""
    p = positions.astype(np.float64)
    t = uv.astype(np.float64)
    i0, i1, i2 = triangles[:, 0], triangles[:, 1], triangles[:, 2]
    e1, e2 = p[i1] - p[i0], p[i2] - p[i0]
    du1, dv1 = (t[i1] - t[i0]).T
    du2, dv2 = (t[i2] - t[i0]).T
    det = du1*dv2 - du2*dv1
    ok = np.abs(det) > 1e-20
    r = np.where(ok, 1.0/np.where(ok, det, 1.0), 0.0)[:, None]
    sdir = (e1*dv2[:, None] - e2*dv1[:, None])*r      # dP/du
    tdir = (e2*du1[:, None] - e1*du2[:, None])*r      # dP/dv (v increases down the image)
    tan = np.zeros_like(p)
    bit = np.zeros_like(p)
    for k in (i0, i1, i2):
        np.add.at(tan, k, sdir)
        np.add.at(bit, k, tdir)
    n = normals
    tan = tan - n*np.sum(n*tan, axis=1, keepdims=True)
    length = np.linalg.norm(tan, axis=1, keepdims=True)
    fallback = _orthogonal(n)
    tan = np.where(length > 1e-12, tan/np.maximum(length, 1e-300), fallback)
    w = np.where(np.sum(np.cross(n, tan)*(-bit), axis=1) >= 0, 1.0, -1.0)
    return np.concatenate([tan, w[:, None]], axis=1)


def prepare_primitive(prim, notes=None):
    """Return (vertices (n,12) float32, triangles (m,3) int64) with valid unit normals and tangents.

    V1.3 (defect A04): zero-length TANGENT vectors - written by exporters for vertices whose UV triangles are
    degenerate - are regenerated with generate_tangents (same convention) for those vertices only; valid
    authored tangents are kept bit for bit. The count is appended to `notes`. A |w| != 1 is still rejected
    (no exporter writes that: it means corrupt data)."""
    pos = prim["positions"].astype(np.float64)
    tri = prim["indices"].reshape(-1, 3)
    if prim["normals"] is None:
        normals = smooth_normals(pos, tri)
    else:
        normals = prim["normals"].astype(np.float64)
        length = np.linalg.norm(normals, axis=1, keepdims=True)
        require(bool((length > 1e-6).all()), "zero-length NORMAL")
        normals = normals/length
    uv = prim["uv"].astype(np.float64) if prim["uv"] is not None else np.zeros((len(pos), 2))
    if prim["tangents"] is None:
        tangents = generate_tangents(pos, normals, uv, tri)
    else:
        given = prim["tangents"].astype(np.float64)
        xyz = given[:, :3]
        length = np.linalg.norm(xyz, axis=1, keepdims=True)
        bad = (length[:, 0] <= 1e-6)
        require(bool((np.abs(np.abs(given[:, 3]) - 1) <= 1e-3)[~bad].all()), "TANGENT w must be +1 or -1")
        tangents = np.concatenate([xyz/np.where(bad[:, None], 1.0, length), np.sign(given[:, 3:4])], axis=1)
        if bad.any():
            generated = generate_tangents(pos, normals, uv, tri)
            tangents[bad] = generated[bad]
            if notes is not None:
                notes.append(int(bad.sum()))
    vertices = np.concatenate([pos, normals, tangents, uv], axis=1).astype(np.float32)
    # Renormalise after the float32 cast so stored vectors are unit length to float precision.
    for a, b in ((3, 6), (6, 9)):
        v = vertices[:, a:b].astype(np.float64)
        vertices[:, a:b] = (v/np.linalg.norm(v, axis=1, keepdims=True)).astype(np.float32)
    return vertices, tri


def gather_submeshes(prims, slot_count, notes=None):
    """Merge primitives by material slot (GLB material index; none -> slot 0). notes: repaired tangent counts."""
    slots = sorted({p["material"] for p in prims})
    require(len(slots) <= MSH2_MAX_SUBMESHES, "too many submeshes (materials)")
    require(max(slots) < slot_count, "GLB material index has no entry in the asset's materials list")
    vertices, submeshes, base = [], [], 0
    for slot in slots:
        tris = []
        for prim in (p for p in prims if p["material"] == slot):
            v, t = prepare_primitive(prim, notes)
            vertices.append(v)
            tris.append(t + base)
            base += len(v)
        submeshes.append((slot, np.concatenate(tris).astype(np.uint32).reshape(-1)))
    vertices = np.concatenate(vertices)
    require(len(vertices) <= MSH2_MAX_VERTICES, "MSH2 vertex count limit")
    require(sum(len(i) for _, i in submeshes) <= MSH2_MAX_INDICES, "MSH2 index count limit")
    return vertices, submeshes


# ---- meshtool round trip and MSH2 assembly ---------------------------------------------------------------
def run_meshtool(ctx, vertices, submeshes, ratios, max_error):
    tool = ctx.tool("bobbin_meshtool")
    blob = bytearray(b"BMI1")
    blob += struct.pack("<IIIIfII", 1, len(vertices), len(submeshes), len(ratios), max_error, 0, 0)
    blob += struct.pack(f"<{len(ratios)}f", *ratios)
    blob += np.ascontiguousarray(vertices, dtype="<f4").tobytes()
    for _, idx in submeshes:
        blob += struct.pack("<I", len(idx)) + np.ascontiguousarray(idx, dtype="<u4").tobytes()
    with tempfile.TemporaryDirectory(prefix="bobbin-mesh-") as tmp:
        src, dst = Path(tmp)/"in.bmi", Path(tmp)/"out.bmo"
        src.write_bytes(blob)
        report = run_tool([tool, src, dst], timeout=1800)
        out = dst.read_bytes()
    if len(out) < 32 or out[:4] != b"BMO1":
        raise CompileError("bobbin_meshtool wrote an unreadable result")
    _, version, vcount, scount, lcount, icount, _, _ = struct.unpack_from("<4s7I", out)
    if version != 1 or scount != len(submeshes) or not 1 <= lcount <= len(ratios) + 1:
        raise CompileError("bobbin_meshtool result does not match the request")
    at = 32
    lods = []
    for _ in range(lcount):
        err_m, err_rel = struct.unpack_from("<ff", out, at)
        at += 8
        ranges = struct.unpack_from(f"<{2*scount}I", out, at)
        at += 8*scount
        lods.append((err_m, list(zip(ranges[0::2], ranges[1::2]))))
    if len(out) != at + 48*vcount + 4*icount:
        raise CompileError("bobbin_meshtool result length")
    verts = np.frombuffer(out, dtype="<f4", count=12*vcount, offset=at).reshape(vcount, 12).copy()
    indices = np.frombuffer(out, dtype="<u4", count=icount, offset=at + 48*vcount).copy()
    return verts, indices, lods, report


def assemble_msh2(vertices, indices, slots, lods):
    """Build the MSH2 payload. lods: [(error_m, [(first, count) per submesh])]."""
    pos = vertices[:, 0:3]
    lo, hi = pos.min(axis=0).astype(np.float32), pos.max(axis=0).astype(np.float32)
    half = 0.5*math.sqrt(sum((float(b) - float(a))**2 for a, b in zip(lo, hi)))
    radius = np.nextafter(np.float32(half), np.float32(np.inf))
    head = struct.pack("<4s7I3f3ffI", b"MSH2", 1, len(vertices), len(indices), len(slots), len(lods), 0, 0,
                       *map(float, lo), *map(float, hi), float(radius), 0)
    body = [head, struct.pack(f"<{len(slots)}I", *slots)]
    for error, ranges in lods:
        body.append(struct.pack("<fI", error, 0))
        body.append(b"".join(struct.pack("<II", f, c) for f, c in ranges))
    body.append(np.ascontiguousarray(vertices, dtype="<f4").tobytes())
    body.append(np.ascontiguousarray(indices, dtype="<u4").tobytes())
    payload = b"".join(body)
    assert len(payload) == msh2_length(len(vertices), len(indices), len(slots), len(lods))
    return payload


# ---- collision --------------------------------------------------------------------------------------
def _col1(kind, surface, points, indices, lo, hi, extra=b""):
    head = struct.pack("<4s5I3f3f4I", b"COL1", 1, kind, len(points), len(indices), surface,
                       *map(float, lo), *map(float, hi), 0, 0, 0, 0)
    return (head + np.ascontiguousarray(points, dtype="<f4").tobytes() +
            np.ascontiguousarray(indices, dtype="<u4").tobytes() + extra)


def fibonacci_directions(n):
    k = np.arange(n) + 0.5
    phi = np.arccos(1 - 2*k/n)
    theta = math.pi*(1 + 5**0.5)*k
    return np.stack([np.cos(theta)*np.sin(phi), np.sin(theta)*np.sin(phi), np.cos(phi)], axis=1)


def convex_points(points):
    """At most 256 extreme points of the point set (support points over sphere directions + AABB extremes)."""
    unique = np.unique(points.astype(np.float32), axis=0).astype(np.float64)
    centred = unique - unique.mean(axis=0)
    extent = float(np.abs(centred).max()) if len(unique) else 0.0
    require(len(unique) >= 4 and extent > 0, "convex collision needs at least four distinct points")
    sv = np.linalg.svd(centred, compute_uv=False)
    require(len(sv) == 3 and sv[2] > 1e-6*sv[0], "convex collision needs a three-dimensional point set")
    directions = 1024
    while True:
        dirs = np.concatenate([fibonacci_directions(directions), np.eye(3), -np.eye(3)])
        chosen = np.unique(np.argmax(centred @ dirs.T, axis=0))
        if len(chosen) <= COL1_CONVEX_POINTS[1]:
            break
        directions //= 2
    hull = unique[chosen]
    if len(hull) < 4:  # tiny/thin sets: fall back to all points if they fit
        hull = unique[:COL1_CONVEX_POINTS[1]]
    require(COL1_CONVEX_POINTS[0] <= len(hull) <= COL1_CONVEX_POINTS[1], "convex hull point count")
    return hull.astype(np.float32)


def compile_collision(kind, surface_name, vertices, indices, lod0):
    surface = SURFACES.index(surface_name)
    pos = vertices[:, 0:3].astype(np.float32)
    if kind == "box":
        lo, hi = pos.min(axis=0).astype(np.float64), pos.max(axis=0).astype(np.float64)
        centre = (lo + hi)/2
        half = np.maximum((hi - lo)/2, 1e-3)  # flat meshes get a 1 mm minimum half extent
        payload = _col1(3, surface, np.zeros((0, 3)), np.zeros(0), (centre - half).astype(np.float32),
                        (centre + half).astype(np.float32), struct.pack("<6f", *half, *centre))
    else:
        used = np.concatenate([indices[f:f + c] for f, c in lod0]).astype(np.int64)
        if kind == "convex":
            pts = convex_points(pos[np.unique(used)])
            payload = _col1(2, surface, pts, np.zeros(0), pts.min(axis=0), pts.max(axis=0))
        else:
            welded, inverse = np.unique(pos, axis=0, return_inverse=True)
            tris = inverse.reshape(-1)[used].reshape(-1, 3)
            tris = tris[triangle_twice_areas(welded, tris) > DEGENERATE_TWICE_AREA_M2]
            require(len(tris) > 0, "collision mesh has no non-degenerate triangles")
            keep, remap = np.unique(tris.reshape(-1), return_inverse=True)
            pts = welded[keep]
            tris = remap.reshape(-1, 3)
            require(len(pts) <= COL1_MAX_MESH_VERTICES and tris.size <= COL1_MAX_MESH_INDICES,
                    "collision mesh exceeds COL1 limits; use convex or box collision")
            payload = _col1(1, surface, pts, tris.reshape(-1), pts.min(axis=0), pts.max(axis=0))
    validate_col1(payload)
    return payload


# ---- asset compile ------------------------------------------------------------------------------------
def preflight(glb_path, asset):
    """Everything compile_asset checks about the GLB itself (profile, attributes, indices, material slots,
    normals, tangents) without running bobbin_meshtool: seconds, not minutes. V1.3 (brief §14) runs this for
    every asset before any texture is compiled, so a mesh incompatibility is reported at once."""
    prims, _ = read_glb2(glb_path)
    gather_submeshes(prims, len(asset["materials"]))


def compile_asset(ctx, glb_path, asset, surface):
    """Compile one source-v2 asset. Returns (msh2 payload, col1 payload or None, report)."""
    glb = bounded(glb_path, GLB_LIMIT)
    lod = asset.get("lod")
    ratios = list(lod["ratios"]) if lod else []
    max_error = float(lod["max_error"]) if lod else 0.0
    tool = ctx.tool("bobbin_meshtool")
    key = cache_key("mesh", COMPILER_VERSION, tool_identity(tool), hashlib.sha256(glb).hexdigest(),
                    ratios, max_error, len(asset["materials"]), asset.get("collision", "none"), surface)
    hit = ctx.cache_get("mesh", key)
    if hit is not None:
        data, meta = hit
        split = meta["msh2_bytes"]
        msh2, col1 = data[:split], (data[split:] or None)
        validate_msh2(msh2)
        if col1 is not None:
            validate_col1(col1)
        ctx.stats["mesh_cache_hits"] += 1
        return msh2, col1, dict(meta["report"], cache="hit")
    prims, _ = read_glb2(glb_path)
    repaired = []
    vertices, submeshes = gather_submeshes(prims, len(asset["materials"]), repaired)
    verts, indices, lods, report = run_meshtool(ctx, vertices, submeshes, ratios, max_error)
    if repaired:
        report = dict(report, repaired_tangents=sum(repaired))
        ctx.emit("note", asset=asset.get("id"), message=f"{sum(repaired)} zero-length tangents regenerated")
    msh2 = assemble_msh2(verts, indices, [slot for slot, _ in submeshes], lods)
    validate_msh2(msh2)
    collision = asset.get("collision", "none")
    col1 = None if collision == "none" else compile_collision(collision, surface, verts, indices, lods[0][1])
    meta = {"msh2_bytes": len(msh2), "report": report}
    ctx.cache_put("mesh", key, msh2 + (col1 or b""), meta)
    ctx.stats["mesh_compiles"] += 1
    return msh2, col1, dict(report, cache="miss")
