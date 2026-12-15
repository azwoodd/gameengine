"""Compile Grab3D's CC0 potatoes for the optional Free World food pack.
Source https://grab3d.com/models/food/potato/ (the full GLB).
"""
import hashlib
import io
import json
from pathlib import Path
import struct
import sys
import numpy as np
from PIL import Image


def compile_food(src, dest):
    data=src.read_bytes()
    if hashlib.sha256(data).hexdigest()!="b929d7e661bdbdd592a62361c54ab6e1d771b5d7d7837ae3dfa7bcdd3a2953e4":
        raise ValueError("Unexpected potato source")
    end=20+struct.unpack_from("<I",data,12)[0]
    gltf=json.loads(data[20:end])
    def view(i):
        desc=gltf["bufferViews"][i]
        start=end+8+desc["byteOffset"]
        return data[start:start+desc["byteLength"]]
    pos=np.frombuffer(view(0),"<f4").reshape(-1,3)+gltf["nodes"][0]["translation"]
    normals=np.frombuffer(view(1),"<f4").reshape(-1,3)
    uv=np.frombuffer(view(2),"<f4").reshape(-1,2)
    indices=np.frombuffer(view(3),"<u2").astype("<u4")
    tangent=np.cross(normals,[0,1,0])
    tangent[np.linalg.norm(tangent,axis=1)<.001]=[1,0,0]
    tangent/=np.linalg.norm(tangent,axis=1)[:,None]
    vertices=np.zeros(len(pos),dtype=[("base","<f4",12),("j","<u2",4),("w","<f4",4)])
    vertices["base"]=np.column_stack((pos,normals,tangent,np.ones(len(pos)),uv))
    vertices["w"][:,0]=1
    mesh=struct.pack("<4s7I32s",b"SKM1",1,len(pos),len(indices),1,1,0,0,b"potato")
    mesh+=struct.pack("<II6f",0,len(indices),1,1,1,1,0,.72)+vertices.tobytes()+indices.tobytes()
    image=Image.open(io.BytesIO(view(5))).convert("RGBA")
    levels=[]
    for i in range(9,-1,-1):
        image=image.resize((1<<i,1<<i),Image.Resampling.LANCZOS)
        levels.append(image.tobytes())
    dest.mkdir(exist_ok=True)
    index={}
    for name,blob in (("potato.skm",mesh),("potato.rgba",b"".join(levels))):
        (dest/name).write_bytes(blob)
        index[name]=hashlib.sha256(blob).hexdigest()
    (dest/"index.json").write_text(json.dumps(index),encoding="utf8")
    print(index)


if __name__=="__main__":
    compile_food(*map(Path,sys.argv[1:]))
