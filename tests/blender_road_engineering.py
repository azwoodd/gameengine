"""V1.5 road engineering in WorldBuilder on a new synthetic world (fixtures built here, nothing invented elsewhere):
Audit Roads finds a road at water level, a level crossing, an over-steep road, a wrong-level junction, an overpass
(a concrete bridge built with Bridge From Alignment, mesh collision) and its unramped approach steps; markers are
references and never published. Ground Layer From Outline lays industrial and paving layers over the terrain
without changing it, follows a terrain edit on Rebuild, and publishes with derived (varied library) materials.

    scripts/windows/Run-BlenderTest.ps1 -Test tests/blender_road_engineering.py <new world folder>
"""
import json
import os
from pathlib import Path
import sys

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("BOBBIN_ENGINE_DIR", str(ROOT))
WORLD = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
import blender_addon  # noqa: E402
blender_addon.register()
from blender_addon.services import tasks  # noqa: E402
from blender_addon.services.scene import fingerprint  # noqa: E402
from blender_addon.operators import road_engineering as RE  # noqa: E402
from blender_addon.operators.roads import PARAMS  # noqa: E402


def check(value, message):
    if not value:
        raise AssertionError(message)
    print("PASS:", message, flush=True)


def curve(name, pts, **props):
    c = bpy.data.curves.new(name, "CURVE")
    sp = c.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for k, p in enumerate(pts):
        sp.points[k].co = (*p, 1)
    o = bpy.data.objects.new(name, c)
    bpy.context.scene.collection.objects.link(o)
    for k, v in props.items():
        o[k] = v
    return o


def terrain_z(tree, x, y):
    return RE._down(tree, x, y, 500.0)[0].z


check(not WORLD.exists(), "world folder is new")
for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)
assert bpy.ops.bobbin.new_world(directory=str(WORLD), origin_e=383000, origin_n=397500) == {"FINISHED"}
scene = bpy.context.scene
scene.bobbin_world.world_dir = str(WORLD)
assert bpy.ops.bobbin.create_test_world() == {"FINISHED"}
scene.bobbin_world.wait_for_ack = False
terrain = [o for o in scene.objects if RE._is_terrain(o)]
check(len(terrain) == 1, "test world terrain found")
T = RE._bvh(terrain)
road = json.dumps({"width": 6.0, "pavement": 2.0})

# Fixtures (heights relative to the terrain under them).
z0 = terrain_z(T, -70, -70)
bpy.ops.mesh.primitive_plane_add(size=1, location=(-70, -70, z0 + 0.05))
canal = bpy.context.active_object
canal.scale = (8, 40, 1)
bpy.ops.object.transform_apply(scale=True)
canal.name = "Fixture canal"
canal.bobbin.role = "WATER"
curve("Canal lane", [(-90, -70, z0 + 0.15), (-50, -70, z0 + 0.15)], **{PARAMS: road})
zr = terrain_z(T, -70, -30)
curve("Mill road", [(-90, -30, zr + 0.05), (-50, -30, zr + 0.05)], **{PARAMS: road})
curve("Goods line", [(-70, -45, zr + 0.05), (-70, -15, zr + 0.05)], bobbin_railway=json.dumps({"tracks": 1}))
zs = terrain_z(T, 60, -80)
curve("Steep brow", [(60, -90, zs), (60, -50, zs + 8.0)], **{PARAMS: road})
zm = terrain_z(T, 70, 30)
curve("Main street", [(40, 30, zm + 0.05), (95, 30, zm + 0.05)], **{PARAMS: road})
curve("Raised spur", [(70, 30, zm + 1.3), (70, 60, zm + 1.6)], **{PARAMS: road})
zb = terrain_z(T, 0, 85)
under = curve("Under road", [(-10, 70, zb + 0.05), (-10, 99, zb + 0.05)], **{PARAMS: road})
deck = curve("Flyover", [(-40, 85, zb + 8.0), (20, 85, zb + 8.0)], **{PARAMS: json.dumps({"width": 7.3, "pavement": 1.5})})
for o in bpy.context.selected_objects:
    o.select_set(False)
under.select_set(True)
deck.select_set(True)
bpy.context.view_layer.objects.active = deck
r = bpy.ops.bobbin.bridge("EXEC_DEFAULT", family="concrete", clearance=5.0)
check(r == {"FINISHED"}, "concrete bridge built under the flyover alignment")

# ---- audit ----
check(bpy.ops.bobbin.audit_roads() == {"FINISHED"}, "Audit Roads runs")
found = RE.last["findings"]
kinds = {(f["kind"], f["subject"]) for f in found}
for kind, subject in (("road at water level", "Canal lane"), ("level crossing", "Mill road"),
                      ("gradient", "Steep brow"), ("wrong-level junction", "Raised spur"),
                      ("overpass", "Flyover")):
    check((kind, subject) in kinds, f"finds {kind}: {subject}")
check(any(f["kind"] == "approach step" and f["subject"].startswith("Flyover") for f in found),
      "finds the flyover's unramped approach steps")
check(not any(f["kind"] == "bridge collision" for f in found), "bridge spans use mesh collision (render = collision)")
report = json.loads((WORLD / "source" / "worldbuilder" / "road_audit.json").read_text())
check(report["findings"] == json.loads(json.dumps(found)), "report written to source/worldbuilder/road_audit.json")
coll = next(c for c in bpy.data.collections if c.get(RE.AUDIT_TAG) is True)
mk = coll.objects
check(len(mk) == len(found) and all(m.bobbin.role == "REFERENCE" for m in mk), f"{len(mk)} reference markers")
keep = bpy.data.objects.new("User object in the audit collection", None)
coll.objects.link(keep)
check(bpy.ops.bobbin.audit_roads() == {"FINISHED"} and keep.name in coll.objects and len(coll.objects) == len(found) + 1,
      "re-running the audit replaces only its own markers")
