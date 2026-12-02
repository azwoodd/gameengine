"""V1.4 brief §27: replace a generated building with an authored one, in Blender 5.3. Isolated profile:

    BLENDER_USER_CONFIG=/tmp/wx/config BLENDER_USER_SCRIPTS=/tmp/wx/scripts BLENDER_USER_EXTENSIONS=/tmp/wx/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_building_replace.py -- \
        --zip dist/WorldBuilder_V1.4.zip

A generated building (a placement in the base source manifest, as geographic generation writes it) is published.
Replace Building with an authored building turns the generated one into a wireframe reference, links the two, and
queues a tombstone; a delta removes the generated building and adds the authored one; a later full snapshot still
leaves it out of the base; turning the reference back into a normal object is refused at publish (never both);
Restore Generated Building undoes it and the next delta brings it back; loading a chunk shows a replaced
building as a reference.
"""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

import addon_utils
import bpy

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.4.zip"
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
T0 = time.time()
WORLD_ID = "1e2f3a4b-5c6d-4e7f-8a9b-0c1d2e3f4a5b"


def ok(m):
    print(f"[{time.time() - T0:7.1f}s] PASS {m}", flush=True)


def select(objs, active):
    for o in bpy.context.scene.objects:
        o.select_set(o in objs)
    bpy.context.view_layer.objects.active = active


def op(fn, expect="FINISHED", **kw):
    try:
        r = fn(**kw)
    except RuntimeError as error:
        assert expect == "CANCELLED", str(error)
        return str(error)
    assert r == {expect}, r
    return ""


def box(name, location, size):
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    o = bpy.context.active_object
    o.name = o.data.name = name
    o.scale = size
    bpy.ops.object.transform_apply(scale=True)
    o.data.materials.append(sys.modules[MODULE].services.scene.ensure_library_material(
        "grass" if name == "ground" else "brick", str(ROOT)))
    return o


