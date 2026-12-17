"""Portraits of a few wardrobe looks in a disposable copy of the cached test world.
usage: check_looks.py OUT  (run under scripts/guard.py; never writes to an existing expedition)
Appearance bytes: body, skin, hair, brows, eyes, outfit, top colour, lower colour, weave, facial hair, hat."""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

repo = Path(__file__).resolve().parents[2]
exe = repo / "build/windows-runtime/engine/FreeWorld.exe"
base = Path("D:/WorldForge/tests/expedition-+54.5775079_-003.3512437")
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)

SURVIVAL = "survival" in sys.argv  # the sewn survival looks follow the 36 pattern looks: slots 39 and 40
LOOKS = [
    ("1-man-trapper", [0, 10, 1, 3, 6, 39, 6, 5, 0, 0, 0], "preview"),
    ("2-woman-trapper", [1, 12, 8, 4, 2, 39, 6, 5, 0, 0, 0], "preview"),
    ("3-man-drover", [0, 13, 3, 3, 6, 40, 6, 5, 0, 1, 0], "preview"),
    ("4-woman-drover", [1, 11, 5, 4, 5, 40, 6, 5, 0, 0, 0], "preview"),
    ("5-man-trapper-face", [0, 12, 1, 3, 6, 39, 6, 5, 0, 2, 0], "portrait"),
    ("6-woman-drover-face", [1, 12, 8, 4, 2, 40, 6, 5, 0, 0, 0], "portrait"),
] if SURVIVAL else [
    ("1-man-work-shirt", [0, 10, 1, 3, 6, 0, 7, 5, 2, 0, 0], "preview"),
    ("2-woman-blouse-skirt", [1, 12, 8, 4, 2, 0, 4, 3, 2, 0, 0], "preview"),
    ("3-man-mill-hand", [0, 13, 3, 3, 6, 3, 0, 5, 1, 1, 0], "preview"),
    ("4-man-harbour-master-hat", [0, 11, 2, 3, 2, 9, 5, 5, 2, 2, 1], "preview"),
    ("5-woman-telegraphist", [1, 11, 8, 4, 5, 7, 7, 5, 2, 0, 0], "preview"),
    ("6-woman-promenade-hat", [1, 10, 5, 4, 2, 9, 5, 5, 2, 0, 1], "preview"),
    ("7-man-face", [0, 12, 1, 3, 6, 0, 7, 5, 2, 2, 0], "portrait"),
    ("8-woman-face", [1, 12, 8, 4, 2, 3, 0, 5, 1, 0, 0], "portrait"),
]


def render(work, name, commands, duration=6.0, extra=()):
    route = out / (name + ".route.json")
    steps = [dict(t0=t, t1=t + .1, action="camp " + a) for t, a in commands] + list(extra)
    route.write_text(json.dumps(dict(steps=steps)))
    result = subprocess.run([exe, "--worldforge", work, "--virtual-fps", "15", "--duration", str(duration),
                             "--backend", "d3d11", "--width", "1280", "--height", "720", "--time", "12",
                             "--script", route, "--screenshot", out / (name + ".png"), "--screenshot-at", str(duration - .4),
                             "--log", out / (name + ".log"), "--report", out / name], capture_output=True)
    if result.returncode:
        print(result.stdout[-700:], result.stderr[-700:])
    result.check_returncode()
    report = json.loads((out / (name + ".json")).read_bytes())
    assert not report["script_failed"], name
    print("PASS", name, flush=True)


with tempfile.TemporaryDirectory(dir=out) as temp:
    work = Path(temp)
    for item in ("world.json", "ground.i32", "terrain", "nature", "joinery"):
        src = base / item
        if src.is_file():
            shutil.copy2(src, work / item)
        elif src.is_dir():
            shutil.copytree(src, work / item)
    profile = work / "saves/appearance-v1.bin"
    profile.parent.mkdir(exist_ok=True)
    for name, look, action in LOOKS:
        profile.write_bytes(bytes(look))
        render(work, name, [(3, "ready"), (4, "wardrobe " + action)])
    if SURVIVAL:
        profile.unlink()  # a new traveller: the starter look
        render(work, "7-new-traveller", [(3, "ready")])
        render(work, "8-walking", [(3, "ready")], extra=[dict(t0=3.2, t1=5.6, move_y=1)])
        render(work, "9-running", [(3, "ready")], extra=[dict(t0=3.2, t1=5.6, move_y=1, sprint=True)])
    else:
        profile.write_bytes(bytes(LOOKS[0][1]))
        render(work, "9-in-the-world", [(3, "ready")])

sheet = Image.new("RGB", (3 * 640, 3 * 360), (20, 20, 20))
for i, png in enumerate(sorted(out.glob("[1-9]-*.png"))):
    sheet.paste(Image.open(png).convert("RGB").resize((640, 360)), ((i % 3) * 640, (i // 3) * 360))
sheet.save(out / "contact-sheet.png")
print("contact sheet", out / "contact-sheet.png")
