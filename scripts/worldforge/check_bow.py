"""Bow and arrows in the running game: taken from the rack, drawn, let down, shot at trees and at an animal, arrows
found where they stuck after a reload and picked up again. usage: check_bow.py OUT [part ...] [--dx12]"""
from pathlib import Path
import json, math, sys, tempfile
import check_survival as trial

out=Path(sys.argv[1])
out.mkdir()
only=[a for a in sys.argv[2:] if not a.startswith("--")]
want=lambda part: not only or part in only

def visit(world,name,keys,end,render=False,hour=12):
    """keys: (second, command). Headless visits let the ground load first; their clock runs at 60 ticks a second."""
    delay=0 if render else 360
    steps=[dict(t0=round(t+delay,3),t1=round(t+delay+.07,3),action=("" if op.startswith("=") else "camp ")+op.lstrip("=")) for t,op in keys]
    state=trial.play(world,out,name,steps,end+delay,render,hour,virtual=60)
    return state,[s["detail"] for s in json.loads((out/(name+".json")).read_bytes())["script_results"]]

def told(name,a):
    print("  ",name,{k:(round(v,3) if isinstance(v,float) else v) for k,v in a.items() if k!="shafts"},"shafts",len(a["shafts"]))

def total(a): return a["arrows"]+a["air"]+a["stuck"]+len(a["shafts"])

KIT=[(3,"ready"),(3.2,"key f"),(6.2,"ready")]
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="bow-") as tmp:
    if want("shoot"):
        world=Path(tmp)/"shoot"; world.mkdir()
        trial.inputs("holme",world)
        visit(world,"rack",[(3,"ready")],4.6,True)
        # Draw and let down: nothing leaves. Draw a little and let go: nothing leaves either.
        s,seen=visit(world,"ease",KIT+[(6.4,"slot 7"),(8,"ready"),(8.1,"hold"),(9.0,"ready"),(9.7,"ready"),(9.8,"ease"),(10.6,"release"),(10.7,"ease off"),(11.5,"ready"),
                                       (11.6,"hold"),(11.72,"release"),(12.6,"ready")],13)
        kit,ready,half,full,eased,short=(seen[i]["archer"] for i in (2,4,6,7,11,14))
        for n,a in (("kit",kit),("ready",ready),("half",half),("full",full),("eased",eased),("short",short)): told(n,a)
        assert kit["bow"]==1 and kit["arrows"]==12,kit
        assert ready["phase"]==2 and half["phase"]==3 and 0<half["draw"]<1 and full["phase"]==4 and full["draw"]==1
        assert eased["phase"]==2 and eased["shots"]==0 and short["shots"]==0 and short["arrows"]==12
        assert full["spread"]<half["spread"]
        # Six shots at a tree, the same again after a reload, then pick up what can be reached.
        keys=[(3,"ready"),(3.2,"slot 7"),(4.6,"bow tree")]
        t=4.8
        for i in range(6):
            keys+=[(t,"bow tree"),(t+.1,"hold"),(t+2.0,"bow tree"),(t+2.1,"release"),(t+3.0,"ready")]
            t+=3.3
        s,seen=visit(world,"trees",keys,t+1)
        a=s["archer"]; told("trees",a)
        # Drawing puts the view behind the eyes, and it goes back to over the shoulder once the bow is down.
        drawn=[d["archer"]["eyes"] for d in seen if d["archer"]["phase"] in (3,4) and d["archer"]["draw"]>.5]
        down=[d["archer"]["eyes"] for d in seen[-1:]]
        print("   eyes while drawn",drawn,"after",down)
        assert drawn and all(drawn) and down==[False],(drawn,down)
        for d in seen:
            if d["archer"]["last"]: last=d["archer"]["last"]
        print("   last",last)
        assert a["shots"]==6 and a["air"]==0 and a["arrows"]==6 and len(a["shafts"])>=5,a
        s2,_=visit(world,"again",[(3,"ready"),(3.5,"ready")],4)
        b=s2["archer"]
        assert b["shafts"]==a["shafts"] and b["arrows"]==6,(a["shafts"],b["shafts"])
        x,y,z=(v/1000 for v in b["shafts"][0][2:5])
        dx,dz=b["shafts"][0][5]/1000,b["shafts"][0][7]/1000
        back=max(.01,math.hypot(dx,dz))
        stand=(x-dx/back*1.1,z-dz/back*1.1)
        s3,_=visit(world,"gather",[(3,"ready"),(3.2,"slot 7"),(4,f"ground {stand[0]:.3f} {stand[1]:.3f}"),(5,f"sight {x:.3f} {y:.3f} {z:.3f}"),(5.4,"ready"),(5.6,"key e"),(6.2,"ready")],7)
        c=s3["archer"]; told("gather",c)
        assert c["arrows"]==7 and len(c["shafts"])==len(b["shafts"])-1,c
        print("PASS draw, let down, shoot, reload, pick up")
        # What it looks like. The same world, so the arrows are still in the tree.
        look=[(3,"ready"),(3.2,"slot 7"),(4.4,"bow tree")]
        visit(world,"carry",look,6.6,True)
        visit(world,"nocking",[(3,"ready"),(4.4,"=yaw 32"),(4.9,"slot 7")],6.0,True)
        visit(world,"drawn",look+[(4.5,"archer aside 0"),(4.8,"hold"),(6.6,"bow tree")],7.6,True)
        visit(world,"drawn-side",look+[(4.5,"archer aside -1.57"),(4.8,"hold"),(6.6,"bow tree")],7.6,True)
        visit(world,"drawn-front",look+[(4.5,"archer aside 2.5"),(4.8,"hold"),(6.6,"bow tree")],7.6,True)
        visit(world,"half-side",look+[(4.5,"archer aside -1.57"),(6.9,"hold")],7.6,True)
        visit(world,"carry-side",look+[(4.5,"archer aside -1.57")],6.6,True)
        visit(world,"drawn-eyes",look+[(4.5,"view"),(4.8,"hold"),(6.6,"bow tree")],7.6,True)
        visit(world,"carry-eyes",look+[(4.5,"view")],6.6,True)
        visit(world,"stuck",[(3,"ready"),(3.2,"slot 7"),(4,f"ground {stand[0]-dz:.3f} {stand[1]+dx:.3f}"),(5,f"sight {x:.3f} {y:.3f} {z:.3f}"),(5.1,"view")],6.6,True)
    if want("hunt"):
        world=Path(tmp)/"hunt"; world.mkdir()
        trial.inputs("holme",world)
        visit(world,"armed",KIT+[(6.4,"slot 7")],7)
        for kind,ahead in (("hind",17),("bear",13)):
            keys=[(3,"ready"),(3.2,"slot 7"),(5.0,f"animal {kind} {ahead}"),(5.1,"hold")]
            t=5.1
            for i in range(5):
                keys+=[(t+1.6+k*.1,"bow animal") for k in range(5)]+[(t+2.1,"release"),(t+2.8,"ready"),(t+2.9,"hold")]
                t+=2.9
            s,seen=visit(world,kind,keys,t+1.5)
            told(kind,s["archer"])
            for d in seen:
                l=d["archer"]["last"]
                if l and l["what"]=="flesh": print("   hit",l); break
            print("   alarm",s["alarm"],"health",s["health"],"animals",s["animals"])
            assert s["archer"]["hits"]>=1,s["archer"]["last"]
            assert total(s["archer"])<=12
        print("PASS animals are hit and arrows stay with them")
print("PASS")
