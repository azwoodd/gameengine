"""Disposable Holme Wood run. Exercise input, acceleration, water volumes and posture."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import check_survival as trial


def run(out):
    out.mkdir()
    with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="free-world-") as folder:
        root=Path(folder)
        trial.inputs("holme",root)

        def visit(name,steps,end):
            route=out/(name+".route.json")
            route.write_text(json.dumps({"steps":steps}),encoding="utf8")
            args=[trial.GAME.with_name("FreeWorld.exe"),"--worldforge",root,"--duration",str(end),
                  "--time","12","--script",route,"--log",out/(name+".log"),"--report",out/name,
                  "--camera-trace",out/(name+".camera.csv"),"--backend","d3d11","--width","1280","--height","720",
                  "--screenshot",out/(name+".png"),"--screenshot-at",str(end-.35)]
            subprocess.run(args,check=True,stdout=subprocess.DEVNULL)
            data=json.loads((out/(name+".json")).read_bytes())
            assert not data["script_failed"] and not data["worldforge"]["expedition"]["fault"]
            with (out/(name+".camera.csv")).open() as f:
                rows=list(csv.DictReader(f))
            states=[r["state"] for i,r in enumerate(rows) if not i or r["state"]!=rows[i-1]["state"]]
            print(name,states,data["final"],flush=True)
            return rows, data["worldforge"]["expedition"]

        def camp(t,op):
            return dict(t0=t,t1=t+.08,action="camp "+op)
        rows,_=visit("swim",[camp(1.5,"ready"),dict(t0=1.6,t1=2.9,move_y=1,sprint=True),
                             camp(3,"ground -100 -103"),
                             dict(t0=4,t1=15,move_y=1,sprint=True),
                             dict(t0=13,t1=13.035,jump=True)],16)
        wet={r["state"] for r in rows}
        print("wet states",wet,flush=True)
        for pose in ("crouch","prone"):
            _,state=visit(pose,[camp(2,"ready"),dict(t0=2.2,t1=5.2,**{pose:True},move_y=1)],5)
            assert abs(state["posture"]-(1 if pose=="crouch" else 2))<.01
        _,stock=visit("rack",[camp(2,"ready"),camp(2.2,"key f"),camp(2.7,"key g"),
                                camp(3,"key r"),camp(3.5,"key g")],4.5)
        assert "Wood axe" not in stock["pack"] and stock["pack"]["Iron nail"]==32
        assert {"run","wade","swim"}<=wet
        assert any(r["state"]=="jump" and 13<=float(r["sim_t"])<=13.5 for r in rows)
        assert rows[-1]["state"]=="swim"
        print("PASS wading, swimming, water jump, two low poses and returning tools")


if __name__=="__main__":
    run(Path(sys.argv[1]))
