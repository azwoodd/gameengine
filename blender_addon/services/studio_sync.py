# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only Studio selection handoff. No executable commands or paths in the packet."""
import json
import math
import re
import uuid
from pathlib import Path

MAX_PACKET = 4096
DIGEST = re.compile(r"[0-9a-f]{64}")

def canonical_uuid(value):
    try:
        return isinstance(value, str) and str(uuid.UUID(value)) == value
    except (ValueError, TypeError, AttributeError):
        return False

def read_bounded(path, size):
    with path.open("rb") as handle:
        data = handle.read(size + 1)
    if len(data) > size:
        raise ValueError("Studio selection file exceeds size limit")
    return data.decode("utf-8")

def read_selections(world_dir):
    root = Path(world_dir)
    raw = read_bounded(root / "store/studio_selection.json", 65536)
    try:
        packet = json.loads(raw)
    except ValueError:
        if len(raw.encode("utf-8"))>MAX_PACKET:
            raise ValueError("Studio selection file exceeds size limit") from None
        raise
    if not isinstance(packet,dict) or type(packet.get("version")) is not int:
        raise ValueError("Unsupported Studio selection protocol")
    version=packet["version"]
    if version==1:
        if set(packet)!={"version","world","revision","placement","asset"} or len(raw.encode("utf-8"))>MAX_PACKET:
            raise ValueError("Unsupported Studio selection protocol")
        entries=[{"placement":packet["placement"],"asset":packet["asset"]}]
    elif version==2:
        if set(packet)!={"version","world","revision","placements"}:
            raise ValueError("Unsupported Studio selection protocol")
        entries=packet["placements"]
        if not isinstance(entries,list) or not 1<=len(entries)<=256:
            raise ValueError("Studio selection must contain 1 to 256 objects")
    else:
        raise ValueError("Unsupported Studio selection protocol")
    if not canonical_uuid(packet.get("world")):
        raise ValueError("Invalid Studio selection identity")
    revision=packet.get("revision")
    if not isinstance(revision,str) or not DIGEST.fullmatch(revision):
        raise ValueError("Invalid Studio selection revision")
    seen=set()
    for entry in entries:
        if not isinstance(entry,dict) or set(entry)!={"placement","asset"} or any(not canonical_uuid(entry[k]) for k in ("placement","asset")):
            raise ValueError("Invalid Studio selection identity")
        if entry["placement"] in seen:
            raise ValueError("Duplicate Studio selection identity")
        seen.add(entry["placement"])
    world=json.loads(read_bounded(root/"world.json",1<<20))
    if world.get("id")!=packet["world"]:
        raise ValueError("Studio is using a different world")
    if read_bounded(root/"store/active",256).strip()!=revision:
        raise ValueError("Studio selection is stale; resend it after the active revision changes")
    return [dict(version=1,world=packet["world"],revision=revision,**entry) for entry in entries]


def read_selection(world_dir):
    packets=read_selections(world_dir)
    if len(packets)!=1:
        raise ValueError("This isolated-session operation needs one object; use Select Studio entity to select the complete group in the main world")
    return packets[0]

# ---- V1.5 Studio transform edits (store/studio_edits.json) ----------------------------------------------------
MAX_EDITS_PACKET = 256 * 1024
MAX_EDITS = 256
EDIT_KEYS = {"version", "kind", "world", "revision", "edits"}
XFORM_KEYS = {"runtime_m", "rotation_xyzw", "scale"}
# Blender keeps float32 matrices: compare at the scale WorldBuilder's own change detection works at.
POSITION_TOLERANCE_M = 1e-3
ROTATION_TOLERANCE = 1e-4
SCALE_TOLERANCE = 1e-5


def _finite_list(value, n):
    return (isinstance(value, list) and len(value) == n
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in value))


