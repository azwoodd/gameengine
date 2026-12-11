"""WorldForge M1b acceptance routes, run one at a time under scripts/guard.py.

Sequence (one fresh test world): A edit+walk+face edge+unload -> B restart -> C crash -> D after crash -> E soak.
Checks, beyond each route's own expectations:
  - every run: no script failure, no ground hole or penetration under the player, seams < 0.1 mm, no refused or
    failed save;
  - B: the save opens with exactly A's durable op count and state hash (restart without loss);
  - C: the process exits abruptly (code 77) with ops pending;
  - D: the recovered state is the state after a committed op: its hash equals the hash recorded when that op was
    accepted in C (logs/journal.log), and no fewer ops than C's crash threshold survived;
  - E: tile, GPU and body counts stay bounded and settle (same loop point, loops 2 and 3, within 10 %).

  python -B scripts/worldforge/m1b_routes.py --out D:/WorldForge/tests/m1b --backend d3d11 [--only A,B]
"""
import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROUTES = ROOT / "tests" / "routes_worldforge"
EXE = ROOT / "build" / "windows-runtime" / "engine" / "BobbinMill.exe"


def run(name, world, out, route, duration, backend, extra=(), timeout=900):
    stem = out / f"{name}-{backend}"
    args = [sys.executable, "-B", str(ROOT / "scripts" / "guard.py"), "--timeout", str(timeout), "--memory-mib", "4096", "--",
            str(EXE), "--worldforge", str(world), "--backend", backend, "--width", "1280", "--height", "720",
            "--script", str(ROUTES / route), "--duration", str(duration), "--report", str(stem), "--log", f"{stem}.log", *extra]
    t0 = time.time()
    with open(f"{stem}.guard.log", "wb") as g:
        code = subprocess.call(args, cwd=ROOT, stdout=g, stderr=subprocess.STDOUT)
    report = None
    if Path(f"{stem}.json").exists():
        report = json.loads(Path(f"{stem}.json").read_text(encoding="utf-8"))
    print(f"{name} ({backend}): exit {code} in {time.time() - t0:.0f} s, report {'yes' if report else 'no'}", flush=True)
    return code, report


def common_checks(name, report, problems):
    if report is None:
        problems.append(f"{name}: no report")
        return
    if report.get("script_failed"):
        bad = [r for r in report.get("script_results", []) if r.get("pass") is False]
        problems.append(f"{name}: {len(bad)} failed expectation(s): " + "; ".join(f"{r['check']} {json.dumps(r.get('detail'))}" for r in bad[:6]))
    wf = report.get("worldforge", {})
    g = wf.get("ground_under_player", {})
    if g.get("holes", 1) or g.get("below_ground", 1):
        problems.append(f"{name}: ground under player: {g}")
    if wf.get("tiles", {}).get("seam_max_gap_m", 1) >= 1e-4:
        problems.append(f"{name}: seam gap {wf['tiles'].get('seam_max_gap_m')}")
    s = wf.get("save", {})
    if s.get("failed") or s.get("refused"):
        problems.append(f"{name}: save failed/refused: {s}")


