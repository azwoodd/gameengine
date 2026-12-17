"""Blender background job: a canvas rucksack with leather shoulder straps for the survival looks.

blender -b -t 2 --factory-startup --python-exit-code 1 -P survival_bag.py -- SEX OUT

The bag is a closed canvas body (back, front, sides, bottom, top) shaped by Blender cloth with a little
internal pressure, so it sags and creases like a stuffed rucksack, with a lid flap that falls over the
front under gravity. Straps are leather ribbons laid over the shoulders on the body's own surface.
Both are bound to the rig (spine and collar bones) and exported as rigged GLBs with metric UVs.
Writes only to OUT. Run under scripts/guard.py with BLENDER_USER_RESOURCES set to the factory profile."""
import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

root = Path("D:/WorldForge/Factory")
tools = root / "Tools"
sys.path[:0] = [str(tools / "bobbinmill_character_factory")]
import core, worker  # noqa: E402
worker.enable(bpy, ["bl_ext.user_default.mpfb"])
from bl_ext.user_default.mpfb.services.humanservice import HumanService as H  # noqa: E402
from bl_ext.user_default.mpfb.services.targetservice import TargetService as T  # noqa: E402
from bl_ext.user_default.mpfb.services.exportservice import ExportService as E  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:]
sex, out = args[0], Path(args[1])
out.mkdir(parents=True, exist_ok=True)

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete()
macro = T.get_default_macro_info_dict()
macro.update(gender=float(sex == "male"))
body = H.create_human(macro_detail_dict=macro)
T.bake_targets(body)
rig = H.add_builtin_rig(body, "game_engine")
bpy.context.view_layer.update()
E.bake_modifiers_remove_helpers(body)
for mod in list(body.modifiers):
    if mod.type in {"MASK", "SUBSURF"}:
        body.modifiers.remove(mod)
bpy.context.view_layer.update()

# The body faces -Y, so its back is +Y. Measure the back at chest height from the evaluated surface.
dg = bpy.context.evaluated_depsgraph_get()
evaluated = body.evaluated_get(dg)
mesh = evaluated.to_mesh()
points = np.array([body.matrix_world @ v.co for v in mesh.vertices])
tree = BVHTree.FromObject(body, dg)
evaluated.to_mesh_clear()
height = points[:, 2].max() - points[:, 2].min()
bones = {b.name: rig.matrix_world @ b.head_local for b in rig.data.bones}
chest_z = bones["spine_03"].z
neck_z = bones["neck_01"].z
# --- the bag: canvas box, 31 x 15 x 42 cm, its top just under the shoulder line
W, D, Hh = .31 * (1 if sex == "male" else .92), .15, .42 * (1 if sex == "male" else .93)
top = neck_z - .10
# Its back panel rests on whatever stands proudest behind it: shoulder blades, or lower down the seat.
behind = points[(np.abs(points[:, 0]) < W / 2) & (points[:, 2] > top - Hh) & (points[:, 2] < top)]
back_y = behind[:, 1].max()
blade_y = points[(np.abs(points[:, 0]) < .06) & (np.abs(points[:, 2] - (chest_z + .02)) < .03)][:, 1].max()
print("height", round(height, 3), "chest", round(chest_z, 3), "back", round(back_y, 3), flush=True)
centre = Vector((0, back_y + .012 + D / 2, top - Hh / 2))
bpy.ops.mesh.primitive_cube_add(size=1, location=centre)
bag = bpy.context.active_object
bag.name = "Bag"
bag.scale = (W, D, Hh)
bpy.ops.object.transform_apply(location=True, scale=True)  # vertices in world space from here on
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.subdivide(number_cuts=9)
bpy.ops.mesh.select_all(action="SELECT")
# Metric UVs before anything moves: each panel projected along its axis, 1 unit = 1 m.
bpy.ops.uv.cube_project(cube_size=2.0, scale_to_bounds=False, correct_aspect=False)
bpy.ops.uv.pack_islands(rotate=False, scale=False, margin=.02)
bpy.ops.object.mode_set(mode="OBJECT")

xyz = np.array([v.co for v in bag.data.vertices])
print("box", xyz.min(0).round(3), xyz.max(0).round(3), flush=True)
# A stuffed canvas sack, not a box: round the edges and corners, bulge the front and sides, draw
# the mouth in where the cord cinches it, and flatten the back where it rides against the body.
for v in bag.data.vertices:
    q = v.co - centre
    u, d, h = q.x / (W / 2), (q.y + D / 2) / D, q.z / (Hh / 2)  # -1..1, 0 back..1 front, -1..1
    round_ = 1 - .16 * (abs(u) ** 3) * (abs(h) ** 3)                                 # soften corners
    belly = .55 + .45 * math.cos(h * math.pi / 2)                                    # fullest mid-height
    cinch = 1 - .22 * max(0., h - .55) / .45                                         # drawn in at the mouth
    v.co.x = centre.x + q.x * round_ * cinch * (.92 + .08 * belly)
    v.co.y = centre.y - D / 2 + d * D * (.55 + .45 * belly) * cinch * (1 - .25 * abs(u) ** 4)
    v.co.z = q.z + (top - Hh / 2) - .012 * (abs(u) ** 2) * (h < -.8)

