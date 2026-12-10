# SPDX-License-Identifier: GPL-3.0-or-later
"""Isolated, non-publishing Studio edit sessions. Session files are never authoritative."""
import hashlib
import json
import math
import os
import uuid
from pathlib import Path
from .studio_sync import canonical_uuid, DIGEST, read_bounded

SESSION_VERSION = 1
GROUP_VERSION = 2                      # several parts of one building in one session
EDITABLE_NAME = "BM_EDITABLE"
MEMBER = "studio_member"               # object property in a group session: the placement the part came from
MAX_DESCRIPTOR = 16384
MAX_GROUP_DESCRIPTOR = 1 << 20
MAX_MEMBERS = 256
MATERIAL_MODES = ("locked", "edit")   # V1.5: "edit" is the explicit, opt-in material-editing session

def session_parent(world_dir):
    return Path(world_dir).resolve() / "studio_sessions"

def create_directory(world_dir):
    parent = session_parent(world_dir)
    parent.mkdir(exist_ok=True)
    path = parent / str(uuid.uuid4())
    path.mkdir()
    return path

def write_descriptor(path, packet, matrix, source_fingerprint, material_mode="locked", edit_frame=None):
    if material_mode not in MATERIAL_MODES:
        raise ValueError("Unknown material mode")
    descriptor = {
        "version": SESSION_VERSION, "session": path.name,
        "selection": packet, "source_matrix": [list(row) for row in matrix],
        "source_fingerprint": source_fingerprint, "material_mode": material_mode,
    }
    if edit_frame is not None:
        descriptor["edit_frame"] = [list(row) for row in edit_frame]
    # A new directory belongs to this session only. No existing file is replaced.
    with (path / "session.json").open("x", encoding="utf-8") as f:
        json.dump(descriptor, f, indent=2, allow_nan=False)
    return descriptor

def write_group_descriptor(path, world, revision, members, material_mode, frame):
    """members: [{placement, asset, object, source_matrix, source_fingerprint, session_signature}];
    frame: rigid world -> modelling matrix shared by every part."""
    if material_mode not in MATERIAL_MODES:
        raise ValueError("Unknown material mode")
    descriptor = {
        "version": GROUP_VERSION, "session": path.name, "world": world, "revision": revision,
        "material_mode": material_mode, "frame": [list(row) for row in frame],
        "members": [dict(m, source_matrix=[list(row) for row in m["source_matrix"]]) for m in members],
    }
    with (path / "session.json").open("x", encoding="utf-8") as f:
        json.dump(descriptor, f, indent=1, allow_nan=False)
    return descriptor


def _is_matrix(value, bound=math.inf):
    return (isinstance(value, list) and len(value) == 4 and all(
        isinstance(row, list) and len(row) == 4 and
        all(type(x) in (int, float) and math.isfinite(x) and abs(x) <= bound for x in row) for row in value))


def _check_frame(frame):
    if not _is_matrix(frame, 1e6):
        raise ValueError("Invalid modelling frame")
    if (any(abs(frame[3][k]-v) > 1e-5 for k, v in enumerate((0, 0, 0, 1))) or
        any(abs(frame[i][2]-v) > 1e-5 for i, v in enumerate((0, 0, 1))) or
        any(abs(frame[2][i]) > 1e-5 for i in (0, 1)) or
        abs(frame[0][0]-frame[1][1]) > 1e-5 or abs(frame[0][1]+frame[1][0]) > 1e-5 or
        abs(frame[0][0]**2+frame[1][0]**2-1) > 1e-5):
        raise ValueError("Modelling frame must be a rigid horizontal rotation and translation")


def _check_current(root, world_id, revision):
    if not isinstance(revision, str) or not DIGEST.fullmatch(revision):
        raise ValueError("Invalid edit session revision")
    world = json.loads(read_bounded(root / "world.json", 1 << 20))
    if world.get("id") != world_id:
        raise ValueError("Edit session belongs to a different world")
    if read_bounded(root / "store" / "active", 256).strip() != revision:
        raise ValueError("Edit session is stale; reopen from the current revision before importing")


def _check_group(root, doc):
    if not canonical_uuid(doc.get("world")):
        raise ValueError("Invalid edit session identity")
    _check_current(root, doc["world"], doc.get("revision"))
    members = doc.get("members")
    if not isinstance(members, list) or not 2 <= len(members) <= MAX_MEMBERS:
        raise ValueError(f"A group session holds 2 to {MAX_MEMBERS} parts")
    keys = {"placement", "asset", "object", "source_matrix", "source_fingerprint", "session_signature"}
    seen = set()
    for m in members:
        if (not isinstance(m, dict) or set(m) != keys
                or not canonical_uuid(m["placement"]) or not canonical_uuid(m["asset"]) or m["placement"] in seen
                or not isinstance(m["object"], str) or not m["object"] or not _is_matrix(m["source_matrix"], 1e7)
                or any(not isinstance(m[k], str) or not DIGEST.fullmatch(m[k])
                       for k in ("source_fingerprint", "session_signature"))):
            raise ValueError("Invalid edit session member")
        seen.add(m["placement"])
    _check_frame(doc.get("frame"))
    if doc.get("material_mode") not in MATERIAL_MODES:
        raise ValueError("Invalid edit session material mode")


