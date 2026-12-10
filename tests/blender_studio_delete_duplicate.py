"""Studio's staged delete and copy, applied by WorldBuilder and published with Publish Selected, on a new world.

    scripts/windows/Run-BlenderTest.ps1 -Test <this> NEW_WORLD_FOLDER
    scripts/windows/Run-BlenderTest.ps1 -Test <this> WORLD_COPY apply    # after tests/studio_delete_duplicate.py
"""
import json
from pathlib import Path
import sys

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
WORLD = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
import blender_addon  # noqa: E402

blender_addon.register()
from blender_addon.services import scene as scenesvc  # noqa: E402
from blender_addon.services import tasks  # noqa: E402
from blender_addon.services.identity import PLACEMENT  # noqa: E402


def check(value, message):
    if not value:
        raise AssertionError(message)
    print("PASS:", message, flush=True)


def publish(**kw):
    assert bpy.ops.bobbin.publish(**kw) == {"FINISHED"}
    task = tasks.current()
    tasks.run_until_idle(900)
    check(task.state == "done", f"published {kw.get('scope')}")
    head = (WORLD / "store" / "active").read_text(encoding="utf-8").strip()
    revision = json.loads((WORLD / "store" / "revisions" / head).read_bytes())
    return head, {p["id"]: p for p in revision["placements"]}


def entry(op, placement, record, move=None):
    before = {k: record[k] for k in ("runtime_m", "rotation_xyzw", "scale")}
    out = {"op": op, "placement": placement, "asset": record["asset"], "before": before}
    if move:
        out["after"] = dict(before, runtime_m=[a + b for a, b in zip(before["runtime_m"], move)])
    return out


def send(head, edits):
    world = json.loads((WORLD / "world.json").read_text(encoding="utf-8"))["id"]
    (WORLD / "store" / "studio_edits.json").write_text(json.dumps(
        {"version": 2, "kind": "studio_transform_edits", "world": world, "revision": head, "edits": edits}),
        encoding="utf-8")


if sys.argv[-1] == "apply":      # end to end: what Studio itself sent, applied and published
    bpy.ops.wm.open_mainfile(filepath=str(WORLD / "scene.blend"))
    bpy.context.scene.bobbin_world.world_dir = str(WORLD)
    bpy.context.scene.bobbin_world.wait_for_ack = False
    names = json.loads((WORLD / "source" / "worldbuilder" / "names.json").read_text(encoding="utf-8"))["placements"]
    ids = {entry["name"]: pid for pid, entry in names.items()}
    head = (WORLD / "store" / "active").read_text(encoding="utf-8").strip()
    old = {p["id"]: p for p in json.loads((WORLD / "store" / "revisions" / head).read_bytes())["placements"]}
    check(bpy.ops.bobbin.apply_studio_edits() == {"FINISHED"}, "Studio's own packet applies")
    _, new = publish(scope="SELECTED", mode="DELTA")
    b, added = old[ids["Cube B"]], [p for pid, p in new.items() if pid not in old]
    check(ids["Cube C"] not in new and ids["Cube D"] in new, "Studio's deletion published, nothing else removed")
    check(len(added) == 1 and added[0]["asset"] == b["asset"] and
          abs(added[0]["runtime_m"][2] - b["runtime_m"][2] - 4) < 1e-3 and new[ids["Cube B"]] == b,
          "Studio's copy published 4 m from the unchanged original")
    sys.exit(0)

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
assert bpy.ops.bobbin.new_world(directory=str(WORLD), origin_e=383000, origin_n=397500) == {"FINISHED"}
bpy.context.scene.bobbin_world.world_dir = str(WORLD)
bpy.context.scene.bobbin_world.wait_for_ack = False
cubes = {}
for i, name in enumerate("ABCD"):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(i * 4, 10, 0.5))
    cubes[name] = bpy.context.object
    cubes[name].name = f"Cube {name}"
    cubes[name].data.materials.append(scenesvc.ensure_library_material("concrete", str(ROOT)))
bpy.ops.object.select_all(action="SELECT")
assert bpy.ops.bobbin.identify() == {"FINISHED"}
ids = {name: o[PLACEMENT] for name, o in cubes.items()}
head, placed = publish(scope="ALL", mode="SCENE")

# Delete From World by hand on D: an unapproved, unrelated pending deletion
bpy.ops.object.select_all(action="DESELECT")
cubes["D"].select_set(True)
assert bpy.ops.bobbin.delete_from_world("EXEC_DEFAULT") == {"FINISHED"}

send(head, [entry("delete", ids["A"], placed[ids["A"]]),
            entry("duplicate", ids["B"], placed[ids["B"]], move=[0, 0, 6]),
            entry("transform", ids["C"], placed[ids["C"]], move=[0, 2, 0])])
check(bpy.ops.bobbin.apply_studio_edits() == {"FINISHED"}, "delete, copy and move applied together")
check("Cube A" not in bpy.data.objects, "the deleted object is gone from the scene")
copies = [o for o in bpy.context.scene.objects if o.type == "MESH" and o.get(PLACEMENT) not in ids.values()]
check(len(copies) == 1 and copies[0].data == bpy.data.objects["Cube B"].data, "the copy shares the mesh, new identity")
check(abs(bpy.data.objects["Cube B"].location.y - 10) < 1e-5 and abs(copies[0].location.y - 4) < 1e-5,
      "the original stays, the copy is where Studio put it")
copy_id = copies[0][PLACEMENT]
check(set(o.get(PLACEMENT) for o in bpy.context.selected_objects) == {ids["C"], copy_id}, "moved and copied selected")
from blender_addon.services import mcp_inbox  # noqa: E402
try:
    mcp_inbox.handle(bpy.context, WORLD, "publish_selected", {"placements": [ids["C"], copy_id]})
    refused = False
except ValueError as exc:
    refused = "deletion" in str(exc)
check(refused, "an engine MCP publish that does not name the pending Studio deletion is refused")
head, after = publish(scope="SELECTED", mode="DELTA")
check(ids["A"] not in after and copy_id in after and ids["B"] in after, "published: A gone, copy added, B kept")
check(ids["D"] in after, "the unrelated pending deletion is not swept in")
check(abs(after[ids["C"]]["runtime_m"][1] - placed[ids["C"]]["runtime_m"][1] - 2) < 1e-4, "the move published")
check([s.target for s in bpy.context.scene.bobbin_world.deletions] == [ids["D"]], "only D is still pending")

send(head, [entry("delete", copy_id, after[copy_id])])
check(bpy.ops.bobbin.apply_studio_edits() == {"FINISHED"} and not bpy.context.selected_objects,
      "a deletion on its own applies")
_, last = publish(scope="SELECTED", mode="DELTA")
check(copy_id not in last and ids["D"] in last and len(last) == len(after) - 1, "and publishes with nothing selected")
bpy.ops.wm.save_as_mainfile(filepath=str(WORLD / "scene.blend"), copy=True)
