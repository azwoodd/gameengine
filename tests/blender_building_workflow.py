"""V1.5 Blender building workflow, end to end, in three fresh Blender processes on a new synthetic world:

  setup   new world + synthetic test world + a building (facade and two Window materials) and a linked-duplicate
          neighbour sharing its mesh + a road curve; Publish (full). Source-vs-published status (published, moved,
          changed, not published, reference) and the world-target safeguard (an object from another world's chunk
          is refused by Publish). Studio selects the building; an isolated session opens with material editing.
  edit    the separate Blender (bootstrap, no add-on): guides present and protected (envelope, footprint, ground
          from the scene's terrain, road edges, north arrow, surroundings); the facade material is recoloured, a
          new trim material is assigned, a wall is pushed out; saved.
  import  preview import resolves materials (unchanged window copies -> originals, edited facade -> a new
          "(edited)" material, trim -> new), the shared original and neighbour are untouched; apply; Publish
          Selected (Delta): the new revision has the new asset and materials, the neighbour keeps the old asset and
          the original facade material record is unchanged.

    scripts/windows/Run-BlenderTest.ps1 -Test tests/blender_building_workflow.py PHASE <new world folder>
"""
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch

import bmesh
import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PHASE, WORLD = sys.argv[sys.argv.index("--") + 1:][:2]
WORLD = Path(WORLD).resolve()
GUIDES = ("BM_GREEN_ENVELOPE_REFERENCE", "BM_GREEN_FOOTPRINT_REFERENCE", "BM_GROUND_REFERENCE",
          "BM_ROAD_REFERENCE", "BM_NORTH_REFERENCE", "BM_SURROUNDINGS_REFERENCE")


def check(value, message):
    if not value:
        raise AssertionError(message)
    print("PASS:", message, flush=True)


def revision():
    head = (WORLD / "store" / "active").read_text().strip()
    return head, json.loads((WORLD / "store" / "revisions" / head).read_bytes())


if PHASE == "edit":
    session = next((WORLD / "studio_sessions").iterdir())
    from blender_addon.services import studio_session_bootstrap
    sys.argv = [sys.argv[0], "--", str(session)]
    studio_session_bootstrap.main()
    descriptor = json.loads((session / "session.json").read_text())
    check(descriptor["material_mode"] == "edit", "session descriptor records the explicit material mode")
    for name in GUIDES:
        g = bpy.data.objects.get(name)
        check(g is not None and g.hide_select and g.hide_render and g.get("studio_reference")
              and all(g.lock_location), f"{name} present, unselectable, locked, never rendered")
    ground = bpy.data.objects["BM_GROUND_REFERENCE"].data
    check(len(ground.polygons) > 100, f"ground guide sampled from the scene's terrain ({len(ground.polygons)} quads)")
    zs = [v.co.z for v in ground.vertices]
    check(max(zs) - min(zs) < 5.0, "ground guide lies at the building's foundation level")
    road = bpy.data.objects["BM_ROAD_REFERENCE"].data
    check(len(road.edges) > 10, f"road guide has kerb and pavement edges ({len(road.edges)} segments)")
    obj = bpy.data.objects["BM_EDITABLE"]
    facade = obj.data.materials[0]
    bsdf = next(n for n in facade.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (0.25, 0.32, 0.6, 1.0)
    trim = bpy.data.materials.new("Session trim")
    trim.use_nodes = True
    obj.data.materials.append(trim)
    roof = max(obj.data.polygons, key=lambda p: p.center.z)
    roof.material_index = len(obj.data.materials) - 1
    for v in obj.data.vertices:
        if v.co.y < -4.9 and v.co.z > 11.9:
            v.co.y -= 0.5
    obj.data.update()
    bpy.ops.wm.save_as_mainfile(filepath=str(session / "edit.blend"))
    print("PASS: building workflow phase edit")
    sys.exit(0)

os.environ.setdefault("BOBBIN_ENGINE_DIR", str(ROOT))
import blender_addon  # noqa: E402
blender_addon.register()
from blender_addon.services import tasks  # noqa: E402
from blender_addon.services.identity import ASSET, PLACEMENT  # noqa: E402
from blender_addon.services import source_status  # noqa: E402


def publish(scope):
    assert bpy.ops.bobbin.publish(scope=scope, mode="SCENE" if scope == "ALL" else "DELTA") == {"FINISHED"}
    task = tasks.current()
    tasks.run_until_idle(900)
    from blender_addon.services import publish as pub
    code = task.exit_code if task.exit_code is not None else (0 if task.state == "done" else None)
    assert code == 0, f"publish failed: {pub.last.get('message')} | {list(task.log)[-5:]}"


def select_only(*objs):
    for o in bpy.context.selected_objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]


