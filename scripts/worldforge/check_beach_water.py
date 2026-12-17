"""Offline Irish Sea beach transect. Use only a disposable expedition, never player saves."""
import json
import sys
import tempfile
from pathlib import Path
import numpy as np
import check_survival as trial

out=Path(sys.argv[1])
out.mkdir()
trial.GAME=trial.GAME.with_name("FreeWorld.exe")
trial.PINS["beach"]=(54.493,-3.598)
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="beach-") as tmp:
    world=Path(tmp)
    trial.inputs("beach",world)
    coast=world/"nature"/"coast.i16"
    if not coast.exists():
        # Older test templates predate the marine layer. Upgrade only this copy.
        earth=trial.earth
        earth.grid(*trial.PINS["beach"],False,coast_path=coast)
        manifest=coast.with_name("manifest.json")
        data=json.loads(manifest.read_bytes())
        data["sha256"][coast.name]=earth.digest(coast)
        manifest.write_text(json.dumps(data,sort_keys=True))
        doc=json.loads((world/"world.json").read_bytes())
        doc["nature"]=earth.digest(manifest)
        (world/"world.json").write_text(json.dumps(doc))
    h=np.fromfile(world/"ground.i32",dtype="<i4").reshape(513,513)*.001
    wet=np.fromfile(world/"nature"/"habitat.rgba",dtype="u1").reshape(1025,1025,4)[::2,::2,3]
    # Pick a west-facing shore with open water offshore and low relief on the land side.
    candidates=[]
    for j in range(186,327):
        for i in range(153,340):
            if wet[j,i]<91 and wet[j,i+1:i+5].max()<91 and wet[j,i-1]>=91 and wet[j,i-12:i-3].min()>240:
                if np.hypot(i-256,j-256)>112: continue
                rise=float(h[j,i+3]-h[j,i-6])
                if -.1<=rise<=6:
                    candidates.append((abs(rise-1.5)+.012*np.hypot(i-256,j-256),i,j))
    assert candidates,(wet.min(),wet.max(),h.min(),h.max())
    _,i,j=min(candidates)
    x,z=(i-256)*8,(j-256)*8
    y=float(h[j,i-8]+.14)
    transect=[[x+8*k,z,round(float(h[j,i+k]),3),int(wet[j,i+k])] for k in range(-16,6)]
    (out/"profile.json").write_text(json.dumps(transect))
    print("SHORE",x,y,z,transect,flush=True)
    def visit(label,offset,delay=0,dive=0,pitch=-.25):
        xx=x+offset
        steps=[]
        def camp(t,op):
            steps.append(dict(t0=t,t1=t+.1,action="camp "+op))
        camp(2,"ready")
        camp(2.5,f"ground {xx} {z-1.3}")
        camp(7,"view")
        camp(7.5,f"sight {xx-8} {y+pitch*8} {z}")
        if dive:
            steps.append(dict(t0=8,t1=8+dive,crouch=True,move_y=.5))
        state=trial.play(world,out,label,steps,10+delay,True,13,virtual=20)
        print("VIEW",label,state["builder_xz"],state["feet_y"],state["swimming"],state["water_column"],flush=True)
        assert abs(state["builder_xz"][0]-xx)<12
        surface,depth,bed,distance=state["water_column"]
        if offset<0:
            assert state["swimming"] and distance>0
            assert state["feet_y"]>=bed-.3
            submersion=surface-state["feet_y"]
            if label in ("dive","look-up","drop"):
                assert submersion>2.1,(label,submersion)
            else:
                assert 1.25<submersion<1.75,(label,submersion)
        return state
    if "controls" in sys.argv:
        steps=[]
        for t,key in [(2,"ready"),(2.5,f"ground {x-108} {z-1.3}"),(7,"view"),
                      (7.5,"coast clock 0"),(8,"slot 0"),(12,"slot 0"),(13.5,"slot 0"),
                      (16,"slot 0"),(19,"slot 0"),(23,"slot 0")]:
            steps.append(dict(t0=t,t1=t+.07,action="camp "+key))
        steps.extend([dict(t0=8.1,t1=12,crouch=True),dict(t0=12,t1=15.9,handbrake=True),
                      dict(t0=16.1,t1=19,crouch=True)])
        steps.sort(key=lambda s:s["t0"])
        trial.play(world,out,"controls",steps,24,True,13,virtual=24)
        reports=json.loads((out/"controls.json").read_bytes())["script_results"]
        states=[r["detail"] for r in reports if r["check"]=="camp slot 0"]
        depths=[s["water_column"][0]-s["feet_y"] for s in states]
        print("FEET BELOW SURFACE",depths,flush=True)
        assert len(depths)==6 and all(s["swimming"] for s in states)
        assert depths[1]>4 and depths[1]-depths[2]>2 and depths[3]<1.95
        assert depths[4]>3.5 and depths[5]<1.95
    elif "film" in sys.argv:
        from film_water_evidence import capture
        for label in sys.argv[3:]:
            if label=="river":
                from check_niagara import copy_world
                with tempfile.TemporaryDirectory(dir=trial.TESTS) as dest:
                    copy_world(Path(dest),False)
                    capture(trial,Path(dest),out,x,y,z,label)
            else:
                capture(trial,world,out,x,y,z,label)
    elif "tide" in sys.argv:
        # Keep the sun and camera fixed. Only the test boundary clock changes.
        # Each shot includes a fresh sampled cross-section in the report.
        def tide(label,hours):
            actions=[(2,"ready"),(2.5,f"ground {x+48} {z-1.3}"),(7,"view"),
                     (7.5,f"sight {x} {y} {z}"),(8,f"coast clock {round(hours*36000)}"),
                     (9,f"coast profile {x} {z}")]
            steps=[dict(t0=t,t1=t+.1,action="camp "+op) for t,op in actions]
            trial.play(world,out,label,steps,10,True,13,virtual=20)
            report=json.loads((out/(label+".json")).read_bytes())
            data=next(r["detail"]["coast"] for r in report["script_results"]
                      if r["check"].startswith("camp coast profile"))
            wet=[row[0] for row in data if row[2]>.01]
            assert wet
            print("WET EDGE",label,max(wet),flush=True)
            return max(wet),data
        low,a=tide("low",9)
        high,b=tide("high",3)
        assert high-low>10,(high,low)
        assert all(abs(r[1]-s[1])<.001 for r,s in zip(a,b))
        _,c=tide("crest",0)
        _,d=tide("trough",.005)
        assert max(abs(r[2]-s[2]) for r,s in zip(c,d))>.05
    else:
        visit("beach",8)
        visit("swim",-48)
        visit("dive",-48,3,5,-.65)
    if "long" in sys.argv:
        visit("look-up",-48,3,5,.8)
        visit("resurface",-48,8,4)
        deep=visit("drop",-108,6,8,-.6)
        assert deep["water_column"][1]>5.
