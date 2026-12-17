"""Headless Blender: report what an FBX holds, without changing it.

blender -b --factory-startup --python inspect_fbx.py -- MODEL.fbx OUT.json

For each mesh object: its name, parent, triangle count, world-space bounding box (metres as imported), UV layers and
whether its UVs lie in 0..1, its materials and image textures. Written for Aaron's Tripo models, which arrive whole
(the torch) or in separately modelled parts (the saw bench).
"""
import json
import sys

import bpy
import numpy as np

src, out = sys.argv[sys.argv.index('--') + 1:][:2]
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.import_scene.fbx(filepath=src, use_anim=False, use_image_search=True)
report = {'source': src, 'objects': []}
lo_all, hi_all = np.full(3, np.inf), np.full(3, -np.inf)
for ob in bpy.context.scene.objects:
    entry = {'name': ob.name, 'type': ob.type, 'parent': ob.parent.name if ob.parent else None}
    if ob.type == 'MESH':
        me = ob.data
        me.calc_loop_triangles()
        m = np.array(ob.matrix_world)
        p = np.array([tuple(v.co) for v in me.vertices]) @ m[:3, :3].T + m[:3, 3] if len(me.vertices) else np.zeros((1, 3))
        lo, hi = p.min(0), p.max(0)
        lo_all, hi_all = np.minimum(lo_all, lo), np.maximum(hi_all, hi)
        uvs = []
        for layer in me.uv_layers:
            a = np.zeros(len(me.loops) * 2)
            layer.data.foreach_get('uv', a)
            a = a.reshape(-1, 2) if len(a) else np.zeros((1, 2))
            uvs.append({'name': layer.name, 'min': a.min(0).round(4).tolist(), 'max': a.max(0).round(4).tolist()})
        mats = []
        for slot in ob.material_slots:
            mat = slot.material
            imgs = []
            if mat and mat.use_nodes:
                imgs = sorted({n.image.filepath for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image})
            mats.append({'name': mat.name if mat else None, 'images': imgs})
        entry.update(triangles=len(me.loop_triangles), vertices=len(me.vertices),
                     min=lo.round(4).tolist(), max=hi.round(4).tolist(), size=(hi - lo).round(4).tolist(),
                     uv_layers=uvs, materials=mats)
    report['objects'].append(entry)
report['meshes'] = sum(o['type'] == 'MESH' for o in report['objects'])
report['triangles'] = sum(o.get('triangles', 0) for o in report['objects'])
if np.isfinite(lo_all).all():
    report['min'], report['max'], report['size'] = lo_all.round(4).tolist(), hi_all.round(4).tolist(), (hi_all - lo_all).round(4).tolist()
with open(out, 'w', encoding='utf8') as f:
    json.dump(report, f, indent=1)
print('meshes', report['meshes'], 'triangles', report['triangles'], 'size', report.get('size'))
