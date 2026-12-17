"""Compile MPFB components to ASYE's 17-joint SKM1 bind space, leaving source rigs intact."""
import io
import json
import struct
from pathlib import Path
import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation
from recipes import core,root

import publish
import tempfile
source_key=publish.signature()
if not source_key:
    raise RuntimeError("Generate both character and clothing libraries before compiling")
stage=tempfile.TemporaryDirectory(dir=root,prefix="compile-")
out=Path(stage.name)
exports=root/"Exports"
mapping={"Root":0,"pelvis":0,"spine_01":1,"spine_02":1,"spine_03":2,"neck_01":3,"head":4}
for side,arm,leg in [("l",5,11),("r",8,14)]:
    for key,j in (("clavicle",2),("upperarm",arm),("lowerarm",arm+1),("hand",arm+2),
                  ("thigh",leg),("calf",leg+1),("foot",leg+2),("ball",leg+2)):
        mapping[key+"_"+side]=j


def unit(v):
    return v/np.maximum(np.linalg.norm(v,axis=-1,keepdims=True),1e-8)


def image(name,source,size):
    import gc
    gc.collect()
    with Image.open(source) as im:
        im=im.convert("RGBA").resize((size,size),Image.Resampling.LANCZOS)
        with (out/(name+".rgba")).open("wb") as stream:
            while size:
                stream.write(im.tobytes())
                size//=2
                if size:
                    im=im.resize((size,size),Image.Resampling.BOX)


def convert(path,index,name,texture=None,kind="head"):
    blob=path.read_bytes()
    size=struct.unpack_from("<I",blob,12)[0]
    g=json.loads(blob[20:20+size])
    data=blob[28+size:]
    part=g["meshes"][index]["primitives"][0]
    attrs=part["attributes"]
    def values(i,width):
        a=g["accessors"][i]
        v=g["bufferViews"][a["bufferView"]]
        typ={5121:"u1",5123:"<u2",5125:"<u4",5126:"<f4"}[a["componentType"]]
        return np.frombuffer(data,typ,width*a["count"],v.get("byteOffset",0)+a.get("byteOffset",0)).reshape(-1,width)
    if texture:
        mat=g["materials"][part["material"]]
        tid=mat["pbrMetallicRoughness"]["baseColorTexture"]["index"]
        view=g["bufferViews"][g["images"][g["textures"][tid]["source"]]["bufferView"]]
        start=view.get("byteOffset",0)
        image(texture,io.BytesIO(data[start:start+view["byteLength"]]),1024 if kind=="suit" else 512)
        if "normalTexture" in mat:
            tid=mat["normalTexture"]["index"]
            view=g["bufferViews"][g["images"][g["textures"][tid]["source"]]["bufferView"]]
            start=view.get("byteOffset",0)
            image(texture+"_n",io.BytesIO(data[start:start+view["byteLength"]]),1024)
    p=values(attrs["POSITION"],3)*[-1,1,-1]
    normal=values(attrs["NORMAL"],3)*[-1,1,-1]
    faces=values(part["indices"],1).reshape(-1,3)
    bones=[g["nodes"][i]["name"] for i in g["skins"][0]["joints"]]
    ids=np.array([mapping.get(b,7 if b.endswith("_l") else 10) for b in bones])[values(attrs["JOINTS_0"],4)]
    w=np.zeros((len(p),17))
    np.add.at(w,(np.arange(len(p))[:,None],ids),values(attrs["WEIGHTS_0"],4))
    if kind=="head":
        w[:]=0
        w[:,4]=1
    # Rotate each limb into the runtime rest pose, retaining transverse thickness.
    pos=np.zeros_like(p)
    norm=np.zeros_like(p)
    for j in range(17):
        rot,scale,src,dst=transforms[j]
        pos+=w[:,j,None]*(((p-src)@rot.T)*scale+dst)
        norm+=w[:,j,None]*(normal@rot.T)
    n=unit(norm)
    uv=values(attrs["TEXCOORD_0"],2)
    sections=[faces]
    if kind=="body":
        hands=w[:,7]+w[:,10]>.22
        face=(p[:,1]>neck-.085)&(np.abs(p[:,0])<.13)
        skin=(hands|face)[faces].all(1)
        # Covered body vertices still drive the limb collider but never poke through the garment.
        faces=faces[skin]
        sections=[faces]
    if kind=="suit" and name.endswith("skirt"):
        # Prevent the welded hem collapsing between the two legs when reposing.
        pos=p*s
        pos[:,0]*=1.06
        pos[:,2]*=1.08
        n=normal
        t=np.clip(.5+pos[:,0]*2.3,0,1)
        leg=np.clip((1.01-pos[:,1])/.23,0,1)
        calf=np.clip((.53-pos[:,1])/.28,0,1)
        w[:]=0
        w[:,0]=1-leg
        for j,f in [(11,1-t),(14,t)]:
            w[:,j]=leg*f*(1-calf)
            w[:,j+1]=leg*f*calf
    if kind=="suit" and name.endswith(("day","formal","double")):
        from scipy.sparse.csgraph import connected_components
        from scipy.sparse import coo_matrix
        _,weld=np.unique(p.round(5),axis=0,return_inverse=True)
        a,b,c=weld.flatten()[faces].T
        r=np.r_[a,b,c]
        q=np.r_[b,c,a]
        count,labels=connected_components(coo_matrix((np.ones(len(r)),(r,q))),directed=False)
        ids=labels[weld.flatten()[faces[:,0]]]
        low=np.full(count,3.)
        high=np.zeros(count)
        np.minimum.at(low,ids,p[faces,1].min(1))
        np.maximum.at(high,ids,p[faces,1].max(1))
        bottom=(low[ids]<.6)&(high[ids]<1.1)
        if name=="mday":
            bottom=p[faces,1].mean(1)<.981
        if name in ("fday","fdouble"):
            faces=faces[~bottom]
            sections=[faces]
        elif bottom.any():
            sections=[faces[~bottom],faces[bottom]]
    # Tangent and handedness from the UV derivatives. ASYE uses image-up as B.
    a,b,c=faces.T
    e1,e2=pos[b]-pos[a],pos[c]-pos[a]
    u,v=(uv[b]-uv[a]).T
    x,y=(uv[c]-uv[a]).T
    hand=np.sign(u*y-v*x)[:,None]
    t=np.zeros_like(pos)
    bit=np.zeros_like(pos)
    for idx in (a,b,c):
        np.add.at(t,idx,hand*(e1*y[:,None]-e2*v[:,None]))
        np.add.at(bit,idx,hand*(e1*x[:,None]-e2*u[:,None]))
    t-=n*(n*t).sum(1)[:,None]
    bad=np.linalg.norm(t,axis=1)<1e-9
    t[bad]=np.cross(np.eye(3)[np.abs(n[bad]).argmin(1)],n[bad])
    tangents=unit(t)
    signs=np.where((np.cross(n,tangents)*bit).sum(1)<0,-1,1)
    buf=np.empty(len(pos),dtype=[("base","<f4",12),("j","<u2",4),("w","<f4",4)])
    buf["base"]=np.column_stack((pos,n,tangents,signs,uv))
    buf["j"]=np.argsort(-w,axis=1)[:,:4]
    buf["w"]=np.take_along_axis(w,buf["j"],axis=1)
    assert np.isfinite(buf["base"]).all() and np.allclose(buf["w"].sum(1),1,atol=.001)
    with (out/(name+".skm")).open("wb") as f:
        f.write(struct.pack("<4s7I",b"SKM1",1,len(pos),faces.size,len(sections),17,0,0))
        for j in range(17):
            f.write(struct.pack("32s",f"field_{j}".encode()))
        start=0
        for sub in sections:
            assert sub.size
            f.write(struct.pack("<II6f",start,sub.size,1,1,1,1,0,.8))
            start+=sub.size
        f.write(buf.tobytes())
        for sub in sections:
            f.write(sub.astype("<u4").tobytes())


