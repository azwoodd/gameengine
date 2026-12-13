"""Compile field textures and render inventory icons from the same SKM1 triangles."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct

import numpy as np
from PIL import Image

TOOLS = ('axe','saw','hammer','pick','knife','hoe','rake','chisel')


def portrait(path, tex, angle=.36):
    """Orthographic miniature with barycentric UVs, one key light and a z buffer."""
    data = path.read_bytes()
    nv, ni, _, nj = struct.unpack_from('<4I',data,8)
    v = np.frombuffer(data,'<f4',nv*18,64+32*nj).reshape(nv,18)
    tri = np.frombuffer(data,'<u4',ni,len(data)-ni*4).reshape(-1,3)
    xyz = v[:,:3].copy()
    c,s = np.cos(angle),np.sin(angle)
    xyz = xyz @ np.array([[s,0,c],[0,-1,0],[c,0,-s]])
    xy = xyz[:,:2] @ np.array([[.8,.6],[-.6,.8]])
    xy = (xy-(xy.max(0)+xy.min(0))*.5)*(222/np.ptp(xy,axis=0).max())+128
    light = .69 + .56*np.maximum(0,v[:,3:6]@np.array([.65,.58,-.49]))
    result=np.zeros((256,256,4),np.uint8)
    depth=np.full((256,256),-100.)
    # Batch spans by size. Split long faces into modest screen tiles.
    cells=xy[tri]
    lo=np.floor(cells.min(1)).astype(int)
    hi=np.ceil(cells.max(1)).astype(int)
    w,h=(hi-lo+1).T
    spans=w*h
    for i in range(0,len(tri),500):
        sl=slice(i,i+500)
        ids=np.repeat(np.arange(len(tri))[sl],spans[sl])
        f=tri[ids]
        ofs=np.arange(len(f))-np.repeat(np.cumsum(spans[sl])-spans[sl],spans[sl])
        x,y=lo[ids,0]+ofs%w[ids],lo[ids,1]+ofs//w[ids]
        a,b,d=cells[ids].transpose(1,0,2)
        ax,ay=(b-a).T
        bx,by=(d-a).T
        dx,dy=x-a[:,0],y-a[:,1]
        den=ax*by-bx*ay
        den[np.abs(den)<1e-12]=np.nan
        u=(dx*by-dy*bx)/den
        t=(dy*ax-dx*ay)/den
        keep=(u>=0)&(t>=0)&(u+t<=1)
        f,x,y=f[keep],x[keep],y[keep]
        bary=np.stack([1-u-t,u,t],1)[keep]
        z=(bary*xyz[f,2]).sum(1)
        np.maximum.at(depth,(y,x),z)
        take=z>=depth[y,x]
        f,bary=f[take],bary[take]
        uv=(bary[:,:,None]*v[f,10:12]).sum(1)
        tx,ty=(uv*len(tex)).astype(int).T%len(tex)
        col=tex[ty,tx].astype(float)
        col[:,:3]*=(bary*light[f]).sum(1)[:,None]
        result[y[take],x[take]]=np.clip(col,0,255)
    return Image.fromarray(result).resize((160,160), Image.Resampling.LANCZOS)


def build(work, target):
    source=work/'geometry'
    target.mkdir(parents=True,exist_ok=False)
    manifest={}
    icons=Image.new('RGBA',(640,320))
    for index,name in enumerate((*TOOLS,'fox','hind','survivor')):
        model=source/(name+'.skm')
        mesh=target/model.name
        shutil.copyfile(model,mesh)
        size = 2048 if name=='survivor' else 1024 if name in ('fox','hind','axe') else 512
        raw=target/(name+'.rgba')
        with Image.open(source/(name+'.texture')) as tex, raw.open('xb') as out:
            im=tex.convert('RGBA').resize((size,size),Image.Resampling.LANCZOS)
            if name in TOOLS:
                pic=portrait(model,np.asarray(im),1.25 if name=='rake' else .36)
                icons.paste(pic,(index%4*160,index//4*160))
            while True:
                out.write(im.tobytes())
                if im.width==1:
                    break
                im=im.resize((im.width//2,)*2,Image.Resampling.BOX)
        print(name,mesh.stat().st_size,raw.stat().st_size,flush=True)
    icons.save(work/'gear.png')
    (target/'gear.rgba').write_bytes(icons.tobytes())
    for file in sorted(target.iterdir()):
        manifest[file.name]=hashlib.sha256(file.read_bytes()).hexdigest()
    (target/'index.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('work',type=Path)
    ap.add_argument('target',type=Path)
    args=ap.parse_args()
    build(args.work,args.target)
