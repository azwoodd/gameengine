"""Multipart isolated Studio edit session, end to end, in three fresh Blender processes on a new synthetic world:

  setup   new world + test world + a building made of separate walls, roof and two instanced window panes (rotated,
          with geometry baked away from each part's origin), a neighbour building and a third window instance of the
          same mesh; Publish (full). Studio selects the four parts (protocol v2); one isolated session opens.
  edit    the separate Blender (bootstrap): one straightened modelling frame with the layout preserved, one shared set
          of guides that excludes the parts and shows the neighbours, the Window material operator available; assign a
          Window material to the front wall, lift the roof (object move), reshape one pane; save.
  import  stale member refused with nothing added; preview only for the changed parts; a moved preview refuses the
          whole apply; apply; unchanged pane and neighbour keep the shared asset; Publish Selected (Delta); rollback.

    scripts/windows/Run-BlenderTest.ps1 -Test tests/blender_studio_group_session.py PHASE <new world folder>

BOBBIN_KEEP_PUBLISH=1 skips the final rollback, so Studio can render the published building afterwards
(tests/studio/group_window_material.json).
"""
import json
import math
import os
from pathlib import Path
import sys
from unittest.mock import patch

import bmesh
import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PHASE, WORLD = sys.argv[sys.argv.index("--") + 1:][:2]
WORLD = Path(WORLD).resolve()
EXPECT = WORLD / "group_expect.json"
HEADING = math.radians(23)
PARTS = ("Group walls", "Group roof", "Group window A", "Group window B")


def check(value, message):
    if not value:
        raise AssertionError(message)
    print("PASS:", message, flush=True)


def centre(obj):
    return sum((obj.matrix_world @ v.co for v in obj.data.vertices), Vector()) / len(obj.data.vertices)


def front_face(mesh, normal_world, matrix):
    rotation = matrix.to_3x3()
    return max(mesh.polygons, key=lambda p: (rotation @ p.normal).normalized().dot(normal_world))


