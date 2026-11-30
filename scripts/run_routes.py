"""Run the scripted gameplay routes headless and record evidence.

Usage:
  python -B scripts/run_routes.py                      (source repository)
  python -B tools\\scripts\\run_routes.py               (extracted Engine_V1.x release, any CWD)
Options: [--root DIR] [--engine PATH] [--world DIR] [--data DIR] [--routes-dir DIR]
         [--pattern GLOB] [--allow-partial] [--out DIR] [--timeout S]

Root discovery: --root, else the nearest directory containing tests/routes/*.json, walking up from
this script's directory and then from the current directory. Engine default (first existing):
bin/BobbinMill.exe, build/windows-runtime/engine/BobbinMill.exe (Windows); bin/BobbinMill,
build/linux/engine/BobbinMill (other platforms). World default <root>/worlds/castlefield.

Per route: engine exit 0 = PASS, 10 = FAIL (expectations failed), anything else, a timeout, a missing
or unreadable report, a route with zero assertions, or a report that contradicts the exit code = ERROR.
Writes <out>/<route>.json/.csv/.log and <out>/summary.json.

Runner exit codes: 0 every selected route executed and passed; 1 a route failed or errored;
2 setup error (no root/engine/world, zero routes, missing mandatory route); 130 interrupted.
"""
import argparse
import datetime
import fnmatch
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

MANDATORY = ("castlefield_walk_run_jump", "castlefield_swim", "castlefield_drive",
             "castlefield_exit_blocked", "castlefield_save_load", "castlefield_interior",
             "castlefield_canal_exit")
DEFAULT_PATTERN = "castlefield_*"
IS_WINDOWS = os.name == "nt"
ENGINE_CANDIDATES = ("bin/BobbinMill.exe", "build/windows-runtime/engine/BobbinMill.exe",
                     "bin/BobbinMill", "build/linux/engine/BobbinMill")


def has_routes(d):
    r = d / "tests" / "routes"
    return r.is_dir() and any(r.glob("*.json"))


def find_root(explicit):
    if explicit:
        return Path(explicit).resolve()
    for start in (Path(__file__).resolve().parent, Path.cwd().resolve()):
        for d in (start, *start.parents):
            if has_routes(d):
                return d
    return None


def default_engine(root):
    for rel in ENGINE_CANDIDATES:
        if rel.endswith(".exe") != IS_WINDOWS:
            continue
        p = root / rel
        if p.is_file():
            return p
    return None


def route_duration(steps):
    return max(s.get("t1", s["t0"]) for s in steps) + 1.0


