"""Multipart isolated session on real geometry of a COPIED world: nothing is saved to its .blend or published.

    scripts/windows/Run-BlenderTest.ps1 -Test tests/blender_studio_group_real.py PHASE WORLD BLEND ID,ID[,ID...]

  export  open the authoring scene, write a Studio group packet, Select Studio entity, open one isolated session
  edit    the session bootstrap in a fresh Blender: raise the last listed part by 1 m; save edit.blend
  import  fresh authoring scene: only the raised part previews (the others compare unchanged), apply, verify
"""
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PHASE, WORLD, BLEND, IDS = sys.argv[sys.argv.index("--") + 1:][:4]
WORLD, BLEND, IDS = Path(WORLD).resolve(), Path(BLEND).resolve(), IDS.split(",")
STATE = WORLD / "studio_sessions" / "group_real.json"
RAISE_M = 1.0


def check(value, message):
    if not value:
        raise AssertionError(message)
    print("PASS:", message, flush=True)


assert (WORLD / "BOBBINMILL_TEST_COPY").exists(), "use a disposable copy of the world"

if PHASE == "edit":
    session = Path(json.loads(STATE.read_text())["session"])
    from blender_addon.services import studio_session_bootstrap
    sys.argv = [sys.argv[0], "--", str(session)]
    studio_session_bootstrap.main()
    parts = {o["studio_member"]: o for o in bpy.context.scene.objects if o.get("studio_member")}
    check(set(parts) == set(IDS), f"all {len(IDS)} real parts in one session")
    corners = [v.co for o in parts.values() for v in o.data.vertices]
    lo = [min(c[k] for c in corners) for k in range(3)]
    hi = [max(c[k] for c in corners) for k in range(3)]
    check(abs(lo[2]) < 1e-2 and abs(lo[0] + hi[0]) < 1e-2 and abs(lo[1] + hi[1]) < 1e-2,
          f"building centred with base on Z=0 ({hi[0] - lo[0]:.1f} x {hi[1] - lo[1]:.1f} x {hi[2]:.1f} m)")
    guides = sorted(o.name for o in bpy.context.scene.objects if o.get("studio_reference"))
    check("BM_GREEN_ENVELOPE_REFERENCE" in guides and "BM_GREEN_FOOTPRINT_REFERENCE" in guides, f"guides: {guides}")
    parts[IDS[-1]].location.z += RAISE_M
    bpy.ops.wm.save_as_mainfile(filepath=str(session / "edit.blend"))
    print("PASS: real group session phase edit")
    sys.exit(0)

os.environ.setdefault("BOBBIN_ENGINE_DIR", str(ROOT))
if PHASE == "light":      # a small copy holding only these parts, for machines without room for the whole scene
    import blender_addon  # noqa: E402
    blender_addon.register()
    source = BLEND.stat()
    names = json.loads((WORLD / "source" / "worldbuilder" / "names.json").read_text(encoding="utf-8"))["placements"]
    wanted = [names[i]["name"] for i in IDS]
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    with bpy.data.libraries.load(str(BLEND), link=False) as (available, incoming):
        incoming.objects = [n for n in wanted if n in available.objects]
    for obj in incoming.objects:
        bpy.context.scene.collection.objects.link(obj)
    check([o.get("bobbin_placement_id") for o in incoming.objects] == IDS, "appended the real parts: " + ", ".join(wanted))
    target = WORLD / "studio_sessions" / "group_real_light.blend"
    target.parent.mkdir(exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(target), copy=True)
    check((BLEND.stat().st_mtime_ns, BLEND.stat().st_size) == (source.st_mtime_ns, source.st_size),
          "review scene untouched")
    sys.exit(0)
before_file = BLEND.stat()
bpy.ops.wm.open_mainfile(filepath=str(BLEND), load_ui=False)
import blender_addon  # noqa: E402
blender_addon.register()
from blender_addon.services import source_status  # noqa: E402
from blender_addon.services.identity import ASSET, PLACEMENT  # noqa: E402
bpy.context.scene.bobbin_world.world_dir = str(WORLD)
head = (WORLD / "store" / "active").read_text().strip()
found = {o.get(PLACEMENT): o for o in bpy.context.view_layer.objects if o.get(PLACEMENT) in IDS}
check(len(found) == len(IDS), "every part is loaded in the authoring scene: " + ", ".join(o.name for o in found.values()))
objects = [found[i] for i in IDS]

if PHASE == "export":
    world = json.loads((WORLD / "world.json").read_text())
    (WORLD / "store" / "studio_selection.json").write_text(json.dumps(
        {"version": 2, "world": world["id"], "revision": head,
         "placements": [{"placement": o[PLACEMENT], "asset": o.data[ASSET]} for o in objects]}))
    check(bpy.ops.bobbin.select_studio_entity() == {"FINISHED"}, "Select Studio entity selects the whole building")
    existing = set((WORLD / "studio_sessions").glob("*"))
    with patch("blender_addon.operators.studio_sessions.subprocess.Popen") as launch:
        check(bpy.ops.bobbin.open_studio_session(allow_materials=True) == {"FINISHED"}, "isolated session exported")
        check(launch.call_count == 1, "one separate Blender requested")
    session, = set((WORLD / "studio_sessions").glob("*")) - existing
    STATE.write_text(json.dumps({"session": str(session)}))
elif PHASE == "import":
    session = Path(json.loads(STATE.read_text())["session"])
    old = {o[PLACEMENT]: (o.data, o.data[ASSET], o.matrix_world.copy(),
                          [o.matrix_world @ v.co for v in o.data.vertices]) for o in objects}
    check(bpy.ops.bobbin.import_studio_preview(filepath=str(session / "edit.blend")) == {"FINISHED"}, "preview imported")
    previews = [o for o in bpy.context.scene.objects if o.get("studio_session") == session.name]
    check([p["studio_original"] for p in previews] == [IDS[-1]],
          "only the raised part previews; the others compare unchanged on real geometry")
    bpy.context.view_layer.update()
    shown, was = previews[0], old[IDS[-1]][3]
    error = max((shown.matrix_world @ v.co - w - Vector((0, 0, RAISE_M))).length for v, w in zip(shown.data.vertices, was))
    check(len(shown.data.vertices) == len(was) and error < 2e-3,
          f"raised part returns to its geographic position (max error {error * 1000:.3f} mm, {len(was)} vertices)")
    check(bpy.ops.bobbin.apply_studio_preview() == {"FINISHED"}, "applied to the original placement")
    changed = found[IDS[-1]]
    check(changed.data[ASSET] != old[IDS[-1]][1] and changed.matrix_world == old[IDS[-1]][2], "new asset, same transform")
    check(all(found[i].data is old[i][0] for i in IDS[:-1]), "other parts keep their meshes and assets")
    check(list(bpy.context.selected_objects) == [changed], "only the changed part is selected for publishing")
    statuses = source_status.status(bpy.context, objects)[2]
    check(statuses[changed.name] == "new asset", f"source vs published: {statuses}")
else:
    raise ValueError(PHASE)

after_file = BLEND.stat()
check((after_file.st_mtime_ns, after_file.st_size) == (before_file.st_mtime_ns, before_file.st_size)
      and (WORLD / "store" / "active").read_text().strip() == head, "authoring .blend untouched; nothing published")
print("PASS: real group session phase", PHASE)
