"""Move spoil between measured Niagara posts, then restore the same posts in reverse order."""
from check_niagara import trial, copy_world, digest, Path, sys, tempfile
import json

out=Path(sys.argv[1])
out.mkdir()
trial.GAME=trial.GAME.with_name("FreeWorld.exe")
before=digest()
x,z,dump=map(float,sys.argv[2:5])
posts=int(sys.argv[5])
mode=sys.argv[6]
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="trench-") as tmp:
    world=Path(tmp)
    copy_world(world,False)
    def walk(name,ops):
        steps=[]
        t=3.
        for key,dt in ops:
            steps.append(dict(t0=t,t1=t+.10,action="camp "+key))
            t+=dt
        state=trial.play(world,out,name,steps,t+.7,True,13,virtual=24)
        print("TRENCH",name,state["earth"],state["spoil"],state["ground_hint"],state["source_draw_ml"],
              sum(q[3] for q in state["source_profile"] if q[2]==0),flush=True)
        assert state["source_draw_ml"]==0
        assert state["feet_y"]>130
        return state
    def place(u):
        return [(f"ground {u} {z}",2.5)]
    def scoop(u):
        return place(u)+[("hold",.15),("release",1.8)]
    ready=[("ready",.3)]
    equip=[("tools",.35),("wheel hands",.26),("stow",.45)]
    first=walk("before",ready+[("admin refill",.5)]+place(x)+equip+[(f"earth probe {x} {z}",.2)])
    assert first["tool"]=="Wooden shovel",first["tool"]
    baseline={}
    for line in (out/"before.log").read_text(errors="replace").splitlines():
        if "EARTH_PROBE " in line:
            u,w,bed,depth,tile=line.split("EARTH_PROBE ")[1].split()
            baseline[float(u)]=(float(bed),tile)
    route=ready+place(x)+equip
    for i in range(posts):
        route+=scoop(x+.25*i)+scoop(dump+.25*i)
    opened=walk("opened",route+place(x))
    assert not opened["spoil"] and opened["earth_revision"]==2*posts
    assert len(opened["earth"])==2*posts and sum(p[2] for p in opened["earth"])==0
    if mode=="edge": assert len({p[4] for p in opened["earth"] if p[2]<0})>=2
    if mode=="stream": assert any(q[2]!=q[3] for q in opened["source_profile"])
    for u,w,n,y,tile,*_ in opened["earth"]:
        assert abs(y-baseline[u][0]-.08*n)<.005 and w==z
    again=walk("reloaded",ready+place(x)+equip)
    assert again["earth_revision"]==2*posts
    route=ready+place(x)+equip
    for i in reversed(range(posts)):
        route+=scoop(dump+.25*i)+scoop(x+.25*i)
    restored=walk("restored",route+place(x))
    assert restored["earth_revision"]==4*posts and not restored["spoil"]
    for u,w,n,y,*_ in restored["earth"]:
        assert n==0 and abs(y-baseline[u][0])<.005
    assert digest()==before
    print("PASS",mode,posts*5000,"ml moved and returned")
