"""Blender background job: sew Free World's survival starter clothes from OpenSew sewing patterns.

blender -b -t 2 --factory-startup --python-exit-code 1 -P survival.py -- SEX OUT

Drafts heavy work trousers and a long hooded smock for the MPFB reference body, dresses them in
order (trousers, then the smock untucked over them), sews and settles both with Blender cloth,
binds them to the body's rig and exports each garment as a rigged GLB with its flat pattern.
UVs come from the flat pattern pieces themselves, in metres, so real fabric tiles at true scale.
Writes only to OUT. Run it under scripts/guard.py like every other factory job."""
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np

root = Path("D:/WorldForge/Factory")
tools = root / "Tools"
sys.path[:0] = [str(tools / "bobbinmill_character_factory"), str(tools / "opensew-2-main")]
import core, worker, clothing_design  # noqa: E402
clothing_design.register()
worker.enable(bpy, ["bl_ext.user_default.mpfb"])
from bl_ext.user_default.mpfb.services.humanservice import HumanService as H  # noqa: E402
from bl_ext.user_default.mpfb.services.targetservice import TargetService as T  # noqa: E402
from bl_ext.user_default.mpfb.services.exportservice import ExportService as E  # noqa: E402
from clothing_design import avatar, build, library, sim  # noqa: E402

args = sys.argv[sys.argv.index("--") + 1:]
sex, out = args[0], Path(args[1])
out.mkdir(parents=True, exist_ok=True)

# Name, OpenSew preset, ease over the body measurement, pattern options. Worn in this order.
GARMENTS = [
    ("trousers", "TROUSERS", .17, {}),
    ("smock", "HOODIE", .24, {"length_to": "thigh"}),
]
FLAT = {}  # garment -> {"pieces": [...], "metres_per_uv": s}


def flat_uv(context, ob):
    """Per-corner UVs from the flat pattern, packed on shelves at one uniform scale."""
    pieces = build.garment_pieces(context, ob.cd.garment)
    shapes = []
    for piece in pieces:
        co = np.array([tuple(v.co) for v in piece.data.vertices], dtype=float)
        span = co.max(0) - co.min(0)
        a, b = sorted(np.argsort(-span)[:2])  # the two axes the panel is drawn in
        flat = co[:, [a, b]] - co[:, [a, b]].min(0)
        shapes.append((piece.name, flat))
    gap = .03
    width = max(1.2, max(s[:, 0].max() for _, s in shapes) + gap)
    x = y = row = 0.
    placed = []
    for name, s in sorted(shapes, key=lambda p: -p[1][:, 1].max()):
        w, h = s[:, 0].max(), s[:, 1].max()
        if x + w > width:
            x, y, row = 0., y + row + gap, 0.
        placed.append((name, s + [x, y]))
        x += w + gap
        row = max(row, h)
    size = max(width, y + row)  # metres covered by the UV square
    lookup = dict(placed)
    uv_of = np.concatenate([lookup[name] for name, _ in shapes]) / size
    me = ob.data
    if len(uv_of) != len(me.vertices):
        raise ValueError(f"{ob.name}: {len(me.vertices)} vertices for {len(uv_of)} pattern points")
    layer = me.uv_layers.get("UVMap") or me.uv_layers.new(name="UVMap")
    for loop in me.loops:
        u, v = uv_of[loop.vertex_index]
        layer.data[loop.index].uv = (u, 1 - v)
    FLAT[ob.cd.garment] = {"metres_per_uv": size,
                           "pieces": {name: (s / size).round(5).tolist() for name, s in placed}}


original_sync = build.sync_garment


def sync_with_uv(context, report=None, garment=None):
    ob = original_sync(context, report, garment)
    if ob is not None:
        flat_uv(context, ob)
    return ob


build.sync_garment = sync_with_uv

# The body, as generate.py makes it for the existing drafts.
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
ctx = bpy.context
ctx.view_layer.update()
cd = ctx.scene.cd
cd.avatar = body
for group in list(body.vertex_groups):
    if group.name not in rig.data.bones:
        body.vertex_groups.remove(group)
avatar.EXCLUDE_TORSO += ("lowerarm",)
for side in ("l", "r"):
    for key, first, last in [("arm", "upperarm", "lowerarm"), ("farm", "lowerarm", "hand"),
                             ("thigh", "thigh", "calf"), ("calf", "calf", "foot")]:
        avatar.LIMB_CHAINS[key + "_" + side] = ([first + "_" + side], [last + "_" + side])
        avatar.LIMB_GROUPS[key + "_" + side] = (first + "_" + side,)
