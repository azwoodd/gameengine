"""WorldForge M2 performance against matched M1b settings (RTX 3070 only), one guarded engine run at a time.

  python -B scripts/worldforge/m2_perf.py --pack D:/WorldForge/tests/<bake>/pack --anchor LAT LON
      --out D:/WorldForge/tests/m2-perf-<stamp> --backend d3d11 [--only M-A,L-A,M-E,L-E]

Every run uses m1b_perf.run unchanged: 1600x900, no vsync, per-frame trace, guard 4096 MiB / 60 % CPU / 1,200 s.
  M-A  synthetic M1b world, route A (edit + walk, 130 s): same-day baseline
  L-A  Loweswater world from the verified production pack, its route A (edit + walk, 125 s)
  M-E  synthetic M1b world, route E (eight 900 m jumps x 3 loops, 300 s): streaming baseline
  L-E  Loweswater world, the same route E moves around its anchor (300 s)
Each world is made fresh. Adds frame-time jitter from the trace: standard deviation, mean absolute
difference of successive frames, and p99 - p50. Writes perf.json; the M2 world itself is not modified.
"""
import argparse
import csv
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import m1b_perf  # noqa: E402
import m2_loweswater_runs as lw_runs  # noqa: E402

RUNS = {"M-A": ("synthetic", "worldforge_a_edit_walk.json", 130), "L-A": ("loweswater", "loweswater_a_edit_walk.json", 125),
        "M-E": ("synthetic", "worldforge_e_soak.json", 300), "L-E": ("loweswater", "worldforge_e_soak.json", 300)}


def jitter(trace):
    dts = []
    with open(trace, newline="", encoding="utf-8") as f:
        for row in csv.reader(f):
            try:
                dts.append(float(row[2])*1000.)
            except (ValueError, IndexError):
                continue
    if len(dts) < 2:
        return None
    s = sorted(dts)
    pct = lambda p: s[min(len(s)-1, int(p*(len(s)-1)+.5))]
    return {"sd_ms": statistics.pstdev(dts), "mean_abs_successive_ms": statistics.fmean(abs(b-a) for a, b in zip(dts, dts[1:])),
            "p99_minus_p50_ms": pct(.99)-pct(.5), "frames": len(dts)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", type=Path, required=True)
    ap.add_argument("--anchor", type=float, nargs=2, metavar=("LAT", "LON"), required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--backend", default="d3d11", choices=["d3d11", "d3d12"])
    ap.add_argument("--only", default="M-A,L-A,M-E,L-E")
    a = ap.parse_args()
    out = a.out.resolve()/a.backend
    if not out.is_relative_to(lw_runs.TESTS.resolve()) or out.exists():
        ap.error("use a fresh output folder under D:\\WorldForge\\tests")
    names = a.only.split(",")
    if not set(names) <= set(RUNS):
        ap.error(f"runs are {','.join(RUNS)}")
    out.mkdir(parents=True)
    pack = a.pack.resolve()
    results = {"backend": a.backend, "pack_manifest_sha256": lw_runs.sha256(pack/"manifest.json"), "anchor": a.anchor,
               "settings": "1600x900, no vsync, guard 4096 MiB / 60 % CPU / 1200 s (m1b_perf.run)", "runs": {}}
    for name in names:
        kind, route, duration = RUNS[name]
        world = out/f"world-{name}"
        if kind == "loweswater":
            lw_runs.make_world(world, pack, a.anchor)
        res = m1b_perf.run(name, world, out, route, duration, a.backend, 60)
        res["world"] = kind
        res["route"] = route
        res["jitter"] = jitter(out/f"{name}-{a.backend}.frames.csv")
        results["runs"][name] = res
        (out/"perf.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
    print(json.dumps({n: {"exit": r["exit"], "p95": r["frame_ms"]["p95"], "over33": r["frames_over_33ms"],
                          "adapter": r["adapter"]} for n, r in results["runs"].items()}, indent=1))
    return 0 if all(r["exit"] == 0 and not r["script_failed"] for r in results["runs"].values()) else 1


if __name__ == "__main__":
    sys.exit(main())
