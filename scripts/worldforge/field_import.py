"""Headless Blender 4.2 import for the owner's local field assets. See FIELD_TRIAL.md."""
import hashlib
from pathlib import Path
import struct
import sys
import tempfile
import zipfile

import numpy as np


# Tool grip, point along shaft towards head, direction towards working edge,
# total length in metres. Blender input is Z up. Runtime grip is +Y, edge -Z.
TOOLS = {
    'hoe': ((.19,.15,.33),(-.32,-.12,.227),(0,0,-1),1.24),
    'axe': ((.27,-.23,.14),(-.32,.32,.46),(0,0,-1),.72),
    'hammer': ((.25,.13,.08),(-.34,.027,.209),(0,0,-1),.41),
    'pick': ((.015,0,.26),(.015,0,.89),(1,0,0),.91),
    'rake': ((.22,0,.084),(-.44,0,.068),(0,0,-1),1.36),
    'knife': ((.29,0,.407),(-.37,-.03,.072),(0,0,-1),.305),
    'saw': ((.409,0,.103),(-.34,0,.09),(0,0,-1),.56),
    'chisel': ((.26,0,.078),(-.43,0,.072),(0,0,-1),.255),
}
SOURCES = {
    'hoe': ('00740031-9fec-4809-8a6a-acd4225bf088.zip', 'adbd10b9f03765207a4cbd3ef212d7b7737bee2cac40d4a3829cfacefd93050c'),
    'axe': ('6fd7be3e-375b-401a-aebd-41a8ad566663.zip', '4f862c5779ca24a4e4b73c67b0f01765eae573a46dda0826427b27a4a8cd4e26'),
    'hammer': ('ad4de8ec-5d4e-4e7a-a4ff-fa381a29adb9.zip', '57f417a9858add1a352ad897bd5e21a3c9976959a275eac03d52c3c86b5fdd50'),
    'pick': ('b621b7c9-e0ac-44d8-82f6-09ada264671f.zip', '6ff3c4e6c0489a21b08b48c3c73cb14b713394041b8beabf8141f5bb3853a910'),
    'rake': ('garden rake 3d model.zip', '4f8745265cf9591202483b08b5acac513397e0c8e67a91df90b6ec46e81d0fd4'),
    'knife': ('rustic knife 3d model.zip', 'd6e3167a061957a31e4fa1e00b4dfa156d609321583112a09748708393f32410'),
    'survivor': ('survivor character 3d model.zip', 'eced76ae4587faa61fa6768363125b29542d7f5fe1732d769c0127fbb3516c25'),
    'saw': ('vintage hand saw 3d model.zip', '8f66261396af79d0971c1350e8cd60bafe2ec4f82fc4e630d7c9a94b970cb19d'),
    'chisel': ('wood chisel 3d model.zip', '2b10546596f71c68e5bdb103200e04c21728a22e845c2941f25eef9b1ede7922'),
    'fox': ('red-fox.glb', 'e8f2ba85d8eab8d468e0c2e0adad13c6845276c60f52c43c887041303ba870ab'),
    'hind': ('red-deer-hind.glb', '960285673ad0a247879ff9206e1a2089144ef0100e0fa6f5adf043cc01def88f'),
}


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-8)


def joint(name):
    side = 3 if 'Right' in name else 0
    if 'Hand' in name:
        return 7 + side
    if 'ForeArm' in name:
        return 6 + side
    if 'Arm' in name:
        return 5 + side
    if 'UpLeg' in name:
        return 11 + side
    if 'Leg' in name:
        return 12 + side
    if 'Toe' in name or 'Foot' in name:
        return 13 + side
    if 'Shoulder' in name:
        return 2
    return {'Hips':0, 'Spine':1, 'Spine1':1, 'Spine2':2, 'Neck':3, 'Head':4}[name]


