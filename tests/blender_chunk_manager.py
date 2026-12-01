"""V1.4 brief §10-§12: chunk manager, batch generation, generation modes, unload/park/reload, partial publish,
overview, reference lines and world expansion - on a copy of the Castlefield world and its real offline cache.

    BLENDER_USER_CONFIG=/tmp/wc/config BLENDER_USER_SCRIPTS=/tmp/wc/scripts BLENDER_USER_EXTENSIONS=/tmp/wc/ext \
    blender --background --factory-startup --python-exit-code 1 --python tests/blender_chunk_manager.py -- \
        --zip dist/WorldBuilder_V1.4.zip --gis-python /path/to/python-with-the-GIS-packages

worlds/castlefield is copied to a temporary folder (without its store): nothing in the repository changes.
"""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

import bpy

ROOT = Path(__file__).resolve().parents[1]
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ZIP = Path(ARGS[ARGS.index("--zip") + 1]) if "--zip" in ARGS else ROOT / "dist" / "WorldBuilder_V1.4.zip"
GIS = ARGS[ARGS.index("--gis-python") + 1] if "--gis-python" in ARGS else None
MODULE = "bl_ext.user_default.bobbin_mill_worldbuilder"
T0 = time.time()


def ok(m):
    print(f"[{time.time() - T0:7.1f}s] PASS {m}", flush=True)


def op(_op, expect="FINISHED", **kw):
    """Run an operator; expect="CANCELLED" returns the refusal message (background Blender raises on ERROR
    reports)."""
    g, f = _op.split(".")
    try:
        r = getattr(getattr(bpy.ops, g), f)(**kw)
    except RuntimeError as error:
        assert expect == "CANCELLED", f"{_op} raised {error}"
        return str(error)
    assert r == {expect}, f"{_op} -> {r}"
    return ""


def wait_running(task, timeout=60):
    """Step the batch until a worker process is running."""
    deadline = time.time() + timeout
    while task.running and (task.job is None or task.job.state != "running") and time.time() < deadline:
        task.step()
        time.sleep(0.05)
    assert task.job is not None and task.job.state == "running", (task.state, list(task.log))


def revision(world):
    return json.loads((world / "store" / "revisions" / (world / "store" / "active").read_text().strip()).read_bytes())


