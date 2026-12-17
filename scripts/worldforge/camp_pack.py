"""Separate the connected rocks, keep their UVs and write individual textured SKM1s."""
import hashlib
import json
from pathlib import Path
import struct
import sys

import numpy as np
from PIL import Image


def split(p, count):
    if count==1:
        return [np.arange(len(p))]
    # FBX splits vertices on UV seams. Weld geometrically only for connectivity.
    _,verts = np.unique(p.reshape(-1,3).round(5),axis=0,return_inverse=True)
    face = verts.reshape(-1,3)
    labels = np.arange(verts.max()+1)
    while True:
        before = labels.copy()
        np.minimum.at(labels,face,labels[face].min(1)[:,None])
        labels = labels[labels]
        if np.array_equal(before,labels):
            break
    indices = labels[face[:,0]]
    groups = sorted((np.flatnonzero(indices==key) for key in np.unique(indices)), key=len,reverse=True)
    print(len(groups),[len(g) for g in groups[:count+2]],flush=True)
    if len(groups)<count or len(groups[count-1])<120:
        raise ValueError("Unexpected connected rocks")
    # Small separate crystals belong to the nearest rock, never bridge two variants.
    parts = groups[:count]
    centres = np.array([p[g].mean((0,1)) for g in parts])
    for g in groups[count:]:
        j = np.linalg.norm(centres-p[g].mean((0,1)),axis=1).argmin()
        parts[j] = np.r_[parts[j],g]
    return parts


def write_mesh(path, name, p, n, uv, count):
    # Runtime dimensions in metres, centred on the lowest contact plane.
    p = p-p.min((0,1))
    dims = p.max((0,1))
    p -= dims*[.5,0,.5]
    size = {'chest':(.99,.58,.56),'door':(1.02,1.98,.10)}.get(name)
    if size is None:
        width = {'coil':.38,'wrap':.23,'flake':.15,'block':.32,'drill':.37,'pebble':.26}.get(name)
        size = dims*(width/dims.max()) if width else np.array([1.52,.96,1.08])
    p *= size/dims
    n = n*dims/size
    def unit(v):
        return v/np.maximum(1e-7,np.linalg.norm(v,axis=-1,keepdims=True))
    face = unit(np.cross(p[:,1]-p[:,0], p[:,2]-p[:,0]))
    face[np.linalg.norm(face,axis=1)<.9] = [0,1,0]
    n = unit(n)
    n = np.where(np.linalg.norm(n,axis=2,keepdims=True)<.9,face[:,None,:],n)
    t = unit(np.cross(np.eye(3)[np.abs(n).argmin(2)],n))
    vertices,indices = np.unique(np.concatenate([p,n,t,np.ones_like(uv[:,:,:1]),uv],2).reshape(-1,12).astype('<f4'),
                                 axis=0,return_inverse=True)
    assert np.isfinite(vertices).all() and np.linalg.norm(n,axis=2).min()>.99
    buf = np.zeros((len(vertices),18),'<f4')
    buf[:,:12] = vertices
    buf[:,14] = 1
    with path.open('wb') as f:
        f.write(struct.pack('<4s7I32sII6f',b'SKM1',1,len(vertices),indices.size,1,1,0,0,
                            path.stem.encode(),0,indices.size,1,1,1,1,0,.79))
        f.write(buf.tobytes())
        f.write(indices.astype('<u4').tobytes())


def pack(src, dest):
    dest.mkdir(exist_ok=False)
    for model in sorted(src.glob('*.npz')):
        name = model.stem
        data = np.load(model)
        count = int(data['count'])
        p,n,uv = data['p'],data['n'],data['uv']
        print(name,end=' ',flush=True)
        parts = split(p,count)
        assert np.array_equal(np.sort(np.concatenate(parts)),np.arange(len(p)))
        # All pieces in a set share one atlas. Keep all original UV islands intact.
        with Image.open(src/(name+'.texture')) as im, (dest/(name+'.rgba')).open('xb') as out:
            size = 512 if count==1 and name not in ('chest','door') else 1024
            im = im.convert('RGBA').resize((size,size),Image.Resampling.LANCZOS)
            while True:
                out.write(im.tobytes())
                if im.width==1:
                    break
                im=im.resize((im.width//2,)*2,Image.Resampling.BOX)
        for i,g in enumerate(parts):
            key = name+str(i) if count>1 else name
            write_mesh(dest/(key+'.skm'),name,p[g],n[g],uv[g],count)
    assert len(list(dest.glob('*.skm')))==77
    digest = {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(dest.iterdir())}
    (dest/'index.json').write_text(json.dumps(digest,indent=2))


if __name__=='__main__':
    pack(*map(Path,sys.argv[1:]))
