"""WorldBuilder "Apply Studio edits" (store/studio_edits.json) in one fresh Blender process.

Run with --background --factory-startup --disable-autoexec --python-exit-code 1
--python tests/blender_studio_edits.py -- EMPTY_TEST_DIRECTORY [STUDIO_WORLD]
Uses generated objects only. With STUDIO_WORLD (a world where Studio just wrote store/studio_edits.json), the real
packet is also parsed with the same reader (read-only) to prove the C++ writer and Python reader agree.
"""
import json
import math
import sys
import uuid
from pathlib import Path

import bpy
from mathutils import Quaternion

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
args = sys.argv[sys.argv.index("--") + 1:]
world = Path(args[0]).resolve()
studio_world = Path(args[1]).resolve() if len(args) > 1 else None


def check(value, message):
    if not value:
        raise AssertionError(message)
    print("PASS:", message, flush=True)


import blender_addon  # noqa: E402
blender_addon.register()
from blender_addon.services.identity import ASSET, PLACEMENT  # noqa: E402
from blender_addon.services.scene import fingerprint  # noqa: E402
from blender_addon.services.studio_sync import read_edits  # noqa: E402
from blender_addon.operators.studio_sync import runtime_transform  # noqa: E402

check(not world.exists(), "test directory must be new")
(world / "store").mkdir(parents=True)
WORLD_ID, REVISION = str(uuid.uuid4()), "b" * 64
(world / "world.json").write_text(json.dumps({"id": WORLD_ID}))
(world / "store/active").write_text(REVISION)
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)


def placement(name, location, heading, scale, mesh=None):
    if mesh is None:
        bpy.ops.mesh.primitive_cube_add()
        obj = bpy.context.object
        obj.data[ASSET] = str(uuid.uuid4())
    else:
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
    obj.name = name
    obj.location = location
    obj.rotation_euler.z = heading
    obj.scale = (scale, scale, scale)
    obj[PLACEMENT] = str(uuid.uuid4())
    return obj


a = placement("Edited A", (125.5, -84.25, 12.0), 0.3, 1.5)
b = placement("Neighbour B", (150.0, -90.0, 12.0), 0.0, 1.0, a.data)  # shares A's mesh
c = placement("Locked C", (160.0, -95.0, 12.0), 0.0, 1.0)
c.hide_select = True
bpy.context.view_layer.update()
bpy.context.scene.bobbin_world.world_dir = str(world)
mesh_before = fingerprint(a.data, a)
blocks_before = (set(bpy.data.objects.keys()), set(bpy.data.meshes.keys()), set(bpy.data.materials.keys()))
b_matrix = b.matrix_world.copy()


def runtime_after(before, move=(2.0, 0.0, -1.5), heading_deg=30.0, scale=1.25):
    x, y, z, w = before["rotation_xyzw"]
    q = (Quaternion((0.0, 1.0, 0.0), math.radians(heading_deg)) @ Quaternion((w, x, y, z))).normalized()
    return {"runtime_m": [p + d for p, d in zip(before["runtime_m"], move)],
            "rotation_xyzw": [q.x, q.y, q.z, q.w], "scale": before["scale"] * scale}


def write(edits, **override):
    packet = {"version": 1, "kind": "studio_transform_edits", "world": WORLD_ID, "revision": REVISION, "edits": edits}
    packet.update(override)
    (world / "store/studio_edits.json").write_text(json.dumps(packet))


def edit(obj, after=None):
    before = runtime_transform(obj)
    return {"placement": obj[PLACEMENT], "asset": obj.data[ASSET], "before": before, "after": after or runtime_after(before)}


def refused(message, edits, **override):
    snapshot = {o.name: o.matrix_world.copy() for o in bpy.data.objects}
    write(edits, **override)
    result = bpy.ops.bobbin.apply_studio_edits()
    check(result == {"CANCELLED"}, "refused: " + message)
    check(all(o.matrix_world == snapshot[o.name] for o in bpy.data.objects), "nothing moved after refusal: " + message)


# ---- refusals first (nothing may change) ------------------------------------------------------------------------
good = edit(a)
refused("stale revision", [good], revision="c" * 64)
refused("another world", [good], world=str(uuid.uuid4()))
refused("unknown protocol version", [good], version=2)
refused("extra packet key", [good], command="rm -rf /")
refused("duplicate placement", [good, good])
refused("non-unit rotation", [dict(good, after=dict(good["after"], rotation_xyzw=[0, 0, 0, 2]))])
refused("zero scale", [dict(good, after=dict(good["after"], scale=0))])
refused("non-finite position", [dict(good, after=dict(good["after"], runtime_m=[float("nan"), 0, 0]))])
refused("wrong asset", [dict(good, asset=str(uuid.uuid4()))])
refused("unknown placement", [dict(good, placement=str(uuid.uuid4()))])
refused("all or nothing: one locked object", [good, edit(c)])
moved_in_blender = dict(good, before=runtime_after(good["before"], move=(0.5, 0, 0), heading_deg=0, scale=1))
refused("object moved in Blender since the revision", [moved_in_blender])

# ---- apply --------------------------------------------------------------------------------------------------
for o in bpy.context.selected_objects:
    o.select_set(False)
b.select_set(True)
write([good])
check(bpy.ops.bobbin.apply_studio_edits() == {"FINISHED"}, "apply operator succeeds")
check(tuple(round(v, 4) for v in a.location) == (127.5, -82.75, 12.0),
      "position follows the runtime move in authoring axes (runtime +X, -Z north -> authoring +X, +Y)")
check(abs(a.matrix_world.to_euler().z - (0.3 + math.radians(30))) < 1e-5, "runtime heading +30 deg = authoring Z +30 deg")
check(all(abs(s - 1.875) < 1e-5 for s in a.matrix_world.to_scale()), "uniform scale 1.5 x 1.25")
now = runtime_transform(a)
check(max(abs(x - y) for x, y in zip(now["runtime_m"], good["after"]["runtime_m"])) < 1e-4, "runtime position round-trips")
check(b.matrix_world == b_matrix, "the neighbour sharing the mesh did not move")
check(list(bpy.context.selected_objects) == [a] and bpy.context.view_layer.objects.active == a,
      "only the edited object is selected and active (ready for Publish Selected)")
check(fingerprint(a.data, a) == mesh_before, "mesh data unchanged (transform edits never re-export geometry)")
check((set(bpy.data.objects.keys()), set(bpy.data.meshes.keys()), set(bpy.data.materials.keys())) == blocks_before,
      "no datablocks created or removed")
check("UNDO" in bpy.types.BOBBIN_OT_apply_studio_edits.bl_options, "operator is undoable")
refused("re-applying the same packet (the object no longer sits at 'before')", [good])

if studio_world:
    real = read_edits(studio_world)
    check(len(real["edits"]) >= 1, f"real Studio packet parses: {len(real['edits'])} edit(s), revision {real['revision'][:12]}")
print("PASS: Studio edits test")
