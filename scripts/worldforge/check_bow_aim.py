"""Where arrows land against where the view was aimed (Aaron, third playtest: "the bow always shoots way off to the
right and sometimes not anywhere near as far"). A tree 24 m or more away is aimed at, the bow drawn full and loosed:
first re-aimed once drawn (the view moves behind the eyes), then loosed without re-aiming, as a player does who aims
over the shoulder first. Each landing is printed. Disposable Holme world. usage: check_bow_aim.py OUT"""
from pathlib import Path
import json, math, sys, tempfile
import check_survival as trial

out = Path(sys.argv[1]); out.mkdir()
KIT = [(3, "ready"), (3.2, "key f"), (6.2, "ready"), (6.4, "slot 7")]


def visit(world, name, keys, end):
    steps = [dict(t0=round(t+360, 3), t1=round(t+360.07, 3), action="camp "+op) for t, op in keys]
    trial.play(world, out, name, steps, end+360, False, 12, virtual=60)
    return [s["detail"] for s in json.loads((out/(name+".json")).read_bytes())["script_results"]]


with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="bow-aim-") as tmp:
    world = Path(tmp)
    trial.inputs("holme", world)
    for flow in ("re-aimed", "shoulder"):
        keys, t = list(KIT), 7.0
        for i in range(4):
            keys += [(t, "bow tree far"), (t+.1, "hold")]
            if flow == "re-aimed": keys += [(t+2.0, "bow tree far")]
            keys += [(t+2.1, "release"), (t+3.4, "ready")]
            t += 3.7
        seen = visit(world, "aim-"+flow, keys, t+.5)
        shots = [d["archer"]["last"] for d in seen if d.get("archer", {}).get("last")]
        print(flow, "shots", len(shots), flush=True)
        for s in shots[-4:]: print("  ", s, flush=True)
        shafts = seen[-1]["archer"]["shafts"]
        print("   shafts", [[round(v, 2) if isinstance(v, float) else v for v in s[2:5]] for s in shafts[-4:]], flush=True)
print("DONE bow aim")
