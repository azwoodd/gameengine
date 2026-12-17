"""Read back generated GLBs independently of Blender, including actual skin attributes."""
import json
import struct
import hashlib
import numpy as np
from recipes import core, root, plan


def inspect(path):
    with path.open("rb") as stream:
        magic,version,total,n,tag=struct.unpack("<4sIII4s",stream.read(20))
        assert (magic,version,total,tag)==(b"glTF",2,path.stat().st_size,b"JSON")
        gltf=json.loads(stream.read(n))
        size,chunk=struct.unpack("<I4s",stream.read(8))
        data=stream.read(size)
        assert chunk==b"BIN\0" and len(data)==size

    def values(index):
        a=gltf["accessors"][index]
        view=gltf["bufferViews"][a["bufferView"]]
        offset=view.get("byteOffset",0)+a.get("byteOffset",0)
        dtype={5121:"u1",5123:"<u2",5125:"<u4",5126:"<f4"}[a["componentType"]]
        width={"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4,"MAT4":16}[a["type"]]
        assert "byteStride" not in view
        return np.frombuffer(data,dtype,count=width*a["count"],offset=offset).reshape(-1,width)

    bones=[gltf["nodes"][i]["name"] for i in gltf["skins"][0]["joints"]]
    assert len(set(bones))==53, path
    for mesh in gltf["meshes"]:
        for part in mesh["primitives"]:
            a=part["attributes"]
            pos=values(a["POSITION"])
            weights=values(a["WEIGHTS_0"])
            assert np.isfinite(pos).all() and np.max(np.abs(pos))<2.4,path
            assert np.allclose(weights.sum(1),1,atol=.001),path
            assert values(a["JOINTS_0"]).max()<len(bones),path
            assert values(part["indices"]).max()<len(pos),path
            if mesh["name"]=="HumanBody":
                keys=mesh["extras"]["targetNames"]
                assert len(set(keys))==len(part["targets"])>=70
                for name in ("jawOpen","eyeBlinkLeft","viseme_PP"):
                    assert np.any(values(part["targets"][keys.index(name)]["POSITION"])),name
    return set(bones)


def audit():
    fits=set()
    rig=None
    for mode in ("Characters","Clothes"):
        jobs=plan("Both",mode)
        assert len(jobs)==len({core.destination(root,j) for j in jobs})
        for job in jobs:
            folder=core.destination(root,job)
            assert core.verify(folder,job),folder
            if job["category"]=="fit_bodies":
                points=np.load(folder/"fit.npz")["points"]
                digest=hashlib.sha256(points.tobytes()).digest()
                assert digest not in fits
                fits.add(digest)
            for glb in folder.glob("*.glb"):
                bones=inspect(glb)
                if rig is None:
                    rig=bones
                assert rig==bones,glb
        print(mode,len(jobs),"verified")
    assert len(fits)==54


if __name__=="__main__":
    audit()