def main():
    assert os.environ.get("BLENDER_USER_EXTENSIONS"), "isolated profile required"
    assert GIS, "--gis-python is required"
    assert bpy.ops.extensions.package_install_files(repo="user_default", filepath=str(ZIP), enable_on_install=True) == {"FINISHED"}
    addon = sys.modules[MODULE]
    prefs = bpy.context.preferences.addons[MODULE].preferences
    prefs.engine_dir, prefs.gis_python, prefs.offline, prefs.ack_timeout = str(ROOT), GIS, True, 1.0
    tasks, CM, LW = addon.services.tasks, addon.services.chunk_manager, addon.services.large_world
    cmops = addon.operators.chunk_manager
    tmp = Path(tempfile.mkdtemp(prefix="wb-chunks-"))
    try:
        world = tmp / "castlefield copy"
        shutil.copytree(ROOT / "worlds/castlefield", world, ignore=shutil.ignore_patterns("store", "saves"))
        world_json = (world / "world.json").read_bytes()
        s = bpy.context.scene.bobbin_world
        s.world_dir = str(world)
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o)
        ctx = bpy.context

        # ---- states ----
        root, w, geo, problems = cmops.world_context(ctx)
        assert not problems, problems
        rows, st, batch = cmops.manager_rows(ctx, root, w, geo)
        assert rows[(0, 0)]["primary"] == "generated" and rows[(1, 0)]["primary"] == "generated", rows
        assert CM.missing(rows) == [] and batch is None
        ok("chunk manager: c_0_0 and c_1_0 generated, nothing missing, no batch")

        # ---- completed chunks are never regenerated without authorisation ----
        cmops.set_selection(ctx, [(0, 0), (1, 0)])
        msg = op("bobbin.batch_generate", expect="CANCELLED", target="SELECTION")
        assert "Nothing to generate" in msg, msg
        before = (world / "source/chunks/c_0_0/chunk.json").read_bytes()
        ok("Generate Selected refuses completed chunks (nothing to generate)")

        # ---- explicit regeneration of c_1_0 in reference mode, as a batch ----
        s.generation_mode = "reference"
        cmops.set_selection(ctx, [(1, 0)])
        op("bobbin.batch_generate", target="SELECTION", regenerate=True)
        task = tasks.current()
        tasks.run_until_idle(1800)
        b = CM.load_batch(world)
        assert task.state == "done" and b["status"] == "done" and b["done"] == [[1, 0]] and b["assembled"], (task.state, b, list(task.log))
        doc = json.loads((world / "source/chunks/c_1_0/chunk.json").read_text(encoding="utf-8"))
        assert doc["mode"] == "reference" and any(r["kind"] == "reference" for r in doc["records"])
        assert not any(r["kind"] == "building" for r in doc["records"])
        assert (world / "source/chunks/c_0_0/chunk.json").read_bytes() == before, "c_0_0 untouched"
        ok(f"batch: c_1_0 regenerated in reference mode ({doc['report']['counts']['references']} reference "
           f"lines), assembled once, c_0_0 untouched; {b['timings']['1,0']} s")

        # ---- pause after the current chunk, then resume ----
        s.generation_mode = "blockout"
        cmops.set_selection(ctx, [(1, 0), (0, 0)])
        op("bobbin.batch_generate", target="SELECTION", regenerate=True)
        wait_running(tasks.current())
        tasks.current().request_pause()
        tasks.run_until_idle(1800)
        b = CM.load_batch(world)
        assert b["status"] == "paused" and b["done"] == [[1, 0]] and CM.remaining(b) == [(0, 0)], b
        assert (world / "source/chunks/c_0_0/chunk.json").read_bytes() == before
        op("bobbin.batch_control", action="RESUME")
        tasks.run_until_idle(1800)
        b = CM.load_batch(world)
        assert b["status"] == "done" and not CM.remaining(b), b
        modes = {k: json.loads((world / f"source/chunks/c_{k}/chunk.json").read_text(encoding="utf-8")).get("mode")
                 for k in ("0_0", "1_0")}
        assert modes == {"0_0": "blockout", "1_0": "blockout"}, modes
        ok("pause stopped after the current chunk (c_0_0 untouched); resume finished the batch")

        # ---- cancel mid-chunk: the previous chunk stays complete ----
        s.generation_mode = "full"
        cmops.set_selection(ctx, [(0, 0)])
        blockout = (world / "source/chunks/c_0_0/chunk.json").read_bytes()
        op("bobbin.batch_generate", target="SELECTION", regenerate=True)
        wait_running(tasks.current())
        op("bobbin.batch_control", action="CANCEL")
        tasks.run_until_idle(120)
        b = CM.load_batch(world)
        assert b["status"] == "cancelled" and CM.resumable(b), b
        assert (world / "source/chunks/c_0_0/chunk.json").read_bytes() == blockout, "cancel must keep the chunk"
        op("bobbin.batch_control", action="RESUME")
        tasks.run_until_idle(1800)
        doc = json.loads((world / "source/chunks/c_0_0/chunk.json").read_text(encoding="utf-8"))
        assert "mode" not in doc and CM.load_batch(world)["status"] == "done"     # full = V1.3 output
        ok("cancel left the previous c_0_0 complete; resume regenerated it in full mode")

        # ---- load, edit, publish, park, partial publish ----
        cmops.set_selection(ctx, [(0, 0)])
        op("bobbin.chunks_load")
        tasks.run_until_idle(1800)
        coll = LW.chunk_collections(ctx.scene)[(0, 0)]
        st = LW.scene_state(ctx.scene, world)
        assert (0, 0) in st["loaded"] and not st["modified"], st
        assert bpy.ops.bobbin.publish(scope="ALL", mode="FULL") == {"FINISHED"}
        tasks.run_until_idle(900)
        assert addon.services.publish.last["status"] == "published", addon.services.publish.last
        rev = revision(world)
        n0 = len(rev["placements"])
        building = next(o for o in coll.all_objects if o.name.startswith("building"))
        pid = building["bobbin_placement_id"]
        building.location.z += 5.0
        bpy.ops.mesh.primitive_cube_add(size=2, location=(60, 60, 20))
        cube = ctx.active_object
        for c in list(cube.users_collection):
            c.objects.unlink(cube)
        coll.objects.link(cube)
        cube.data.materials.append(addon.services.scene.ensure_library_material("brick", str(ROOT)))
        for o in ctx.scene.objects:
            o.select_set(o == cube)
        op("bobbin.identify")
        cube_id = cube["bobbin_placement_id"]
        st = LW.scene_state(ctx.scene, world)
        assert st["modified"] == {(0, 0)} and building.name in st["edits"][(0, 0)]["modified"], st
        assert cube.name in st["edits"][(0, 0)]["added"]
        ok(f"full publish ({n0} placements); a building moved and a cube added are reported as modified")

        moved_z = building.location.z
        op("bobbin.chunks_unload")
        assert (0, 0) not in LW.chunk_collections(ctx.scene) and LW.parked_path(world, 0, 0).is_file()
        rows, st, _ = cmops.manager_rows(ctx, world, w, geo)
        assert "modified" in rows[(0, 0)]["flags"] and st["parked"] == {(0, 0)}
        msg = op("bobbin.publish", expect="CANCELLED", scope="ALL", mode="FULL")
        assert "full snapshot would rebuild" in msg, msg
        ok("unloaded with edits -> parked (saved .blend); a full snapshot is refused while chunks are unloaded")

        cmops.set_selection(ctx, [(0, 0)])
        op("bobbin.chunks_load")
        tasks.run_until_idle(1800)
        objs = {o.get("bobbin_placement_id"): o for o in LW.chunk_collections(ctx.scene)[(0, 0)].all_objects}
        assert pid in objs and cube_id in objs, sorted(k for k in objs if k)[:5]
        moved = objs[pid]
        assert abs(moved.location.z - moved_z) < 1e-5, (moved.location.z, moved_z)
        ok(f"parked chunk reloaded exactly: moved building at z {moved.location.z:.2f}, added cube kept, same IDs")
        assert bpy.ops.bobbin.publish(scope="ALL", mode="AUTO") == {"FINISHED"}
        tasks.run_until_idle(900)
        assert addon.services.publish.last["status"] == "published", addon.services.publish.last
        rev = revision(world)
        placements = {p["id"]: p for p in rev["placements"]}
        assert cube_id in placements and len(placements) == n0 + 1, (len(placements), n0)
        assert abs(placements[pid]["runtime_m"][1] - moved_z) < 1e-3, (placements[pid], moved_z)  # runtime y = up
        assert addon.services.publish.last["entry"]["mode"] == "DELTA", addon.services.publish.last["entry"]["mode"]
        st = LW.scene_state(ctx.scene, world)
        assert not st["modified"], st
        ok("delta publish while c_1_0 stays unloaded: the edits are published and every other placement kept")

        op("bobbin.chunks_unload")
        assert not LW.parked_path(world, 0, 0).is_file(), "published chunk unloads without parking"
        ok("after publishing, unloading c_0_0 parks nothing (it reloads from the files and the revision)")

        # ---- overview and references ----
        op("bobbin.load_overview")
        tasks.run_until_idle(600)
        ov = [o for o in bpy.data.objects if o.name.startswith("overview c_")]
        assert len(ov) == 2 and all(o.bobbin.role == "REFERENCE" and o.hide_select for o in ov), ov
        nverts = sum(len(o.data.vertices) for o in ov)
        assert nverts < 6000, nverts
        cmops.set_selection(ctx, [(1, 0)])
        op("bobbin.load_references")
        tasks.run_until_idle(600)
        refs = [o for o in bpy.data.objects if o.get("bobbin_reference_category")]
        cats = {o["bobbin_reference_category"] for o in refs}
        assert {"road_centreline", "building_footprint", "rail_centreline"} <= cats, cats
        op("bobbin.reference_visibility", category="building_footprint", visible=False)
        assert all(o.hide_viewport for o in refs if o["bobbin_reference_category"] == "building_footprint")
        assert (world / "source/chunks/c_1_0/chunk.json").is_file()
        ok(f"overview: 2 chunks in {nverts} vertices; reference lines {sorted(cats)}; hiding keeps the files")

        # ---- expansion (west and south, negative chunks) ----
        s.range_i0, s.range_j0, s.range_i1, s.range_j1 = -1, -1, 0, 0
        r = bpy.ops.bobbin.expand_world()
        if tasks.busy():
            tasks.current().cancel()            # acquisition of the new area is not part of this test
            tasks.run_until_idle(120)
        g2 = json.loads((world / "geo.json").read_text(encoding="utf-8"))
        assert [-1, -1] in g2["acquire_chunks"] and [0, 0] in g2["acquire_chunks"], g2["acquire_chunks"]
        assert g2["vector_alignment_offset_m"] == geo["vector_alignment_offset_m"]
        assert (world / "world.json").read_bytes() == world_json, "world.json must not change"
        assert list(world.glob("geo.json.bak-*")), "geo.json backup"
        rows, _, _ = cmops.manager_rows(ctx, world, w, g2, detailed=False)
        assert rows[(-1, -1)]["primary"] == "available" and rows[(0, 0)]["primary"] in ("published", "generated")
        ok(f"expand world: {len(g2['acquire_chunks'])} acquired chunks incl. (-1,-1); UUID/origin/H0/alignment "
           f"unchanged; geo.json backed up; new chunks 'available' ({r})")
        ok(f"chunk manager test complete on Blender {bpy.app.version_string}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


try:
    main()
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
