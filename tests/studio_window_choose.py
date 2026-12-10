"""Choosing window pictures inside Studio, on a COPY of the world made by tests/blender_window_picture.py.

    python tests/studio_window_choose.py write WORLD OUT      # writes OUT/choose.json and OUT/reopen.json
    (run choose.json, then reopen.json, with scripts/windows/Run-StudioScript.ps1; outputs in OUT/choose, OUT/reopen)
    python tests/studio_window_choose.py verify WORLD OUT
"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
PHASE, WORLD, OUT = sys.argv[1], Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()

names = json.loads((WORLD / "source" / "worldbuilder" / "names.json").read_text(encoding="utf-8"))["placements"]
ids = {entry["name"]: pid for pid, entry in names.items()}
PLANE, BUILDING = ids["Window plane out"], ids["Picture window building"]
AT_PLANE = {"do": "camera", "pos": [-4.0, 6.4, -23.47], "yaw": 0, "pitch": 0}
AT_FACADE = {"do": "camera", "pos": [0.0, 3.5, -13.0], "yaw": 0, "pitch": 0}


def shot(name):
    return {"do": "screenshot", "path": name + ".png", "delay": 1.0}


NONE = {"do": "keys", "keys": ["Escape"], "expect_selection": 0}  # no gizmo over the window in comparison shots


if PHASE == "write":
    OUT.mkdir(parents=True, exist_ok=True)
    choose = [{"do": "view", "time": 13.0, "grid": False}, AT_PLANE,
              {"do": "wait_streaming", "timeout": 40, "delay": 2.0}, shot("1-published"),
              {"do": "select", "placement": PLANE}, {"do": "window_picture", "picture": "cafe", "expect": 1},
              NONE, AT_PLANE, shot("2-cafe"), {"do": "select", "placement": PLANE},
              {"do": "window_picture", "picture": ""}, NONE, AT_PLANE, shot("3-back"),
              {"do": "select", "placement": PLANE},
              {"do": "add_window_picture", "file": str(ROOT / "blender_addon" / "textures" / "window" / "office.png")},
              {"do": "window_picture", "picture": "kitchen", "expect": 1},
              {"do": "select", "placement": BUILDING}, AT_FACADE, {"do": "window_picture", "mix": True, "expect": 7},
              shot("4-building-mixed"),
              {"do": "select_windows", "expect": 3}, {"do": "window_picture", "picture": "shop", "expect": 3},
              AT_FACADE, shot("5-windows-on-building"), {"do": "edits", "expect": 0},
              {"do": "select", "placement": PLANE}, {"do": "window_picture", "picture": "living"},
              NONE, AT_PLANE, shot("6-living"), {"do": "quit"}]
    reopen = [{"do": "view", "time": 13.0, "grid": False}, AT_PLANE,
              {"do": "wait_streaming", "timeout": 40, "delay": 2.0}, shot("7-reopened"), {"do": "quit"}]
    for name, steps in (("choose", choose), ("reopen", reopen)):
        (OUT / f"{name}.json").write_text(json.dumps({"steps": steps}, indent=1), encoding="utf-8")
    print("written")
else:
    from PIL import Image, ImageChops

    def pane(folder, name):
        image = Image.open(OUT / folder / f"{name}.png").convert("RGB")
        cx, cy = image.width // 2, image.height // 2
        return image.crop((cx - 100, cy - 100, cx + 100, cy + 100))

    def differs(a, b):
        histogram = ImageChops.difference(a, b).convert("L").histogram()
        return sum(histogram[12:]) / (a.width * a.height)

    published, cafe, back = pane("choose", "1-published"), pane("choose", "2-cafe"), pane("choose", "3-back")
    living, reopened = pane("choose", "6-living"), pane("reopen", "7-reopened")
    saved = json.loads((WORLD / "windows" / "choices.json").read_text())["windows"]
    results = {"choosing changes the window": differs(published, cafe) > 0.5,
               "as published brings it back": differs(published, back) < 0.01,
               "choices are saved beside the world": saved[PLANE] == {"0": "living"} and len(saved) >= 4,
               "and still shown after reopening": differs(living, reopened) < 0.02 and differs(published, reopened) > 0.5,
               "a picture added in Studio is copied into the world": (WORLD / "windows" / "pictures").is_dir()}
    for what, ok in results.items():
        print("PASS" if ok else "FAIL", what)
    sys.exit(0 if all(results.values()) else 1)
