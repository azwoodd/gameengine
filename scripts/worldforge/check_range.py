"""Disposable game visits with deterministic animal placement and ordinary field orders."""
from pathlib import Path
import json, sys, tempfile
import check_survival as trial

out=Path(sys.argv[1])
out.mkdir()
with tempfile.TemporaryDirectory(dir=trial.TESTS,prefix="range-") as tmp:
    world=Path(tmp)
    trial.inputs("holme",world)
    def visit(name,keys,end,render=True,move=False):
        delay=0 if render else 360
        steps=[dict(t0=t+delay,t1=t+delay+.09,action="camp "+op) for t,op in keys]
        if move: steps.append(dict(t0=6,t1=7.5,move_y=1.0))
        return trial.play(world,out,name,steps,end+delay,render,12)
    stock=visit("root",[(3,"ready"),(4,"seek 104"),(5.2,"key e"),(13,"ready")],14,False)
    assert stock["pack"].get("Wild root")
    horse=visit("horse",[(3,"ready"),(3.4,"ground -5 5"),(4.5,"horse"),(4.7,"key f")],5.8)
    assert horse["companions"]==1
    ride=visit("ride",[(3,"ready"),(3.4,"ground -5 5"),(4.5,"horse"),(4.9,"key f")],8,move=True)
    assert ride["restored"] and ride["mounted"] and ride["builder_xz"][1]<4
    back=visit("return",[(3,"ready"),(3.5,"ground -5 5"),(4.6,"bear")],6)
    assert back["restored"] and back["companions"]==1 and not back["mounted"]
    print("PASS horse feeding, mount, travel, reload, bear")
    setup=[(3,"ready"),(3.2,"key f"),(4.1,"slot 9"),(5,"ground -10.4 10.2"),(6,"horse"),(6.28,"key f")]
    lead=visit("lead",setup+[(6.5,"view"),(6.7,"sight -10.4 179.55 9.58"),(7,"ready")],7.3)
    assert lead["led"]==99003 and not lead["waiting"]
    release=visit("release",setup+[(6.6,"ready"),(6.8,"key e"),(7.2,"ready")],7.5)
    assert json.loads((out/"release.json").read_bytes())["script_results"][-3]["detail"]["led"]==99003
    assert not release["led"] and not release["waiting"]
    print("PASS visible lead state and release without hitch")
    hitch=visit("hitch",[(3,"ready"),(3.2,"key f"),(4.1,"slot 9"),(5,"ground -10.4 10.2"),
                         (6,"horse"),(6.15,"key f"),(6.4,"hold"),(6.56,"release")],7.2)
    assert hitch["waiting"]==1 and not hitch["led"]
    wait=visit("stay",[(3,"ready"),(4,"ground -10.4 10.2"),(5,"slot 9")],6)
    assert wait["restored"] and wait["waiting"]==1 and wait["companions"]==1
    free=visit("untie",[(3,"ready"),(4,"ground -10.4 10.2"),(5,"slot 9"),(5.6,"hold"),(5.8,"release")],6.4)
    assert free["waiting"]==0
    print("PASS hitch, reload and release")
