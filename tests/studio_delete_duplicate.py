"""Staging delete and copy in Studio, on a COPY of the world left by tests/blender_studio_delete_duplicate.py.

    python tests/studio_delete_duplicate.py write WORLD OUT    # then Run-StudioScript.ps1 with OUT/steps.json -> OUT/run
    python tests/studio_delete_duplicate.py verify WORLD OUT
"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
PHASE, WORLD, OUT = sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
names = json.loads((WORLD / "source" / "worldbuilder" / "names.json").read_text(encoding="utf-8"))["placements"]
ids = {entry["name"]: pid for pid, entry in names.items()}
B, C = ids["Cube B"], ids["Cube C"]


def edits(n):
    return {"do": "edits", "expect": n}


if PHASE == "write":
    OUT.mkdir(parents=True, exist_ok=True)
    shot = lambda name: {"do": "screenshot", "path": name + ".png", "delay": 0.8}  # noqa: E731
    pick = lambda p: {"do": "select", "placement": p}  # noqa: E731
    steps = [{"do": "view", "time": 13.0, "grid": False},
             {"do": "camera", "pos": [6.0, 7.0, 2.0], "yaw": 0, "pitch": -28},
             {"do": "wait_streaming", "timeout": 40, "delay": 2.0}, shot("0-published"),
             pick(C), {"do": "stage_delete"}, edits(1), shot("1-deleted"),
             {"do": "keys", "keys": ["Ctrl", "Z"], "delay": 0.4}, edits(0),
             pick(C), {"do": "keys", "keys": ["Delete"], "delay": 0.4}, edits(1),
             pick(B), {"do": "stage_duplicate", "expect": 0},
             {"do": "transform", "translate": [0, 0, 4]}, {"do": "stage_duplicate"}, edits(2), shot("2-copy"),
             {"do": "undo"}, edits(2), {"do": "redo"}, edits(2),
             {"do": "send_edits"},
             {"do": "revert_edits"}, edits(0), shot("3-reverted"), {"do": "quit"}]
    (OUT / "steps.json").write_text(json.dumps({"steps": steps}, indent=1), encoding="utf-8")
    print("written")
else:
    sys.path.insert(0, str(ROOT))
    import importlib
    import types
    for name, path in (("blender_addon", ROOT / "blender_addon"), ("blender_addon.services", ROOT / "blender_addon" / "services")):
        package = types.ModuleType(name)           # the packages' own __init__ needs Blender
        package.__path__ = [str(path)]
        sys.modules[name] = package
    packet = importlib.import_module("blender_addon.services.studio_sync").read_edits(WORLD)
    got = sorted((e["op"], e["placement"]) for e in packet["edits"])
    ok = got == sorted([("delete", C), ("duplicate", B)])
    print("PASS" if ok else f"FAIL {got}", "WorldBuilder accepts what Studio sent: one deletion and one copy")
    sys.exit(0 if ok else 1)
