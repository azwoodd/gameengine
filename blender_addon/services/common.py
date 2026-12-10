# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure-Python helpers shared by the WorldBuilder services (no bpy import: unit-testable outside Blender)."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import tempfile
import uuid

FEATURE_LISTS = ("spawns", "water", "interiors", "doors", "vehicles", "roads")
SURFACES = ("default", "asphalt", "concrete", "cobble", "grass", "soil", "wood", "metal", "brick", "glass",
            "stone", "water_edge", "window")
COLLISION_MODES = ("mesh", "convex", "box", "none")
SEGMENT = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*")
DIGEST = re.compile(r"[0-9a-f]{64}")


def valid_uuid(value):
    try:
        return isinstance(value, str) and str(uuid.UUID(value)) == value
    except ValueError:
        return False


def new_uuid():
    return str(uuid.uuid4())


def material_id(name):
    """Same derivation as geo_worker/common.py: library materials keep one UUID across tools."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "bobbinmill:material:" + name))


def chunk_collection_id(world_id, i, j):
    """Same derivation as geo_worker/assemble.py (stable_id("bobbinmill", "collection/<world>/chunk/i/j", ...))."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"bobbinmill:bobbinmill:collection/{world_id}/chunk/{i}/{j}:collection"))


def is_digest(value):
    return isinstance(value, str) and DIGEST.fullmatch(value) is not None


def basis(v):
    """Authoring (+X east, +Y north, +Z up) to runtime (+X east, +Y up, -Z north)."""
    return [v[0] + 0.0, v[2] + 0.0, -v[1] + 0.0]


def safe_relative(name):
    """Mirror of tools/assetc/assetc.py safe() syntax checks (link and existence checks happen in the compiler)."""
    if not isinstance(name, str) or not name or len(name) > 240:
        return False
    for part in name.split("/"):
        if not SEGMENT.fullmatch(part) or part.endswith("."):
            return False
        if part.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                                          *(f"LPT{i}" for i in range(1, 10))}:
            return False
    return True


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


class TextEncodingError(ValueError):
    """A project text file is not UTF-8 (V1.4 defect U01). Message names the file and the byte offset."""


def read_json(path, default=None):
    """JSON from a UTF-8 file (a UTF-8 byte-order mark, as Windows PowerShell 5 writes, is accepted). A file
    that is not UTF-8 raises TextEncodingError naming it - never decoded with a guessed code page."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except FileNotFoundError:
        return default
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise TextEncodingError(f"{path}: not UTF-8 (byte 0x{data[error.start]:02x} at offset {error.start}) - "
                                "use Repair Text Encoding") from error
    return json.loads(text)


def atomic_write(path, data):
    """Write bytes or text next to the destination, fsync, then rename over it."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode("utf8")
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".wb-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def write_json(path, value, indent=1):
    atomic_write(path, json.dumps(value, indent=indent, sort_keys=False, allow_nan=False) + "\n")


def finite(values):
    return all(isinstance(v, (int, float)) and math.isfinite(v) for v in values)


def round_vec(values, digits=6):
    return [round(float(v), digits) + 0.0 for v in values]


def normalised_quat(xyzw):
    n = math.sqrt(sum(float(c) * float(c) for c in xyzw))
    if not n or not math.isfinite(n):
        return [0.0, 0.0, 0.0, 1.0]
    q = [round(float(c) / n, 9) + 0.0 for c in xyzw]
    # Canonical hemisphere (w >= 0) so equal rotations compare equal.
    if q[3] < 0 or (q[3] == 0 and next((c for c in q[:3] if c), 0) < 0):
        q = [-c + 0.0 for c in q]
    return q