for prefix,sex in [("m","male"),("f","female")]:
    folder=exports/sex
    adult=folder/"reference/adult"
    skel=core.read_json(adult/"skeleton.json")
    def joint(name):
        return np.array(skel[name]["bind"])[[0,2,1],3]*[-1,1,1]
    neck=joint("neck_01")[1]
    s=1.51/joint("upperarm_l")[1]
    transforms=[(np.eye(3),s,np.zeros(3),np.zeros(3))]*17
    for side,sign,arm,leg in [("l",-1,5,11),("r",1,8,14)]:
        for first,names,x,ys in [(arm,["upperarm","lowerarm","hand"],.216,[1.51,1.22,.96]),
                                 (leg,["thigh","calf","foot"],.1,[.92,.48,.06])]:
            origins=[joint(b+"_"+side) for b in names]
            for k,origin in enumerate(origins):
                if k<2:
                    axis=origins[k+1]-origin
                    rot=Rotation.align_vectors([0,-1,0],unit(axis))[0].as_matrix()
                    scale=(ys[k]-ys[k+1])/np.linalg.norm(axis)
                elif first==leg:
                    rot,scale=np.eye(3),s
                else:
                    scale=s
                transforms[first+k]=(rot,scale,origin,np.array([sign*x,ys[k],0]))
    body=adult/"asset.glb"
    convert(body,0,prefix+"body",kind="body")
    for path in (folder/"details/portrait").glob("*.glb"):
        convert(path,0,prefix+path.stem,None if path.stem=="eyes_hd" else prefix+path.stem)
    for path in (folder/"tailored/clothing").glob("*.glb"):
        convert(path,0,prefix+path.stem,prefix+path.stem,"head" if path.stem=="hat" else "suit")
    extra=root/"Tools/Detail/skins"
    if sex=="male":
        for i,(directory,base,normal) in enumerate([
                ("mindfront_aksel_skin","Aksel_Skin_diffuse","Aksel_Skin_NRM"),
                ("mindfront_skin_male_african_middleage","skin_male_african_middleage","skin_male_african_middleage_NRM")]):
            image("mskin"+str(i+10),extra/directory/(base+".png"),2048)
            image("mskin"+str(i+10)+"_n",extra/directory/(normal+".png"),1024)
    else:
        image("fskin10",extra/"nyloseth_zoeyskin/zoeyskin.png",2048)
        image("fskin11",extra/"callharvey3d_midtoned_female/harvey_midtoned_female_diffuse.png",2048)
    for i,path in enumerate(sorted((folder/"textures/skins").glob("*.png"))):
        image(prefix+"skin"+str(i),path,1024)
    for i,path in enumerate(sorted((folder/"appearance/hair_and_brows").glob("*.glb"))):
        convert(path,0,prefix+path.stem,path.stem if prefix=="m" else None)

for path in (exports/"shared/textures/eyes").glob("*.png"):
    image(path.stem,path,256)
for path in (exports/"shared/materials/woven").glob("*.png"):
    if not path.stem.endswith(("_normal","_roughness")):
        image(path.stem,path,256)
publish.publish(out,source_key)
stage.cleanup()

