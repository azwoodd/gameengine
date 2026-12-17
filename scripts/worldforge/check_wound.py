"""Ropes wound round a tree by walking about it: the hauling rope on a felled log, and a horse's lead.
Ordinary walking the whole way. It has to stay wound, stay out of the bark, and stop the walker at its length."""
from pathlib import Path
import json, math, sys, tempfile
import check_survival as trial

out=Path(sys.argv[1])
out.mkdir()
only=sys.argv[2:]

def visit(world,name,keys,moves,end,render=False):
    delay=0 if render else 360
    steps=[dict(t0=round(t+delay,3),t1=round(t+delay+.07,3),action="camp "+op) for t,op in keys]
    steps+=[dict(t0=a+delay,t1=b+delay,**m) for a,b,m in moves]
    state=trial.play(world,out,name,steps,end+delay,render,12,virtual=60)
    return state,[s["detail"] for s in json.loads((out/(name+".json")).read_bytes())["script_results"]]

def circle(t,seconds,x,y,z):
    """Look at the tree and step sideways."""
    return [(round(t+i*.1,3),f"sight {x:.3f} {y:.3f} {z:.3f}") for i in range(int(seconds*10))]

def judge(name,seen,x,z):
    lines=[(s,l) for s in seen for l in s["ropes"]["lines"]]
    assert lines,(name,len(seen),seen[-1]["led"],seen[-1]["rope"],seen[-1]["message"])
    far=[math.dist(s["builder_xz"],(x,z)) for s,_ in lines]
    for i in range(0,len(lines),max(1,len(lines)//12)):
        s,l=lines[i]
        print(f"  {name} {i:3d} at {far[i]:.2f} m  turned {math.degrees(l['turned']):.0f}  long {l['length']:.2f}  in solid {l['solid_m']*1000:.0f} mm  pace {s['pace']:.2f}  lead {s['lead'][0]:.2f} from {l['from'][0]-x:.2f} {l['from'][2]-z:.2f} hand {s['builder_xz'][0]-x:.2f} {s['builder_xz'][1]-z:.2f}")
    deep=sorted((round(l["deepest_m"]*1000),i) for i,(_,l) in enumerate(lines))[-6:]
    # The first reading also holds the moment the test put the player there.
    fast=sorted((round(l["fastest_mps"],1),i) for i,(_,l) in enumerate(lines) if i)[-6:]
    print("  every frame: deepest in something solid, mm (at)",deep,"  fastest, m/s (at)",fast)
    # What is seen: no frame with the rope inside the trunk, and no frame in which it leaps.
    assert deep[-1][0]<45,deep
    assert fast[-1][0]<14,fast
    return [l for _,l in lines],far

with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="wound-") as tmp:
    if not only or "lead" in only:
        world=Path(tmp)/"lead"; world.mkdir()
        trial.inputs("holme",world)
        stock,_=visit(world,"root",[(3,"ready"),(4,"seek 104"),(5.2,"key e"),(13,"ready")],[],14)
        assert stock["pack"].get("Wild root")
        got,_=visit(world,"tame",[(3,"ready"),(3.2,"key f"),(4.1,"slot 0"),(5,"ground -10.4 10.2"),(6,"horse"),(6.2,"key f")],[],7)
        assert got["companions"]==1
        y=got["feet_m"]
        x,z,r=min((t for t in got["ropes"]["trunks"] if .11<t[2]<.4),key=lambda t:abs(t[2]-.2))
        start=[(3,"ready"),(3.2,"slot 9"),(4.2,f"ground {x-1.7:.3f} {z+.65:.3f}"),(4.8,"horse"),(5.0,"key f"),(5.1,f"ground {x-1.2:.3f} {z-1.3:.3f}")]
        for name,render in (("lead",True),):
            t=5.3
            keys=start+circle(t,6,x,y+1,z)+[(t+6,f"sight {x:.3f} {y+1:.3f} {z:.3f}")]+[(round(t+6.2+i*.25,3),"ready") for i in range(15)]+[(t+10.2,"ready")]
            state,seen=visit(world,name,keys,[(t,t+6,dict(move_x=1.)),(t+6,t+10,dict(move_y=-1.))],t+10.6,render)
            lines,far=judge(name,seen[len(start):],x,z)
            assert state["led"]==99003,"the lead was lost"
            solid=sorted(l["solid_m"] for l in lines)  # a moment as it snaps tight is allowed, staying in there is not
            assert solid[int(len(solid)*.95)]<.03 and max(l["solid_m"] for l in lines[-8:])<.03,solid[-9:]
            print("  slipped free in",sum(l["slips"] for l in lines),"of",len(lines))
            held=lines[-8:]
            assert max(l["length"] for l in held)<3.6+.75,[l["length"] for l in held]
            # Wound up it holds whoever has it. A horse that came along round the tree leaves nothing wound, and follows.
            wound=min(l["turned"] for l in held)>.6
            print("  at the end:","held by the tree" if wound else "the horse came round too and follows")
            assert not wound or max(far[-8:])-min(far[-8:])<.35,("not held still",far[-8:])
        print("PASS the lead goes round a tree and is as long as it is")
    if not only or "haul" in only:
        world=Path(tmp)/"haul"; world.mkdir()
        trial.inputs("holme",world)
        fell=[(4,"ready"),(4.2,"key f"),(4.6,"slot 1"),(5,"approach"),(6,"hold"),(9.8,"release"),(13,"down")]
        tie=fell+[(13.2,"slot 9"),(13.6,"hold"),(14,"release"),(14.4,"ready")]
        state,seen=visit(world,"tied",tie,[],16)
        print("TIED",state["rope"],state["load_kg"],state["builder_xz"])
        assert state["rope"]
        y=state["feet_m"]; here=state["builder_xz"]
        x,z,r=min((t for t in state["ropes"]["trunks"] if .1<t[2]<.45 and math.dist(t[:2],here)>1.5),key=lambda t:math.dist(t[:2],here))
        print("TREE",x,z,r,"from",math.dist((x,z),here))
        # The save has no rope in hand, so each visit ties it afresh.
        again=[(3,"ready"),(3.4,"slot 9"),(3.9,"wood 12000"),(4.6,"hold"),(5.0,"release"),(5.3,"ready")]
        for name,render in (("haul",True),):
            t=6.
            side=(x+(here[0]-x)/math.dist((x,z),here)*1.2,z+(here[1]-z)/math.dist((x,z),here)*1.2)
            keys=again+[(t-.2,f"ground {side[0]:.3f} {side[1]-1.3:.3f}")]+circle(t,14,x,y+1,z)+[(t+14,f"sight {x:.3f} {y+1:.3f} {z:.3f}")]+[(round(t+14.2+i*.25,3),"ready") for i in range(19)]+[(t+19.2,"ready")]
            state,seen=visit(world,name,keys,[(t,t+14,dict(move_x=1.)),(t+14,t+19,dict(move_y=-1.))],t+19.7,render)
            lines,far=judge(name,seen[len(again):],x,z)
            assert state["rope"],"the rope was lost"
            solid=sorted(l["solid_m"] for l in lines)
            print("  deepest in solid, mm",[round(v*1000) for v in solid[-9:]])
            assert solid[int(len(solid)*.95)]<.03 and max(l["solid_m"] for l in lines[-6:])<.07,solid[-9:]
            # The hauling rope is 2.3 m. Fully out it holds whoever walks round, and it is never longer than that.
            print("  slipped free in",sum(l["slips"] for l in lines),"of",len(lines),"most turned",math.degrees(max(l["turned"] for l in lines)))
            assert max(l["turned"] for l in lines)>2,"it never went round"
            assert lines[-1]["turned"]>.6,"it came off the tree"
            assert max(l["length"] for l in lines if not l["slips"])<3.6,max(l["length"] for l in lines if not l["slips"])
            assert sum(l["slips"] for l in lines)<len(lines)*.1
        print("PASS the hauling rope stays wound round a tree")