def main():
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "isolated profile required"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    assert addon_utils.check(MODULE) == (True, True)
    addon = sys.modules[MODULE]
    S = addon.services
    tmp = Path(tempfile.mkdtemp(prefix="wb-replace-"))
    try:
        world = tmp / "replacement world"
        world.mkdir()
        (world / "world.json").write_text(json.dumps({
            "version": 1, "id": WORLD_ID, "crs": "EPSG:27700", "origin_e": 383000, "origin_n": 397500, "h0": 22.0,
            "chunk_m": 250, "cell_m": 125, "buffer_m": 25}), encoding="utf-8")
        prefs = bpy.context.preferences.addons[MODULE].preferences
        prefs.engine_dir, prefs.ack_timeout = str(ROOT), 1.0
        scene = bpy.context.scene
        scene.bobbin_world.world_dir = str(world)
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)

        def publish(mode):
            for o in scene.objects:
                o.select_set(o.type == "MESH" and o.bobbin.role == "NONE")
            bpy.context.view_layer.objects.active = next(o for o in scene.objects if o.select_get())
            op(bpy.ops.bobbin.identify)
            op(bpy.ops.bobbin.publish, scope="ALL", mode=mode)
            S.tasks.run_until_idle(1800)
            assert S.publish.last["status"] == "published", S.publish.last.get("message")
            index = S.world.read_index(str(world), S.world.active(str(world)))
            return {p["id"] for p in index["placements"]}

        # 1. a generated building, published, and its manifest made the generated base (as generation writes it)
        ground = box("ground", (0, 0, -0.5), (60, 60, 1))
        gen = box("generated mill", (5, 5, 6), (12, 8, 12))
        gen["bobbin_record_id"] = "osm-way-123456"
        published = publish("FULL")
        pid = gen[S.identity.PLACEMENT]
        assert pid in published
        shutil.copyfile(world / "source" / "worldbuilder.manifest.json", world / "source" / "manifest.json")
        ok(f"generated building published ({len(published)} placements) and recorded in the base manifest")

        # 2. replace it with an authored building (two objects)
        body = box("mill body", (5, 5, 6.5), (11.6, 7.6, 13))
        roof = box("mill roof", (5, 5, 13.3), (12.2, 8.2, 0.6))
        select([body], body)
        msg = op(bpy.ops.bobbin.building_replace, expect="CANCELLED")
        assert "generated building" in msg, msg                     # an authored object is not a generated one
        select([gen], gen)
        msg = op(bpy.ops.bobbin.building_replace, expect="CANCELLED")
        assert "finished building" in msg, msg                      # nothing selected to replace it with
        select([gen, body, roof], gen)
        op(bpy.ops.bobbin.building_replace)
        assert gen.bobbin.role == "REFERENCE" and gen.display_type == "WIRE" and gen.hide_render
        by = json.loads(gen["bobbin_replaced_by"])
        assert sorted(by) == sorted([body[S.identity.PLACEMENT], roof[S.identity.PLACEMENT]]), by
        assert body["bobbin_replaces"] == pid and roof["bobbin_replaces"] == pid
        reg = json.loads((world / "source/worldbuilder/replacements.json").read_text(encoding="utf-8"))
        assert reg["replaced"][pid]["record"] == "osm-way-123456" and reg["replaced"][pid]["by"] == sorted(by), reg
        stones = [s for s in scene.bobbin_world.deletions if s.target == pid]
        assert len(stones) == 1 and stones[0].kind == "placement", list(scene.bobbin_world.deletions)
        ok("Replace Building: generated building is a wireframe reference, linked to its 2 replacement objects; "
           "registry written; tombstone queued")

        # 3. a delta removes the generated building and adds the authored one
        published = publish("DELTA")
        assert pid not in published and set(by) <= published, (pid in published, set(by) - published)
        assert not any(s.target == pid for s in scene.bobbin_world.deletions)
        ok("delta: generated building removed, authored building published (never both)")

        # 4. a full snapshot leaves the generated building out of the base
        published = publish("FULL")
        assert pid not in published and set(by) <= published
        doc = json.loads((world / "source" / "worldbuilder.manifest.json").read_text(encoding="utf-8"))
        assert pid not in {p["id"] for p in doc["placements"]}
        assert all(pid not in members for members in doc["collections"].values())
        ok("full snapshot: the base manifest's generated building is left out")

        # 5. turning the reference back into a normal object is refused at publish
        gen.bobbin.role = "NONE"
        for o in scene.objects:
            o.select_set(o.type == "MESH")
        op(bpy.ops.bobbin.identify)
        msg = op(bpy.ops.bobbin.publish, expect="CANCELLED", scope="ALL", mode="DELTA")
        last = S.publish.last
        text = msg + " " + json.dumps(last, default=str)
        assert "both would be published" in text, text[:600]
        gen.bobbin.role = "REFERENCE"
        ok("refused: the generated building made a normal object again while it is replaced")

        # 6. restore: the generated building comes back with the next delta
        select([roof], roof)                                         # from a replacement object
        op(bpy.ops.bobbin.building_restore)
        assert gen.bobbin.role == "NONE" and gen.display_type == "TEXTURED" and "bobbin_replaced_by" not in gen
        assert "bobbin_replaces" not in body and "bobbin_replaces" not in roof
        reg = json.loads((world / "source/worldbuilder/replacements.json").read_text(encoding="utf-8"))
        assert reg["replaced"] == {}, reg
        published = publish("DELTA")
        assert pid in published, "generated building not restored"
        select([body], body)
        msg = op(bpy.ops.bobbin.building_restore, expect="CANCELLED")
        assert "not part of a building replacement" in msg, msg
        ok("Restore Generated Building: registry cleared, links removed, the next delta publishes it again")

        # 7. a chunk record that was replaced loads as a wireframe reference
        chunk = world / "source" / "chunks" / "c_0_0"
        chunk.mkdir(parents=True)
        select([ground], ground)
        bpy.ops.export_scene.gltf(filepath=str(chunk / "house.glb"), export_format="GLB", use_selection=True)
        house = {"id": "2a3b4c5d-6e7f-4a8b-9c0d-1e2f3a4b5c6d", "glb": "chunks/c_0_0/house.glb", "materials": []}
        recs = [{"id": f"rec-{k}", "kind": "building", "asset": house,
                 "placement": {"id": f"{k}0000000-0000-4000-8000-000000000000", "asset": house["id"],
                               "position_m": [100.0 + 20 * k, 0, 0], "rotation_xyzw": [0, 0, 0, 1], "scale": 1}}
                for k in (1, 2)]
        (chunk / "chunk.json").write_text(json.dumps({"status": "complete", "records": recs}), encoding="utf-8")
        RP = S.replacements
        RP.save(str(world), RP.add(RP.load(str(world)), recs[0]["placement"]["id"], "house 1", "rec-1", ["x"]))
        task = S.tasks.StepTask("chunk", lambda t: S.scene.load_chunk_steps(t, scene, str(world), {"id": WORLD_ID},
                                                                             0, 0, str(ROOT)))
        while task.running:
            task.step()
        assert task.state == "done", task.message
        loaded = {o[S.identity.PLACEMENT]: o for o in bpy.data.objects if o.get("bobbin_chunk") is not None and list(o["bobbin_chunk"]) == [0, 0]}
        a, b = loaded[recs[0]["placement"]["id"]], loaded[recs[1]["placement"]["id"]]
        assert a.bobbin.role == "REFERENCE" and a.display_type == "WIRE" and json.loads(a["bobbin_replaced_by"]) == ["x"]
        assert b.bobbin.role == "NONE" and b.display_type != "WIRE"
        ok("chunk load: the replaced record loads as a wireframe reference, the other as a normal building")
        ok(f"building replacement test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
