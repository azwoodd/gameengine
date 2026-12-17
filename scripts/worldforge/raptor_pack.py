"""Optional local flight rig. Preserve owner GLB and refuse to overwrite any pack."""
from pathlib import Path
import hashlib, struct, io, json
import numpy as np
from PIL import Image

def build(src,dest):
    blob=src.read_bytes()
    eagle=src.name=='flying-bald-eagle.glb'
    assert hashlib.sha256(blob).hexdigest()==('6e6c3a5c9054dfab9ffe4887dde6c06111d6a301e42a10e36325a5da304c5f5f' if eagle else 'd307a84fa33cbf975b51b54af6a4fd198e404db6a0f1fbbfb3f49731eb828ce7')
    end=20+struct.unpack_from('<I',blob,12)[0]
    doc=json.loads(blob[20:end])
    def view(i):
        v=doc['bufferViews'][i]
        start=end+8+v.get('byteOffset',0)
        return blob[start:start+v['byteLength']]
    def read(i,width):
        a=doc['accessors'][i]
        return np.frombuffer(view(a['bufferView']),{5123:'<u2',5125:'<u4',5126:'<f4'}[a['componentType']]).reshape(-1,width)
    p,n=read(0,3),read(1,3)
    for z in np.arange(-.4,.41,.08):
        section=p[abs(p[:,2]-z)<.035]
        if len(section): print(round(z,2),section.min(0),section.max(0))
    if not dest: return
    flip=np.array([-1,1,-1])
    p,n=p*flip*.65,n*flip
    span=np.abs(p[:,0])
    blend=lambda start:np.clip((span-start)/.085,0,1)
    inner,outer=blend(.055),blend(.285)
    v=np.zeros(len(p),dtype=[('base','<f4',12),('joint','<u2',4),('weights','<f4',4)])
    t=np.cross(np.eye(3)[np.abs(n).argmin(1)],n)
    t/=np.linalg.norm(t,axis=1)[:,None]
    v['base']=np.column_stack((p,n,t,np.ones(len(p)),read(2,2)))
    v['joint'][:,1]=np.where(p[:,0]<0,1,3)
    v['joint'][:,2]=v['joint'][:,1]+1
    v['weights'][:,:3]=np.column_stack((1-inner,inner-outer,outer))
    ix=read(3,3).astype('<u4')
    assert ix.max()<len(v) and np.isfinite(v['base']).all()
    mesh=struct.pack('<4s7I',b'SKM1',1,len(p),ix.size,1,5,0,0)
    mesh+=struct.pack('<32s32s32s32s32s',b'body',b'left',b'left_tip',b'right',b'right_tip')
    mesh+=struct.pack('<II6f',0,ix.size,1,1,1,1,0,.85)+v.tobytes()+ix.tobytes()
    tex=Image.open(io.BytesIO(view(doc["images"][0]["bufferView"]))).convert('RGBA')
    levels=[]
    for i in range(9,-1,-1):
        tex=tex.resize((1<<i,)*2,Image.Resampling.LANCZOS)
        levels.append(tex.tobytes())
    dest.mkdir()
    index={}
    for file,data in [('hawk.skm',mesh),('hawk.rgba',b''.join(levels))]:
        (dest/file).write_bytes(data)
        index[file]=hashlib.sha256(data).hexdigest()
    (dest/'index.json').write_text(json.dumps(index))
    print(len(p),len(ix),index)

if __name__=='__main__':
    import sys
    if '--eagle' in sys.argv:
        build(Path('D:/Downloads/animals/flying-bald-eagle.glb'),Path('D:/WorldForge/assets/eagle-v1'))
        sys.exit()
    build(Path('D:/Downloads/animals/flying-red-tailed-hawk.glb'),
          None if '--inspect' in sys.argv else Path('D:/WorldForge/assets/flight-v1'))