def states(*objs):
    return source_status.status(bpy.context, list(objs))[2]


if PHASE == "setup":
    check(not WORLD.exists(), "world folder is new")
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    assert bpy.ops.bobbin.new_world(directory=str(WORLD), origin_e=383000, origin_n=397500) == {"FINISHED"}
    scene = bpy.context.scene
    scene.bobbin_world.world_dir = str(WORLD)
    assert bpy.ops.bobbin.create_test_world() == {"FINISHED"}
    scene.bobbin_world.wait_for_ack = False
    sys.path.insert(0, str(ROOT / "tests"))
    from blender_fixture_building import assign, building as make_building
    building, _, front, side = make_building()
    building.location = (-40, 40, 0)
    assign(building, front, "residential", "uv")
    assign(building, side, "commercial", "world")
    neighbour = bpy.data.objects.new("Neighbour (shared mesh)", building.data)
    scene.collection.objects.link(neighbour)
    neighbour.location = (-40, 70, 0)
    from blender_addon.operators.roads import PARAMS
    curve = bpy.data.curves.new("Fixture road", "CURVE")
    sp = curve.splines.new("POLY")
    sp.points.add(3)
    for k, x in enumerate((-80, -50, -20, 10)):
        sp.points[k].co = (x, 28, 0.1, 1)
    road = bpy.data.objects.new("Fixture road", curve)
    scene.collection.objects.link(road)
    road[PARAMS] = json.dumps({"width": 6.0, "pavement": 2.0})
    select_only(building, neighbour)
    assert bpy.ops.bobbin.identify() == {"FINISHED"}
    publish("ALL")
    head, rev = revision()
    check(building[PLACEMENT] in {p["id"] for p in rev["placements"]}, f"building published in {head[:12]}")

    # ---- source vs published ----
    s = states(building, neighbour)
    check(s == {building.name: "published", neighbour.name: "published"}, f"published and unchanged: {s}")
    building.location.x += 2.0
    bpy.context.view_layer.update()
    check(states(building)[building.name] == "moved", "moved after publishing")
    building.location.x -= 2.0
    bpy.context.view_layer.update()
    v = building.data.vertices[0]
    saved = v.co.copy()
    v.co.z += 0.3
    building.data.update()
    check(states(building)[building.name] == "changed", "geometry changed after publishing")
    v.co = saved
    building.data.update()
    check(states(building)[building.name] == "published", "restored geometry matches the published asset")
    bpy.ops.mesh.primitive_cube_add(location=(60, 60, 1))
    loose = bpy.context.active_object
    check(states(loose)[loose.name] == "not published", "new object reported as not published")
    loose.bobbin.role = "REFERENCE"
    check(states(loose)[loose.name] == "reference", "reference reported as never published")
    bpy.data.objects.remove(loose)

    # ---- world target ----
    foreign = bpy.data.collections.new("chunk c_0_0 (other world)")
    foreign["bobbin_collection_id"] = "00000000-0000-4000-8000-000000000000"
    foreign["bobbin_chunk"] = [0, 0]
    scene.collection.children.link(foreign)
    bpy.ops.mesh.primitive_cube_add(location=(70, 60, 1))
    stray = bpy.context.active_object
    for c in list(stray.users_collection):
        c.objects.unlink(stray)
    foreign.objects.link(stray)
    select_only(stray)
    assert bpy.ops.bobbin.identify() == {"FINISHED"}
    check(states(stray)[stray.name] == "other world", "object from another world's chunk reported")
    try:
        bpy.ops.bobbin.publish(scope="SELECTED", mode="DELTA")
        refused = False
    except RuntimeError as exc:
        refused = "different world" in str(exc)
    check(refused and revision()[0] == head, "Publish refuses another world's object and publishes nothing")
    bpy.data.objects.remove(stray)
    bpy.data.collections.remove(foreign)

    # ---- isolated session with guides and explicit material editing ----
    world = json.loads((WORLD / "world.json").read_text())
    (WORLD / "store" / "studio_selection.json").write_text(json.dumps(
        {"version": 1, "world": world["id"], "revision": head, "placement": building[PLACEMENT],
         "asset": building.data[ASSET]}))
    select_only(building)
    before = set(bpy.data.objects.keys())
    with patch("blender_addon.operators.studio_sessions.subprocess.Popen") as launch:
        check(bpy.ops.bobbin.open_studio_session(allow_materials=True) == {"FINISHED"}, "session opened")
        check(launch.call_count == 1 and "--disable-autoexec" in launch.call_args.args[0], "separate Blender launch")
    check(set(bpy.data.objects.keys()) == before, "guide and editable objects cleaned from the main scene")
    bpy.ops.wm.save_as_mainfile(filepath=str(WORLD / "original.blend"))

