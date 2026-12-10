"""Three fresh Blender processes: export, edit/bootstrap, import/apply.

Run with --background --factory-startup --disable-autoexec --python-exit-code 1
--python tests/blender_studio_sessions.py -- PHASE EMPTY_TEST_DIRECTORY.
Uses generated geometry only; never opens a user's world or saves preferences.
"""
import json
import sys
import uuid
from pathlib import Path
from unittest.mock import patch

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
phase, directory = sys.argv[sys.argv.index("--") + 1:]
world = Path(directory).resolve()


def check(value, message):
    if not value:
        raise AssertionError(message)
    print("PASS:", message, flush=True)


if phase == "edit":
    session = next((world / "studio_sessions").iterdir())
    from blender_addon.services import studio_session_bootstrap
    sys.argv = [sys.argv[0], "--", str(session)]
    studio_session_bootstrap.main()
    obj = bpy.data.objects["BM_EDITABLE"]
    check(tuple(obj.location) == (0, 0, 0), "isolated editable has local origin")
    coords=[v.co for v in obj.data.vertices]
    check(abs(min(v.z for v in coords))<1e-4 and
          abs(min(v.x for v in coords)+max(v.x for v in coords))<1e-4,
          "offset mesh centred with base on modelling ground")
    check(all(abs(abs(v.x)-1)<1e-4 and abs(abs(v.y)-1)<1e-4 for v in coords),
          "rotated footprint aligned to modelling axes")
    guide = bpy.data.objects["BM_GREEN_ENVELOPE_REFERENCE"]
    check(guide.hide_select and guide.hide_render, "guide is locked and hidden from rendering")
    obj.data.vertices[0].co.z += 0.25
    obj.data.update()
    bpy.ops.wm.save_as_mainfile(filepath=str(session / "edit.blend"))
else:
    import blender_addon
    blender_addon.register()
    from blender_addon.services.identity import ASSET, PLACEMENT
    from blender_addon.services.scene import fingerprint
    if phase == "export":
        check(not world.exists(), "test directory must be new")
        (world / "store").mkdir(parents=True)
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.ops.mesh.primitive_cube_add()
        original = bpy.context.object
        original.name = "Studio original"
        original.data.transform(Matrix.Translation((100,50,10)) @ Matrix.Rotation(0.41,4,'Z'))
        original.location = (125.5, -84.25, 12.0)
        original.rotation_euler.z = 0.3
        original.scale = (1.5, 1.5, 1.5)
        original[PLACEMENT] = str(uuid.uuid4())
        original.data[ASSET] = str(uuid.uuid4())
        original.data.bobbin.collision = "box"
        original.data.bobbin.lod_enabled = True
        original.data.bobbin.cast_shadow = False
        material = bpy.data.materials.new("Studio fixture material")
        material["bobbin_material_id"] = str(uuid.uuid4())
        original.data.materials.append(material)
        neighbour = bpy.data.objects.new("Shared neighbour", original.data)
        bpy.context.collection.objects.link(neighbour)
        neighbour.location = (150, -90, 12)
        neighbour[PLACEMENT] = str(uuid.uuid4())
        bpy.context.view_layer.update()
        packet = dict(version=1, world=str(uuid.uuid4()), revision="a" * 64,
                      placement=original[PLACEMENT], asset=original.data[ASSET])
        (world / "world.json").write_text(json.dumps({"id": packet["world"]}))
        (world / "store/active").write_text(packet["revision"])
        (world / "store/studio_selection.json").write_text(json.dumps(packet))
        bpy.context.scene.bobbin_world.world_dir = str(world)
        before = fingerprint(original.data, original)
        objects_before = set(bpy.data.objects.keys())
        # Suppress only the interactive launch. The next process executes the actual bootstrap.
        with patch("blender_addon.operators.studio_sessions.subprocess.Popen") as launch:
            check(bpy.ops.bobbin.open_studio_session() == {"FINISHED"}, "export operator succeeds")
            check(launch.call_count == 1, "one separate Blender launch requested")
            check("--disable-autoexec" in launch.call_args.args[0], "launch disables project scripts")
        check(set(bpy.data.objects.keys()) == objects_before, "temporary source objects cleaned up")
        check(fingerprint(original.data, original) == before, "export preserves source geometry")
        check(original.data == neighbour.data, "export preserves shared mesh")
        bpy.ops.wm.save_as_mainfile(filepath=str(world / "original.blend"))
    elif phase == "import":
        bpy.ops.wm.open_mainfile(filepath=str(world / "original.blend"))
        original = bpy.data.objects["Studio original"]
        neighbour = bpy.data.objects["Shared neighbour"]
        old_mesh = original.data
        old_matrix = original.matrix_world.copy()
        old_collections = tuple(original.users_collection)
        old_id, old_asset = original[PLACEMENT], old_mesh[ASSET]
        old_material_id = old_mesh.materials[0]["bobbin_material_id"]
        old_fp = fingerprint(old_mesh, original)
        session = next((world / "studio_sessions").iterdir())
        check(bpy.ops.bobbin.import_studio_preview(filepath=str(session / "edit.blend")) == {"FINISHED"},
              "import real edited blend as preview")
        preview = bpy.context.active_object
        check(preview.bobbin.role == "REFERENCE" and preview.hide_render, "preview is non-publishing reference")
        check(PLACEMENT not in preview and ASSET not in preview.data, "preview does not duplicate authoritative IDs")
        check(original.data == old_mesh and fingerprint(old_mesh, original) == old_fp, "preview leaves original intact")
        check(list(preview.data.materials) == list(old_mesh.materials), "preview uses the original material (V1.5)")
        check(not [m for m in bpy.data.materials if m.name.startswith("Studio fixture material.")],
              "no session material copies left (V1.5)")
        preview.location.x += 1
        bpy.context.view_layer.update()
        check(bpy.ops.bobbin.apply_studio_preview() == {"CANCELLED"}, "moved preview refused")
        preview.matrix_world = old_matrix
        bpy.context.view_layer.update()
        check(bpy.ops.bobbin.apply_studio_preview() == {"FINISHED"}, "apply real edited mesh")
        check(original[PLACEMENT] == old_id and original.matrix_world == old_matrix, "placement ID and transform preserved")
        check(tuple(original.users_collection) == old_collections, "collection membership preserved")
        check(original.data[ASSET] != old_asset, "edited instance gets unique asset identity")
        check(list(original.data.materials) == list(old_mesh.materials),
              "edited asset uses the original material datablocks, not session copies")
        check(neighbour.data == old_mesh and old_mesh[ASSET] == old_asset, "shared neighbour retains original asset")
        check(old_mesh.materials[0]["bobbin_material_id"] == old_material_id, "neighbour material identity preserved")
        check(original.data.bobbin.collision == "box" and original.data.bobbin.lod_enabled
              and not original.data.bobbin.cast_shadow, "collision, LOD and shadow settings preserved")
        check(fingerprint(old_mesh, neighbour) == old_fp and old_mesh.use_fake_user, "old geometry retained for recovery")
        check(fingerprint(original.data, original) != old_fp, "geometry edit survives round trip")
        for i,(before_v,after_v) in enumerate(zip(old_mesh.vertices,original.data.vertices)):
            expected=before_v.co+Vector((0,0,.25 if i==0 else 0))
            check((after_v.co-expected).length<1e-4, "inverse modelling frame restores source coordinates")
        check((world / "store/active").read_text() == "a" * 64, "no implicit publication")
        bpy.ops.wm.save_as_mainfile(filepath=str(world / "result.blend"))
    else:
        raise ValueError("Unknown phase")
print("PASS: Studio Blender phase", phase)