if PHASE == "edit":
    session = next((WORLD / "studio_sessions").iterdir())
    from blender_addon.services import studio_session_bootstrap
    sys.argv = [sys.argv[0], "--", str(session)]
    studio_session_bootstrap.main()
    expect = json.loads(EXPECT.read_text())
    parts = {o["studio_member"]: o for o in bpy.context.scene.objects if o.get("studio_member")}
    check(set(parts) == set(expect["placements"].values()), "every selected part is in the one session")
    by = {name: parts[pid] for name, pid in expect["placements"].items()}
    check(all(o.matrix_basis == Matrix.Identity(4) for o in parts.values()), "parts start with applied transforms")
    check(set(bpy.context.selected_objects) == set(parts.values()), "all parts selected on open")

    verts = [v.co for o in parts.values() for v in o.data.vertices]
    lo = [min(v[k] for v in verts) for k in range(3)]
    hi = [max(v[k] for v in verts) for k in range(3)]
    check(abs(lo[2]) < 1e-3 and abs(lo[0] + hi[0]) < 1e-3 and abs(lo[1] + hi[1]) < 1e-3,
          "group centred on the modelling origin with its base on Z=0")
    walls = by["Group walls"].data.vertices
    mid = centre(by["Group walls"])     # the group is centred on its whole bounds (panes sit proud of the walls)
    check(all(abs(abs(v.co.x - mid.x) - 6.0) < 1e-3 and abs(abs(v.co.y - mid.y) - 4.0) < 1e-3 for v in walls),
          "rotated building straightened onto the modelling axes")
    for name, d in expect["distances"].items():
        check(abs((centre(by[name]) - centre(by["Group walls"])).length - d) < 1e-3, f"layout preserved: {name}")

    names = [o.name for o in bpy.context.scene.objects if o.get("studio_reference")]
    for guide in ("BM_GREEN_ENVELOPE_REFERENCE", "BM_GREEN_FOOTPRINT_REFERENCE", "BM_GROUND_REFERENCE",
                  "BM_NORTH_REFERENCE", "BM_SURROUNDINGS_REFERENCE"):
        check(sum(n.startswith(guide) for n in names) == 1, f"one shared {guide}")
    envelope = bpy.data.objects["BM_GREEN_ENVELOPE_REFERENCE"].data.vertices
    check(all(abs(max(v.co[k] for v in envelope) - hi[k]) < 1e-3 and abs(min(v.co[k] for v in envelope) - lo[k]) < 1e-3
              for k in range(3)), "envelope bounds the whole group")
    around = [v.co for v in bpy.data.objects["BM_SURROUNDINGS_REFERENCE"].data.vertices]
    for name, part in by.items():
        check(not any((v - part.data.vertices[0].co).length < 1e-4 for v in around),
              f"surroundings exclude the edited part: {name}")
    origin = centre(by["Group walls"])
    check(any(abs((v - origin).length - expect["neighbour_corner"]) < 1e-3 for v in around),
          "surroundings show the neighbouring building where it really is")

    # Window material assigned inside the isolated session with the real operator.
    check(hasattr(bpy.types, "BOBBIN_OT_assign_window_material"), "Window material operator available in session")
    check(not hasattr(bpy.types, "BOBBIN_OT_publish"), "publishing is not available in the session")
    wall_obj = by["Group walls"]
    for o in bpy.context.selected_objects:
        o.select_set(False)
    wall_obj.select_set(True)
    bpy.context.view_layer.objects.active = wall_obj
    south = min(wall_obj.data.polygons, key=lambda p: p.center.y).index
    bpy.ops.object.mode_set(mode="EDIT")
    bm = bmesh.from_edit_mesh(wall_obj.data)
    bm.faces.ensure_lookup_table()
    for f in bm.faces:
        f.select = f.index == south
    bmesh.update_edit_mesh(wall_obj.data)
    check(bpy.ops.bobbin.assign_window_material("EXEC_DEFAULT", style="drawn", interior="office", mapping="world")
          == {"FINISHED"},
          "Window material assigned to the selected wall face")
    bpy.ops.object.mode_set(mode="OBJECT")

    by["Group roof"].location.z += 0.5                      # whole part moved in Object Mode
    for v in by["Group window A"].data.vertices:            # geometry edit
        v.co.x += 0.25
    by["Group window A"].data.update()
    bpy.ops.wm.save_as_mainfile(filepath=str(session / "edit.blend"))
    print("PASS: group session phase edit")
    sys.exit(0)

os.environ.setdefault("BOBBIN_ENGINE_DIR", str(ROOT))
import blender_addon  # noqa: E402
blender_addon.register()
from blender_addon.services import tasks  # noqa: E402
from blender_addon.services.identity import ASSET, PLACEMENT  # noqa: E402


def publish(scope):
    assert bpy.ops.bobbin.publish(scope=scope, mode="SCENE" if scope == "ALL" else "DELTA") == {"FINISHED"}
    task = tasks.current()
    tasks.run_until_idle(900)
    from blender_addon.services import publish as pub
    code = task.exit_code if task.exit_code is not None else (0 if task.state == "done" else None)
    assert code == 0, f"publish failed: {pub.last.get('message')} | {list(task.log)[-5:]}"


def revision():
    head = (WORLD / "store" / "active").read_text().strip()
    return head, json.loads((WORLD / "store" / "revisions" / head).read_bytes())


def make(name, verts, faces, matrix, material, mesh=None):
    if mesh is None:
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(verts, [], faces)
        mesh.update()
        mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.matrix_world = matrix
    return obj


def box(w, d, h, off, top=True):
    ox, oy, oz = off
    v = [(ox + x, oy + y, oz + z) for z in (0, h) for x, y in ((-w, -d), (w, -d), (w, d), (-w, d))]
    f = [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)] + ([(4, 5, 6, 7)] if top else [])
    return v, f


def material(name, colour):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"].default_value = colour
    return m


def select_only(*objs):
    for o in bpy.context.selected_objects:
        o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]