xyz = np.array([v.co for v in bag.data.vertices])
print("sack", xyz.min(0).round(3), xyz.max(0).round(3), flush=True)
# A short settle under gravity with the back panel held: the load slumps, the front creases.
pin = bag.vertex_groups.new(name="pin")
for v in bag.data.vertices:
    w = max(0., 1 - (v.co.y - (centre.y - D / 2)) / (D * .35))
    if v.co.z > top - .03:
        w = max(w, .6)
    if w > 0:
        pin.add([v.index], w, "REPLACE")
cloth = bag.modifiers.new("Cloth", "CLOTH")
s = cloth.settings
s.quality = 8
s.mass = .4
s.tension_stiffness = s.compression_stiffness = 45
s.shear_stiffness = 20
s.bending_stiffness = 6
s.use_pressure = True
s.uniform_pressure_force = .8
s.pin_stiffness = 8
s.vertex_group_mass = "pin"
cloth.point_cache.frame_start, cloth.point_cache.frame_end = 1, 70

# The lid: a canvas flap hinged on the top back edge, long enough to fall over the front.
lid_w, lid_l = W + .02, D + .17
bpy.ops.mesh.primitive_grid_add(x_subdivisions=16, y_subdivisions=16, size=1,
                                location=(0, centre.y - D / 2 + lid_l / 2 + .004, top + .012))
lid = bpy.context.active_object
lid.name = "Lid"
lid.scale = (lid_w, lid_l, 1)
bpy.ops.object.transform_apply(scale=True)
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.uv.cube_project(cube_size=2.0, scale_to_bounds=False, correct_aspect=False)
bpy.ops.object.mode_set(mode="OBJECT")
lid_pin = lid.vertex_groups.new(name="pin")
for v in lid.data.vertices:
    if (lid.matrix_world @ v.co).y < centre.y - D / 2 + .024:  # the hinge, sewn to the back panel
        lid_pin.add([v.index], 1.0, "REPLACE")
bag_collision = bag.modifiers.new("Collision", "COLLISION")
bag.collision.thickness_outer = .004
flap = lid.modifiers.new("Cloth", "CLOTH")
f = flap.settings
f.quality = 6
f.mass = .3
f.tension_stiffness = f.compression_stiffness = 30
f.bending_stiffness = 2.5
f.vertex_group_mass = "pin"
flap.point_cache.frame_start, flap.point_cache.frame_end = 1, 70
for frame in range(1, 71):
    bpy.context.scene.frame_set(frame)
for ob in (bag, lid):
    bpy.context.view_layer.objects.active = ob
    for mod in list(ob.modifiers):
        if mod.type == "CLOTH":
            bpy.ops.object.modifier_apply(modifier=mod.name)
        elif mod.type == "COLLISION":
            ob.modifiers.remove(mod)
    xyz = np.array([v.co for v in ob.data.vertices])
    print(ob.name, "settled", xyz.min(0).round(3), xyz.max(0).round(3), flush=True)

# Thickness: the lid is a single layer of heavy canvas; a thin solidify keeps it from reading as paper.
# The sack is closed, so it needs none.
for ob, t in ((lid, .004),):
    sol = ob.modifiers.new("Solidify", "SOLIDIFY")
    sol.thickness = t
    sol.offset = -1
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.modifier_apply(modifier="Solidify")
bpy.ops.object.select_all(action="DESELECT")
bag.select_set(True)
lid.select_set(True)
bpy.context.view_layer.objects.active = bag
bpy.ops.object.join()
bag = bpy.context.active_object
bag.name = "Bag"
bpy.ops.object.shade_smooth()