def traveller(ob, p, n):
    # Reduce the Tripo Mixamo vertex groups to CharacterAnim's semantic joints.
    # Repose the T arms into the engine bind pose before applying runtime IK.
    groups = [joint(g.name.split(':')[-1]) for g in ob.vertex_groups]
    assert set(groups) == set(range(17))
    weights = np.zeros((len(p),17))
    for v in ob.data.vertices:
        for g in v.groups:
            weights[v.index,groups[g.group]] += g.weight
    if np.any(weights.sum(1) < .01):
        raise ValueError("Unweighted survivor")
    weights /= weights.sum(1)[:,None]
    p = (p + [0,0,.049])*1.81
    for sign,arm in [(-1,5),(1,8)]:
        a = np.clip(weights[:,arm:arm+3].sum(1),0,1)
        # Limit chest collapse at the shoulder seam. Pivot about each shoulder.
        pivot = np.array([sign*.184,1.447,.017])
        angle = -sign * 1.48 * a
        x,y = np.cos(angle),np.sin(angle)
        v = p-pivot
        p[:,0] = pivot[0]+v[:,0]*x-v[:,1]*y
        p[:,1] = pivot[1]+v[:,0]*y+v[:,1]*x
        n[:,0],n[:,1] = n[:,0]*x-n[:,1]*y,n[:,0]*y+n[:,1]*x
        # Keep the palm over the runtime grip. Preserve forearm seam weights.
        p[:,1] -= .056 * weights[:,arm+2]
        p[:,0] += sign*.032*a
    return p, n, weights


def animal(name,p,n):
    # Skin one standing animal continuously across shoulder, hock and neck.
    # Coordinates for weights are normalized by height above the soles.
    p[:,1] -= p[:,1].min()
    p /= p[:,1].max()
    deer = name=='hind'
    x,y,z = p.T
    w = np.zeros((len(p),12))
    def fade(a,b,v):
        t=np.clip((v-a)/(b-a),0,1)
        return t*t*(3-2*t)
    head = fade(-.12,-.36,z)*fade(.38,.68,y) if deer else fade(-.18,-.35,z)*fade(.4,.65,y)
    chin = fade(.70,.84,y) if deer else fade(-.29,-.43,z)
    w[:,1]=head*(1-chin)
    w[:,2]=head*chin
    tail=fade(.39,.45,z)*fade(.49,.43,y) if deer else fade(.33,.48,z)
    w[:,3]=tail
    leg=fade(.59 if deer else .55,.34 if deer else .31,y)*(1-head)*(1-tail)
    front=fade(.09,-.06,z)
    left=fade(.02,-.02,x)
    lower=fade(.29,.19,y)
    for j,part in enumerate((front*left,front*(1-left),(1-front)*left,(1-front)*(1-left))):
        w[:,4+2*j]=leg*part*(1-lower)
        w[:,5+2*j]=leg*part*lower
    w[:,0]=np.maximum(0,1-w.sum(1))
    return p*(1.51 if deer else 1.06 if name=='wolf' else .60), n, w


