"""Frame time and real ground speed at a busy camp against clear ground, on a disposable copy of a real world.

usage: check_busy_site.py OUT [WORLD [X Z]]   WORLD defaults to Aaron's Alps camp; a bare name is looked for in
D:/WorldForge/worlds. X Z: start there instead of the saved spot (written into the copy's last-walk.json only).

The copy is played in real time (no virtual frame rate) with the renderer on, so frame times are what a player gets:
  0-25 s   stand at the saved spot (the camp), the camera on the player;
  25-35 s  walk straight on, 35-45 s jog (Shift), 45-60 s sprint (Shift twice and hold);
  60-85 s  stand on the ground reached.
Every frame's time, game ticks, game clock and position come from the camera trace; the slow-frame lines name the costly
part of the expedition tick. The original world's saves are hashed before and after and must not change."""
from pathlib import Path
import csv, hashlib, json, re, shutil, statistics, subprocess, sys, tempfile
import check_survival as trial

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
name = sys.argv[2] if len(sys.argv) > 2 else "expedition-+46.5982000_+007.9075000"
source = Path(name) if Path(name).is_absolute() else Path("D:/WorldForge/worlds") / name


def digest(folder):
    h = hashlib.sha256()
    for f in sorted(folder.rglob("*")):
        if f.is_file(): h.update(f.relative_to(folder).as_posix().encode()); h.update(f.read_bytes())
    return h.hexdigest()


PHASES = [("camp, standing", 3, 25), ("walking", 26, 35), ("jogging", 36, 45), ("sprinting", 47, 60), ("away, standing", 62, 85)]
steps = [dict(t0=25, t1=35, move_y=1.0), dict(t0=35, t1=45, move_y=1.0, sprint=True),
         dict(t0=45, t1=45.15, move_y=1.0, sprint=True), dict(t0=45.15, t1=45.3, move_y=1.0),  # tap, release, hold
         dict(t0=45.3, t1=60, move_y=1.0, sprint=True, dash=True)]

before = digest(source / "saves")
with tempfile.TemporaryDirectory(dir=trial.TESTS, prefix="busy-site-") as tmp:
    world = Path(tmp)
    for item in ("world.json", "ground.i32"):
        if (source / item).is_file(): shutil.copyfile(source / item, world / item)
    for item in ("terrain", "nature", "joinery", "saves", "config"):
        if (source / item).is_dir(): shutil.copytree(source / item, world / item)
    if len(sys.argv) > 4:
        walk = world / "saves" / "last-walk.json"
        spot = json.loads(walk.read_text(encoding="utf8"))
        spot["x"], spot["z"] = float(sys.argv[3]), float(sys.argv[4])
        walk.write_text(json.dumps(spot), encoding="utf8")
        print("starting at", spot["x"], spot["z"], flush=True)
    route = out / "busy-route.json"
    route.write_text(json.dumps({"steps": steps}), encoding="utf8")
    trace = out / "busy-trace.csv"
    args = [trial.GAME, "--worldforge", world, "--virtual-fps", "0", "--duration", "85", "--time", "12",
            "--script", route, "--log", out / "busy.log", "--report", out / "busy", "--camera-trace", trace,
            "--backend", "d3d11", "--width", "1600", "--height", "900",
            "--screenshot", out / "busy.png", "--screenshot-at", "20"]
    proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if proc.returncode: raise RuntimeError((proc.returncode, proc.stdout.decode(errors="replace")[-1500:]))
assert digest(source / "saves") == before, "the original save changed"

rows = list(csv.DictReader(open(trace, encoding="utf8")))
wall = 0.
for r in rows:
    wall += float(r["frame_dt"]); r["wall"] = wall
summary = {}
for label, a, b in PHASES:
    seg = [r for r in rows if a <= float(r["sim_t"]) < b]
    if len(seg) < 2: summary[label] = "no frames"; continue
    dts = sorted(float(r["frame_dt"]) * 1000 for r in seg)
    sim = float(seg[-1]["sim_t"]) - float(seg[0]["sim_t"]); real = seg[-1]["wall"] - seg[0]["wall"]
    dist = sum(((float(q["char_x"]) - float(p["char_x"])) ** 2 + (float(q["char_z"]) - float(p["char_z"])) ** 2) ** .5
               for p, q in zip(seg, seg[1:]))
    summary[label] = dict(frames=len(seg), fps=round(len(seg) / real, 1), frame_ms_p50=round(dts[len(dts) // 2], 1),
                          frame_ms_p95=round(dts[int(.95 * len(dts))], 1), frame_ms_max=round(dts[-1]),
                          game_s_per_real_s=round(sim / real, 3), speed_game_mps=round(dist / sim, 2),
                          speed_real_mps=round(dist / real, 2))
    print(f"{label:16} {summary[label]}", flush=True)
slow = re.findall(r"slow frame (\d+) ms: .*?expedition (\d+) \(field rules (\d+); ([^)]*)\)", (out / "busy.log").read_text(errors="replace"))
parts = {}
for _, _, _, top in slow:
    for item in top.split(", "):
        k, v = item.rsplit(" ", 1); parts[k] = parts.get(k, 0) + float(v)
print("slow frames", len(slow), "time by tick part (ms, top three of each slow frame):",
      dict(sorted(parts.items(), key=lambda kv: -kv[1])), flush=True)
(out / "busy-summary.json").write_text(json.dumps(dict(phases=summary, slow_frames=len(slow), parts=parts), indent=1))
print("PASS busy site measured, original save unchanged")