# --- straps: leather ribbons following the body surface from the bag's top over each shoulder,
# under the arm and back to the bag's lower corners.
def strap(side):
    sign = -1 if side == "l" else 1
    clav = bones["clavicle_" + side]
    upper = bones["upperarm_" + side]
    x0 = sign * W * .32
    path = [Vector((x0, centre.y - D / 2 + .01, top - .02)),
            Vector((sign * .09, blade_y + .01, neck_z - .015)),
            Vector((sign * (abs(clav.x) * .6 + .045), (clav.y + blade_y) / 2, clav.z + .055)),
            Vector((sign * (abs(clav.x) * .6 + .065), clav.y - .07, clav.z + .02)),
            Vector((sign * (abs(upper.x) * .55 + .03), clav.y - .11, chest_z + .03)),
            Vector((sign * (abs(upper.x) * .62 + .05), clav.y - .07, chest_z - .09)),
            Vector((sign * (abs(upper.x) * .62 + .07), blade_y - .02, chest_z - .13)),
            Vector((sign * W * .45, centre.y - D / 2 + .005, top - Hh + .05))]
    # Resample densely, then push every point just outside the skin along the surface normal.
    dense = []
    for a, b in zip(path, path[1:]):
        for k in range(12):
            dense.append(a.lerp(b, k / 12))
    dense.append(path[-1])
    smooth = [p.copy() for p in dense]
    for _ in range(6):
        smooth = [smooth[0]] + [(smooth[i - 1] + smooth[i] * 2 + smooth[i + 1]) / 4 for i in range(1, len(smooth) - 1)] + [smooth[-1]]
    surface = []
    for p in smooth:
        hit, normal, *_ = tree.find_nearest(p)
        if hit is not None and (p - hit).length < .06:
            p = hit + normal * .009
        surface.append((p, normal if hit is not None else Vector((0, 1, 0))))
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")
    width, thick = .042, .005
    rows, run = [], 0.
    for i, (p, n) in enumerate(surface):
        if i:
            run += (p - surface[i - 1][0]).length
        ahead = (surface[min(i + 1, len(surface) - 1)][0] - surface[max(i - 1, 0)][0]).normalized()
        across = ahead.cross(n).normalized()
        rows.append([bm.verts.new(p + across * width / 2), bm.verts.new(p - across * width / 2),
                     bm.verts.new(p - across * width / 2 + n * thick), bm.verts.new(p + across * width / 2 + n * thick), run])
    for a, b in zip(rows, rows[1:]):
        for k in range(4):
            face = bm.faces.new((a[k], b[k], b[(k + 1) % 4], a[(k + 1) % 4]))
            for loop, (vrow, corner) in zip(face.loops, ((a, k), (b, k), (b, (k + 1) % 4), (a, (k + 1) % 4))):
                loop[uv_layer].uv = ((.06 + (corner in (1, 2)) * width) * (1 if side == "l" else 1) + (side == "r") * .2,
                                     vrow[4])
    me = bpy.data.meshes.new("Strap_" + side)
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new("Strap_" + side, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


straps = [strap("l"), strap("r")]
bpy.ops.object.select_all(action="DESELECT")
for ob in straps:
    ob.select_set(True)
bpy.context.view_layer.objects.active = straps[0]
bpy.ops.object.join()
harness = bpy.context.active_object
harness.name = "Harness"


def bind(ob, rule):
    """Weights by hand: the bag rides the upper spine; straps follow spine and collar bones."""
    for name in ("spine_02", "spine_03", "clavicle_l", "clavicle_r"):
        ob.vertex_groups.new(name=name)
    for v in ob.data.vertices:
        p = ob.matrix_world @ v.co
        for name, w in rule(p).items():
            if w > 0:
                ob.vertex_groups[name].add([v.index], w, "REPLACE")
    world = ob.matrix_world.copy()
    ob.parent = rig
    ob.matrix_world = world
    arm = ob.modifiers.new("Armature", "ARMATURE")
    arm.object = rig


def bag_rule(p):
    t = min(1, max(0, (p.z - (top - Hh)) / Hh))
    return {"spine_02": 1 - .7 * t, "spine_03": .7 * t}


def harness_rule(p):
    side = "clavicle_l" if p.x < 0 else "clavicle_r"
    over = min(1, max(0, (p.z - (chest_z + .0)) / .12)) * min(1, max(0, (abs(p.x) - .07) / .06))
    low = min(1, max(0, (chest_z - p.z) / .15))
    return {side: .75 * over, "spine_03": (1 - .75 * over) * (1 - low), "spine_02": (1 - .75 * over) * low}


bind(bag, bag_rule)
bind(harness, harness_rule)

summary = {}
for name, ob in (("bag", bag), ("harness", harness)):
    me = ob.data
    xyz = np.array([ob.matrix_world @ v.co for v in me.vertices])
    inside = 0
    for p in xyz:
        hit, normal, *_ = tree.find_nearest(Vector(p))
        inside += hit is not None and (Vector(p) - hit).dot(normal) < -.004
    # UV metres: compare 3D and UV areas over all faces.
    uv = me.uv_layers.active.data
    area3 = sum(poly.area for poly in me.polygons)
    area2 = 0.
    for poly in me.polygons:
        pts = [uv[li].uv for li in poly.loop_indices]
        area2 += abs(sum(pts[i].x * pts[i - 1].y - pts[i - 1].x * pts[i].y for i in range(len(pts)))) / 2
    metres = math.sqrt(area3 / max(area2, 1e-9))
    lo, hi = xyz.min(0), xyz.max(0)
    print(name, "bounds", lo.round(3), hi.round(3), "inside", inside, "metres per uv", round(metres, 3), flush=True)
    if not np.isfinite(xyz).all() or inside > .03 * len(xyz):
        raise ValueError(name + " failed the fit check")
    folder = out / name
    folder.mkdir(exist_ok=True)
    info = worker.export(bpy, folder, [rig, ob])
    if not info["skins"] or info["meshes"] != 1:
        raise ValueError(info)
    core.write_json(folder / "pattern.json", dict(metres_per_uv=metres, piece=name))
    core.write_json(folder / "metadata.json", dict(sex=sex, piece=name, glb=info, vertices=len(me.vertices),
                                                   inside=int(inside), low=lo.tolist(), high=hi.tolist()))
    summary[name] = len(me.vertices)
print("SURVIVAL BAG", json.dumps(summary), flush=True)
