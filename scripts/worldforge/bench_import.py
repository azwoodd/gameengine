"""Headless Blender: Aaron's saw bench, made in 43 separate parts without UVs, plus the same model textured as one mesh.
Gives each textured triangle to the part it lies on, so every part keeps its real UVs and texture and can move on its
own in the game (the saw frame rides its guides, the stop block slides, the handles turn). Reads both sources only.

blender -b --factory-startup --python bench_import.py -- PARTS.fbx TEXTURED.fbx WORK_DIR TRIANGLES

Writes WORK_DIR/bench.npz: part_<i>_p, _n, _uv per triangle corner (right handed, Y up, model units as imported),
`names`, and `centres`/`mins`/`maxs` of each part. Also bench.texture (the base colour) and bench-labels.json with
how many textured triangles each part took and how far the farthest one lay from it.
"""
from pathlib import Path
import json
import shutil
import sys

import bpy
import numpy as np
from mathutils import kdtree

parts_fbx, textured_fbx, work, budget = sys.argv[sys.argv.index('--') + 1:][:4]
work, budget = Path(work), int(budget)
work.mkdir(parents=True, exist_ok=True)


def to_y_up(a):
    return a[:, [0, 2, 1]] * [1, 1, -1]


bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=parts_fbx, use_anim=False)
parts = sorted((o for o in bpy.context.scene.objects if o.type == 'MESH'), key=lambda o: o.name)
names, points, labels = [], [], []
for i, ob in enumerate(parts):
    m = np.array(ob.matrix_world)
    p = np.array([tuple(v.co) for v in ob.data.vertices]) @ m[:3, :3].T + m[:3, 3]
    names.append(ob.name)
    points.append(p)
    labels.append(np.full(len(p), i))
points, labels = np.concatenate(points), np.concatenate(labels)
tree = kdtree.KDTree(len(points))
for j, q in enumerate(points):
    tree.insert(q, j)
tree.balance()

for ob in list(bpy.context.scene.objects):
    bpy.data.objects.remove(ob, do_unlink=True)
bpy.ops.import_scene.fbx(filepath=textured_fbx, use_anim=False, use_image_search=True)
whole, = [o for o in bpy.context.scene.objects if o.type == 'MESH']
texture = None
for slot in whole.material_slots:
    for node in slot.material.node_tree.nodes if slot.material and slot.material.use_nodes else []:
        if node.type == 'TEX_IMAGE' and node.image and 'basecolor' in node.image.filepath.lower():
            texture = Path(bpy.path.abspath(node.image.filepath))
bpy.context.view_layer.objects.active = whole
mod = whole.modifiers.new('Bench LOD', 'DECIMATE')
mod.ratio = min(1., budget / len(whole.data.polygons))
bpy.ops.object.modifier_apply(modifier=mod.name)
me = whole.data
me.calc_loop_triangles()
m = np.array(whole.matrix_world)
p = np.array([tuple(v.co) for v in me.vertices]) @ m[:3, :3].T + m[:3, 3]
n = np.array([tuple(v.normal) for v in me.vertices]) @ np.linalg.inv(m[:3, :3])
uv = np.empty(2 * len(me.loops), np.float32)
me.uv_layers.active.data.foreach_get('uv', uv)
uv = uv.reshape(-1, 2)
uv[:, 1] = 1 - uv[:, 1]
loops = np.empty(len(me.loops), np.int32)
me.loops.foreach_get('vertex_index', loops)
ids = np.array([tuple(t.loops) for t in me.loop_triangles])
if np.linalg.det(m[:3, :3]) < 0:
    ids = ids[:, ::-1]
tp, tn, tuv = p[loops[ids]], n[loops[ids]], uv[ids]
owner, gap = np.empty(len(ids), int), np.empty(len(ids))
for t, centre in enumerate(tp.mean(1)):
    _, j, d = tree.find(centre)
    owner[t], gap[t] = labels[j], d

out = {'names': np.array(names)}
centres, mins, maxs, report = [], [], [], {}
for i, name in enumerate(names):
    sel = owner == i
    a, b, c = to_y_up(tp[sel].reshape(-1, 3)).reshape(-1, 3, 3), to_y_up(tn[sel].reshape(-1, 3)).reshape(-1, 3, 3), tuv[sel]
    out[f'part_{i}_p'], out[f'part_{i}_n'], out[f'part_{i}_uv'] = a, b, c
    own = to_y_up(points[labels == i])
    centres.append(own.mean(0)); mins.append(own.min(0)); maxs.append(own.max(0))
    report[name] = {'triangles': int(sel.sum()), 'farthest': round(float(gap[sel].max()), 4) if sel.any() else None}
out.update(centres=np.array(centres), mins=np.array(mins), maxs=np.array(maxs))
np.savez(work / 'bench.npz', **out)
if texture and texture.exists():
    shutil.copyfile(texture, work / 'bench.texture')
(work / 'bench-labels.json').write_text(json.dumps(report, indent=1))
print('bench', len(ids), 'triangles over', len(names), 'parts; median gap', round(float(np.median(gap)), 4),
      'worst', round(float(gap.max()), 4), 'empty parts', [k for k, v in report.items() if not v['triangles']], flush=True)
