"""Paired expedition capture for the opt-in 17-joint player. Run via the guarded script step."""
import csv
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from PIL import Image
import check_survival as trial

OUT = Path(sys.argv[1])
OUT.mkdir()
PACKAGE = os.environ["AYSE_MOTION_PACKAGE"]
GAME = trial.GAME.with_name("FreeWorld.exe")
FPS, W, H = 24, 768, 720
START, END = 4, 12
extended = "sprint" in sys.argv[2:]
if extended:
    END = 14
STILLS = {"standing": 4.55, "walking": 5.8, "running": 7.0, "turning": 7.58,
          "stopping": 8.4, "stopped": 9, "hammer": 10, "bow": 11.42}
if extended:
    STILLS.update(jog=7.33, sprint=8.79, turning=9.28, stopping=9.87, stopped=10.56,
                  hammer=11.4, back=12.57, bow=13.33)
steps = []


def action(t, name):
    steps.append(dict(t0=t, t1=t+.09, action=name))


action(2.9, "camp slot 0")
action(3.4, "yaw 0")
action(4, "camp ready")
steps.extend([dict(t0=5, t1=6.35, move_y=1),
              dict(t0=6.36, t1=7.55 if extended else 8.25, move_y=1, sprint=True)])
if extended:
    steps.append(dict(t0=7.56, t1=9.65, move_y=1, sprint=True, dash=True))
action(9.17 if extended else 7.48, "yaw 75")
action(10.94 if extended else 9.32, "camp slot 3")
action(11.94 if extended else 10.5, "camp slot 7")
action(13 if extended else 11.05, "camp hold")
action(13.8 if extended else 11.8, "camp release")



def run(root, name, film):
    delay = 0 if film else 360
    route = OUT/(name+"-route.json")
    route.write_text(json.dumps({"steps":[dict(s, t0=s["t0"]+delay, t1=s["t1"]+delay) for s in steps]}))
    world = root/name
    shutil.copytree(root/"seed", world)
    env = os.environ.copy()
    env.pop("AYSE_PLAYER_MOTION", None)
    if name == "on":
        env["AYSE_PLAYER_MOTION"] = PACKAGE
    args = [GAME, "--worldforge", world, "--virtual-fps", str(FPS), "--duration", str(END+delay),
            "--time", "12", "--script", route, "--report", OUT/name,
            "--camera-trace", OUT/(name+"-trace.csv"), "--log", OUT/(name+".log")]
    if film:
        args += ["--backend", "d3d11", "--msaa", "2", "--width", str(W), "--height", str(H),
                 "--camera-route", OUT/"camera.json", "--film", OUT/name,
                 "--screenshot-at", str(START), "--film-fov", "40"]
    else:
        args += ["--headless"]
    proc = subprocess.run(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if proc.returncode:
        raise RuntimeError((name, proc.returncode, proc.stdout.decode(errors="replace")[-450:]))
    report = json.loads((OUT/(name+".json")).read_bytes())
    state = report["worldforge"]["expedition"]
    print(name, "outfits", state["outfit_count"], "tool", state["tool"], flush=True)
    assert not (report["script_failed"] or state["fault"] or state["save_failed"])
    if name == "on":
        assert "17-joint locomotion enabled" in (OUT/"on.log").read_text(errors="ignore")
    with (OUT/(name+"-trace.csv")).open() as f:
        return list(csv.DictReader(f))[delay*FPS:]


def extract(name):
    with (OUT/name/"frames.rgba").open("rb") as film:
        for label, t in STILLS.items():
            film.seek(round((t-START)*FPS)*W*H*4)
            Image.frombytes("RGBA", (W,H), film.read(W*H*4)).convert("RGB").save(OUT/f"{label}-{name}.png")


with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="gait-") as tmp:
    root = Path(tmp)
    seed = root/"seed"
    seed.mkdir()
    trial.inputs("holme", seed)
    trial.GAME = GAME
    trial.play(seed, OUT, "landing", [dict(t0=362, t1=362.12, action="camp admin refill")], 364, False, 12)
    trace = run(root, "track", False)
    points = []
    for i, row in enumerate(trace):
        t = (i+1)/FPS
        x, y, z = [float(row["char_"+k]) for k in "xyz"]
        # Place a tripod relative to the recorded route, identical in both passes.
        angle = -155 + 58*max(0, min(1, (t-4.8)/1.2)) + 37*max(0, min(1, (t-7.45)/1.2))
        if extended:
            # Side view through sprint, then orbit for back and hand checks.
            angle = (-155 + 58*max(0,min(1,(t-4.8)/1.2))
                     + 37*max(0,min(1,(t-9.17)/1.3))
                     + 121*max(0,min(1,(t-11.5)/.9))
                     - 139*max(0,min(1,(t-12.6)/.6)))
        yaw = math.radians(angle)
        points.append(dict(t=t, pos=[x+3.12*math.sin(yaw),y+1.13,z+3.12*math.cos(yaw)],
                           yaw=angle, pitch=-4))
    (OUT/"camera.json").write_text(json.dumps(dict(points=points, loop=False)))
    for mode in ("off", "on"):
        rows = run(root, mode, True)
        extract(mode)
        for label, t in STILLS.items():
            j = round(t*FPS)-1
            r = rows[j]
            speed = FPS*math.hypot(*(float(r["char_"+k])-float(rows[j-1]["char_"+k]) for k in "xz"))
            print(mode, label, r["state"], round(speed, 2))
        if mode == "off":
            baseline = rows
        else:
            error = max(abs(float(a["char_"+k])-float(b["char_"+k])) for a,b in zip(rows,baseline)
                        if float(a["sim_t"])>=START for k in "xyz")
            print("paired world position delta (m)", error)
            assert error < .01
    (OUT/"pairs.html").write_text('<title>Free World gait comparison</title><style>body{background:#151619;color:white;font:18px system-ui}img{width:49%}</style><h1>Procedural (left) and library idle and walk (right)</h1>' +
        ''.join(f'<h2>{key.title()}</h2><img src="{key}-off.png"> <img src="{key}-on.png">' for key in STILLS))
    print("PASS matched captures")