if PHASE == "setup":
    check(not WORLD.exists(), "world folder is new")
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    assert bpy.ops.bobbin.new_world(directory=str(WORLD), origin_e=383000, origin_n=397500) == {"FINISHED"}
    scene = bpy.context.scene
    scene.bobbin_world.world_dir = str(WORLD)
    assert bpy.ops.bobbin.create_test_world() == {"FINISHED"}
    scene.bobbin_world.wait_for_ack = False

    brick, slate, frame_mat = (material("Group brick", (0.5, 0.2, 0.15, 1)), material("Group slate", (0.1, 0.1, 0.12, 1)),
                               material("Group glazing", (0.3, 0.4, 0.5, 1)))
    # Real materials use image files and node groups, which Blender renames (".001") when a session copy returns.
    image = bpy.data.images.new("group_brick.png", 8, 8)
    image.generated_color = (0.55, 0.27, 0.18, 1)       # visibly brick in the engine screenshots
    image.filepath_raw, image.file_format = str(WORLD / "group_brick.png"), "PNG"
    image.save()
    image = bpy.data.images.load(str(WORLD / "group_brick.png"), check_existing=False)
    image.name = "group_brick.png"
    for textured in (brick, slate):
        node = textured.node_tree.nodes.new("ShaderNodeTexImage")
        node.image = image
        shader = next(n for n in textured.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        textured.node_tree.links.new(node.outputs["Color"], shader.inputs["Base Color"])
    group = bpy.data.node_groups.new("Group roughness", "ShaderNodeTree")
    group.interface.new_socket("Value", in_out="OUTPUT", socket_type="NodeSocketFloat")
    value = group.nodes.new("ShaderNodeValue")
    value.outputs[0].default_value = 0.2
    group.links.new(value.outputs[0], group.nodes.new("NodeGroupOutput").inputs[0])
    holder = frame_mat.node_tree.nodes.new("ShaderNodeGroup")
    holder.node_tree = group
    from blender_addon.services.studio_sessions import material_signature
    twin, twin_group = frame_mat.copy(), group.copy()
    twin.node_tree.nodes[holder.name].node_tree = twin_group
    check(material_signature(twin) == material_signature(frame_mat), "a renamed copy of a node group is not an edit")
    twin_group.nodes[value.name].outputs[0].default_value = 0.9
    check(material_signature(twin) != material_signature(frame_mat), "an edit inside a node group is detected")
    bpy.data.materials.remove(twin)
    bpy.data.node_groups.remove(twin_group)

    building = Matrix.Translation((-40, 40, 0)) @ Matrix.Rotation(HEADING, 4, "Z")

    def at(offset):        # a part whose mesh is baked away from its object origin
        return building @ Matrix.Translation(-Vector(offset))

    v, f = box(6, 4, 7, (30, 12, 0), top=False)
    walls = make("Group walls", v, f, at((30, 12, 0)), brick)
    v, f = box(6, 4, 0.6, (-18, 5, 7))
    roof = make("Group roof", v, f, at((-18, 5, 0)), slate)
    pane = [(-0.6, 0, 0), (0.6, 0, 0), (0.6, 0, 1.4), (-0.6, 0, 1.4)]
    win_a = make("Group window A", pane, [(0, 1, 2, 3)], building @ Matrix.Translation((-3, -4.02, 1)), frame_mat)
    win_b = make("Group window B", None, None, building @ Matrix.Translation((3, -4.02, 1)), None, win_a.data)
    v, f = box(4, 4, 5, (0, 0, 0))
    other = make("Neighbour block", v, f, building @ Matrix.Translation((18, 0, 0)), brick)
    win_c = make("Neighbour window", None, None, building @ Matrix.Translation((18, -4.02, 1)), None, win_a.data)
    bpy.context.view_layer.update()
    select_only(walls, roof, win_a, win_b, other, win_c)
    assert bpy.ops.bobbin.identify() == {"FINISHED"}
    publish("ALL")
    head, _ = revision()
    parts = [bpy.data.objects[n] for n in PARTS]
    world = json.loads((WORLD / "world.json").read_text())
    (WORLD / "store" / "studio_selection.json").write_text(json.dumps(
        {"version": 2, "world": world["id"], "revision": head,
         "placements": [{"placement": o[PLACEMENT], "asset": o.data[ASSET]} for o in parts]}))
    EXPECT.write_text(json.dumps({
        "placements": {o.name: o[PLACEMENT] for o in parts},
        "distances": {o.name: (centre(o) - centre(walls)).length for o in parts[1:]},
        "neighbour_corner": (other.matrix_world @ other.data.vertices[6].co - centre(walls)).length}))
    before = (set(bpy.data.objects.keys()), set(bpy.data.collections.keys()))
    with patch("blender_addon.operators.studio_sessions.subprocess.Popen") as launch:
        check(bpy.ops.bobbin.open_studio_session(allow_materials=True) == {"FINISHED"}, "group session opened")
        check(launch.call_count == 1 and "--disable-autoexec" in launch.call_args.args[0], "one separate Blender launch")
    check((set(bpy.data.objects.keys()), set(bpy.data.collections.keys())) == before,
          "temporary session objects cleaned from the main scene")
    check(win_a.data is win_b.data and len(list((WORLD / "studio_sessions").iterdir())) == 1,
          "source scene untouched; exactly one session")
    bpy.ops.wm.save_as_mainfile(filepath=str(WORLD / "original.blend"))

elif PHASE == "import":
    bpy.ops.wm.open_mainfile(filepath=str(WORLD / "original.blend"))
    bpy.context.scene.bobbin_world.wait_for_ack = False
    head, rev = revision()
    parts = [bpy.data.objects[n] for n in PARTS]
    walls, roof, win_a, win_b = parts
    other_win = bpy.data.objects["Neighbour window"]
    shared = win_a.data
    old = {o.name: (o.data, o.data[ASSET], o.matrix_world.copy(), o[PLACEMENT],
                    [o.matrix_world @ v.co for v in o.data.vertices]) for o in parts}
    brick = walls.data.materials[0]
    session = next((WORLD / "studio_sessions").iterdir())
    edit = str(session / "edit.blend")
    frame = Matrix(json.loads((session / "session.json").read_text())["frame"])

    def inventory():
        return (len(bpy.data.objects), len(bpy.data.meshes), len(bpy.data.materials))

    start = inventory()
    win_b.location.x += 0.5
    bpy.context.view_layer.update()
    check(bpy.ops.bobbin.import_studio_preview(filepath=edit) == {"CANCELLED"}, "one stale member refuses the import")
    check(inventory() == start, "refused import adds nothing")
    win_b.matrix_world = old[win_b.name][2]
    bpy.context.view_layer.update()

    from blender_addon.services import mcp_inbox

    def request(kind):
        return mcp_inbox.handle(bpy.context, WORLD, kind, {"session": session.name})

    check(request("import_session")["ok"], "group preview imported (through the engine MCP request)")
    previews = {o["studio_original"]: o for o in bpy.context.scene.objects if o.get("studio_original")}
    check(set(previews) == {walls[PLACEMENT], roof[PLACEMENT], win_a[PLACEMENT]},
          "previews only for the three changed parts")
    check(all(p.bobbin.role == "REFERENCE" and p.hide_render and PLACEMENT not in p and ASSET not in p.data
              for p in previews.values()), "previews are non-publishing references without identities")
    for obj in (walls, roof, win_a):
        p = previews[obj[PLACEMENT]]
        bpy.context.view_layer.update()
        got = p.matrix_world
        check(all(abs(got[i][j] - old[obj.name][2][i][j]) < 1e-5 for i in range(4) for j in range(4)),
              f"{obj.name}: preview at the original transform ({[round(v, 4) for v in got.translation]})")
    got = [previews[walls[PLACEMENT]].matrix_world @ v.co for v in previews[walls[PLACEMENT]].data.vertices]
    check(all((a - b).length < 1e-3 for a, b in zip(got, old[walls.name][4])),
          "walls return to their exact geographic coordinates")
    p = previews[roof[PLACEMENT]]
    check(all((p.matrix_world @ v.co - w - Vector((0, 0, 0.5))).length < 1e-3
              for v, w in zip(p.data.vertices, old[roof.name][4])), "roof lifted exactly 0.5 m in the world")
    delta = frame.inverted().to_3x3() @ Vector((0.25, 0, 0))
    p = previews[win_a[PLACEMENT]]
    check(all((p.matrix_world @ v.co - w - delta).length < 1e-3 for v, w in zip(p.data.vertices, old[win_a.name][4])),
          "pane edit returns along the building's own axis")
    wall_mats = list(previews[walls[PLACEMENT]].data.materials)
    check(wall_mats[0] is brick and len(wall_mats) == 2 and wall_mats[1].bobbin.window
          and wall_mats[1].bobbin.window_type == "office", "walls keep brick and gain the Window material")
    check(inventory()[2] == start[2] + 1, "only the new Window material was added")
    check(list(previews[roof[PLACEMENT]].data.materials) == list(roof.data.materials)
          and list(previews[win_a[PLACEMENT]].data.materials) == list(win_a.data.materials),
          "untouched textured and node-group materials return as the originals")
    check(bpy.ops.bobbin.import_studio_preview(filepath=edit) == {"CANCELLED"}, "second import of one session refused")

    moved = previews[roof[PLACEMENT]]
    keep = moved.matrix_world.copy()
    moved.location.x += 1
    bpy.context.view_layer.update()
    select_only(previews[walls[PLACEMENT]])
    check(bpy.ops.bobbin.apply_studio_preview() == {"CANCELLED"}, "one moved preview refuses the whole apply")
    check(all(bpy.data.objects[n].data is old[n][0] for n in PARTS), "refused apply changes no part")
    moved.matrix_world = keep
    bpy.context.view_layer.update()
    applied = request("apply_session")
    check(applied["ok"] and applied["placements"], "group preview applied (through the engine MCP request)")

    for obj in (walls, roof, win_a):
        data, asset, matrix, placement, _ = old[obj.name]
        check(obj.data is not data and obj.data[ASSET] != asset and obj[PLACEMENT] == placement
              and obj.matrix_world == matrix and data.use_fake_user,
              f"{obj.name}: unique asset, same placement, old mesh kept")
    check(win_b.data is shared and other_win.data is shared and shared[ASSET] == old[win_b.name][1],
          "unchanged pane and neighbour instance keep the shared asset")
    check(set(bpy.context.selected_objects) == {walls, roof, win_a}, "only the changed parts selected for publishing")
    check(revision()[0] == head, "nothing published by import or apply")
    for p in previews.values():
        bpy.data.objects.remove(p)
    select_only(walls, roof, win_a)
    publish("SELECTED")
    head2, rev2 = revision()
    check(head2 != head and rev2["parent"] == head, "Publish Selected made one delta revision")
    new_by, old_by = ({p["id"]: p for p in r["placements"]} for r in (rev2, rev))
    for obj in (walls, roof, win_a):
        check(new_by[obj[PLACEMENT]]["asset"] == obj.data[ASSET], f"{obj.name}: new asset published")
    changed_ids = {walls[PLACEMENT], roof[PLACEMENT], win_a[PLACEMENT]}
    check(all(new_by[k] == v for k, v in old_by.items() if k not in changed_ids), "every other placement unchanged")
    check(any(m.get("window") for m in rev2["materials"].values()), "Window material published")
    if os.environ.get("BOBBIN_KEEP_PUBLISH") == "1":
        print("kept the published group edit for engine viewing", head2, flush=True)
    else:
        check(bpy.ops.bobbin.rollback(digest=head) == {"FINISHED"}, "rollback accepted")
        tasks.run_until_idle(300)
        check(revision()[0] == head, "rolled back to the revision before the group edit")
else:
    raise ValueError(PHASE)
blender_addon.unregister()
print("PASS: group session phase", PHASE)