def run_route(route, args, out):
    """Run one route; return a result dict with status PASS / FAIL / ERROR."""
    name = route.stem
    res = {"route": name, "file": str(route), "status": "ERROR", "exit_code": None, "assertions": 0,
           "failed_assertions": 0, "failures": [], "error": "", "state_hash": None, "seconds": 0.0}
    try:
        steps = json.loads(route.read_text(encoding="utf-8"))["steps"]
        duration = route_duration(steps)
    except (OSError, ValueError, KeyError, TypeError) as e:
        res["error"] = f"unreadable route file: {e}"
        return res
    report = out / f"{name}.json"
    for stale in (report, out / f"{name}.csv"):
        if stale.exists():
            stale.unlink()
    cmd = [str(args.engine), "--headless", "--world", str(args.world), "--script", str(route),
           "--virtual-fps", "60", "--duration", f"{duration:.1f}", "--report", str(out / name)]
    if args.data:
        cmd[2:2] = ["--data", str(args.data)]
    res["command"] = cmd
    t0 = time.monotonic()
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=args.timeout)
    except subprocess.TimeoutExpired as e:
        res["seconds"] = round(time.monotonic() - t0, 2)
        res["error"] = f"timeout after {args.timeout} s"
        log = (e.stdout or b"") if isinstance(e.stdout, bytes) else (e.stdout or "").encode()
        (out / f"{name}.log").write_bytes(log)
        return res
    except OSError as e:
        res["error"] = f"cannot start engine: {e}"
        return res
    res["seconds"] = round(time.monotonic() - t0, 2)
    res["exit_code"] = proc.returncode
    (out / f"{name}.log").write_text(proc.stdout + ("\n--- stderr ---\n" + proc.stderr if proc.stderr else ""),
                                     encoding="utf-8")
    if proc.returncode not in (0, 10):
        res["error"] = f"engine exit code {proc.returncode} (expected 0 or 10)"
        return res
    try:
        rep = json.loads(report.read_text(encoding="utf-8"))
        checks = [r for r in rep["script_results"] if "check" in r]
    except (OSError, ValueError, KeyError, TypeError) as e:
        res["error"] = f"missing or unreadable report {report}: {e}"
        return res
    bad = [r for r in checks if not r.get("pass")]
    res.update(assertions=len(checks), failed_assertions=len(bad), state_hash=rep.get("state_hash"),
               failures=[{"t": r.get("t"), "check": r.get("check"), "detail": r.get("detail")} for r in bad])
    if not checks:
        res["error"] = "route has zero assertions"
    elif proc.returncode == 0 and not bad:
        res["status"] = "PASS"
    elif proc.returncode == 10 and bad:
        res["status"] = "FAIL"
    else:
        res["error"] = f"engine exit {proc.returncode} contradicts report ({len(bad)} failed assertions)"
    return res


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", help="repository or extracted release root (contains tests/routes)")
    ap.add_argument("--engine", help="engine executable")
    ap.add_argument("--world", help="world directory (default <root>/worlds/castlefield)")
    ap.add_argument("--data", help="data directory (default <root>/data when present)")
    ap.add_argument("--routes-dir", help="route directory (default <root>/tests/routes)")
    ap.add_argument("--pattern", help=f"route name glob (default {DEFAULT_PATTERN})")
    ap.add_argument("--allow-partial", action="store_true",
                    help="with --pattern: do not require every mandatory route to be selected")
    ap.add_argument("--out", help="evidence directory (default <root>/docs/evidence/v1/routes in the source "
                                  "repository, <root>/validation_evidence/routes elsewhere)")
    ap.add_argument("--timeout", type=float, default=900.0, help="per-route timeout in seconds (default 900)")
    args = ap.parse_args()

    def setup_error(msg):
        print(f"run_routes: ERROR: {msg}", file=sys.stderr)
        sys.exit(2)

    root = find_root(args.root)
    if root is None:
        setup_error("cannot find a directory containing tests/routes/*.json above "
                    f"{Path(__file__).resolve().parent} or {Path.cwd()}; pass --root")
    routes_dir = Path(args.routes_dir).resolve() if args.routes_dir else root / "tests" / "routes"
    args.engine = Path(args.engine).resolve() if args.engine else default_engine(root)
    if args.engine is None or not args.engine.is_file():
        setup_error(f"engine not found (tried {', '.join(ENGINE_CANDIDATES)} under {root}); pass --engine"
                    if args.engine is None else f"engine not found: {args.engine}")
    args.world = Path(args.world).resolve() if args.world else root / "worlds" / "castlefield"
    if not (args.world / "store" / "active").is_file():
        setup_error(f"world {args.world} has no store/active; pass --world")
    if args.data:
        args.data = Path(args.data).resolve()
    elif (root / "data").is_dir():
        args.data = root / "data"
    if args.out:
        out = Path(args.out).resolve()
    elif (root / "docs" / "evidence" / "v1").is_dir():
        out = root / "docs" / "evidence" / "v1" / "routes"
    else:
        out = root / "validation_evidence" / "routes"
    out.mkdir(parents=True, exist_ok=True)

    pattern = args.pattern or DEFAULT_PATTERN
    discovered = sorted(routes_dir.glob("*.json")) if routes_dir.is_dir() else []
    selected = [r for r in discovered if fnmatch.fnmatch(r.stem, pattern)]
    names = {r.stem for r in selected}
    partial = bool(args.pattern) and args.allow_partial
    missing = [] if partial else [m for m in MANDATORY if m not in names]

    summary = {"tool": "run_routes", "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
               "platform": platform.platform(), "python": platform.python_version(),
               "root": str(root), "routes_dir": str(routes_dir), "engine": str(args.engine), "world": str(args.world),
               "data": str(args.data) if args.data else None, "out": str(out), "pattern": pattern,
               "allow_partial": partial, "discovered": [r.stem for r in discovered],
               "selected": sorted(names), "skipped": sorted(r.stem for r in discovered if r.stem not in names),
               "missing_mandatory": missing, "executed": [], "passed": [], "failed": [], "errored": [],
               "total_assertions": 0, "failed_assertions": 0, "results": [], "exit_code": None, "diagnostic": ""}

    def finish(code, diagnostic=""):
        summary["exit_code"] = code
        summary["diagnostic"] = diagnostic
        (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        print(f"root      {root}\nengine    {args.engine}\nworld     {args.world}")
        print(f"discovered {len(summary['discovered'])}, selected {len(names)}, executed {len(summary['executed'])}, "
              f"passed {len(summary['passed'])}, failed {len(summary['failed'])}, errored {len(summary['errored'])}, "
              f"skipped {len(summary['skipped'])}")
        print(f"assertions {summary['total_assertions']}, failed assertions {summary['failed_assertions']}")
        if missing:
            print(f"missing mandatory routes: {', '.join(missing)}")
        print(f"summary   {out / 'summary.json'}")
        verdict = "PASS" if code == 0 else ("INTERRUPTED" if code == 130 else "FAIL")
        print(f"RESULT: {verdict} (exit {code}){' - ' + diagnostic if diagnostic else ''}")
        sys.exit(code)

    if not discovered:
        finish(2, f"no route files (*.json) in {routes_dir}")
    if not selected:
        finish(2, f"no route in {routes_dir} matches pattern '{pattern}'")
    if missing:
        hint = " (use --pattern with --allow-partial to run a subset on purpose)" if args.pattern else ""
        finish(2, f"mandatory routes missing from selection: {', '.join(missing)}{hint}")

    try:
        for route in selected:
            res = run_route(route, args, out)
            summary["results"].append(res)
            summary["executed"].append(res["route"])
            summary[{"PASS": "passed", "FAIL": "failed", "ERROR": "errored"}[res["status"]]].append(res["route"])
            summary["total_assertions"] += res["assertions"]
            summary["failed_assertions"] += res["failed_assertions"]
            print(f"{res['status']:5} {res['route']}: exit {res['exit_code']}, "
                  f"{res['assertions'] - res['failed_assertions']}/{res['assertions']} assertions passed, "
                  f"state hash {res['state_hash']}, {res['seconds']} s" + (f"  [{res['error']}]" if res["error"] else ""))
            for f in res["failures"]:
                print(f"    FAIL t={f['t']:.2f} {f['check']} {json.dumps(f['detail'])}")
    except KeyboardInterrupt:
        finish(130, "interrupted")
    if summary["errored"] or summary["failed"]:
        finish(1, f"{len(summary['failed'])} failed, {len(summary['errored'])} errored")
    if len(summary["passed"]) != len(selected):
        finish(1, "not every selected route executed")
    finish(0)


if __name__ == "__main__":
    main()
