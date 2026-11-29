"""Minimal deterministic GLB 2.0 writer/reader for generated geography.

Profile written (and checked by read_glb):
  * one scene, one node (identity, mesh 0), one mesh, one or more TRIANGLES primitives,
    primitive k uses material k (materials carry names only; no textures, images, extensions);
  * per primitive: POSITION, NORMAL, TEXCOORD_0 (float32, tightly packed, 4-byte aligned views)
    and uint32 indices; POSITION accessors carry min/max;
  * positions are glTF axes (right-handed, +Y up): authoring (x east, y north, z up) maps to
    glTF (x, z, -y).  Use to_gltf() for that conversion; it is the only place it happens.
  * UV in texture repeats (metres / material tile_m), glTF convention (origin top-left, v down).
Output bytes depend only on the input arrays (no timestamps), so regeneration is byte-identical.
"""
import json
import struct

import numpy as np

MAX_VERTS_PER_PRIMITIVE = 65536


def to_gltf(points_authoring):
    """(N,3) authoring (east, north, up) -> glTF (x=east, y=up, z=-north)."""
    p = np.asarray(points_authoring, dtype=np.float64)
    return np.stack([p[:, 0], p[:, 2], -p[:, 1]], axis=1)


def _pad(b, fill=b"\0"):
    return b + fill * ((4 - len(b) % 4) % 4)


def write_glb(primitives, material_names, generator="bobbin-mill geo_worker"):
    """primitives: list of dicts {positions (N,3) glTF axes, normals (N,3), uvs (N,2), indices (M,)}.

    primitive k is bound to material k; len(primitives) == len(material_names)."""
    if not primitives or len(primitives) != len(material_names):
        raise ValueError("one primitive per material required")
    blob = bytearray()
    views, accessors, prims = [], [], []

    def add(array, comp, kind, target, minmax=False):
        data = np.ascontiguousarray(array, dtype="<f4" if comp == 5126 else "<u4").tobytes()
        while len(blob) % 4:
            blob.append(0)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data), "target": target})
        blob.extend(data)
        acc = {"bufferView": len(views) - 1, "componentType": comp, "count": int(len(array)), "type": kind}
        if minmax:
            a = np.asarray(array, dtype=np.float32)
            acc["min"] = [float(v) for v in a.min(axis=0)]
            acc["max"] = [float(v) for v in a.max(axis=0)]
        accessors.append(acc)
        return len(accessors) - 1

    for k, p in enumerate(primitives):
        pos = np.asarray(p["positions"], dtype=np.float32)
        nor = np.asarray(p["normals"], dtype=np.float32)
        uv = np.asarray(p["uvs"], dtype=np.float32)
        idx = np.asarray(p["indices"], dtype=np.uint32)
        n = len(pos)
        if not (0 < n <= MAX_VERTS_PER_PRIMITIVE and nor.shape == (n, 3) and uv.shape == (n, 2)
                and pos.shape == (n, 3) and len(idx) >= 3 and len(idx) % 3 == 0 and int(idx.max()) < n):
            raise ValueError(f"bad primitive {k}")
        if not (np.isfinite(pos).all() and np.isfinite(nor).all() and np.isfinite(uv).all()):
            raise ValueError("non-finite vertex data")
        a_pos = add(pos, 5126, "VEC3", 34962, True)
        a_nor = add(nor, 5126, "VEC3", 34962)
        a_uv = add(uv, 5126, "VEC2", 34962)
        a_idx = add(idx, 5125, "SCALAR", 34963)
        prims.append({"attributes": {"POSITION": a_pos, "NORMAL": a_nor, "TEXCOORD_0": a_uv},
                      "indices": a_idx, "material": k, "mode": 4})
    while len(blob) % 4:
        blob.append(0)
    meta = {"asset": {"version": "2.0", "generator": generator},
            "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
            "meshes": [{"primitives": prims}],
            "materials": [{"name": n} for n in material_names],
            "buffers": [{"byteLength": len(blob)}], "bufferViews": views, "accessors": accessors}
    js = _pad(json.dumps(meta, separators=(",", ":"), sort_keys=True).encode(), b" ")
    total = 12 + 8 + len(js) + 8 + len(blob)
    return (struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<I4s", len(js), b"JSON") + js
            + struct.pack("<I4s", len(blob), b"BIN\0") + bytes(blob))


def read_glb(data):
    """Parse and structurally verify the profile above. Returns (meta, [primitive arrays])."""
    if len(data) < 28:
        raise ValueError("short GLB")
    magic, version, total = struct.unpack_from("<4sII", data)
    if magic != b"glTF" or version != 2 or total != len(data):
        raise ValueError("GLB header")
    n_json, tag = struct.unpack_from("<I4s", data, 12)
    if tag != b"JSON" or n_json % 4:
        raise ValueError("JSON chunk")
    meta = json.loads(data[20:20 + n_json])
    off = 20 + n_json
    n_bin, tag = struct.unpack_from("<I4s", data, off)
    if tag != b"BIN\0" or off + 8 + n_bin != len(data) or n_bin % 4:
        raise ValueError("BIN chunk")
    blob = data[off + 8:]
    if meta["buffers"] != [{"byteLength": n_bin}] or meta["scenes"] != [{"nodes": [0]}] or \
            meta["nodes"] != [{"mesh": 0}] or len(meta["meshes"]) != 1 or meta.get("extensionsUsed"):
        raise ValueError("GLB profile")
    out = []
    spans = []
    for k, prim in enumerate(meta["meshes"][0]["primitives"]):
        if prim.get("mode", 4) != 4 or prim.get("material") != k:
            raise ValueError("primitive/material order")
        arrays = {}
        for name, acc_i in list(prim["attributes"].items()) + [("INDICES", prim["indices"])]:
            acc = meta["accessors"][acc_i]
            view = meta["bufferViews"][acc["bufferView"]]
            width = {"VEC3": 3, "VEC2": 2, "SCALAR": 1}[acc["type"]]
            dtype = "<f4" if acc["componentType"] == 5126 else "<u4"
            nbytes = acc["count"] * width * 4
            if view["byteOffset"] % 4 or view["byteLength"] != nbytes or view["byteOffset"] + nbytes > n_bin:
                raise ValueError("view alignment/packing")
            spans.append((view["byteOffset"], view["byteOffset"] + nbytes))
            arr = np.frombuffer(blob, dtype=dtype, count=acc["count"] * width, offset=view["byteOffset"])
            arrays[name] = arr.reshape(-1, width) if width > 1 else arr
        if set(arrays) != {"POSITION", "NORMAL", "TEXCOORD_0", "INDICES"}:
            raise ValueError("attribute set")
        n = len(arrays["POSITION"])
        if len(arrays["INDICES"]) % 3 or int(arrays["INDICES"].max()) >= n:
            raise ValueError("indices")
        acc = meta["accessors"][prim["attributes"]["POSITION"]]
        if not (np.allclose(arrays["POSITION"].min(axis=0), acc["min"]) and
                np.allclose(arrays["POSITION"].max(axis=0), acc["max"])):
            raise ValueError("POSITION min/max")
        out.append(arrays)
    spans.sort()
    if any(a[1] > b[0] for a, b in zip(spans, spans[1:])):
        raise ValueError("overlapping buffer views")
    if len(meta["materials"]) != len(out):
        raise ValueError("material count")
    return meta, out
