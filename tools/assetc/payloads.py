"""Semantic validators for V1 compiled payloads: MSH2, COL1 and DDS (docs/ASSET_CONTRACT_V1.md section 1).

Registered in assetc.PAYLOAD_VALIDATORS. A matching digest is never proof of validity: the revision verifier
runs these for every reachable object. Each validator raises ValueError on the first violated rule and returns
a small summary tuple/dict on success. numpy is used for the per-vertex checks (Blender's Python ships it).
"""
import math
import struct

try:
    import numpy as np
except ImportError:  # pragma: no cover - the V1 toolchain requires numpy for MSH2/COL1
    np = None


def require(test, message):
    if not test:
        raise ValueError(message)


def _numpy():
    require(np is not None, "numpy is required to validate MSH2/COL1 payloads")
    return np


def _finite(values):
    return all(math.isfinite(v) for v in values)


# ---- MSH2 -------------------------------------------------------------------------------------------
MSH2_HEADER = struct.Struct("<4s7I3f3ffI")
MSH2_MAX_VERTICES = 1_048_576
MSH2_MAX_INDICES = 8_388_608
MSH2_MAX_SUBMESHES = 64
MSH2_MAX_LODS = 8
MSH2_MAX_SLOT = 63
MSH2_VERTEX_BYTES = 48
UNIT_TOLERANCE = 0.01
BOUNDS_TOLERANCE = 1e-3
assert MSH2_HEADER.size == 64


def msh2_length(vertices, indices, submeshes, lods):
    return 64 + 4*submeshes + lods*(8 + 8*submeshes) + MSH2_VERTEX_BYTES*vertices + 4*indices


def validate_msh2(payload):
    payload = bytes(payload)
    require(len(payload) >= 64 and payload[:4] == b"MSH2", "MSH2 magic")
    (_, version, vcount, icount, scount, lcount, flags, reserved0,
     x0, y0, z0, x1, y1, z1, radius, reserved1) = MSH2_HEADER.unpack_from(payload)
    require(version == 1, "MSH2 format_version")
    require(1 <= vcount <= MSH2_MAX_VERTICES, "MSH2 vertex count limit")
    require(3 <= icount <= MSH2_MAX_INDICES, "MSH2 index count limit")
    require(1 <= scount <= MSH2_MAX_SUBMESHES, "MSH2 submesh count limit")
    require(1 <= lcount <= MSH2_MAX_LODS, "MSH2 LOD count limit")
    require(flags == 0 and reserved0 == 0 and reserved1 == 0, "MSH2 reserved header fields")
    # Counts are bounded above, so the exact length check below cannot overflow.
    require(len(payload) == msh2_length(vcount, icount, scount, lcount), "MSH2 payload length")
    lo, hi = (x0, y0, z0), (x1, y1, z1)
    require(_finite(lo + hi + (radius,)), "MSH2 nonfinite bounds")
    require(all(a <= b for a, b in zip(lo, hi)), "MSH2 AABB min greater than max")
    half_diagonal = 0.5*math.sqrt(sum((b - a)**2 for a, b in zip(lo, hi)))
    require(radius >= half_diagonal - BOUNDS_TOLERANCE, "MSH2 radius smaller than half the AABB diagonal")
    at = 64
    slots = struct.unpack_from(f"<{scount}I", payload, at)
    at += 4*scount
    require(all(s <= MSH2_MAX_SLOT for s in slots), "MSH2 material slot range")
    previous = None
    lods = []
    for lod in range(lcount):
        error, reserved = struct.unpack_from("<fI", payload, at)
        at += 8
        ranges = struct.unpack_from(f"<{2*scount}I", payload, at)
        at += 8*scount
        require(math.isfinite(error) and error >= 0, "MSH2 LOD error must be finite and non-negative")
        require(reserved == 0, "MSH2 LOD reserved field")
        if lod == 0:
            require(error == 0, "MSH2 LOD0 error must be zero")
        else:
            require(error >= previous, "MSH2 LOD errors must be non-decreasing")
        previous = error
        pairs = list(zip(ranges[0::2], ranges[1::2]))
        for first, count in pairs:
            require(first + count <= icount, "MSH2 LOD range outside index buffer")
            require(count % 3 == 0, "MSH2 LOD range is not a triangle list")
            require(lod > 0 or count > 0, "MSH2 LOD0 submesh without triangles")
        lods.append((error, pairs))
    numpy = _numpy()
    vertices = numpy.frombuffer(payload, dtype="<f4", count=12*vcount, offset=at).reshape(vcount, 12)
    at += MSH2_VERTEX_BYTES*vcount
    require(bool(numpy.isfinite(vertices).all()), "MSH2 nonfinite vertex data")
    positions = vertices[:, 0:3].astype(numpy.float64)
    require(bool((positions >= numpy.array(lo) - BOUNDS_TOLERANCE).all() and
                 (positions <= numpy.array(hi) + BOUNDS_TOLERANCE).all()), "MSH2 position outside AABB")
    normal_length = numpy.linalg.norm(vertices[:, 3:6].astype(numpy.float64), axis=1)
    require(bool((numpy.abs(normal_length - 1) <= UNIT_TOLERANCE).all()), "MSH2 normal is not unit length")
    tangent_length = numpy.linalg.norm(vertices[:, 6:9].astype(numpy.float64), axis=1)
    require(bool((numpy.abs(tangent_length - 1) <= UNIT_TOLERANCE).all()), "MSH2 tangent is not unit length")
    require(bool(numpy.isin(vertices[:, 9], (1.0, -1.0)).all()), "MSH2 tangent w must be +1 or -1")
    indices = numpy.frombuffer(payload, dtype="<u4", count=icount, offset=at)
    require(int(indices.max()) < vcount, "MSH2 index range")
    return {"vertices": vcount, "indices": icount, "submeshes": scount, "lods": lcount,
            "slots": list(slots), "aabb": [list(lo), list(hi)], "lod_table": lods}


