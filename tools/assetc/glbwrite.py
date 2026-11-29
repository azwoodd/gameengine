"""Minimal GLB 2.0 writer for test fixtures (one scene, one identity mesh node, N triangle primitives)."""
import json
import struct

import numpy as np


def _pad(data, fill=b"\0"):
    return data + fill*(-len(data) % 4)


def write_glb(path, primitives, *, material_count=None, meta_patch=None):
    """primitives: list of dicts with positions (n,3), indices (m,), optional normals, tangents, uv, material.

    meta_patch(meta) may mutate the JSON before it is written (to build malformed variants).
    """
    blob = bytearray()
    views, accessors, prims = [], [], []

    def add(array, dtype, kind, target=None):
        array = np.ascontiguousarray(array, dtype=dtype)
        while len(blob) % 4:
            blob.append(0)
        offset = len(blob)
        blob.extend(array.tobytes())
        view = {"buffer": 0, "byteOffset": offset, "byteLength": array.nbytes}
        if target:
            view["target"] = target
        views.append(view)
        component = {"<f4": 5126, "<u4": 5125, "<u2": 5123}[dtype]
        acc = {"bufferView": len(views) - 1, "componentType": component, "count": int(array.shape[0]),
               "type": kind}
        if kind == "VEC3" and dtype == "<f4" and "min" not in acc:
            acc["min"] = [float(v) for v in array.min(axis=0)]
            acc["max"] = [float(v) for v in array.max(axis=0)]
        accessors.append(acc)
        return len(accessors) - 1

    for prim in primitives:
        attributes = {"POSITION": add(prim["positions"], "<f4", "VEC3", 34962)}
        if prim.get("normals") is not None:
            attributes["NORMAL"] = add(prim["normals"], "<f4", "VEC3", 34962)
        if prim.get("tangents") is not None:
            attributes["TANGENT"] = add(prim["tangents"], "<f4", "VEC4", 34962)
        if prim.get("uv") is not None:
            attributes["TEXCOORD_0"] = add(prim["uv"], "<f4", "VEC2", 34962)
        entry = {"attributes": attributes, "indices": add(np.asarray(prim["indices"]).reshape(-1), "<u4", "SCALAR", 34963),
                 "mode": 4}
        if prim.get("material") is not None:
            entry["material"] = prim["material"]
        prims.append(entry)
    count = material_count if material_count is not None else 1 + max(
        [p.get("material") or 0 for p in primitives])
    meta = {"asset": {"version": "2.0", "generator": "bobbin glbwrite"}, "scene": 0, "scenes": [{"nodes": [0]}],
            "nodes": [{"mesh": 0, "name": "mesh"}], "meshes": [{"primitives": prims}],
            "materials": [{"name": f"m{i}", "pbrMetallicRoughness": {"metallicFactor": 0.0}} for i in range(count)],
            "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(blob)}]}
    if meta_patch is not None:
        meta_patch(meta)
    js = _pad(json.dumps(meta).encode(), b" ")
    bin_chunk = _pad(bytes(blob))
    total = 12 + 8 + len(js) + 8 + len(bin_chunk)
    data = struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<I4s", len(js), b"JSON") + js
    data += struct.pack("<I4s", len(bin_chunk), b"BIN\0") + bin_chunk
    path.write_bytes(data)
    return path


def grid(n, size=1.0, *, z=0.0, offset=(0.0, 0.0)):
    """A flat n x n quad grid in the XZ plane (Y up), with normals, UVs; returns (positions, normals, uv, indices)."""
    xs = np.linspace(0, size, n + 1)
    px, pz = np.meshgrid(xs + offset[0], xs + offset[1], indexing="xy")
    positions = np.stack([px.ravel(), np.full(px.size, z), pz.ravel()], axis=1)
    normals = np.tile([0.0, 1.0, 0.0], (len(positions), 1))
    uv = np.stack([(px.ravel() - offset[0])/size, (pz.ravel() - offset[1])/size], axis=1)
    idx = []
    for j in range(n):
        for i in range(n):
            a = j*(n + 1) + i
            b, c, d = a + 1, a + n + 1, a + n + 2
            idx += [a, c, b, b, c, d]
    return positions, normals, uv, np.array(idx, dtype=np.uint32)


def uv_sphere(rings=16, segments=32, radius=1.0):
    """Closed UV sphere with a UV seam; positions, normals, uv, indices."""
    pos, nrm, uv, idx = [], [], [], []
    for r in range(rings + 1):
        theta = np.pi*r/rings
        for s in range(segments + 1):
            phi = 2*np.pi*s/segments
            n = [np.sin(theta)*np.cos(phi), np.cos(theta), np.sin(theta)*np.sin(phi)]
            pos.append([radius*c for c in n])
            nrm.append(n)
            uv.append([s/segments, r/rings])
    for r in range(rings):
        for s in range(segments):
            a = r*(segments + 1) + s
            b, c, d = a + 1, a + segments + 1, a + segments + 2
            if r > 0:
                idx += [a, b, c]
            if r < rings - 1:
                idx += [b, d, c]
    return np.array(pos), np.array(nrm), np.array(uv), np.array(idx, dtype=np.uint32)


def write_png(path, pixels):
    """Write an 8- or 16-bit greyscale/RGB/RGBA PNG from an (h, w[, c]) uint8/uint16 array (test fixtures)."""
    import zlib
    a = np.asarray(pixels)
    if a.ndim == 2:
        a = a[:, :, None]
    h, w, c = a.shape
    colour = {1: 0, 2: 4, 3: 2, 4: 6}[c]
    depth = 16 if a.dtype == np.uint16 else 8
    rows = a.astype(">u2" if depth == 16 else "u1").reshape(h, -1).view(np.uint8).reshape(h, -1)
    raw = b"".join(b"\0" + r.tobytes() for r in rows)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, depth, colour, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")
    path.write_bytes(png)
    return path
