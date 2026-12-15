"""A lead that has to go round a tree, the player and the horse itself. Disposable world, ordinary keys."""
from pathlib import Path
import json, math, sys, tempfile
import check_survival as trial

out=Path(sys.argv[1])
out.mkdir()
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="rope-") as tmp:
    world=Path(tmp)
    trial.inputs("holme",world)
    def visit(name,keys,end,render=True):
        steps=[dict(t0=t,t1=t+.07,action="camp "+op) for t,op in keys]
        state=trial.play(world,out,name,steps,end,render,12,virtual=None if end>300 else 0)
        return state,[s["detail"] for s in json.loads((out/(name+".json")).read_bytes())["script_results"]]
    stock,_=visit("root",[(363,"ready"),(364,"seek 104"),(365.2,"key e"),(373,"ready")],374,False)
    assert stock["pack"].get("Wild root")
    got,_=visit("tame",[(3,"ready"),(3.2,"key f"),(4.1,"slot 0"),(5,"ground -10.4 10.2"),(6,"horse"),(6.2,"key f")],7,False)
    assert got["companions"]==1
    trees=[t for t in got["ropes"]["trunks"] if .11<t[2]<.4]
    print("TREES",trees)
    start=[(3,"ready"),(3.2,"slot 9")]
    def walk(t,points,pace=.05):
        """Short steps, so that the rope is carried and never thrown."""
        keys=[]
        x,z=points[0]
        for tx,tz in points[1:]:
            n=max(1,math.ceil(math.hypot(tx-x,tz-z)/.35))
            for i in range(1,n+1):
                keys.append((round(t,3),f"ground {x+(tx-x)*i/n:.3f} {z+(tz-z)*i/n-1.3:.3f}"))
                t+=pace
            x,z=tx,tz
        return keys,t
    def bent(line):
        """How much longer it lies than the straight way between its ends."""
        return line["length"]-math.dist(line["from"],line["to"])
    def judge(name,states):
        lines=[l for s in states for l in s["ropes"]["lines"]]
        assert lines,name
        worst={k:max(l[k] for l in lines) for k in ("solid_m","alive_m","ground_m")}
        print("ROPE",name,worst,"longest",max(l["length"] for l in lines),"bent by",[round(bent(l),2) for l in lines],"of",len(lines),"looks",flush=True)
        assert worst["solid_m"]<.03 and worst["ground_m"]<.02 and worst["alive_m"]<.05,(name,worst)
        return lines[-1]
    y=got["feet_m"]
    x,z,r=min(trees,key=lambda t:abs(t[2]-.2))
    # The horse stands west of the tree. The player runs round the south side to the far side before it can follow.
    path,t=walk(5.3,[(x-1.7,z+1.95),(x-.7,z+1.35),(x+.5,z+1.1),(x+1.3,z+.3),(x+1.5,z-.5)])
    lead=start+[(4.2,f"ground {x-1.7:.3f} {z+.65:.3f}"),(4.8,"horse"),(5.0,"key f")]
    for name,first in (("tree",False),("tree-eye",True)):
        view=[(5.2,"view")] if first else []
        aim=[(round(t+.05,3),f"sight {x:.3f} {y+.7:.3f} {z+.2:.3f}"),(round(t+.2,3),"ready"),(round(t+.4,3),"ready")]
        state,seen=visit(name,lead+view+path+aim,t+.95)
        assert state["led"]==99003
        judge(name,seen[-3:])
    # Hitched, the rope hangs between halter and trunk. Walk into it and it lies round the legs.
    state,seen=visit("hitch",start+[(4.2,"ground -10.4 10.2"),(4.8,"horse"),(5.1,"key f"),(5.8,"hold"),(5.95,"release"),(7,"ready")],7.6,False)
    assert state["waiting"]==1
    look=[(3,"ready"),(3.2,"slot 0"),(4,"ground -7.6 8.8"),(5,"ready")]
    state,seen=visit("found",look,5.6,False)
    line=judge("found",seen[-1:]) if seen[-1]["ropes"]["lines"] else None
    state,seen=visit("away",look+[(5.2,"sight -10.6 179 9.2"),(6,"ready")],6.6)
    line=judge("away",seen[-1:])
    (ax,ay,az),(bx,by,bz)=line["from"],line["to"]
    mx,mz=(ax+bx)/2,(az+bz)/2
    side=(az-bz,bx-ax)
    size=math.hypot(*side)
    side=(side[0]/size,side[1]/size)
    if side[0]+side[1]<0: side=(-side[0],-side[1])
    path,t=walk(5.2,[(mx+side[0]*1.5,mz+side[1]*1.5),(mx-side[0]*.12,mz-side[1]*.12)],.1)
    state,seen=visit("into",look[:2]+[(4,f"ground {mx+side[0]*1.5:.3f} {mz+side[1]*1.5-1.3:.3f}")]+path+
                     [(round(t+.2,3),f"sight {mx-side[0]*6:.3f} {y-1:.3f} {mz-side[1]*6:.3f}"),(round(t+1,3),"ready")],t+1.8)
    judge("into",seen[-2:])
    print("PASS the rope goes round a tree, the player and the horse")
