"""Offline camp regression. Reopen the same disposable clearing after each step."""
import json
import sys
import tempfile
from pathlib import Path
import check_survival as trial

def visit(root,out,name,actions,render=False,*,start=None):
    steps=[]
    t=(3 if render else 360) if start is None else start
    for step in actions:
        key, wait=step if isinstance(step, tuple) else (step,.35)
        steps.append(dict(t0=t,t1=t+.12,action=key if key.startswith('yaw ') else "camp "+key))
        t=round(t+wait,2)
    return trial.play(root,out,name,steps,t+1.45,render,12)

def hit(t):
    return [("hold",t),("release",1.)]


def cut(mm):
    return [("wood 12000 end",.9),("cut "+str(mm),.45)]+hit(7.)


def site(kind):
    return ["key k"]+["key r"]*(kind-1)+hit(.3)+[("ready",.4)]

prep=(["ready","key f","slot 1",("approach",1.)]+hit(3.8)+[("ready",2.1),"down",("slot 1",.6)]
      +hit(4.2)+["ready","view",("slot 2",.6)]+cut(3000)+cut(400)+[("wood 3000",1.),"ready"])
mine=["ready","key f","slot 4",("seek 160",2.)]+[(key,.06) for _ in range(4) for key in ("hold","release")]+["ready",("hold",1.45),"release","ready"]

def doorway(world,out,opened):
    # Approach the door from the same point on both visits. Only F changes
    # the door, then normal forward movement tests the collision shapes.
    name="enter" if opened else "closed"
    actions=[(360.0,"ready"),(360.3,"ground -14 9"),(361.5,"key f"),(364.5,"ready")]
    route=[dict(t0=t,t1=t+.12,action="camp "+key) for t,key in actions]
    route.append(dict(t0=362.0,t1=363.55,move_y=1.))
    result=trial.play(world,out,name,route,365)
    assert result["camps"][0][8]==opened
    x,_,z=json.loads((out/(name+".json")).read_bytes())["final"]["position"]
    assert abs(x+14)<.4 and (6.5<z<8.6 if opened else 9.3<z<9.9), (x,z)


def check(out, render):
    out.mkdir(exist_ok=False)
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="homestead-") as tmp:
        world=Path(tmp)
        trial.inputs("holme",world)
        visit(world,out,"timber",prep)
        supplies=visit(world,out,"stakes",["ready","slot 0",("seek 101",1.25),("key e",3.1)])
        assert supplies["pack"]["Stick"]>=3 and supplies["pack"]["Iron nail"]==32
        house=visit(world,out,"cabin",["ready","slot 3",("ground -14 9",1.2)]+site(2)+[("key f",1.5)]+[("key f",2.)]*3+["ready"])
        cabin,=[c for c in house["camps"] if c[0]<0x80000000]
        assert cabin[1]==2 and cabin[6]==3 and cabin[7]>=300000 and not cabin[8]
        assert house["pack"]["Iron nail"]==8
        # Set the short cut down after rotating it and stepping to one side.
        # Check the two endpoints in millimetres, then lift that exact piece again.
        place=[("wood 400",1.),("key e",1.6),("ground -2 4",1.),"key r","ready","scroll 10",
               "ready","key right","ready",("ground -2.3 4",1.),"ready",("key e",1.4),"ready"]
        build=[("wood 400",1.),("key e",1.6),("ground -11.1 11.6",1.),("key f",1.3),
               ("key f",2.),"key f","key e","key f","ready"]
        door_step=["ready",("ground -14 9",1.),("key f",.45),("ground -11.1 12.8",1.)]
        stored=visit(world,out,"stock",door_step+site(3)+place+build)
        steps=json.loads((out/"stock.json").read_bytes())["script_results"]
        marked=[s["detail"] for s in steps if s["check"]=="camp ready" and s["detail"]["free_lay"]]
        assert len(marked)==4 and all(not s["lay_blocked"] for s in marked)
        start,turned,moved,locked=(s["lay_mm"] for s in marked)
        assert abs(start[3]-start[6])<3 and abs(abs(turned[3]-turned[6])-200)<=2
        assert all(abs(moved[i]-turned[i]-100)<=1 for i in (1,4))
        assert moved==locked
        released=[s["detail"] for s in steps if s["check"]=="camp wood 400"][-1]
        settled=next(p for p in released["poses_mm"] if p[0]==moved[0])
        assert not released["shoulder"] and max(abs(x-y) for x,y in zip(settled[8:],locked[1:]))<10
        door,chest=[c for c in stored["camps"] if c[0]<0x80000000]
        assert door[8] and chest[1]==3 and chest[6]==1 and chest[7]>=20000
        assert chest[9]==[[101,1]] and stored["pack"]["Iron nail"]==2
        back=visit(world,out,"clearing",["ready",("ground -12.65 12.4",.65),"strike view","ready"],render)
        assert back["camps"]==stored["camps"]
        taken=visit(world,out,"retrieve",["ready",("ground -11.1 11.6",1.),"key f","key d","key e","key f","ready"])
        assert not taken["camps"][1][9] and taken["pack"]["Stick"]==stored["pack"]["Stick"]+1
        doorway(world,out,False)
        doorway(world,out,True)
        tent=min((c for c in back["camps"] if c[1]==1),key=lambda c:c[2]**2+c[4]**2)
        approach=f"ground {tent[2]/1000} {tent[4]/1000-3.25}"
        refused=visit(world,out,"settlement",["ready",(approach,1.5),"ready","key backspace","ready"])
        assert "Settlement tent" in refused["camp_help"] and "belongs to the settlement" in refused["message"]
        assert tent in refused["camps"] and refused["pack"]==taken["pack"]
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="mineral-") as tmp:
        world=Path(tmp)
        trial.inputs("holme",world)
        ore=visit(world,out,"mine",mine)
        checks=json.loads((out/"mine.json").read_bytes())["script_results"]
        spam=[s["detail"] for s in checks if s["check"]=="camp ready"][1]
        assert spam["quarried"]==0 and not spam["pack"].get("Iron ore")
        assert ore["quarried"]==1 and ore["pack"]["Iron ore"]==2
        back=visit(world,out,"mine-return",["ready"])
        assert back["quarried"]==1 and back["pack"]==ore["pack"]
    print("PASS  cabin, door, chest, transfers, iron and reload")


if __name__=="__main__":
    check(Path(sys.argv[1]),"--render" in sys.argv)