def _xform(value):
    if not isinstance(value, dict) or set(value) != XFORM_KEYS:
        raise ValueError("Unsupported Studio edit transform")
    if not _finite_list(value["runtime_m"], 3) or not _finite_list(value["rotation_xyzw"], 4):
        raise ValueError("Invalid Studio edit transform")
    scale = value["scale"]
    if isinstance(scale, bool) or not isinstance(scale, (int, float)) or not math.isfinite(scale) or not 0.01 <= scale <= 100:
        raise ValueError("Studio edit scale must be between 0.01 and 100")
    q = value["rotation_xyzw"]
    if abs(math.sqrt(sum(v * v for v in q)) - 1.0) > 1e-3:
        raise ValueError("Studio edit rotation is not a unit quaternion")
    return {"runtime_m": [float(v) for v in value["runtime_m"]], "rotation_xyzw": [float(v) for v in q],
            "scale": float(scale)}


def read_edits(world_dir):
    """Validated store/studio_edits.json: identities, revision and every number are checked; nothing in the packet
    is executed or used as a path."""
    root = Path(world_dir)
    packet = json.loads(read_bounded(root / "store" / "studio_edits.json", MAX_EDITS_PACKET))
    if (not isinstance(packet, dict) or set(packet) != EDIT_KEYS or type(packet["version"]) is not int
            or packet["version"] not in (1, 2) or packet["kind"] != "studio_transform_edits"):
        raise ValueError("Unsupported Studio edits protocol")
    if not canonical_uuid(packet["world"]):
        raise ValueError("Invalid Studio edits world")
    revision = packet["revision"]
    if not isinstance(revision, str) or not DIGEST.fullmatch(revision):
        raise ValueError("Invalid Studio edits revision")
    edits = packet["edits"]
    if not isinstance(edits, list) or not 1 <= len(edits) <= MAX_EDITS:
        raise ValueError(f"Studio edits must list 1 to {MAX_EDITS} edits")
    out, seen = [], set()
    for e in edits:
        # version 1: moves only. Version 2 names the operation; a deletion has no "after".
        op = e.get("op") if isinstance(e, dict) and packet["version"] == 2 else "transform"
        keys = {"placement", "asset", "before"} | ({"op"} if packet["version"] == 2 else set())
        if op not in ("transform", "delete", "duplicate") or not isinstance(e, dict) \
                or set(e) != keys | (set() if op == "delete" else {"after"}):
            raise ValueError("Unsupported Studio edit entry")
        if not canonical_uuid(e["placement"]) or not canonical_uuid(e["asset"]):
            raise ValueError("Invalid Studio edit identity")
        if op != "duplicate":                    # one object may be copied several times, but moved or deleted once
            if e["placement"] in seen:
                raise ValueError("Studio edits list a placement twice")
            seen.add(e["placement"])
        out.append({"op": op, "placement": e["placement"], "asset": e["asset"], "before": _xform(e["before"]),
                    "after": None if op == "delete" else _xform(e["after"])})
    world = json.loads(read_bounded(root / "world.json", 1 << 20))
    if world.get("id") != packet["world"]:
        raise ValueError("Studio is using a different world")
    current = read_bounded(root / "store" / "active", 256).strip()
    if current != revision:
        raise ValueError("Studio edits are stale: the active revision changed; stage them again in Studio")
    return {"world": packet["world"], "revision": revision, "edits": out}


def to_authoring(xform):
    """Runtime (+Y up, -Z north) transform to WorldBuilder authoring axes (+Z up, +Y north): inverse of basis()."""
    x, y, z = xform["runtime_m"]
    qx, qy, qz, qw = xform["rotation_xyzw"]
    return [x, -z, y], [qx, -qz, qy, qw], xform["scale"]


def runtime_close(a, b):
    """Two runtime transforms ({runtime_m, rotation_xyzw, scale}) within the tolerances above."""
    if max(abs(x - y) for x, y in zip(a["runtime_m"], b["runtime_m"])) > POSITION_TOLERANCE_M:
        return False
    same = max(abs(x - y) for x, y in zip(a["rotation_xyzw"], b["rotation_xyzw"]))
    flip = max(abs(x + y) for x, y in zip(a["rotation_xyzw"], b["rotation_xyzw"]))
    return min(same, flip) <= ROTATION_TOLERANCE and abs(a["scale"] - b["scale"]) <= SCALE_TOLERANCE
