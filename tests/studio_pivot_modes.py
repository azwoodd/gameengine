"""Group rotation about the three pivots, on a COPY of the world left by tests/blender_studio_delete_duplicate.py.

    python tests/studio_pivot_modes.py write WORLD OUT    # then Run-StudioScript.ps1 with OUT/steps.json -> OUT/run
    python tests/studio_pivot_modes.py verify WORLD OUT
"""
import json
from pathlib import Path
import sys

PHASE, WORLD, OUT = sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
names = json.loads((WORLD / "source" / "worldbuilder" / "names.json").read_text(encoding="utf-8"))["placements"]
ids = {entry["name"]: pid for pid, entry in names.items()}
B, D = ids["Cube B"], ids["Cube D"]                    # engine (4, .5, -10) and (12, .5, -10); D is picked last
TURN = {"do": "transform", "rotate": {"axis": [0, 1, 0], "deg": 90}}
CASES = (("centre", {B: (8, -6), D: (8, -14)}), ("active", {B: (12, -2), D: (12, -10)}),
         ("each", {B: (4, -10), D: (12, -10)}))

if PHASE == "write":
    OUT.mkdir(parents=True, exist_ok=True)
    steps = [{"do": "view", "time": 13.0}, {"do": "camera", "pos": [8.0, 14.0, 6.0], "yaw": 0, "pitch": -42},
             {"do": "wait_streaming", "timeout": 40, "delay": 1.5}]
    for mode, _ in CASES:
        steps += [{"do": "select", "placements": [B, D]}, {"do": "tool", "tool": "rotate", "pivot": mode},
                  dict(TURN, delay=0.3), {"do": "edits", "expect": 2, "case": mode},
                  {"do": "screenshot", "path": mode + ".png", "delay": 0.6},
                  {"do": "undo"}, {"do": "edits", "expect": 0}]
    steps.append({"do": "quit"})
    (OUT / "steps.json").write_text(json.dumps({"steps": steps}, indent=1), encoding="utf-8")
    print("written")
else:
    results = json.loads((OUT / "run" / "results.json").read_text(encoding="utf-8"))
    sent = [s for s in results["steps"] if s.get("do") == "edits" and s.get("detail", {}).get("edits")]
    failed = len(sent) != len(CASES)
    for (mode, want), step in zip(CASES, sent):
        got = {e["placement"]: (e["after"]["runtime_m"][0], e["after"]["runtime_m"][2]) for e in step["detail"]["edits"]}
        # an object left where it was still turns, so it stays staged with an unchanged position
        ok = all(p in got and abs(got[p][0] - x) < 0.01 and abs(got[p][1] - z) < 0.01 for p, (x, z) in want.items())
        failed |= not ok
        print("PASS" if ok else "FAIL", mode, {names[p]["name"]: [round(v, 2) for v in xy] for p, xy in got.items()})
    sys.exit(1 if failed else 0)