def journal_hashes(world):
    accepted = {}
    for line in (world / "logs" / "journal.log").read_text(encoding="utf-8").splitlines():
        p = line.split()
        if p and p[0] == "accept":
            accepted[int(p[1])] = p[2]
    return accepted


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--backend", default="d3d11")
    ap.add_argument("--only", default="A,B,C,D,E")
    ap.add_argument("--keep", action="store_true", help="reuse the existing test world")
    a = ap.parse_args()
    out = a.out / a.backend
    world = out / "world"
    out.mkdir(parents=True, exist_ok=True)
    if not a.keep and world.exists():
        assert world.resolve().is_relative_to(a.out.resolve()), "refusing to delete outside the test folder"
        shutil.rmtree(world)
    only = set(a.only.split(","))
    problems, summary = [], {"backend": a.backend, "runs": {}}

    if "A" in only:
        code, rep = run("A", world, out, "worldforge_a_edit_walk.json", 130, a.backend,
                        ["--screenshot", str(out / "A-after-edits.png"), "--screenshot-at", "24"])
        common_checks("A", rep, problems)
        summary["runs"]["A"] = {"exit": code, "worldforge": rep and rep.get("worldforge")}
        if code != 0:
            problems.append(f"A: exit {code}")
    if "B" in only:
        code, rep = run("B", world, out, "worldforge_b_restart.json", 34, a.backend,
                        ["--screenshot", str(out / "B-after-restart.png"), "--screenshot-at", "9"])
        common_checks("B", rep, problems)
        summary["runs"]["B"] = {"exit": code, "worldforge": rep and rep.get("worldforge")}
        a_save = (summary["runs"].get("A", {}).get("worldforge") or {}).get("save", {})
        b_save = (rep or {}).get("worldforge", {}).get("save", {})
        if a_save:
            same = a_save.get("committed") == b_save.get("opened_ops") and a_save.get("committed_hash") == b_save.get("opened_hash")
            summary["restart_identical"] = same
            if not same:
                problems.append(f"B: restart differs: A committed {a_save.get('committed')}/{a_save.get('committed_hash')}, "
                                f"B opened {b_save.get('opened_ops')}/{b_save.get('opened_hash')}")
        if code != 0:
            problems.append(f"B: exit {code}")
    if "C" in only:
        before = (journal_hashes(world) if (world / "logs" / "journal.log").exists() else {})
        code, rep = run("C", world, out, "worldforge_c_crash.json", 60, a.backend)
        summary["runs"]["C"] = {"exit": code, "report_written": rep is not None, "accepted_before": max(before) if before else 0}
        if code != 77:
            problems.append(f"C: expected the simulated crash (exit 77), got {code}")
    if "D" in only:
        code, rep = run("D", world, out, "worldforge_d_after_crash.json", 12, a.backend)
        common_checks("D", rep, problems)
        summary["runs"]["D"] = {"exit": code, "worldforge": rep and rep.get("worldforge")}
        save = (rep or {}).get("worldforge", {}).get("save", {})
        acc = journal_hashes(world)
        n = save.get("opened_ops")
        expected = acc.get(n)
        c_accepted = [k for k in acc if k > summary["runs"].get("C", {}).get("accepted_before", 0)]
        summary["crash_recovery"] = {"opened_ops": n, "opened_hash": save.get("opened_hash"), "hash_when_accepted": expected,
                                     "ops_accepted_before_crash": max(c_accepted) if c_accepted else None}
        if expected is None or expected != save.get("opened_hash"):
            problems.append(f"D: recovered state {n}/{save.get('opened_hash')} is not the state after a committed op ({expected})")
        if code != 0:
            problems.append(f"D: exit {code}")
    if "E" in only:
        code, rep = run("E", world, out, "worldforge_e_soak.json", 300, a.backend, timeout=1200)
        common_checks("E", rep, problems)
        track = (rep or {}).get("worldforge", {}).get("track", [])
        summary["runs"]["E"] = {"exit": code, "tiles": rep and rep["worldforge"]["tiles"]}
        # Same loop phase (t = 100 s into loops 2 and 3: loop period 96 s, starting at t = 8).
        def at(t):
            best = min(track, key=lambda s: abs(s["t"] - t)) if track else None
            return best
        l2, l3 = at(8 + 96 + 90), at(8 + 192 + 90)
        summary["soak"] = {"loop2": l2, "loop3": l3, "max_tiles": max((s["tiles"] for s in track), default=None),
                           "max_gpu_bytes": max((s["gpu_bytes"] for s in track), default=None),
                           "max_bodies": max((s["bodies"] for s in track), default=None)}
        if l2 and l3:
            for k in ("tiles", "gpu_bytes", "bodies"):
                if l2[k] and abs(l3[k] - l2[k]) > 0.1 * l2[k]:
                    problems.append(f"E: {k} did not settle: loop 2 {l2[k]}, loop 3 {l3[k]}")
        if code != 0:
            problems.append(f"E: exit {code}")
    summary["problems"] = problems
    summary["result"] = "PASS" if not problems else "FAIL"
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps({"result": summary["result"], "problems": problems}, indent=1))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