avatar.BONE_TABLE["chest"] = ["spine_03"]
avatar.BONE_TABLE["waist"] = ["spine_02"]
body["cd_figure"] = "MAN" if sex == "male" else "WOMAN"
cd.resolution = .026
cd.settle_frames = 30
cd.facing = "-Y"
cd.auto_close = True
avatar.measure(ctx, body, force=True)

# A smock reaches the upper thigh. The sewn hem rides up about ten centimetres as the shoulders take
# its weight, so draft it to 40% of the height and it settles over the hips and the trouser waistband.
avatar.PROPORTIONS["thigh"] = .40
_measure = library._measurements


def _with_thigh(m):
    z, g, rest = _measure(m)
    z["thigh"] = avatar.z_of(m, "thigh")
    return z, g, rest


library._measurements = _with_thigh
patterns_out = {}
for name, preset, ease, options in GARMENTS:
    label, draft = library.PRESETS[preset]

    def pattern(m, fit, draft=draft, options=options, name=name):
        panels, seams = draft(m, fit, **options)
        patterns_out[name] = json.loads(json.dumps(dict(panels=panels, seams=seams), default=list))
        return panels, seams

    library.PRESETS[preset] = (label, pattern)
    try:
        if "FINISHED" not in bpy.ops.cd.add_garment(preset=preset, fit=ease, name=name.capitalize()):
            raise ValueError("Draft failed: " + name)
    finally:
        library.PRESETS[preset] = (label, draft)
sim.setup_layers(ctx)
if "FINISHED" not in bpy.ops.cd.sew(all_garments=True):
    raise ValueError("Sew failed")
sim.relax_outfit(ctx)

tree = avatar.body_bvh(ctx)
summary = {}
for name, *_ in GARMENTS:
    cloth = build.garment_object(ctx, name.capitalize(), create=False)
    if cloth is None:
        raise ValueError("Missing garment " + name)
    sim.freeze_garment(ctx, cloth)
    xyz = np.array([cloth.matrix_world @ v.co for v in cloth.data.vertices])
    low, high = xyz.min(0), xyz.max(0)
    print(name, "drape bounds", low.round(3), high.round(3), flush=True)
    if (not np.isfinite(xyz).all() or low[2] < -.02 or high[2] > 1.95 or high[2] < .85 or
            np.abs(xyz[:, :2]).max() > .8 or low[0] > -.08 or high[0] < .08):
        raise ValueError(name + ": garment slipped or diverged")
    inside = 0
    for v in cloth.data.vertices:
        point = cloth.matrix_world @ v.co
        hit, normal, *_ = tree.find_nearest(point)
        inside += (point - hit).dot(normal) < -.004
    ratio = inside / max(1, len(cloth.data.vertices))
    print(name, "inside the body", f"{ratio:.2%}", flush=True)
    if not len(cloth.data.polygons) or ratio >= .03:
        raise ValueError(f"{name}: cloth penetration {ratio:.2%}")
    world = cloth.matrix_world.copy()
    cloth.parent = rig
    cloth.matrix_world = world
    ok, msg = sim.bind_to_armature(ctx, cloth, body)
    if not ok:
        raise ValueError(msg)
    summary[name] = dict(vertices=len(cloth.data.vertices), faces=len(cloth.data.polygons),
                         penetration=ratio, low=low.tolist(), high=high.tolist())

# Export each garment with the rig, after every garment is bound.
ctx.view_layer.update()
for name, preset, ease, options in GARMENTS:
    cloth = build.garment_object(ctx, name.capitalize(), create=False)
    folder = out / name
    folder.mkdir(exist_ok=True)
    others = [o for o in ctx.scene.objects if o.type == "MESH" and o is not cloth]
    hidden = [(o, o.hide_get()) for o in others]
    info = worker.export(bpy, folder, [rig, cloth])
    if not info["skins"] or info["meshes"] != 1:
        raise ValueError(info)
    core.write_json(folder / "pattern.json", dict(preset=preset, ease=ease, options=options,
                                                  metres_per_uv=FLAT[name.capitalize()]["metres_per_uv"],
                                                  flat=FLAT[name.capitalize()]["pieces"], **patterns_out[name]))
    core.write_json(folder / "metadata.json", dict(sex=sex, garment=name, glb=info, **summary[name]))
print("SURVIVAL SEWN", json.dumps(summary), flush=True)