# ---- COL1 -------------------------------------------------------------------------------------------
COL1_HEADER = struct.Struct("<4s5I3f3f4I")
COL1_KINDS = {1: "mesh", 2: "convex", 3: "box"}
COL1_MAX_MESH_VERTICES = 262_144
COL1_MAX_MESH_INDICES = 1_572_864
COL1_CONVEX_POINTS = (4, 256)
SURFACES = ["default", "asphalt", "concrete", "cobble", "grass", "soil", "wood", "metal", "brick", "glass",
            "stone", "water_edge", "window"]
# A triangle is degenerate ("zero area") when |cross(b-a, c-a)| (twice its area, evaluated in float64 from the
# stored float32 coordinates) is at most this many square metres. The compiler removes exactly these.
DEGENERATE_TWICE_AREA_M2 = 1e-12
assert COL1_HEADER.size == 64


def triangle_twice_areas(points, triangles):
    """|cross(b-a,c-a)| per triangle in float64. points: (n,3), triangles: (m,3) integer arrays."""
    numpy = _numpy()
    p = numpy.asarray(points, dtype=numpy.float64)
    t = numpy.asarray(triangles, dtype=numpy.int64)
    a, b, c = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
    return numpy.linalg.norm(numpy.cross(b - a, c - a), axis=1)


def validate_col1(payload):
    payload = bytes(payload)
    require(len(payload) >= 64 and payload[:4] == b"COL1", "COL1 magic")
    _, version, kind, vcount, icount, surface, x0, y0, z0, x1, y1, z1, *reserved = COL1_HEADER.unpack_from(payload)
    require(version == 1, "COL1 version")
    require(kind in COL1_KINDS, "COL1 kind")
    require(surface < len(SURFACES), "COL1 surface ID")
    require(reserved == [0, 0, 0, 0], "COL1 reserved header fields")
    lo, hi = (x0, y0, z0), (x1, y1, z1)
    require(_finite(lo + hi), "COL1 nonfinite bounds")
    require(all(a <= b for a, b in zip(lo, hi)), "COL1 AABB min greater than max")
    numpy = _numpy()
    low, high = numpy.array(lo) - BOUNDS_TOLERANCE, numpy.array(hi) + BOUNDS_TOLERANCE
    if kind == 3:
        require(vcount == 0 and icount == 0, "COL1 box counts")
        require(len(payload) == 64 + 24, "COL1 payload length")
        half = struct.unpack_from("<3f", payload, 64)
        centre = struct.unpack_from("<3f", payload, 76)
        require(_finite(half + centre), "COL1 nonfinite box")
        require(all(h > 0 for h in half), "COL1 box half extents must be positive")
        require(all(abs((c - h) - a) <= BOUNDS_TOLERANCE and abs((c + h) - b) <= BOUNDS_TOLERANCE
                    for c, h, a, b in zip(centre, half, lo, hi)), "COL1 box disagrees with AABB")
        return {"kind": "box", "surface": SURFACES[surface], "half_extents": list(half), "centre": list(centre)}
    if kind == 2:
        require(COL1_CONVEX_POINTS[0] <= vcount <= COL1_CONVEX_POINTS[1], "COL1 convex point count")
        require(icount == 0, "COL1 convex index count must be zero")
        require(len(payload) == 64 + 12*vcount, "COL1 payload length")
    else:
        require(3 <= vcount <= COL1_MAX_MESH_VERTICES, "COL1 mesh vertex count limit")
        require(3 <= icount <= COL1_MAX_MESH_INDICES and icount % 3 == 0, "COL1 mesh index count")
        require(len(payload) == 64 + 12*vcount + 4*icount, "COL1 payload length")
    points = numpy.frombuffer(payload, dtype="<f4", count=3*vcount, offset=64).reshape(vcount, 3)
    require(bool(numpy.isfinite(points).all()), "COL1 nonfinite vertex")
    require(bool((points >= low).all() and (points <= high).all()), "COL1 vertex outside AABB")
    if kind == 2:
        return {"kind": "convex", "surface": SURFACES[surface], "points": vcount}
    indices = numpy.frombuffer(payload, dtype="<u4", count=icount, offset=64 + 12*vcount)
    require(int(indices.max()) < vcount, "COL1 index range")
    areas = triangle_twice_areas(points, indices.reshape(-1, 3))
    require(bool((areas > DEGENERATE_TWICE_AREA_M2).all()), "COL1 degenerate triangle")
    return {"kind": "mesh", "surface": SURFACES[surface], "vertices": vcount, "indices": icount}


