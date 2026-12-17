"""Disposable Holme Wood. Heavy and light hand hauling, carry and preview cancel."""
import json, math
from check_homestead import visit, hit, cut, trial, tempfile, Path, sys

out = Path(sys.argv[1])
out.mkdir()
with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="heave-") as tmp:
    world = Path(tmp)
    trial.inputs("holme", world)
    prep = (["ready","key f","slot 1",("approach",1.)]+hit(3.8)+[("ready",2.1),"down",("slot 1",.6)]
            +hit(4.2)+["ready","view",("slot 2",.6)]+cut(3000)+cut(400)+["ready"])
    visit(world,out,"cut",prep)
    small=["ready","slot 0","view",("wood 400",1.3),"ready"]
    if "smallbase" in sys.argv:
        base=visit(world,out,"carry",small+[("key e",1.6),"ready"])
        print("SMALL BASE",base["shoulder"],base["hand"],base["timber"])
        assert base["shoulder"] and not base["hand"]
        sys.exit()
    s=visit(world,out,"lift",["ready","slot 0",("wood 3000 end",1.3),"ready",("key e",3.4),"ready"],True)
    print("LIFT",s["hand"],s["load_kg"],s["timber"],s["message"])
    if "baseline" not in sys.argv:
        assert s["hand"] and s["load_kg"]>210
        back=visit(world,out,"reload",["ready"])
        assert not back["hand"] and back["stock_cm3"]==s["stock_cm3"]
        print("PASS heavy log, release on reload, wood conserved")
        hold=visit(world,out,"one-end",small+[("key o",1.6),"ready"])
        print("ONE END",hold["hand"],hold["load_kg"],hold["timber"],hold["message"])
        assert hold["hand"] and not hold["shoulder"] and 25<hold["load_kg"]<35
        # Re-aim after the dragged piece settles. Keep carrying when cancelling placement.
        carry=visit(world,out,"cancel",small+[("key e",1.6),("ground -2 4",1.),"key r",
                                             "ready","key escape","ready"])
        states=[i["detail"] for i in json.loads((out/"cancel.json").read_bytes())["script_results"]
                if i["check"]=="camp ready"]
        assert states[-2]["free_lay"] and not carry["free_lay"] and carry["shoulder"]
        print("PASS light log one-end lift, ordinary carry, preview cancel")
        steps=[dict(t0=t,t1=t+.12,action="camp "+k) for t,k in
               [(360.,"ready"),(360.4,"key e"),(361.6,"wood 3000 end"),(362.9,"key e"),
                (366.,"ready"),(369.,"ready")]]
        steps.append(dict(t0=366.2,t1=368.8,move_y=-1.))
        end=trial.play(world,out,"back",steps,370)
        data=json.loads((out/"back.json").read_bytes())["script_results"]
        start=[i["detail"] for i in data if i["check"]=="camp ready"][-2]
        moved=math.dist(start["builder_xz"],end["builder_xz"])
        print("BACK",moved,end["hand"],end["pace"])
        assert not start["shoulder"] and start["hand"] and end["hand"] and moved>.08
        print("PASS walk backwards holding heavy end")
