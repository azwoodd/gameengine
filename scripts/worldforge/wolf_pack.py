"""Convert the owner's static black wolf to the field rig, kept separate from field-v1."""
import hashlib
import io
import json
from pathlib import Path
import struct

import numpy as np
from PIL import Image
from field_import import animal, unit


def build(source, target):
    blob = source.read_bytes()
    if hashlib.sha256(blob).hexdigest() != '2ad32d9de357ff2466b9fa5ddea3ef8cfc161b2603d60109a7915e26befa0c9e':
        raise ValueError('Unknown black wolf mesh')
    size, = struct.unpack_from('<I',blob,12)
    doc=json.loads(blob[20:20+size])
    def view(index):
        desc=doc['bufferViews'][index]
        start=28+size+desc.get('byteOffset',0)
        return blob[start:start+desc['byteLength']]
    def read(index,width):
        a=doc['accessors'][index]
        kind={5123:'<u2',5125:'<u4',5126:'<f4'}[a['componentType']]
        return np.frombuffer(view(a['bufferView']),kind,a['count']*width,a.get('byteOffset',0)).reshape(-1,width)
    prim,=doc['meshes'][0]['primitives']
    attr=prim['attributes']
    # The GLB is Y up, nose +Z. The field rig faces -Z.
    p,n=(read(attr[name],3)*[-1.,1.,-1.] for name in ('POSITION','NORMAL'))
    p,n,w=animal('wolf',p,unit(n))
    ix=read(prim['indices'],1).reshape(-1,3).astype('<u4')
    tangent=unit(np.cross(np.eye(3)[np.abs(n).argmin(1)],n))
    ids=np.argsort(-w,axis=1)[:,:4]
    weights=np.take_along_axis(w,ids,axis=1)
    buf=np.empty(len(p),dtype=[('base','<f4',12),('j','<u2',4),('w','<f4',4)])
    buf['base']=np.column_stack((p,n,tangent,np.ones(len(p)),read(attr['TEXCOORD_0'],2)))
    buf['j']=ids
    buf['w']=weights/weights.sum(1)[:,None]
    assert len(p)==14700 and len(ix)==19496 and ix.max()<len(p)
    assert np.isfinite(buf['base']).all() and np.isfinite(buf['w']).all()
    target.mkdir(exist_ok=False)
    with (target/'wolf.skm').open('xb') as out:
        out.write(struct.pack('<4s7I',b'SKM1',1,len(p),ix.size,1,12,0,0))
        for i in range(12):
            out.write(struct.pack('32s',f'wolf_{i}'.encode()))
        out.write(struct.pack('<II6f',0,ix.size,1,1,1,1,0,.72))
        out.write(buf.tobytes())
        out.write(ix.tobytes())
    with Image.open(io.BytesIO(view(doc['images'][0]['bufferView']))) as tex, (target/'wolf.rgba').open('xb') as out:
        im=tex.convert('RGBA').resize((1024,1024),Image.Resampling.LANCZOS)
        while True:
            out.write(im.tobytes())
            if im.width==1:
                break
            im=im.resize((im.width//2,)*2,Image.Resampling.BOX)
    manifest={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in target.iterdir()}
    (target/'index.json').write_text(json.dumps(manifest,indent=2),encoding='utf8')
    print(len(p),len(ix),p.min(0),p.max(0),manifest)


if __name__=='__main__':
    build(Path('D:/Downloads/animals/black-wolf.glb'),Path('D:/WorldForge/assets/wildlife-v1'))