def write_model(path,ob,name):
    me=ob.data
    me.calc_loop_triangles()
    m=np.array(ob.matrix_world)
    p=np.array([tuple(v.co) for v in me.vertices]) @ m[:3,:3].T + m[:3,3]
    n=unit(np.array([tuple(v.normal) for v in me.vertices]) @ np.linalg.inv(m[:3,:3]))
    if name in TOOLS:
        origin,end,edge,size=TOOLS[name]
        y=unit(np.subtract(end,origin))
        x=unit(np.cross(y,np.negative(edge)))
        rot=np.stack([x,y,np.cross(x,y)]).T
        p=(p-origin)@rot
        p*=size/np.ptp(p[:,1])
        n=n@rot
        w=np.ones((len(p),1))
    else:
        p,n=(a[:,[0,2,1]]*[-1,1,1] for a in (p,n))
        p,n,w=traveller(ob,p,n) if name=='survivor' else animal(name,p,n)
    t=unit(np.cross(np.eye(3)[np.abs(n).argmin(1)],n))
    # Split only at UV seams. Blender uses bottom-left UVs.
    uv=np.empty(2*len(me.loops),np.float32)
    me.uv_layers.active.data.foreach_get("uv",uv)
    loops=np.empty(len(me.loops),np.int32)
    me.loops.foreach_get("vertex_index",loops)
    uv=uv.reshape(-1,2)
    uv[:,1]=1-uv[:,1]
    points,remap=np.unique(np.column_stack((loops,uv)),axis=0,return_inverse=True)
    v=points[:,0].astype(int)
    ix=np.array([tuple(tri.loops) for tri in me.loop_triangles])
    ix=remap.reshape(-1)[ix].astype('<u4')
    if np.linalg.det(m[:3,:3])<0:
        ix=ix[:,::-1]
    ids=np.argsort(-w,axis=1)[:,:4]
    ids=np.pad(ids,((0,0),(0,4-ids.shape[1])))
    weights=np.take_along_axis(w,ids,axis=1)
    if w.shape[1]==1:
        weights[:,1:]=0
    weights/=weights.sum(1)[:,None]
    buf=np.empty(len(v),dtype=[('base','<f4',12),('j','<u2',4),('w','<f4',4)])
    buf['base']=np.column_stack((p[v],n[v],t[v],np.ones(len(v)),points[:,1:]))
    buf['j']=ids[v]
    buf['w']=weights[v]
    assert np.isfinite(buf['base']).all() and np.isfinite(buf['w']).all()
    with path.open('wb') as f:
        f.write(struct.pack('<4s7I',b'SKM1',1,len(v),ix.size,1,w.shape[1],0,0))
        for i in range(w.shape[1]):
            f.write(struct.pack('32s',f'{name}_{i}'.encode()))
        f.write(struct.pack('<II6f',0,ix.size,1,1,1,1,0,.72))
        f.write(buf.tobytes())
        f.write(ix.tobytes())
    print(name,len(v),len(ix),p.min(0).round(3),p.max(0).round(3),flush=True)


def convert(folder):
    import bpy
    for name,(file,pin) in SOURCES.items():
        path=Path('D:/Downloads')/('animals' if file.endswith('.glb') else 'tripoassets')/file
        if hashlib.sha256(path.read_bytes()).hexdigest()!=pin:
            raise ValueError(f"Unrecognized {file}")
        bpy.ops.wm.read_factory_settings(use_empty=True)
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            if name in ('fox','hind'):
                bpy.ops.import_scene.gltf(filepath=str(path))
                tex=next(x for x in bpy.data.images if x.packed_file and x.colorspace_settings.name=='sRGB')
                data=tex.packed_file.data
            else:
                with zipfile.ZipFile(path) as z:
                    model=Path(temp)/'source.fbx'
                    model.write_bytes(z.read(next(x for x in z.namelist() if x.endswith('.fbx'))))
                    data=z.read(next(x for x in z.namelist() if x.endswith('_basecolor.jpg') or Path(x).name.startswith('tripo_rgb_')))
                bpy.ops.import_scene.fbx(filepath=str(model),use_anim=False,use_image_search=False)
            meshes=[x for x in bpy.context.scene.objects if x.type=='MESH']
            ob,=meshes
            if name in TOOLS and len(ob.data.vertices)>25000:
                bpy.context.view_layer.objects.active=ob
                mod=ob.modifiers.new('Field LOD','DECIMATE')
                mod.ratio=10000/len(ob.data.vertices)
                bpy.ops.object.modifier_apply(modifier=mod.name)
            (folder/(name+'.texture')).write_bytes(data)
            write_model(folder/(name+'.skm'),ob,name)


if __name__=='__main__':
    folder=Path(sys.argv[sys.argv.index('--')+1])/'geometry'
    folder.mkdir(exist_ok=True)
    convert(folder)
