"""Summarise backend bake-off reports written by BobbinMill --report (scripts/backend_bakeoff.ps1)."""
import json
from pathlib import Path
import statistics
import sys

def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "benchmarks/results/bakeoff")
    rows = {}
    for f in sorted(out.glob("*-run*.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        rows.setdefault(r["backend"], []).append(r)
    if not rows:
        raise SystemExit(f"no reports in {out}")
    keys = ["average_fps", "median_ms", "p95_ms", "p99_ms", "over_33_3_ms", "over_50_ms", "over_100_ms", "cpu_frame_ms",
            "gpu_frame_ms", "peak_working_set_bytes", "peak_private_commit_bytes", "gpu_local_bytes", "gpu_budget_bytes"]
    summary = {}
    for backend, runs in rows.items():
        summary[backend] = {"runs": len(runs), "adapter": runs[0].get("adapter"), "driver": runs[0].get("driver"),
                            "asset_revision": runs[0].get("asset_revision")}
        for k in keys:
            vals = [r["metrics"].get(k, 0) for r in runs]
            summary[backend][k] = {"median": statistics.median(vals), "min": min(vals), "max": max(vals)}
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8", newline="\n")
    print(f"{'metric':28}" + "".join(f"{b:>18}" for b in summary))
    for k in keys:
        print(f"{k:28}" + "".join(f"{summary[b][k]['median']:>18.3f}" for b in summary))
    print(f"\nwritten {out / 'summary.json'}; record the decision in docs/decisions/ADR-011-backend.md")

if __name__ == "__main__":
    main()
