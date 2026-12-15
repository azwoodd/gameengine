"""Headless Blender preprocessing of the owner's Tripo FBX sets. No edits to source files."""
from pathlib import Path
import hashlib
import json
import sys
import tempfile
import zipfile

import bpy
import numpy as np

SOURCES = {
    '10stonesneedsseperating': ('pebble', 10),
    '5stoneboulders': ('stone', 5),
    **{'5'+key+'oreboulders': (key.replace('sulpher', 'sulphur'), 5)
       for key in ('iron','copper','coal','clay','lead','limestone','quartz','salt','sulpher','tin','zinc')},
    'coiledrope': ('coil', 1), 'woodenchestcrate': ('chest', 1), 'wooddoor': ('door', 1),
    'sharpstonefortoolnowood': ('flake', 1), 'bandagewrap': ('wrap', 1),
    'woodenfirestartblockfortool': ('block', 1), 'woodenfirestarttool': ('drill', 1),
}


def convert(path, folder, name, count):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp, zipfile.ZipFile(path) as archive:
        model = Path(temp)/'source.fbx'
        model.write_bytes(archive.read(next(x for x in archive.namelist() if x.endswith('.fbx'))))
        tex = archive.read(next(x for x in archive.namelist() if x.endswith('_basecolor.jpg')))
        (folder/(name+'.texture')).write_bytes(tex)
        bpy.ops.import_scene.fbx(filepath=str(model),use_anim=False,use_image_search=False)
    ob, = [x for x in bpy.context.scene.objects if x.type=='MESH']
    bpy.context.view_layer.objects.active = ob
    mod = ob.modifiers.new('Camp LOD','DECIMATE')
    mod.ratio = min(1., (8000 if count==1 else 1800*count)/len(ob.data.polygons))
    bpy.ops.object.modifier_apply(modifier=mod.name)
    me = ob.data
    me.calc_loop_triangles()
    matrix = np.array(ob.matrix_world)
    p = np.array([tuple(v.co) for v in me.vertices]) @ matrix[:3,:3].T + matrix[:3,3]
    n = np.array([tuple(v.normal) for v in me.vertices]) @ np.linalg.inv(matrix[:3,:3])
    # Right handed, Y up, +Z facing the entrance.
    p,n = (a[:,[0,2,1]]*[1,1,-1] for a in (p,n))
    uv = np.empty(2*len(me.loops),np.float32)
    me.uv_layers.active.data.foreach_get('uv',uv)
    uv = uv.reshape(-1,2)
    uv[:,1] = 1-uv[:,1]
    loops = np.empty(len(me.loops),np.int32)
    me.loops.foreach_get('vertex_index',loops)
    ids = np.array([tuple(t.loops) for t in me.loop_triangles])
    if np.linalg.det(matrix[:3,:3])<0:
        ids = ids[:,::-1]
    np.savez(folder/(name+'.npz'), p=p[loops[ids]], n=n[loops[ids]], uv=uv[ids], count=count)
    print(name, len(ids), p.min(0).round(3), p.max(0).round(3), flush=True)


if __name__=='__main__':
    src,work = map(Path,sys.argv[sys.argv.index('--')+1:])
    work.mkdir(exist_ok=True)
    pins = {}
    for stem,(name,count) in SOURCES.items():
        path = src/(stem+'.zip')
        pins[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
        if not (work/(name+'.npz')).exists():
            convert(path,work,name,count)
    (work/'sources.json').write_text(json.dumps(pins,indent=2))