elif PHASE == "import":
    bpy.ops.wm.open_mainfile(filepath=str(WORLD / "original.blend"))
    bpy.context.scene.bobbin_world.wait_for_ack = False
    head, rev = revision()
    building = bpy.data.objects["Window fixture building"]
    neighbour = bpy.data.objects["Neighbour (shared mesh)"]
    old_mesh, old_asset = building.data, building.data[ASSET]
    originals = list(old_mesh.materials)
    facade = originals[0]
    facade_colour = tuple(next(n for n in facade.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
                          .inputs["Base Color"].default_value)
    n_materials = len(bpy.data.materials)
    session = next((WORLD / "studio_sessions").iterdir())
    check(bpy.ops.bobbin.import_studio_preview(filepath=str(session / "edit.blend")) == {"FINISHED"}, "preview imported")
    preview = bpy.context.active_object
    mats = list(preview.data.materials)
    check(mats[1] is originals[1] and mats[2] is originals[2], "unchanged window materials map to the originals")
    check(mats[0] is not facade and mats[0].name == "Fixture facade (edited)" and "bobbin_material_id" not in mats[0],
          "edited facade becomes a new material without the original's identity")
    check(mats[3].name.startswith("Session trim"), "material new in the session is kept")
    check(len(bpy.data.materials) == n_materials + 2, "no stray session copies (only the 2 new materials)")
    check(tuple(next(n for n in facade.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"]
                .default_value) == facade_colour, "shared original facade material is unchanged")
    check(preview.bobbin.role == "REFERENCE" and PLACEMENT not in preview, "preview is a non-publishing reference")
    check(bpy.ops.bobbin.apply_studio_preview() == {"FINISHED"}, "preview applied to the original placement")
    check(building.data is not old_mesh and building.data[ASSET] != old_asset, "edited building gets a unique asset")
    check(neighbour.data is old_mesh and old_mesh[ASSET] == old_asset and list(old_mesh.materials) == originals,
          "neighbour keeps the shared mesh, asset and materials")
    check(states(building)[building.name] == "new asset", "status: edited building is a new, unpublished asset")
    bpy.data.objects.remove(preview)
    select_only(building)
    publish("SELECTED")
    head2, rev2 = revision()
    check(head2 != head and rev2["parent"] == head, "Publish Selected made one delta revision")
    by_id = {p["id"]: p for p in rev2["placements"]}
    check(by_id[building[PLACEMENT]]["asset"] == building.data[ASSET], "building placement uses the new asset")
    check(by_id[neighbour[PLACEMENT]]["asset"] == old_asset, "neighbour placement still uses the old asset")
    names = {m["name"] for m in rev2["materials"].values()}
    check({"Fixture_facade", "Fixture_facade__edited_", "Session_trim"} <= names,
          f"edited and new materials published alongside the original ({sorted(names)})")
    old_facade = [m for k, m in rev["materials"].items() if m["name"].startswith("Fixture_facade")]
    check(old_facade and all(rev2["materials"].get(k) == m for k, m in rev["materials"].items()
                             if m["name"].startswith("Fixture_facade")), "original facade material record unchanged")
    check(states(building, neighbour) == {building.name: "published", neighbour.name: "published"},
          "status after publishing: both published")
else:
    raise ValueError(PHASE)
blender_addon.unregister()
print("PASS: building workflow phase", PHASE)
