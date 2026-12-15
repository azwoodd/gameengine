"""Every animal of a region in the live game: placed, seen, moving, struck. Disposable worlds, ordinary keys.
usage: check_fauna.py OUT [holme|alps|africa|rockies|...]"""
from pathlib import Path
import hashlib, json, sys, tempfile
import check_survival as trial

out=Path(sys.argv[1])
pin=sys.argv[2] if len(sys.argv)>2 else "holme"
out.mkdir()
# The same ground moved elsewhere on the globe, for regions with no survey on disk.
MOVED={"rockies":(44.6,-110.5),"carolina":(35.2,-80.1),"india":(22.3,80.6),"japan":(43.4,143.9),"cerrado":(-15.2,-47.6)}
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="fauna-") as tmp:
    world=Path(tmp)
    trial.inputs("alps" if pin in MOVED else pin,world)
    if pin in MOVED:
        lat,lon=MOVED[pin]
        # The world names its nature manifest by its digest, so the world is written after the manifest.
        for path in (world/"nature"/"manifest.json",world/"world.json"):
            doc=json.loads(path.read_bytes())
            if "pin" in doc: doc["pin"]=[lat,lon]
            if "anchor" in doc: doc["anchor"]=[lat,lon] if isinstance(doc["anchor"],list) else dict(doc["anchor"],lat_deg=lat,lon_deg=lon)
            if path.name=="world.json": doc["nature"]=hashlib.sha256((world/"nature"/"manifest.json").read_bytes()).hexdigest()
            path.write_text(json.dumps(doc),encoding="utf8")
    def visit(name,keys,end,render=True,hour=12):
        steps=[dict(t0=t,t1=t+.07,action="camp "+op) for t,op in keys]
        state=trial.play(world,out,name,steps,end,render,hour,virtual=None if end>300 else 0)
        return state,[s["detail"] for s in json.loads((out/(name+".json")).read_bytes())["script_results"]]
    start,_=visit("census",[(40,"ready"),(80,"ready"),(120,"ready")],121,False)
    natives=start["natives"]
    print("NATIVES",pin,natives,flush=True)
    assert natives
    seen={a[8] for a in start["wildlife"]}
    print("ABOUT",sorted(seen),flush=True)
    assert seen<=set(natives)
    # Side by side across the view, from the front row back. Each is put down twice: once just before the picture.
    # Open ground beside the nearest camp, or the landing where nobody lives.
    camp=min((c for c in start["camps"] if c[1]==3),key=lambda c:abs(c[2])+abs(c[4]),default=None)
    x,y,z=(camp[2]/1000,camp[3]/1000,camp[4]/1000+9) if camp else (*start["feet_m"][:2],start["feet_m"][2]+4)
    for n in range(0,len(natives),5):
        row=natives[n:n+5]
        at=[(3,"ready"),(3.2,f"ground {x} {z}"),(4.2,f"sight {x} {y+.4} {z-6}")]
        t=4.6
        for i,name in enumerate(row):
            at.append((round(t,2),f"animal {name} 4.2 {(i-(len(row)-1)/2)*1.9:.2f}"))
            t+=.07
        at.append((round(t+.25,2),"ready"))
        state,seen=visit(f"row{n//5}",at,t+.9)
        there={a[8] for a in seen[-1]["wildlife"]}
        print("ROW",row,"present",sorted(there&set(row)),flush=True)
        assert set(row)<=there
print("PASS",pin,len(natives),"species")
