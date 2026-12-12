"""Offline M2 pack v1 fixture writer. No GIS inputs or synthetic fallback are implicit.

Only C++ evaluates the canonical lattice. The sample key is the join key for
analysis fields and epochs, never a texture coordinate or regional array offset.
"""
import hashlib
import json
import math
from pathlib import Path
import struct
import subprocess

SIDE = 129
COUNT = SIDE * SIDE
SAMPLE = struct.Struct("<Qddd")
KEY = struct.Struct("<Q")
HEIGHTS = struct.Struct(f"<{COUNT}i")
MASK = (1 << 28) - 1


def locate(exe, lat, lon):
    return int(subprocess.check_output([str(exe), "locate", str(lat), str(lon)], timeout=10))


def tile_parts(key):
    face, level, i, j = key >> 61, (key >> 56) & 31, (key >> 28) & MASK, key & MASK
    if not (0 <= face < 6 and level == 16 and i < 65536 and j < 65536):
        raise ValueError("invalid canonical chunk")
    return face, i, j


def tile_id(face, i, j):
    if not (0 <= face < 6 and 0 <= i < 65536 and 0 <= j < 65536):
        raise ValueError("region crosses a face, split it before enumerating")
    return (face << 61) | (16 << 56) | (i << 28) | j


def rectangle(corner_keys, halo=1):
    """Conservative tile envelope for a small single-face pilot plus one chunk margin."""
    corners = [tile_parts(k) for k in corner_keys]
    if len(corners) != 4 or len({p[0] for p in corners}) != 1 or halo < 0:
        raise ValueError("expected four corners on a single face and a nonnegative margin")
    face, ii, jj = zip(*corners)
    nx, ny = max(ii)-min(ii)+1+2*halo, max(jj)-min(jj)+1+2*halo
    if nx*ny > 8192:
        raise ValueError("split large regions into bounded groups")
    return [tile_id(face[0], i, j) for i in range(min(ii)-halo, max(ii)+halo+1)
            for j in range(min(jj)-halo, max(jj)+halo+1)]


def lattice(exe, keys):
    """Yield complete canonical tiles in caller order. At most eight per subprocess."""
    for start in range(0, len(keys), 8):
        group = keys[start:start+8]
        for key in group:
            tile_parts(key)
        block = subprocess.check_output([str(exe), "samples", *map(str, group)], timeout=40)
        stride = KEY.size + COUNT*SAMPLE.size
        if len(block) != stride*len(group):
            raise ValueError("truncated or extra canonical samples")
        for offset, key in enumerate(group):
            pos = stride*offset
            if KEY.unpack_from(block, pos)[0] != key:
                raise ValueError("bridge tile order mismatch")
            yield key, SAMPLE.iter_unpack(memoryview(block)[pos+KEY.size:pos+stride])


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def write_fixture(directory, exe, keys, sample_mm, recipe):
    """Publish one immutable test pack. A partial directory has no completed manifest.

    Editor, runtime and production data acquisition must never select a fixture as real ground.
    """
    keys = sorted(keys)
    if not keys or len(keys) > 8192 or len(set(keys)) != len(keys):
        raise ValueError("expected a bounded nonempty set of distinct tiles")
    directory = Path(directory)
    directory.mkdir(exist_ok=False)
    manifest = {"format": "worldforge-height", "version": 1, "purpose": "fixture",
                "tile_level": 16, "sample_level": 23, "side": SIDE, "source": recipe,
                "layout": "j-major,i-fastest", "datum": "WGS84 ellipsoid",
                "fields": {"height": {"type": "int32-le", "unit": "mm", "nodata": None}},
                "tiles": {}}
    # Only shared border identities are retained, not full geometry or interior rasters.
    # Visit each shared address once per incident tile. No coordinate rounding for joins.
    borders = {}
    for key, points in lattice(exe, keys):
        heights = []
        for index, (sk, x, y, z) in enumerate(points):
            if not all(map(math.isfinite, (x, y, z))):
                raise ValueError("invalid ECEF")
            h = sample_mm(sk, x, y, z)
            if type(h) is not int or not -(2**31) <= h < 2**31:
                raise ValueError("height must be signed int32 mm")
            j, i = divmod(index, SIDE)
            if i in (0, SIDE-1) or j in (0, SIDE-1):
                if borders.setdefault(sk, h) != h:
                    raise ValueError("inconsistent shared height")
            heights.append(h)
        payload = HEIGHTS.pack(*heights)
        name = f"{key:016x}"
        with (directory / (name + ".i32")).open("xb") as f:
            f.write(payload)
        manifest["tiles"][name] = digest(payload)
    blob = encode(manifest)
    temp = directory / "manifest.tmp"
    with temp.open("xb") as f:
        f.write(blob)
    temp.rename(directory / "manifest.json")
    return digest(blob)


def read_fixture(directory, expected):
    raw = (directory / "manifest.json").read_bytes()
    if digest(raw) != expected:
        raise ValueError("manifest hash mismatch")
    record = json.loads(raw)
    if (record["format"], record["version"], record["purpose"]) != ("worldforge-height", 1, "fixture"):
        raise ValueError("unsupported fixture format")
    for name, sha in record["tiles"].items():
        key = int(name, 16)
        tile_parts(key)
        if name != f"{key:016x}":
            raise ValueError("invalid tile identifier")
        with (directory / (name + ".i32")).open("rb") as f:
            data = f.read(HEIGHTS.size+1)
        if len(data) != HEIGHTS.size or digest(data) != sha:
            raise ValueError("tile size or hash mismatch")
        yield key, HEIGHTS.unpack(data)
