"""Repeatable fabric samples with shared normal and roughness maps per weave."""
from pathlib import Path
import numpy as np
from PIL import Image
from recipes import core

DYES = {"indigo":(44,62,87), "madder":(118,48,41), "oat":(188,166,129),
        "moss":(79,82,52), "cream":(221,210,181), "umber":(85,60,44),
        "charcoal":(54,51,48), "slate":(87,98,105), "plum":(85,51,65), "rust":(157,86,46)}
WEAVES = ["plain","twill","herringbone","basket","check"]


def recipe():
    files=["metadata.json","validation.json"]
    for weave in WEAVES:
        files += [weave+"_"+k+".png" for k in [*DYES,"normal","roughness"]]
    return dict(body="shared",category="materials",id="woven",revision=1,required_files=files)


def make(job,out):
    def save(name,pixels):
        Image.fromarray(np.clip(pixels,0,255).astype("uint8")).save(out/(name+".png"))
    y,x=np.indices((512,512))
    i,j=x//8,y//8
    warp=np.sin(np.pi*(x%8+.5)/8)
    weft=np.sin(np.pi*(y%8+.5)/8)
    samples={}
    for n,w in enumerate(WEAVES):
        rng=np.random.default_rng(n)
        over=[(i+j)%2==0,(i+j)%4<2,(np.where(i%16<8,i,15-i)+j)%4<2,
              (i//2+j//2)%2==0,(i+j)%2==1][n]
        fibre=rng.normal(0,.035,x.shape)
        height=np.where(over,warp,weft)+fibre
        dx,dy=[(np.roll(height,1,a)-np.roll(height,-1,a))*.45 for a in (1,0)]
        normals=np.stack([dx,dy,np.ones_like(dx)],2)
        save(w+"_normal",127.5*(1+normals/np.linalg.norm(normals,axis=2,keepdims=True)))
        save(w+"_roughness",227-24*height+fibre*100)
        shade=.74+.35*height+fibre+.065*np.where(over,1,-1)
        if w=="check":
            shade*=1-.22*(i%16<4)-.22*(j%16<4)
        for dye,rgb in DYES.items():
            name=w+"_"+dye
            save(name,shade[:,:,None]*rgb)
            samples[name]=dict(base=name+".png",normal=w+"_normal.png",roughness=w+"_roughness.png",
                               tile_mm=64,colour_space="sRGB",source="ASYE procedural")
    core.write_json(out/"metadata.json",samples)
    hashes={core.digest(out/(name+".png")) for name in samples}
    if len(hashes)!=50:
        raise ValueError("Repeated fabric sample")
    core.write_json(out/"validation.json",dict(passed=True,scope="50 distinct swatches, five weaves"))


if __name__=="__main__":
    from recipes import root
    job=recipe()
    stage=root/"Staging/shared/materials/woven"
    stage.mkdir(parents=True,exist_ok=True)
    make(job,stage)
    core.seal(stage,job)
    core.publish(root,stage,job)
