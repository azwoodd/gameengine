"""WorldForge M1b performance runs (guarded, one at a time): routes A (edit + walk) and E (extended travel) at
1600x900 without vsync, with a per-frame trace (frame time per frame) for hitch analysis.

Also runs route A once under a LOWER guard CPU cap (30 %): if long frames rise sharply, they come from the
guard's CPU hard cap throttling the process rather than from the engine (the default cap is 60 %, the
maximum the guard allows; it is never raised).

  python -B scripts/worldforge/m1b_perf.py --out D:/WorldForge/tests/m1b-perf --backend d3d11
"""
import argparse
import csv
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROUTES = ROOT / "tests" / "routes_worldforge"
EXE = ROOT / "build" / "windows-runtime" / "engine" / "BobbinMill.exe"


def run(name, world, out, route, duration, backend, cpu):
    stem = out / f"{name}-{backend}"
    args = [sys.executable, "-B", str(ROOT / "scripts" / "guard.py"), "--timeout", "1200", "--memory-mib", "4096",
            "--cpu-percent", str(cpu), "--", str(EXE), "--worldforge", str(world), "--backend", backend, "--width", "1600",
            "--height", "900", "--no-vsync", "--script", str(ROUTES / route), "--duration", str(duration),
            "--report", str(stem), "--log", f"{stem}.log", "--camera-trace", f"{stem}.frames.csv"]
    t0 = time.time()
    with open(f"{stem}.guard.log", "wb") as g:
        code = subprocess.call(args, cwd=ROOT, stdout=g, stderr=subprocess.STDOUT)
    dts = []
    with open(f"{stem}.frames.csv", newline="", encoding="utf-8") as f:
        for row in csv.reader(f):
            try:
                dts.append(float(row[2]) * 1000.0)
            except (ValueError, IndexError):
                continue
    rep = json.loads(Path(f"{stem}.json").read_text(encoding="utf-8"))
    dts_sorted = sorted(dts)
    pct = lambda p: dts_sorted[min(len(dts_sorted) - 1, int(p * (len(dts_sorted) - 1) + 0.5))]
    m, w = rep["metrics"], rep["worldforge"]
    res = {"exit": code, "seconds": round(time.time() - t0), "cpu_cap_percent": cpu, "frames": len(dts),
           "frame_ms": {"p50": pct(0.5), "p95": pct(0.95), "p99": pct(0.99), "max": dts_sorted[-1]},
           "frames_over_33ms": sum(d > 33.3 for d in dts), "frames_over_50ms": sum(d > 50 for d in dts),
           "average_fps": m["average_fps"], "cpu_frame_ms_p95": m["cpu_frame_ms_p95"], "gpu_frame_ms_p95": m["gpu_frame_ms_p95"],
           "peak_private_commit_mb": m["peak_private_commit_bytes"] / 2**20, "peak_working_set_mb": m["peak_working_set_bytes"] / 2**20,
           "gpu_local_mb": m["gpu_local_bytes"] / 2**20, "adapter": rep.get("adapter"), "script_failed": rep.get("script_failed"),
           "worldforge_timing_ms": w["timing_ms"], "tiles": w["tiles"], "max_journal_queue": w["save"]["max_queued"]}
    print(f"{name} {backend} cpu{cpu}: exit {code}, p95 {res['frame_ms']['p95']:.2f} ms, >33 ms {res['frames_over_33ms']}", flush=True)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--backend", default="d3d11")
    ap.add_argument("--with-low-cap", action="store_true")
    a = ap.parse_args()
    out = a.out / a.backend
    out.mkdir(parents=True, exist_ok=True)
    results = {}
    for name, route, dur, cpu in [("A", "worldforge_a_edit_walk.json", 130, 60), ("E", "worldforge_e_soak.json", 300, 60)] + \
            ([("A-cap30", "worldforge_a_edit_walk.json", 130, 30)] if a.with_low_cap else []):
        world = out / f"world-{name}"
        if world.exists():
            assert world.resolve().is_relative_to(a.out.resolve())
            shutil.rmtree(world)
        results[name] = run(name, world, out, route, dur, a.backend, cpu)
    (out / "perf.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