def load_descriptor(world_dir, edited_file):
    root = Path(world_dir).resolve()
    edited = Path(edited_file).resolve()
    parent = session_parent(root).resolve()
    if edited.name != "edit.blend" or edited.parent.parent != parent or not canonical_uuid(edited.parent.name):
        raise ValueError("Choose edit.blend in this world's studio_sessions folder")
    raw = read_bounded(edited.parent / "session.json", MAX_GROUP_DESCRIPTOR)
    doc = json.loads(raw)
    if not isinstance(doc, dict) or type(doc.get("version")) is not int or doc.get("session") != edited.parent.name:
        raise ValueError("Invalid edit session descriptor")
    if doc["version"] == GROUP_VERSION:
        _check_group(root, doc)
        if not edited.is_file():
            raise ValueError("Save the isolated Blender file before importing")
        return doc
    if doc["version"] != SESSION_VERSION or len(raw.encode("utf-8")) > MAX_DESCRIPTOR:
        raise ValueError("Invalid edit session descriptor")
    packet = doc.get("selection")
    if not isinstance(packet, dict) or set(packet) != {"version", "world", "revision", "placement", "asset"} or type(packet["version"]) is not int or packet["version"] != 1:
        raise ValueError("Invalid edit session selection")
    if any(not canonical_uuid(packet[key]) for key in ("world", "placement", "asset")):
        raise ValueError("Invalid edit session identity")
    _check_current(root, packet["world"], packet["revision"])
    if not _is_matrix(doc.get("source_matrix")):
        raise ValueError("Invalid edit session transform")
    if doc.get("edit_frame") is not None:
        _check_frame(doc["edit_frame"])
    h = doc.get("source_fingerprint")
    if not isinstance(h, str) or not DIGEST.fullmatch(h):
        raise ValueError("Invalid source fingerprint")
    if doc.setdefault("material_mode", "locked") not in MATERIAL_MODES:
        raise ValueError("Invalid edit session material mode")
    if not edited.is_file():
        raise ValueError("Save the isolated Blender file before importing")
    return doc


def stem(name):
    """Datablock name without Blender's ".001" copy suffix."""
    base, dot, tail = name.rpartition(".")
    return base if dot and len(tail) == 3 and tail.isdigit() else name


def _value(v, depth=0):
    if isinstance(v, float):
        return round(v, 5)
    if isinstance(v, (str, int, bool)) or v is None:
        return v
    if hasattr(v, "name") and hasattr(v, "users"):
        # A datablock is identified by its content, never its name: a session copy returns renamed "x.001".
        if hasattr(v, "nodes"):                             # node group: its graph
            return ("NodeTree", _tree(v, depth + 1))
        path = getattr(v, "filepath", "")
        if path:                                            # image: the file it shows
            import bpy
            return (type(v).__name__, os.path.normcase(os.path.abspath(bpy.path.abspath(path))))
        return (type(v).__name__, stem(v.name))
    try:
        return tuple(_value(x, depth) for x in v)
    except TypeError:
        return repr(v)


def _props(owner, skip=("rna_type", "name", "location", "width", "height", "dimensions", "select", "location_absolute"),
           depth=0):
    out = []
    for prop in owner.bl_rna.properties:
        key = prop.identifier
        if key in skip or prop.type == "COLLECTION" or (prop.type == "POINTER" and key not in ("image", "node_tree")):
            continue
        try:
            out.append((key, _value(getattr(owner, key), depth)))
        except AttributeError:
            continue
    return out


def _tree(tree, depth=0):
    """A node graph as plain data: node types and settings, values, ramps, curves, images, groups and links."""
    if depth > 8:
        return "nested too deeply"
    parts = []
    for n in sorted(tree.nodes, key=lambda n: n.name):
        sockets = [(s.identifier, _value(s.default_value, depth)) for s in n.inputs
                   if not s.is_linked and hasattr(s, "default_value")]
        if not len(n.inputs):                               # Value, RGB: the setting lives on the output
            sockets += [(s.identifier, _value(s.default_value, depth)) for s in n.outputs if hasattr(s, "default_value")]
        extra = []
        ramp = getattr(n, "color_ramp", None)
        if ramp is not None:
            extra.append((ramp.interpolation, [(_value(e.position), _value(e.color)) for e in ramp.elements]))
        mapping = getattr(n, "mapping", None)
        if mapping is not None and hasattr(mapping, "curves"):
            extra.append([[_value(p.location) for p in curve.points] for curve in mapping.curves])
        parts.append((n.bl_idname, n.name, _props(n, depth=depth), sockets, extra))
    parts.append(sorted((l.from_node.name, l.from_socket.identifier, l.to_node.name, l.to_socket.identifier)
                        for l in tree.links))
    return parts


def material_signature(mat):
    """Content hash of a material: viewport colour, blend settings, its WorldBuilder settings and its node graph.
    Two copies of the same material match; any edit in an isolated session changes it. Names of nodes are part of
    the graph (copies keep them); names of images and node groups are not."""
    if mat is None:
        return None
    parts = [("diffuse", _value(mat.diffuse_color)), ("blend", getattr(mat, "blend_method", "")),
             ("bobbin", _props(mat.bobbin)), ("use_nodes", mat.use_nodes)]
    tree = mat.node_tree if mat.use_nodes else None
    if tree is not None:
        parts.append(_tree(tree))
    return hashlib.sha256(repr(parts).encode()).hexdigest()
