"""Headless Blender preprocessing of one of Aaron's Tripo FBX props. Reads the source, never writes to it.

blender -b --factory-startup --python prop_import.py -- MODEL.fbx WORK_DIR NAME TRIANGLES [parts]

Writes WORK_DIR/NAME.npz (positions, normals and UVs per triangle corner, right handed, Y up, metres as imported)
and, when the FBX brings a base colour texture beside it, WORK_DIR/NAME.texture. With `parts`, every mesh object is
kept apart as its own array (`part_<i>`), named in `names`, so a model made in pieces (the saw bench) can move them.
Otherwise all meshes are joined. TRIANGLES is the whole model's budget after decimation.
"""
from pathlib import Path
import shutil
import sys

import bpy
import numpy as np

src, work, name, budget, *rest = sys.argv[sys.argv.index('--') + 1:]
src, work, budget, keep_parts = Path(src), Path(work), int(budget), 'parts' in rest
work.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=str(src), use_anim=False, use_image_search=True)
meshes = [x for x in bpy.context.scene.objects if x.type == 'MESH']
total = sum(len(m.data.polygons) for m in meshes)
texture = None
for ob in meshes:
    for slot in ob.material_slots:
        if slot.material and slot.material.use_nodes:
            for node in slot.material.node_tree.nodes:
                if node.type == 'TEX_IMAGE' and node.image and 'basecolor' in node.image.filepath.lower():
                    texture = Path(bpy.path.abspath(node.image.filepath))
if texture is None:
    found = sorted(src.parent.glob('**/*basecolor*.jp*g')) + sorted(src.parent.glob('**/*basecolor*.png'))
    texture = found[0] if found else None


def arrays(ob):
    bpy.context.view_layer.objects.active = ob
    if total > budget:
        mod = ob.modifiers.new('Prop LOD', 'DECIMATE')
        mod.ratio = max(.02, budget / total)
        bpy.ops.object.modifier_apply(modifier=mod.name)
    me = ob.data
    me.calc_loop_triangles()
    m = np.array(ob.matrix_world)
    p = np.array([tuple(v.co) for v in me.vertices]) @ m[:3, :3].T + m[:3, 3]
    n = np.array([tuple(v.normal) for v in me.vertices]) @ np.linalg.inv(m[:3, :3])
    p, n = (a[:, [0, 2, 1]] * [1, 1, -1] for a in (p, n))  # Blender Z up to Y up, right handed
    if me.uv_layers:
        uv = np.empty(2 * len(me.loops), np.float32)
        me.uv_layers.active.data.foreach_get('uv', uv)
        uv = uv.reshape(-1, 2)
        uv[:, 1] = 1 - uv[:, 1]
    else:
        uv = np.zeros((len(me.loops), 2), np.float32)
    loops = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get('vertex_index', loops)
    ids = np.array([tuple(t.loops) for t in me.loop_triangles])
    if np.linalg.det(m[:3, :3]) < 0:
        ids = ids[:, ::-1]
    return p[loops[ids]], n[loops[ids]], uv[ids]


out = {}
names = []
data = [arrays(ob) for ob in meshes]
if keep_parts:
    for i, (ob, (p, n, uv)) in enumerate(zip(meshes, data)):
        out[f'part_{i}_p'], out[f'part_{i}_n'], out[f'part_{i}_uv'] = p, n, uv
        names.append(ob.name)
else:
    out['p'], out['n'], out['uv'] = (np.concatenate([d[k] for d in data]) for k in range(3))
    names.append(name)
np.savez(work / (name + '.npz'), names=np.array(names), **out)
if texture and texture.exists():
    shutil.copyfile(texture, work / (name + '.texture'))
all_p = np.concatenate([d[0].reshape(-1, 3) for d in data])
print(name, 'meshes', len(meshes), 'triangles', sum(len(d[0]) for d in data), 'of', total,
      'min', all_p.min(0).round(3), 'max', all_p.max(0).round(3), 'texture', texture, flush=True)