coll.objects.unlink(keep)
bpy.data.objects.remove(keep)
mk = [o for o in coll.objects]

# ---- ground layers ----
terrain_fp = fingerprint(terrain[0].data, terrain[0])
zg = terrain_z(T, 25, -25)
out1 = curve("Yard outline", [(20, -30, zg), (32, -30, zg), (32, -18, zg), (24, -14, zg), (20, -18, zg)])
for o in bpy.context.selected_objects:
    o.select_set(False)
bpy.context.view_layer.objects.active = out1
check(bpy.ops.bobbin.ground_patch("EXEC_DEFAULT", ground_class="industrial", resolution=0.5) == {"FINISHED"},
      "industrial ground layer from a curve outline")
bpy.ops.mesh.primitive_plane_add(size=6, location=(40, -25, zg))
out2 = bpy.context.active_object
out2.name = "Square outline"
check(bpy.ops.bobbin.ground_patch("EXEC_DEFAULT", ground_class="paving", resolution=0.5) == {"FINISHED"},
      "paving ground layer from a flat mesh outline")
p1 = bpy.data.objects[out1[RE.OUTLINE_OF]]
p2 = bpy.data.objects[out2[RE.OUTLINE_OF]]
lift = [v.co.z - terrain_z(T, v.co.x, v.co.y) for v in p1.data.vertices]
check(min(lift) > 0.005 and max(lift) < 0.05, f"layer follows the terrain {min(lift):.3f}-{max(lift):.3f} m above it")
check(fingerprint(terrain[0].data, terrain[0]) == terrain_fp, "terrain unchanged (non-destructive)")
check(out1.bobbin.role == "REFERENCE" and out2.bobbin.role == "REFERENCE", "outlines are references")
m1, m2 = p1.data.materials[0], p2.data.materials[0]
check(m1.bobbin.library == "concrete" and m1.bobbin.var_wear > 0.5 and m2.bobbin.library == "pavement",
      "industrial = varied concrete, paving = pavement")
# terrain edit -> rebuild follows it
for v in terrain[0].data.vertices:
    if 15 < v.co.x + terrain[0].location.x < 37 and -35 < v.co.y + terrain[0].location.y < -10:
        v.co.z += 1.0
terrain[0].data.update()
check(bpy.ops.bobbin.rebuild_ground_patches() == {"FINISHED"}, "Rebuild Ground Layers")
T = RE._bvh(terrain)
lift = [v.co.z - terrain_z(T, v.co.x, v.co.y) for v in p1.data.vertices]
check(min(lift) > 0.005 and max(lift) < 0.05, "rebuilt layer follows the edited terrain")

# ---- tampered settings (custom properties in a .blend are not trusted) ----
good = p1[RE.GROUND]
p1[RE.GROUND] = json.dumps({"class": "industrial", "outline": out1.name, "resolution": 1e-9, "offset": 50})
check(RE.patch_spec(p1)["resolution"] == 0.1 and RE.patch_spec(p1)["offset"] == 0.2, "spec values are clamped")
p1[RE.GROUND] = "{not json"
check(bpy.ops.bobbin.rebuild_ground_patches() == {"FINISHED"} and RE.patch_spec(p1) is None,
      "an unreadable spec is skipped with a warning, not a crash")
p1[RE.GROUND] = good
terrain_fp = fingerprint(terrain[0].data, terrain[0])
decoy = curve("Decoy outline", [(50, -30, zg), (56, -30, zg), (56, -24, zg)])
decoy[RE.OUTLINE_OF] = terrain[0].name                    # points at the terrain: must never be overwritten
bpy.context.view_layer.objects.active = decoy
check(bpy.ops.bobbin.ground_patch("EXEC_DEFAULT", ground_class="gravel") == {"FINISHED"}, "gravel layer")
check(fingerprint(terrain[0].data, terrain[0]) == terrain_fp and decoy[RE.OUTLINE_OF] != terrain[0].name,
      "a reference to a foreign object is not reused: a new patch is made, the terrain is untouched")

# ---- publish ----
for o in bpy.context.selected_objects:
    o.select_set(False)
for o in scene.objects:
    if o.type == "MESH" and o.bobbin.role == "NONE":
        o.select_set(True)
bpy.context.view_layer.objects.active = p1
bpy.ops.bobbin.identify()
assert bpy.ops.bobbin.publish(scope="ALL", mode="SCENE") == {"FINISHED"}
task = tasks.current()
tasks.run_until_idle(900)
from blender_addon.services import publish as pub  # noqa: E402
code = task.exit_code if task.exit_code is not None else (0 if task.state == "done" else None)
check(code == 0, f"publish {pub.last.get('message')}")
head = (WORLD / "store" / "active").read_text().strip()
rev = json.loads((WORLD / "store" / "revisions" / head).read_bytes())
pids = {p["id"] for p in rev["placements"]}
check(p1["bobbin_placement_id"] in pids and p2["bobbin_placement_id"] in pids, "both ground layers published")
check(not any(m.get("bobbin_placement_id") in pids for m in mk), "audit markers not published")
check(out2.get("bobbin_placement_id") not in pids, "outline not published")
mats = [m for m in rev["materials"].values() if "variation" in m and m["name"].startswith(("concrete", "pavement"))]
check(len(mats) >= 2, f"ground materials published as varied library records ({[m['name'] for m in mats]})")
check(RE.last["summary"].get("error"), "audit summary has errors")
print("PASS: road engineering")
blender_addon.unregister()
