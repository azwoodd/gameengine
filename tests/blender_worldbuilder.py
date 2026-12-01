"""WorldBuilder V1 extension test. Run in a fresh, isolated Blender profile:

    BLENDER_USER_CONFIG=/tmp/wb/config BLENDER_USER_SCRIPTS=/tmp/wb/scripts BLENDER_USER_EXTENSIONS=/tmp/wb/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_worldbuilder.py -- \
        --zip dist/WorldBuilder_V1.4.zip [--castlefield] [--runtime]

The test installs the built ZIP into the profile's user_default repository, enables it, points the preferences at
this repository as the engine and at a temporary world (never worlds/castlefield itself), then:
  * builds objects sharing one mesh plus a custom-PBR mesh, interiors (2 rooms, 3 portals, door, hinge), a spawn;
  * full publish -> new active revision (verified again by the native bobbin_probe when it is built);
  * transform-only publish -> a placement-only delta and 0 new stored objects;
  * corrupt texture -> compile failure (exit 6), previous revision still active;
  * cancel through the cancel file -> exit 5, active unchanged;
  * rollback -> active == the earlier revision; re-publish after rollback;
  * --castlefield: on a temporary copy of worlds/castlefield (sources + store), worker refusal for a complete chunk,
    real generation of a removed chunk, cancelled generation, chunk load (placements, shared meshes, collection),
    and a transform-only collection delta that stores 0 new objects;
  * --runtime: launches the real runtime headless and waits for store/runtime_ack.json.
"""
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

import addon_utils
import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.4.zip"
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
WORLD_ID = "5f1e2d3c-4b5a-4968-8776-655443322110"
T0 = time.time()


def log(message):
    print(f"[{time.time() - T0:7.1f}s] {message}", flush=True)


def ok(message):
    log("PASS " + message)


def op(_op, **kwargs):
    group, fn = _op.split(".")
    result = getattr(getattr(bpy.ops, group), fn)(**kwargs)
    assert result == {"FINISHED"}, f"bpy.ops.{_op}({kwargs}) returned {result}"
    return result


def expect_cancel(_op, **kwargs):
    """The operator must refuse (CANCELLED, or the RuntimeError Blender raises for an ERROR report)."""
    group, fn = _op.split(".")
    try:
        result = getattr(getattr(bpy.ops, group), fn)(**kwargs)
    except RuntimeError as error:
        return str(error)
    assert result == {"CANCELLED"}, f"bpy.ops.{_op} should have been refused, returned {result}"
    return ""


def select(*objects, active=None):
    for o in bpy.context.view_layer.objects:
        o.select_set(False)
    for o in objects:
        o.select_set(True)
    bpy.context.view_layer.objects.active = active or (objects[0] if objects else None)


def objects_in_store(world):
    folder = Path(world) / "store" / "objects"
    return set(os.listdir(folder)) if folder.is_dir() else set()


def active(world):
    path = Path(world) / "store" / "active"
    return path.read_text(encoding="utf-8").strip() if path.is_file() else "none"


def index(world, digest):
    return json.loads((Path(world) / "store" / "revisions" / digest).read_bytes())


# ---------------------------------------------------------------------------------------------------------
def install():
    assert ZIP.is_file(), f"build the extension first: python3 scripts/package_worldbuilder.py ({ZIP} missing)"
    repo = next(r for r in bpy.context.preferences.extensions.repos if r.module == "user_default")
    assert "/tmp" in repo.directory or os.environ.get("BLENDER_USER_EXTENSIONS"), \
        f"refusing to install into a non-isolated profile ({repo.directory})"
    result = bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True)
    assert result == {"FINISHED"}, result
    assert addon_utils.check(MODULE) == (True, True), addon_utils.check(MODULE)
    for _ in range(2):  # disable / re-enable must leave no stale registration
        bpy.ops.preferences.addon_disable(module=MODULE)
        assert not hasattr(bpy.types.Scene, "bobbin_world")
        bpy.ops.preferences.addon_enable(module=MODULE)
        assert hasattr(bpy.types.Scene, "bobbin_world")
    ok(f"installed {ZIP.name} into {repo.directory}; enable/disable/re-enable x2")
    return sys.modules[MODULE]