# ---- DDS --------------------------------------------------------------------------------------------
DDS_FORMATS = {  # DXGI format -> (bytes per 4x4 block or None, bytes per pixel or None, sRGB)
    71: (8, None, False), 72: (8, None, True),      # BC1
    77: (16, None, False), 78: (16, None, True),    # BC3
    80: (8, None, False),                           # BC4_UNORM
    83: (16, None, False),                          # BC5_UNORM
    95: (16, None, False),                          # BC6H_UF16
    98: (16, None, False), 99: (16, None, True),    # BC7
    28: (None, 4, False), 29: (None, 4, True),      # R8G8B8A8
}
SRGB_FORMATS = {f for f, (_, _, srgb) in DDS_FORMATS.items() if srgb}
DDS_MAX_SIDE = 4096
DDSD_REQUIRED = 0x1 | 0x2 | 0x4 | 0x1000   # CAPS | HEIGHT | WIDTH | PIXELFORMAT
DDSD_MIPMAPCOUNT = 0x20000
DDSD_DEPTH = 0x800000
DDPF_FOURCC = 0x4
DDSCAPS2_CUBEMAP_OR_VOLUME = 0xFE00 | 0x200000
DX10_MISC_TEXTURECUBE = 0x4


def dds_mip_bytes(fmt, width, height, mips):
    block, pixel, _ = DDS_FORMATS[fmt]
    total = 0
    for level in range(mips):
        w, h = max(1, width >> level), max(1, height >> level)
        total += max(1, (w + 3)//4)*max(1, (h + 3)//4)*block if block else w*h*pixel
    return total


def validate_dds(payload):
    payload = bytes(payload)
    require(len(payload) >= 148 and payload[:4] == b"DDS ", "DDS magic")
    size, flags, height, width, _pitch, depth, mip_field = struct.unpack_from("<7I", payload, 4)
    require(size == 124, "DDS header size")
    require(flags & DDSD_REQUIRED == DDSD_REQUIRED, "DDS required header flags")
    require(not flags & DDSD_DEPTH and depth <= 1, "DDS volume textures are unsupported")
    pf_size, pf_flags, fourcc = struct.unpack_from("<II4s", payload, 76)
    require(pf_size == 32 and pf_flags & DDPF_FOURCC and fourcc == b"DX10", "DDS DX10 header required")
    _caps, caps2 = struct.unpack_from("<II", payload, 108)
    require(not caps2 & DDSCAPS2_CUBEMAP_OR_VOLUME, "DDS cube maps and volumes are unsupported")
    fmt, dimension, misc, array_size, misc2 = struct.unpack_from("<5I", payload, 128)
    require(fmt in DDS_FORMATS, "DDS DXGI format not allowed")
    require(dimension == 3, "DDS resource dimension must be 2D")
    require(not misc & DX10_MISC_TEXTURECUBE, "DDS cube flag")
    require(array_size == 1, "DDS array size must be 1")
    require(misc2 <= 4, "DDS miscFlags2")
    require(1 <= width <= DDS_MAX_SIDE and 1 <= height <= DDS_MAX_SIDE, "DDS dimensions")
    # As in the DirectXTex/DDSTextureLoader readers, mipMapCount 0 means one level (flag not consulted).
    mips = mip_field or 1
    full = max(width, height).bit_length()  # floor(log2(max)) + 1
    require(1 <= mips <= full, "DDS mip count")
    require(len(payload) == 148 + dds_mip_bytes(fmt, width, height, mips), "DDS data length")
    return {"format": fmt, "width": width, "height": height, "mips": mips, "srgb": fmt in SRGB_FORMATS}
