"""Exercise the player tools, contact, conservation and replay on a disposable landing."""
from check_niagara import trial, copy_world, digest, Path, sys, tempfile
import json

out=Path(sys.argv[1])
out.mkdir()
trial.GAME=trial.GAME.with_name("FreeWorld.exe")
before=digest()
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="earth-") as tmp:
    world=Path(tmp)
    copy_world(world,False)
    def visit(name,commands):
        steps=[]
        t=3.
        for key,dt in commands:
            steps.append(dict(t0=t,t1=t+.12,action="camp "+key))
            t+=dt
        state=trial.play(world,out,name,steps,t+.75,True,13,virtual=24)
        print("EARTH",name,*(state[k] for k in ("earth_revision","spoil","tool","ground_hint","message","builder_xz","feet_y")),flush=True)
        return state
    def aim(x):
        return [("ready",.3),("ground "+str(x)+" 24",4.),("ready",.3),("slot item 148",.8)]
    strike=[("hold",.16),("release",2.4)]
    wrong=visit("wrong",[("ready",.3),("admin refill",.6)]+aim(-242)+[("earth probe -242 24",.3),("slot 4",.7)]+strike)
    assert not wrong["earth_revision"] and not wrong["spoil"]
    if "survey" in sys.argv:
        assert digest()==before
        sys.exit(0)
    cut=visit("cut",aim(-242)+strike)
    assert cut["earth_revision"]==1 and cut["spoil"] in (1,3,4)
    carried=visit("carried",aim(-240))
    assert carried["spoil"]==cut["spoil"] and carried["earth_revision"]==1
    fill=visit("fill",aim(-240)+strike)
    assert not fill["spoil"] and fill["earth_revision"]==2
    back=visit("reopen",aim(-242))
    assert back["earth_revision"]==2 and not back["spoil"]
    heights={}
    for line in (out/"wrong.log").read_text(errors="replace").splitlines():
        if "EARTH_PROBE " in line:
            x,z,y,depth,tile=line.split("EARTH_PROBE ")[1].split()
            heights[float(x)]=float(y)
    for x,z,steps,y,*_ in back["earth"]:
        assert z==24 and abs(y-heights[x]-.08*steps)<.005,(x,z,steps,y,heights[x])
    assert len(back["earth"])==2 and sum(r[2] for r in back["earth"])==0
    assert digest()==before
    print("PASS 5000 ml, carry and deposit through reload")
