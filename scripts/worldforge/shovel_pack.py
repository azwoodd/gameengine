"""Convert the supplied shovel with the existing single-threaded FBX reader."""
import hashlib, json, subprocess, sys, zipfile
from pathlib import Path
import numpy as np
from prop_pack import write_skm, write_rgba

out=Path(sys.argv[1])
out.mkdir()
source=Path("D:/Downloads/wooden shovel 3d model.zip")
with zipfile.ZipFile(source) as archive:
    for suffix,target in [(".fbx","shovel.fbx"),("_basecolor.jpg","color.jpg")]:
        member,=[i for i in archive.infolist() if i.filename.lower().endswith(suffix)]
        if member.file_size>128*1024**2: raise ValueError(member.filename)
        (out/target).write_bytes(archive.read(member))
subprocess.run(["C:/Program Files/Blender Foundation/Blender 5.3/blender.exe","-b","--factory-startup","-t","1",
    "--python-exit-code","1","--python",Path(__file__).with_name("bucket2_pack.py"),"--",out/"shovel.fbx",out/"mesh.npy"],check=True)
mesh=np.load(out/"mesh.npy").reshape(-1,3,8)
p=mesh[:,:,:3].copy().reshape(-1,3)
# Orient the shaft by its principal axis and the blade by its broad dimension.
_,axes=np.linalg.eigh(np.cov(p.T))
y=axes[:,2]
x=axes[:,1]
along=p@y
u=(along-along.min())/np.ptp(along)
widths=[round(float(np.ptp(p[(u>=k/10)&(u<=(k+1)/10)]@x)/np.ptp(along)),3) for k in range(10)]
print("bounds",p.min(0),p.max(0),"axes",axes,"widths",widths,flush=True)
if max(widths[:4])>max(widths[-4:]): y=-y
basis=np.stack([x,y,np.cross(x,y)],axis=1)
p=p@basis
p[:,1]-=p[:,1].min()
p*=1.22/np.ptp(p[:,1])
shaft=p[(p[:,1]>.18)&(p[:,1]<.41)]
p-=np.array([(shaft[:,0].max()+shaft[:,0].min())/2,.29,(shaft[:,2].max()+shaft[:,2].min())/2])
print("gripped bounds",p.min(0),p.max(0),"cutting edge",p[p[:,1]>.91].mean(0),"triangles",len(mesh))
root=Path("D:/WorldForge/assets/shovel-v1")
root.mkdir()
write_skm(root/"shovel.skm",p.reshape(-1,3,3),mesh[:,:,3:6]@basis,mesh[:,:,6:])
write_rgba(out/"color.jpg",root/"shovel.rgba",1024)
(root/"source.json").write_text(json.dumps(dict(sha256=hashlib.sha256(source.read_bytes()).hexdigest(),length_m=1.22,grip_m=.29)))
(root/"index.json").write_text(json.dumps({q.name:hashlib.sha256(q.read_bytes()).hexdigest() for q in root.iterdir()}))
