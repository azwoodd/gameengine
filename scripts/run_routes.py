"""Run every scripted gameplay route headless and record evidence.

Usage: python -B scripts/run_routes.py [--engine PATH] [--world worlds/castlefield] [--pattern castlefield_*]
Writes docs/evidence/v1/routes/<route>.json (+ .csv) and prints a summary; exit 1 if any check fails.
"""
import argparse
import glob
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default=str(ROOT / "build/linux/engine/BobbinMill"))
    ap.add_argument("--world", default=str(ROOT / "worlds/castlefield"))
    ap.add_argument("--pattern", default="castlefield_*")
    ap.add_argument("--out", default=str(ROOT / "docs/evidence/v1/routes"))
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    failed = 0
    for route in sorted(glob.glob(str(ROOT / "tests/routes" / (args.pattern + ".json")))):
        name = Path(route).stem
        steps = json.loads(Path(route).read_text())["steps"]
        duration = max(s.get("t1", s["t0"]) for s in steps) + 1.0
        cmd = [args.engine, "--headless", "--world", args.world, "--script", route, "--virtual-fps", "60",
               "--duration", f"{duration:.1f}", "--report", str(out / name)]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        report = json.loads((out / f"{name}.json").read_text())
        checks = [r for r in report["script_results"] if "check" in r]
        bad = [r for r in checks if not r["pass"]]
        failed += bool(bad) or proc.returncode not in (0, 10)
        print(f"{name}: exit {proc.returncode}, {len(checks) - len(bad)}/{len(checks)} checks passed, state hash {report['state_hash']}")
        for r in bad:
            print(f"    FAIL t={r['t']:.2f} {r['check']} {json.dumps(r['detail'])}")
    sys.exit(1 if failed else 0)

if __name__ == "__main__":
    main()
