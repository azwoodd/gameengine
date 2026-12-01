# SPDX-License-Identifier: GPL-3.0-or-later
"""Lightweight world overview (V1.4 brief §12). Pure Python (no bpy): tests/test_overview.py.

The full Castlefield project holds about 2.3 million terrain vertices before buildings; loading it all at editable
detail makes Blender slow. The overview turns each generated chunk into one small mesh, read straight from the
chunk's files without the glTF importer:

  terrain    the chunk's terrain GLB positions averaged onto a coarse grid (default 10 m: 26 x 26 nodes per
             250 m chunk instead of ~63 000 vertices)
  structures one box per building / bridge / water wall from the records' bounds (blockout volume)

Coordinates: authoring frame (x = E - origin_e, y = N - origin_n, z = height - H0); GLB meshes are glTF Y-up
relative to their placement position (x, y, z)_gltf = (x, z, -y)_authoring.
"""
import json
import math
from pathlib import Path
import struct

STRUCTURE_KINDS = ("building", "bridge", "water_wall")


def glb_positions(data):
    """[(x, y, z)] glTF POSITION values of every primitive in a GLB (float32, tightly packed or strided)."""
    if len(data) < 20 or data[:4] != b"glTF":
        raise ValueError("not a GLB file")
    n = struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20:20 + n])
    blob_at = 20 + n + 8
    out = []
    for mesh in doc.get("meshes", []):
        for prim in mesh.get("primitives", []):
            idx = prim.get("attributes", {}).get("POSITION")
            if idx is None:
                continue
            acc = doc["accessors"][idx]
            if acc.get("componentType") != 5126 or acc.get("type") != "VEC3":
                raise ValueError("POSITION must be float32 VEC3")
            view = doc["bufferViews"][acc["bufferView"]]
            start = blob_at + view.get("byteOffset", 0) + acc.get("byteOffset", 0)
            stride = view.get("byteStride", 12)
            for k in range(acc["count"]):
                out.append(struct.unpack_from("<3f", data, start + k * stride))
    return out


def to_authoring(points, position):
    px, py, pz = position
    return [(px + x, py - z, pz + y) for x, y, z in points]


def grid_mesh(points, bounds, step):
    """(verts, faces) of a regular grid over bounds (x0, y0, x1, y1) with heights averaged from `points` per node
    cell; nodes without points take the mean of their filled neighbours (repeated), quads only where all four
    corners have heights."""
    x0, y0, x1, y1 = bounds
    nx = max(1, int(math.ceil((x1 - x0) / step - 1e-9)))
    ny = max(1, int(math.ceil((y1 - y0) / step - 1e-9)))
    sums, counts = {}, {}
    for x, y, z in points:
        i = int(round((x - x0) / step))
        j = int(round((y - y0) / step))
        if 0 <= i <= nx and 0 <= j <= ny:
            sums[(i, j)] = sums.get((i, j), 0.0) + z
            counts[(i, j)] = counts.get((i, j), 0) + 1
    h = {k: sums[k] / counts[k] for k in sums}
    for _ in range(3):                         # fill small holes from neighbours
        fill = {}
        for i in range(nx + 1):
            for j in range(ny + 1):
                if (i, j) in h:
                    continue
                nb = [h[k] for k in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)) if k in h]
                if nb:
                    fill[(i, j)] = sum(nb) / len(nb)
        if not fill:
            break
        h.update(fill)
    index, verts = {}, []
    for j in range(ny + 1):
        for i in range(nx + 1):
            if (i, j) in h:
                index[(i, j)] = len(verts)
                verts.append((x0 + min(i * step, x1 - x0), y0 + min(j * step, y1 - y0), h[(i, j)]))
    faces = []
    for j in range(ny):
        for i in range(nx):
            q = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
            if all(k in index for k in q):
                faces.append([index[k] for k in q])
    return verts, faces


def box_mesh(boxes, base=0):
    """(verts, faces) of axis-aligned boxes [minx, miny, minz, maxx, maxy, maxz], outward quads."""
    verts, faces = [], []
    for b in boxes:
        x0, y0, z0, x1, y1, z1 = b
        k = base + len(verts)
        verts += [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
                  (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        faces += [[k, k + 3, k + 2, k + 1], [k + 4, k + 5, k + 6, k + 7], [k, k + 1, k + 5, k + 4],
                  [k + 1, k + 2, k + 6, k + 5], [k + 2, k + 3, k + 7, k + 6], [k + 3, k, k + 4, k + 7]]
    return verts, faces


def chunk_overview(source_dir, doc, step=10.0):
    """(verts, faces, stats) for one chunk document (chunk.json): coarse terrain + structure boxes."""
    source_dir = Path(source_dir)
    terrain_pts, boxes = [], []
    for r in doc.get("records", []):
        kind = r.get("kind")
        if kind == "terrain" and "placement" in r and "glb" in r.get("asset", {}):
            data = (source_dir / r["asset"]["glb"]).read_bytes()
            terrain_pts += to_authoring(glb_positions(data), r["placement"]["position_m"])
        elif kind in STRUCTURE_KINDS and r.get("bounds_m"):
            boxes.append(r["bounds_m"])
    i, j = doc["chunk"]
    cm = None
    b = doc.get("bounds_bng")
    if b:
        cm = b[2] - b[0]
    cm = cm or 250.0
    verts, faces = grid_mesh(terrain_pts, (i * cm, j * cm, (i + 1) * cm, (j + 1) * cm), step) if terrain_pts \
        else ([], [])
    bv, bf = box_mesh(boxes, base=len(verts))
    stats = {"terrain_source_vertices": len(terrain_pts), "overview_vertices": len(verts) + len(bv),
             "overview_faces": len(faces) + len(bf), "structures": len(boxes)}
    return verts + bv, faces + bf, stats