def configure(addon, world, ack_timeout=3.0, args=""):
    prefs = bpy.context.preferences.addons[MODULE].preferences
    prefs.engine_dir = str(ROOT)
    prefs.gis_python = shutil.which("python3") or sys.executable
    prefs.ack_timeout = ack_timeout
    prefs.runtime_args = args
    bpy.context.scene.bobbin_world.world_dir = str(world)
    addon.services.world.clear_cache()


def run_tasks(addon, timeout=900):
    addon.services.tasks.run_until_idle(timeout)


def make_world(tmp):
    world = Path(tmp) / "tiny world"   # space in the path on purpose
    world.mkdir()
    (world / "world.json").write_text(json.dumps({
        "version": 1, "id": WORLD_ID, "crs": "EPSG:27700", "origin_e": 383000, "origin_n": 397500, "h0": 22.0,
        "chunk_m": 250, "cell_m": 125, "buffer_m": 25}, indent=1), encoding="utf-8", newline="\n")
    return world


def textured_material(tmp):
    image = bpy.data.images.new("wb_test_base", 64, 64)
    image.pixels = [v for y in range(64) for x in range(64) for v in ((x // 8 + y // 8) % 2, 0.4, 0.2, 1.0)]
    path = Path(tmp) / "textures" / "wb_test_base.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    image.filepath_raw = str(path)
    image.file_format = "PNG"
    image.save()
    mat = bpy.data.materials.new("custom_pbr")
    if hasattr(mat, "use_nodes"):
        mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = image
    mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.6
    mat.bobbin.surface = "wood"
    return mat, path


def build_scene(addon, tmp):
    scene = bpy.context.scene
    for o in list(scene.objects):
        bpy.data.objects.remove(o)
    coll = bpy.data.collections.new("Test Block")
    scene.collection.children.link(coll)
    layer = bpy.context.view_layer.layer_collection.children[coll.name]
    bpy.context.view_layer.active_layer_collection = layer
    bpy.ops.mesh.primitive_cube_add(size=2, location=(10, 20, 1))
    shell = bpy.context.active_object
    shell.name = "shell A"
    shell.rotation_mode = "QUATERNION"
    shell.rotation_quaternion = Quaternion((0, 0, 1), math.radians(30))
    shared = shell.data
    select(shell)
    bpy.ops.object.duplicate(linked=True)
    other = bpy.context.active_object
    other.name = "shared B"
    other.location = (30, 20, 1)
    bpy.ops.object.duplicate(linked=True)
    door = bpy.context.active_object
    door.name = "door D"
    door.location = (12, 18, 1)
    door.scale = (0.5, 0.5, 0.5)
    assert shell.data == other.data == door.data == shared
    select(shell)
    op("bobbin.assign_library_material", name="concrete")
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.5, location=(40, 40, 2), segments=16, ring_count=8)
    sphere = bpy.context.active_object
    sphere.name = "custom C"
    mat, image_path = textured_material(tmp)
    sphere.data.materials.append(mat)
    select(shell, other, door, sphere)
    op("bobbin.identify")
    assert shell.data["bobbin_asset_id"] == other.data["bobbin_asset_id"]
    assert len({o["bobbin_placement_id"] for o in (shell, other, door, sphere)}) == 4
    op("bobbin.mark_world_collection")
    select(shell)
    op("bobbin.mark_asset")
    assert shell.asset_data is not None
    # Interiors: the golden fixture layout (fixtures/golden/interior.json) expressed in the shell's frame.
    rooms = []
    for k, centre in enumerate(((2, -2, 1.5), (6, -2, 1.5))):
        select(shell)
        op("bobbin.create_room")
        room = bpy.context.active_object
        room.name = f"room {k + 1}"
        room.matrix_world = shell.matrix_world @ Matrix.LocRotScale(Vector(centre), None, Vector((2, 2, 1.5)))
        rooms.append(room)
    golden = json.loads((ROOT / "fixtures/golden/interior.json").read_text(encoding="utf-8"))
    portals = []
    for k, gp in enumerate(golden["portals"]):
        select(shell)
        op("bobbin.create_portal")
        portal = bpy.context.active_object
        portal.name = f"portal {k + 1}"
        verts = [(x, -z, y) for x, y, z in gp["polygon"]]   # runtime -> authoring local
        portal.data.clear_geometry()
        portal.data.from_pydata(verts, [], [tuple(range(len(verts)))])
        portal.data.update()
        portal.matrix_world = shell.matrix_world.copy()
        portals.append(portal)
    p1, p2, p3 = (o.bobbin for o in portals)
    p1.a_outside, p1.room_b = True, rooms[0]
    p2.room_a, p2.room_b = rooms[0], rooms[1]
    p3.room_a, p3.b_outside, p3.walk = rooms[1], True, False
    select(door, portals[0], active=door)
    op("bobbin.make_door")
    assert door.bobbin.hinge is not None and door.bobbin.door_portal == portals[0]
    bpy.context.scene.cursor.location = (15, 25, 0)
    op("bobbin.create_spawn")
    spawn = bpy.context.active_object
    spawn.rotation_euler = (0, 0, math.radians(90))
    bpy.context.scene.bobbin_world.publish_collection = coll
    return {"shell": shell, "other": other, "door": door, "sphere": sphere, "rooms": rooms, "portals": portals,
            "spawn": spawn, "collection": coll, "image": image_path, "golden": golden, "material": mat}


def check_interiors(addon, objs, world):
    op("bobbin.validate_interiors")
    op("bobbin.export_interiors")
    doc = json.loads((Path(world) / "source/worldbuilder/interiors.json").read_text(encoding="utf-8"))
    assert doc["problems"] == [], doc["problems"]
    (interior,), (door,) = doc["interiors"], doc["doors"]
    golden = objs["golden"]
    for got, want in zip(interior["rooms"], golden["rooms"]):
        assert all(abs(a - b) < 1e-5 for ga, wa in zip(got["bounds"], want["bounds"]) for a, b in zip(ga, wa)), (got, want)
    for got, want in zip(interior["portals"], golden["portals"]):
        assert all(abs(a - b) < 1e-5 for gp, wp in zip(got["polygon"], want["polygon"]) for a, b in zip(gp, wp)), (got, want)
        assert (got["see"], got["walk"]) == (want["see"], want["walk"])
    assert interior["portals"][0]["a"] == "outside" and interior["portals"][2]["b"] == "outside"
    assert interior["portals"][0]["door"] == door["id"] and door["portal"] == interior["portals"][0]["id"]
    assert all(abs(a - b) < 1e-4 for a, b in zip(door["hinge_local_m"], (-1, -1, 1))), door["hinge_local_m"]
    assert interior["shell"] == objs["shell"]["bobbin_placement_id"]
    features = addon.services.schema.load("source.v2.schema.json")["properties"]["features"]["properties"]
    assert addon.services.schema.errors(interior, features["interiors"]["items"]) == []
    assert addon.services.schema.errors(door, features["doors"]["items"]) == []
    # A broken graph is reported and blocks publishing.
    keep = objs["portals"][1].bobbin.room_b
    objs["portals"][1].bobbin.room_b = None
    expect_cancel("bobbin.validate_interiors")
    assert "needs a room" in expect_cancel("bobbin.publish", scope="ALL")
    objs["portals"][1].bobbin.room_b = keep
    op("bobbin.validate_interiors")
    ok("interiors: rooms/portals match fixtures/golden/interior.json in the shell's local runtime frame; door hinge, "
       "door-portal binding, schema; broken graph blocks publish")


def diagnostics():
    """Run the Diagnostics operator; it reports problems as ERROR (which raises from scripts) and keeps the list."""
    try:
        bpy.ops.bobbin.diagnostics()
    except RuntimeError:
        pass
    return sys.modules[MODULE + ".operators.publish"].BOBBIN_OT_diagnostics.last


def check_diagnostics(addon, objs):
    from_op = diagnostics()
    errors = [m for level, m in from_op if level == "ERROR"]
    assert not errors, errors
    obj = objs["other"]
    copy = obj.copy()
    bpy.context.scene.collection.objects.link(copy)
    copy.scale = (1, 2, 1)
    copy.location = (5000, 5000, 0)
    bpy.context.view_layer.update()
    # V1.4 (brief §5): a copy gets its own placement ID automatically; the original keeps its ID.
    pid = "bobbin_placement_id"
    assert copy[pid] != obj[pid], "the copy kept the original's placement ID"
    # The publish-time check still catches a duplicate the automatic identities did not see (handlers off, e.g. a
    # script that bypasses them): force one and expect the V1.2 diagnostic.
    auto = sys.modules[MODULE + ".services.auto_identity"]
    auto.unregister()
    try:
        copy[pid] = obj[pid]
        text = "\n".join(m for _, m in diagnostics())
        assert "Identify Copied Placement" in text, text
        assert "non-uniform scale" in text, text
    finally:
        auto.register()
    bpy.data.objects.remove(copy)
    bare = bpy.data.objects.new("no material", bpy.data.meshes.new("bare"))
    bare.data.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    bpy.context.scene.collection.objects.link(bare)
    expect_cancel("bobbin.validate_materials")
    text = "\n".join(m for _, m in diagnostics())
    assert "without IDs" in text and "no material slots" in text, text
    bpy.data.objects.remove(bare)
    op("bobbin.validate_materials")
    ok("diagnostics: copies get new IDs automatically (V1.4); a forced duplicate placement ID, non-uniform scale, "
       "missing IDs, missing material are still reported; validate materials")


def publish(addon, scope="ALL", expect=0, mode="SCENE"):
    tasks = addon.services.tasks
    op("bobbin.publish", scope=scope, mode=mode)
    task = tasks.current()
    run_tasks(addon)
    last = addon.services.publish.last
    code = task.exit_code if task.exit_code is not None else (0 if task.state == "done" else None)
    assert code == expect, f"expected exit {expect}, got {code}: {last['message']} | {list(task.log)[-3:]}"
    return task, last


def core(addon, tmp):
    world = make_world(tmp)
    configure(addon, world)
    op("bobbin.check_project")
    objs = build_scene(addon, tmp)
    check_interiors(addon, objs, world)
    check_diagnostics(addon, objs)
    tasks = addon.services.tasks

    # 1. Full publish into an empty store.
    task, last = publish(addon)
    rev1 = active(world)
    assert task.plan["mode"] == "FULL" and last["revision"] == rev1 and rev1 != "none", last
    first = index(world, rev1)
    assert first["parent"] == "none" and len(first["placements"]) == 4 and len(first["assets"]) == 2
    assert len(first["features"]["interiors"]) == 1 and len(first["features"]["doors"]) == 1
    assert len(first["features"]["spawns"]) == 1
    assert abs(first["features"]["spawns"][0]["yaw_deg"] - 90) < 1e-3
    cid = objs["collection"]["bobbin_collection_id"]
    assert len(first["collections"][cid]) == 4
    assert last["status"] == "published" and "not acknowledged" in last["message"], last  # no engine: honest status
    shell_pl = next(p for p in first["placements"] if p["id"] == objs["shell"]["bobbin_placement_id"])
    assert all(abs(a - b) < 1e-4 for a, b in zip(shell_pl["runtime_m"], (10, 1, -20))), shell_pl
    probe = ROOT / "build/linux/engine/bobbin_probe"
    if probe.is_file():
        out = subprocess.run([str(probe), str(world / "store")], capture_output=True, text=True, timeout=120)
        assert out.returncode == 0, out.stdout[-2000:] + out.stderr[-2000:]
        ok(f"native bobbin_probe verified revision {rev1[:12]}: {out.stdout.strip()[:200]}")
    objects1 = objects_in_store(world)
    ok(f"full publish -> revision {rev1[:12]} ({len(objects1)} objects; 4 placements sharing 2 assets; interiors, "
       f"doors, spawn, collection)")

    # 2. Transform-only change -> placement delta, no new objects.
    objs["other"].location.x += 7.5
    objs["other"].rotation_mode = "XYZ"
    objs["other"].rotation_euler.z = math.radians(45)
    task, last = publish(addon)
    rev2 = active(world)
    packet = json.loads((world / "source/worldbuilder.delta.json").read_text(encoding="utf-8"))
    kinds = [o["kind"] for o in packet["operations"]]
    assert task.plan["mode"] == "DELTA" and kinds == ["placement"], kinds
    assert objects_in_store(world) == objects1, "transform-only publish stored new objects"
    second = index(world, rev2)
    assert second["parent"] == rev1 and second["assets"] == first["assets"], "assets must be reused verbatim"
    moved = next(p for p in second["placements"] if p["id"] == objs["other"]["bobbin_placement_id"])
    assert abs(moved["runtime_m"][0] - 37.5) < 1e-4
    ok(f"transform-only publish -> placement-only delta, revision {rev2[:12]}, 0 new objects, assets identical")

    # 2b. Unchanged scene -> nothing to publish.
    op("bobbin.publish", scope="ALL")
    assert addon.services.publish.last["status"] == "unchanged" and active(world) == rev2
    ok("unchanged scene -> nothing to publish, no revision written")

    # 3. Injected compiler failure: the custom PBR texture is corrupted (valid PNG signature, garbage body).
    image_path = objs["image"]
    good = image_path.read_bytes()
    image_path.write_bytes(good[:8] + b"\x00garbage" * 64)
    objs["sphere"].location.z += 1.0
    task, last = publish(addon, expect=6)
    assert active(world) == rev2 and last["status"] == "failed" and "previous revision stays active" in last["message"]
    ok(f"corrupt texture -> exit 6, active still {rev2[:12]}: {last['message'][:140]}")
    image_path.write_bytes(good)

    # 3b. Collection scope with a stale expected parent is refused (exit 4) without changing anything.
    (world / "store" / "active").write_text(rev1 + "\n", encoding="utf-8", newline="\n")
    plan = addon.services.publish.prepare_publish(bpy.context, "ALL", None, "DELTA")
    (world / "store" / "active").write_text(rev2 + "\n", encoding="utf-8", newline="\n")
    addon.services.publish.start_publish(bpy.context, plan)
    run_tasks(addon)
    assert tasks.history()[0].exit_code == 4 and active(world) == rev2, addon.services.publish.last
    ok("stale expected parent -> exit 4 (conflict), active unchanged")

    # 4. Cancel via cancel file.
    op("bobbin.publish", scope="COLLECTION")
    task = tasks.current()
    tasks.tick_once()  # starts revision.py
    op("bobbin.cancel_task")
    run_tasks(addon)
    assert task.exit_code == 5 and active(world) == rev2, (task.exit_code, addon.services.publish.last)
    assert not list((world / "source/worldbuilder").glob("cancel-*")), "cancel file left behind"
    ok(f"cancelled publish -> exit 5, active still {rev2[:12]}")

    # 5. Publish the pending sphere change for real (collection scope delta).
    task, last = publish(addon, scope="COLLECTION")
    rev3 = active(world)
    kinds = sorted({o["kind"] for o in json.loads((world / "source/worldbuilder.delta.json").read_text(encoding="utf-8"))["operations"]})
    assert kinds == ["placement"], kinds
    ok(f"collection publish -> {rev3[:12]}")

    # 6. Rollback to the first revision.
    revisions = addon.services.world.chain(world)
    assert [r["digest"] for r in revisions] == [rev3, rev2, rev1], [r["digest"][:8] for r in revisions]
    op("bobbin.rollback", digest=rev1)
    run_tasks(addon)
    assert active(world) == rev1, addon.services.publish.last
    assert {r["digest"] for r in addon.services.world.all_revisions(world)} >= {rev1, rev2, rev3}
    ok(f"rollback -> active == {rev1[:12]} (revisions listed via parent chain and store listing)")

    # 7. Republish after rollback: WorldBuilder knows rev1's sources, so only placements change.
    task, last = publish(addon)
    rev4 = active(world)
    assert index(world, rev4)["parent"] == rev1 and task.plan["mode"] == "DELTA"
    assert objects_in_store(world) == objects1 | objects_in_store(world)
    ok(f"publish after rollback -> {rev4[:12]} with parent {rev1[:12]}")

    # 8. Explicit deletion (tombstone) -> delete operation.
    select(objs["sphere"])
    sphere_id = objs["sphere"]["bobbin_placement_id"]
    op("bobbin.delete_from_world")
    assert len(bpy.context.scene.bobbin_world.deletions) == 1
    task, last = publish(addon)
    rev5 = active(world)
    assert all(p["id"] != sphere_id for p in index(world, rev5)["placements"])
    assert len(bpy.context.scene.bobbin_world.deletions) == 0
    ok(f"delete from world -> tombstone -> delete op, revision {rev5[:12]}")
    return world


def runtime_ack(addon, world):
    runtime = ROOT / "build/linux/engine/BobbinMill"
    if not runtime.is_file():
        log("SKIP runtime ack: build/linux/engine/BobbinMill not built")
        return
    configure(addon, world, ack_timeout=120.0, args="--headless --duration 240")
    op("bobbin.launch_engine")
    try:
        deadline = time.time() + 120
        before = active(world)
        while time.time() < deadline:
            ack = addon.services.world.runtime_ack(world)
            if ack and ack.get("revision") == before:
                break
            time.sleep(0.5)
        log(f"runtime initial ack: {addon.services.world.runtime_ack(world)}")
        obj = next(o for o in bpy.context.scene.objects if o.name == "shared B")
        obj.location.y += 3.0
        task, last = publish(addon)
        rev = active(world)
        assert last["status"] == "active", last
        ack = addon.services.world.runtime_ack(world)
        assert ack["revision"] == rev and ack["state"] == "active", ack
        ok(f"real runtime (headless) acknowledged {rev[:12]}: {ack.get('reason')}")
    finally:
        op("bobbin.stop_engine")


# ---------------------------------------------------------------------------------------------------------
def castlefield(addon, tmp):
    src = ROOT / "worlds" / "castlefield"
    world = Path(tmp) / "castlefield copy"
    (world / "source" / "chunks").mkdir(parents=True)
    for name in ("world.json", "geo.json", "provenance.json"):
        shutil.copy2(src / name, world / name)
    # Empty overrides: the test exercises generation, not the working tree's in-progress manual additions.
    (world / "source" / "overrides.json").write_text(json.dumps(
        {"version": 1, "locks": [], "deletions": [], "replacements": [], "additions": []}), encoding="utf-8", newline="\n")
    shutil.copytree(src / "source" / "shared", world / "source" / "shared")
    shutil.copytree(src / "source" / "chunks" / "c_0_0", world / "source" / "chunks" / "c_0_0")
    # The complete chunk (0,0) references the committed hand-made warehouse assets (V1.1 interior); copy them too.
    shutil.copytree(src / "source" / "manual", world / "source" / "manual")
    configure(addon, world)
    tasks = addon.services.tasks
    for o in list(bpy.context.scene.objects):
        bpy.data.objects.remove(o)
    bpy.context.scene.bobbin_world.deletions.clear()

    # Worker refusal passes through for a complete chunk.
    op("bobbin.generate_chunk", i=0, j=0)
    task = tasks.current()
    run_tasks(addon)
    assert task.state == "failed" and task.refused, list(task.log)
    ok(f"generate complete chunk (0,0) -> worker refusal passed through: {list(task.log)[-2][:120]}")

    # Cancelled generation leaves no complete chunk.
    s = bpy.context.scene.bobbin_world
    s.chunk_i, s.chunk_j = 0, 0
    op("bobbin.generate_adjacent", direction="EAST")
    task = tasks.current()
    tasks.tick_once()
    time.sleep(1.0)
    op("bobbin.cancel_task")
    run_tasks(addon)
    assert task.state == "cancelled", (task.state, list(task.log))
    doc = addon.services.common.read_json(world / "source/chunks/c_1_0/chunk.json")
    assert doc is None or doc.get("status") != "complete"
    ok("cancelled generation of (1,0) -> process terminated, no complete chunk written")

    # Real generation of the east neighbour (geo_worker + assemble), never blocking: polled by the task runner.
    op("bobbin.generate_adjacent", direction="EAST")
    task = tasks.current()
    run_tasks(addon, 1800)
    assert task.state == "done", list(task.log)
    chunks = {(c["i"], c["j"]): c for c in addon.services.world.chunks(world)}
    assert chunks[(1, 0)]["status"] == "complete" and (world / "source/manifest.json").is_file()
    ok(f"generated adjacent chunk (1,0) + assembled manifest: {chunks[(1, 0)]['placements']} placements")

    # Publish the assembled manifest from the command line as the 'pre-existing' world revision.
    store = world / "store"
    out = subprocess.run([sys.executable, "-E", "-s", str(ROOT / "tools/assetc/revision.py"), str(store), "none",
                          "--source", str(world / "source/manifest.json")], capture_output=True, text=True, timeout=3600)
    assert out.returncode == 0, out.stdout[-1500:] + out.stderr[-1500:]
    base_rev = active(world)
    objects0 = objects_in_store(world)
    ok(f"command-line publish of the assembled manifest -> {base_rev[:12]} ({len(objects0)} objects)")

    # Load chunk (0,0).
    op("bobbin.load_chunk", i=0, j=0)
    task = tasks.current()
    run_tasks(addon, 1800)
    assert task.state == "done", list(task.log)
    counts = task.counts
    doc = json.loads((world / "source/chunks/c_0_0/chunk.json").read_text(encoding="utf-8"))
    placements = {r["placement"]["id"]: r for r in doc["records"] if "placement" in r}
    objs = {o["bobbin_placement_id"]: o for o in bpy.context.scene.objects if o.get("bobbin_placement_id")}
    assert set(objs) == set(placements), (len(objs), len(placements))
    for pid, rec in placements.items():
        o = objs[pid]
        loc, rot, scale = o.matrix_world.decompose()
        assert (loc - Vector(rec["placement"]["position_m"])).length < 1e-3, (o.name, loc, rec["placement"])
        x, y, z, w = rec["placement"]["rotation_xyzw"]
        q = (rot.w, rot.x, rot.y, rot.z)
        assert min(max(abs(a - b) for a, b in zip(q, (w, x, y, z))),
                   max(abs(a + b) for a, b in zip(q, (w, x, y, z)))) < 1e-5, (o.name, q, (w, x, y, z))
        assert abs(scale.x - rec["placement"]["scale"]) < 1e-5
        assert o.data["bobbin_asset_id"] == rec["asset"]["id"]
    trees = [o for o in objs.values() if o.data.get("bobbin_asset_id") and o.name.startswith("tree")]
    assert len(trees) > 1 and len({t.data.name for t in trees}) == 1 and trees[0].data.users >= len(trees)
    coll = objs[next(iter(objs))].users_collection[0]
    assert coll["bobbin_collection_id"] == addon.services.common.chunk_collection_id(doc["world"], 0, 0)
    ok(f"load chunk (0,0): {counts['placements']} placements, {counts['assets_imported']} GLBs imported, shared tree "
       f"mesh linked by {len(trees)} objects, transforms match chunk.json, collection id matches assemble.py")

    # Re-loading never duplicates.
    op("bobbin.load_chunk", i=0, j=0)
    run_tasks(addon, 600)
    assert tasks.history()[0].counts["placements"] == 0

    # Transform-only collection publish against a revision published outside WorldBuilder.
    building = next(o for o in objs.values() if o.name.startswith("building"))
    building.location.x += 2.0
    bpy.context.scene.bobbin_world.publish_collection = coll
    diagnostics()
    task, last = publish(addon, scope="COLLECTION")
    rev = active(world)
    packet = json.loads((world / "source/worldbuilder.delta.json").read_text(encoding="utf-8"))
    kinds = {}
    for o in packet["operations"]:
        kinds[o["kind"]] = kinds.get(o["kind"], 0) + 1
    assert kinds.get("placement") == 1 and set(kinds) <= {"placement", "asset"}, kinds
    new_objects = objects_in_store(world) - objects0
    assert not new_objects, f"{len(new_objects)} new objects stored"
    before, after = index(world, base_rev), index(world, rev)
    assert after["assets"] == before["assets"] and after["materials"] == before["materials"]
    changed = [p for p in after["placements"] if p not in before["placements"]]
    assert [p["id"] for p in changed] == [building["bobbin_placement_id"]]
    ok(f"castlefield copy: moved one building, collection delta ({kinds}) -> {rev[:12]}, 0 new objects, all assets "
       "and materials identical, exactly one placement changed")

    # Second publish now knows the revision's sources: a further move is a single placement operation.
    building.location.y += 1.0
    publish(addon, scope="COLLECTION")
    packet = json.loads((world / "source/worldbuilder.delta.json").read_text(encoding="utf-8"))
    assert [o["kind"] for o in packet["operations"]] == ["placement"], [o["kind"] for o in packet["operations"]]
    assert objects_in_store(world) == objects0
    ok("castlefield copy: second transform-only publish -> exactly one placement operation, 0 new objects")


def main():
    log(f"Blender {bpy.app.version_string} ({bpy.app.build_hash.decode() if isinstance(bpy.app.build_hash, bytes) else bpy.app.build_hash}), "
        f"Python {sys.version.split()[0]} at {sys.executable}")
    addon = install()
    with tempfile.TemporaryDirectory(prefix="wb-test-") as tmp:
        world = core(addon, tmp)
        if "--runtime" in ARGS:
            runtime_ack(addon, world)
        if "--castlefield" in ARGS:
            castlefield(addon, tmp)
        addon.services.tasks.shutdown()
    bpy.ops.preferences.addon_disable(module=MODULE)
    ok(f"WorldBuilder extension test complete on Blender {bpy.app.version_string}")


main()
