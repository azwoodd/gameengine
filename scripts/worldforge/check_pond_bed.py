"""Measure the collision bed below the Holme water plane on a disposable copy."""
import hashlib
import json
from check_homestead import trial, tempfile, Path, sys

out=Path(sys.argv[1])
out.mkdir()
trial.GAME=trial.GAME.with_name("FreeWorld.exe")
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="pond-bed-") as tmp:
    root=Path(tmp)
    trial.inputs("holme",root)
    habitat=root/"nature"/"habitat.rgba"
    raw=bytearray(habitat.read_bytes())
    for x in range(489,502):
        for z in range(476,490):
            raw[(1025*z+x)*4+3]=0
    habitat.write_bytes(raw)
    manifest=habitat.with_name("manifest.json")
    data=json.loads(manifest.read_bytes())
    data["sha256"][habitat.name]=hashlib.sha256(raw).hexdigest()
    manifest.write_text(json.dumps(data),encoding="utf8")
    meta=root/"world.json"
    data=json.loads(meta.read_bytes())
    data["nature"]=hashlib.sha256(manifest.read_bytes()).hexdigest()
    meta.write_text(json.dumps(data),encoding="utf8")
    steps=[]
    t=360
    for x in range(-56,-81,-4):
        for z in range(-104,-133,-4):
            steps.append(dict(t0=t,t1=t+.12,action=f"camp ground {x} {z-1.3}"))
            steps.append(dict(t0=t+1.5,t1=t+1.62,action="camp slot 0"))
            t+=2
    trial.play(root,out,"bed",steps,t+1)
    bed=[]
    for s in json.loads((out/"bed.json").read_bytes())["script_results"]:
        if s["check"]=="camp slot 0":
            d=s["detail"]
            x,z=d["builder_xz"]
            bed.append([x,z,round(d["feet_y"],4)])
    (out/"heights.json").write_text(json.dumps(bed))
    print("BED",sorted(bed,key=lambda a:abs(a[2]-174.38))[:8])
