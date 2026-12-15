"""Local owner assets. Bake GLB joint matrices at 30 Hz in engine row order."""
from pathlib import Path
import json, hashlib, io, struct, sys
import numpy as np
from PIL import Image
from field_import import animal, unit

out=Path(sys.argv[1])
out.mkdir()
sources={}
def load(path):
    global d, blob, start
    blob=path.read_bytes()
    sources[path.name]=hashlib.sha256(blob).hexdigest()
    start=28+struct.unpack_from('<I',blob,12)[0]
    d=json.loads(blob[20:start-8])

def view(i):
    v=d['bufferViews'][i]
    at=start+v.get('byteOffset',0)
    return blob[at:at+v['byteLength']]

def read(i):
    a=d['accessors'][i]
    width=dict(SCALAR=1,VEC2=2,VEC3=3,VEC4=4,MAT4=16)[a['type']]
    kind={5121:'u1',5123:'<u2',5125:'<u4',5126:'<f4'}[a['componentType']]
    assert 'byteStride' not in d['bufferViews'][a['bufferView']]
    return np.frombuffer(view(a['bufferView']),kind,width*a['count'],a.get('byteOffset',0)).reshape(-1,width)

def convert(name,horse):
    vs,indices=[],[]
    atlas=Image.new('RGBA',(1024,1024))
    for i,m in enumerate(d['meshes']):
        prim,=m['primitives']
        attr=prim['attributes']
        p,n=(read(attr[k])*[-1.,1.,-1.] for k in ('POSITION','NORMAL'))
        uv=read(attr['TEXCOORD_0']).copy()
        if horse:
            p*=.92
            joints,weights=(read(attr[k]) for k in ('JOINTS_0','WEIGHTS_0'))
            uv[:,0]=np.clip(uv[:,0],.001,.999)*(.25 if i else .75)+(.75 if i else 0)
        else:
            p,n,w=animal('wolf',p,unit(n))
            p*=1.31/1.06
            joints=np.argsort(-w,axis=1)[:,:4]
            weights=np.take_along_axis(w,joints,axis=1)
        tex=d['materials'][prim['material']]['pbrMetallicRoughness']['baseColorTexture']['index']
        with Image.open(io.BytesIO(view(d['images'][d['textures'][tex]['source']]['bufferView']))) as img:
            atlas.paste(img.convert('RGBA').resize(((256 if i else 768) if horse else 1024,1024),Image.Resampling.LANCZOS),(768 if i else 0,0))
        tangent=unit(np.cross(np.eye(3)[np.abs(n).argmin(1)],n))
        buf=np.empty(len(p),dtype=[('base','<f4',12),('j','<u2',4),('w','<f4',4)])
        buf['base']=np.column_stack((p,n,tangent,np.ones(len(p)),uv))
        buf['j']=joints
        buf['w']=weights/weights.sum(1)[:,None]
        assert np.isfinite(buf['w']).all()
        indices.append(read(prim['indices']).astype('<u4')+sum(map(len,vs)))
        vs.append(buf)
    count=116 if horse else 12
    with (out/(name+'.skm')).open('xb') as f:
        f.write(struct.pack('<4s7I',b'SKM1',1,sum(map(len,vs)),sum(map(len,indices)),1,count,0,0))
        for i in range(count): f.write(struct.pack('32s',f'{name}_{i}'.encode()))
        f.write(struct.pack('<II6f',0,sum(map(len,indices)),1,1,1,1,0,.74))
        for b in vs+indices: f.write(b.tobytes())
    with (out/(name+'.rgba')).open('xb') as f:
        while True:
            f.write(atlas.tobytes())
            if atlas.width==1: break
            atlas=atlas.resize((atlas.width//2,)*2,Image.Resampling.BOX)

def bake():
    skin,=d['skins']
    inv=read(skin['inverseBindMatrices']).reshape(-1,4,4).transpose(0,2,1)
    basis=np.diag([-.92,.92,-.92,1.])
    with (out/'horse.anim').open('xb') as f:
        for clip in d['animations']:
            frames=100 if clip['name'].startswith('Idle') else 60
            nodes=[dict(n) for n in d['nodes']]
            for ch in clip['channels']:
                prop=ch['target']['path']
                if prop=='weights': continue
                s=clip['samplers'][ch['sampler']]
                t=read(s['input']).ravel()
                v=read(s['output']).astype(float)
                assert len(t)==len(v)
                if prop=='rotation':
                    for j in range(1,len(v)):
                        if v[j]@v[j-1]<0: v[j]*=-1
                nodes[ch['target']['node']][prop]=np.array([np.interp(np.arange(frames)/30,t,col) for col in v.T]).T
            mats={}
            def walk(i,parent):
                n=nodes[i]
                def prop(k,v): return np.broadcast_to(n.get(k,v),(frames,len(v)))
                q=prop('rotation',[0,0,0,1])
                x,y,z,w=(q/np.linalg.norm(q,axis=1)[:,None]).T
                m=np.tile(np.eye(4),(frames,1,1))
                m[:,:3,:3]=np.array([[1-2*y*y-2*z*z,2*x*y-2*w*z,2*x*z+2*w*y],
                    [2*x*y+2*w*z,1-2*x*x-2*z*z,2*y*z-2*w*x],
                    [2*x*z-2*w*y,2*y*z+2*w*x,1-2*x*x-2*y*y]]).transpose(2,0,1)*prop('scale',[1,1,1])[:,None,:]
                m[:,:3,3]=prop('translation',[0,0,0])
                mats[i]=parent@m
                for c in n.get('children',[]): walk(c,mats[i])
            for root in d['scenes'][0]['nodes']: walk(root,basis)
            result=np.stack([mats[j] for j in skin['joints']],axis=1)@inv@np.linalg.inv(basis)
            assert np.isfinite(result).all()
            print(clip['name'],result.shape,result[0,0],result[-1,0,:,3])
            f.write(result.transpose(0,1,3,2).astype('<f4').tobytes())

load(Path('D:/Downloads/sleipner-horse-standard.glb'))
convert('horse',True)
bake()
load(Path('D:/Downloads/animals/walking-brown-bear.glb'))
convert('bear',False)
(out/'sources.json').write_text(json.dumps(sources,indent=2))
(out/'index.json').write_text(json.dumps({p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in out.iterdir()},indent=2))
