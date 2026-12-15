"""Halter, lead and hitch, seen from the side. Disposable world, scripted positions, ordinary keys."""
from pathlib import Path
import json, sys, tempfile
import check_survival as trial

out=Path(sys.argv[1])
out.mkdir()
only=sys.argv[2:]
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="lead-") as tmp:
    world=Path(tmp)
    trial.inputs("holme",world)
    def visit(name,keys,end,render=True,walk=None,hour=12):
        steps=[dict(t0=t,t1=t+.09,action="camp "+op) for t,op in keys]
        if walk: steps.append(dict(t0=walk[0],t1=walk[1],move_y=1.0))
        state=trial.play(world,out,name,steps,end,render and (not only or name in only),hour,virtual=None if end>300 else 0)
        return state,json.loads((out/(name+".json")).read_bytes())["script_results"]
    stock,_=visit("root",[(363,"ready"),(364,"seek 104"),(365.2,"key e"),(373,"ready")],374,False)
    assert stock["pack"].get("Wild root")
    tame=[(3,"ready"),(3.2,"key f"),(4.1,"slot 0"),(5,"ground -10.4 10.2"),(6,"horse"),(6.2,"key f")]
    got,_=visit("tame",tame,7,False)
    assert got["companions"]==1
    rope=[(3,"ready"),(3.2,"slot 9"),(4.2,"ground -10.4 10.2"),(5.2,"horse"),(5.4,"key f")]
    side,_=visit("side",rope+[(5.6,"view"),(5.7,"ground -7.9 8.3"),(5.8,"sight -10.4 179.4 9.2"),(6,"ready")],6.6)
    assert side["led"]==99003
    led,log=visit("led",rope+[(5.6,"view"),(5.8,"sight -10.4 179.2 2")],10.2,walk=(6.2,9.2))
    assert led["led"]==99003 and not led["waiting"]
    third,_=visit("third",rope+[(5.8,"sight -10.4 179.2 2")],9.4,walk=(6.2,8.2))
    far,log=visit("far",rope+[(5.5,"ground -10.4 15.6"),(5.62,"hold"),(5.7,"release")],6.2,False)
    assert far["led"]==99003 and not far["waiting"],"a horse out of reach was hitched"
    print("FAR",far["message"],far["wild_hint"])
    hitch,_=visit("hitch",rope+[(5.8,"hold"),(5.95,"release"),(6.2,"view"),(6.3,"ground -7.9 9.3"),(6.5,"sight -10.4 179.2 9.4")],7.2)
    assert hitch["waiting"]==1 and not hitch["led"]
    for name,end in (("stay",6),("graze",18),("graze2",30)):
        stay,_=visit(name,[(3,"ready"),(3.2,"slot 9"),(4,"ground -7.6 8.8"),(5,"sight -10.4 178.9 9.4"),(5.2,"view")],end)
        assert stay["restored"] and stay["waiting"]==1
    print("PASS halter, lead, refused reach, hitch and return")
