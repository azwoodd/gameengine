# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only Studio selection handoff. No executable commands or paths in the packet."""
import json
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

def read_selection(world_dir):
    root = Path(world_dir)
    packet = json.loads(read_bounded(root / "store" / "studio_selection.json", MAX_PACKET))
    required = {"version", "world", "revision", "placement", "asset"}
    if not isinstance(packet, dict) or set(packet) != required or type(packet["version"]) is not int or packet["version"] != 1:
        raise ValueError("Unsupported Studio selection protocol")
    if any(not canonical_uuid(packet[key]) for key in ("world", "placement", "asset")):
        raise ValueError("Invalid Studio selection identity")
    revision = packet["revision"]
    if not isinstance(revision, str) or not DIGEST.fullmatch(revision):
        raise ValueError("Invalid Studio selection revision")
    world = json.loads(read_bounded(root / "world.json", 1 << 20))
    if world.get("id") != packet["world"]:
        raise ValueError("Studio is using a different world")
    current = read_bounded(root / "store" / "active", 256).strip()
    if current != revision:
        raise ValueError("Studio selection is stale; resend it after the active revision changes")
    return packet
