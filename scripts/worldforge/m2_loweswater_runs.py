"""WorldForge M2 Loweswater runs, one engine process at a time, each under scripts/guard.py.

  python -B scripts/worldforge/m2_loweswater_runs.py --pack D:/WorldForge/tests/<bake>/pack
      --out D:/WorldForge/tests/m2-loweswater-<stamp> --backend d3d11 [--only R,A,B,S]

A fresh world folder is made from a verified production pack (never the synthetic M1b world):
  R  refusals (headless): changed manifest pin, corrupt tile, missing tile, non-production pack;
  A  edit + walk + save over the measured ground;
  B  restart: the save opens with exactly A's durable op count and state hash;
  S  substituted pack: a different valid pack pinned by a changed world.json over A's save is refused
     by the store's template check, and the original world still opens afterwards.
Checks on every rendered run: no script failure, no ground hole or penetration under the player,
seams < 0.1 mm, no refused or failed save, the report names the pinned pack digest.
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROUTES = ROOT / "tests" / "routes_worldforge"
EXE = ROOT / "build" / "windows-runtime" / "engine" / "BobbinMill.exe"
TESTS = Path(r"D:\WorldForge\tests")
SEED = "0x57414c4b53454544"


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_world(world, anchor, pin):
    doc = {"format": "worldforge-world", "version": 1, "name": "loweswater-m2",
           "note": "Loweswater M2: canopy-corrected GLO-30 ground inside the pack region, synthetic planet outside",
           "terrain": {"generator": "terrain.baked", "major": 1, "minor": 0, "seed": SEED,
                       "pack": {"path": "terrain/height", "format": "worldforge-height", "version": 1,
                                "manifest_sha256": pin}},
           "anchor": {"lat_deg": anchor[0], "lon_deg": anchor[1]}, "save": "saves/world.wfsave"}
    (world / "world.json").write_text(json.dumps(doc, indent=2), encoding="utf-8")


def make_world(world, pack, anchor):
    manifest = json.loads((pack / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("purpose") != "production":
        raise ValueError("only a production pack makes a playable world")
    world.mkdir(parents=True)
    shutil.copytree(pack, world / "terrain" / "height")
    write_world(world, anchor, sha256(world / "terrain" / "height" / "manifest.json"))


def run(name, world, out, backend, route=None, duration=None, headless=False, timeout=900):
    stem = out / f"{name}-{backend if not headless else 'headless'}"
    args = [sys.executable, "-B", str(ROOT / "scripts" / "guard.py"), "--timeout", str(timeout), "--memory-mib", "1536",
            "--cpu-percent", "50", "--", str(EXE), "--worldforge", str(world), "--report", str(stem), "--log", f"{stem}.log"]
    if headless:
        args += ["--headless", "--duration", "2"]
    else:
        args += ["--backend", backend, "--width", "1280", "--height", "720", "--script", str(ROUTES / route),
                 "--duration", str(duration)]
    t0 = time.time()
    with open(f"{stem}.guard.log", "wb") as g:
        code = subprocess.call(args, cwd=ROOT, stdout=g, stderr=subprocess.STDOUT)
    report = json.loads(Path(f"{stem}.json").read_text(encoding="utf-8")) if Path(f"{stem}.json").exists() else None
    log = Path(f"{stem}.log").read_text(encoding="utf-8", errors="replace") if Path(f"{stem}.log").exists() else ""
    print(f"{name}: exit {code} in {time.time() - t0:.0f} s, report {'yes' if report else 'no'}", flush=True)
    return code, report, log


def common_checks(name, report, pin, problems):
    if report is None:
        problems.append(f"{name}: no report")
        return
    if report.get("script_failed"):
        bad = [r for r in report.get("script_results", []) if r.get("pass") is False]
        problems.append(f"{name}: {len(bad)} failed expectation(s): " +
                        "; ".join(f"{r['check']} {json.dumps(r.get('detail'))}" for r in bad[:6]))
    wf = report.get("worldforge", {})
    if wf.get("terrain", {}).get("pack_manifest_sha256") != pin:
        problems.append(f"{name}: report does not name the pinned pack {pin}")
    g = wf.get("ground_under_player", {})
    if g.get("holes", 1) or g.get("below_ground", 1):
        problems.append(f"{name}: ground under player: {g}")
    if wf.get("tiles", {}).get("seam_max_gap_m", 1) >= 1e-4:
        problems.append(f"{name}: seam gap {wf['tiles'].get('seam_max_gap_m')}")
    s = wf.get("save", {})
    if s.get("failed") or s.get("refused"):
        problems.append(f"{name}: save failed/refused: {s}")


def expect_refusal(name, world, out, backend, text, problems, summary):
    code, _, log = run(name, world, out, backend, headless=True, timeout=300)
    ok = code == 6 and "worldforge: cannot open" in log and text in log
    summary["refusals"][name] = {"exit": code, "expected_text": text, "refused": ok}
    if not ok:
        problems.append(f"{name}: expected refusal with '{text}', got exit {code}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--anchor", type=float, nargs=2, metavar=("LAT", "LON"), required=True)
    ap.add_argument("--backend", default="d3d11", choices=["d3d11", "d3d12"])
    ap.add_argument("--only", default="R,A,B,S")
    a = ap.parse_args()
    out = a.out.resolve() / a.backend
    if not out.is_relative_to(TESTS.resolve()) or out.exists():
        ap.error("use a fresh output folder under D:\\WorldForge\\tests")
    out.mkdir(parents=True)
    world = out / "world"
    make_world(world, a.pack.resolve(), a.anchor)
    pin = sha256(world / "terrain" / "height" / "manifest.json")
    tiles = sorted((world / "terrain" / "height").glob("*.i32"))
    only = set(a.only.split(","))
    problems = []
    summary = {"backend": a.backend, "pack_manifest_sha256": pin, "tiles": len(tiles), "anchor": a.anchor,
               "runs": {}, "refusals": {}}

    if "R" in only:
        def variant(tag):
            w = out / f"refuse-{tag}"
            shutil.copytree(world, w)
            return w
        w = variant("pin")
        write_world(w, a.anchor, pin[:-1] + ("0" if pin[-1] != "0" else "1"))
        expect_refusal("R-pin", w, out, a.backend, "does not match the world.json pin", problems, summary)
        w = variant("corrupt-tile")
        t = w / "terrain" / "height" / tiles[len(tiles) // 2].name
        data = bytearray(t.read_bytes())
        data[len(data) // 2] ^= 1
        t.write_bytes(bytes(data))
        expect_refusal("R-corrupt-tile", w, out, a.backend, "hash mismatch", problems, summary)
        w = variant("missing-tile")
        (w / "terrain" / "height" / tiles[0].name).unlink()
        expect_refusal("R-missing-tile", w, out, a.backend, "pack payload is missing", problems, summary)
        w = variant("purpose")
        m = w / "terrain" / "height" / "manifest.json"
        doc = json.loads(m.read_text(encoding="utf-8"))
        doc["purpose"] = "surface-preview"
        m.write_bytes((json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8"))
        write_world(w, a.anchor, sha256(m))
        expect_refusal("R-purpose", w, out, a.backend, "pack purpose must be", problems, summary)

    if "A" in only:
        code, rep, _ = run("A", world, out, a.backend, "loweswater_a_edit_walk.json", 125)
        common_checks("A", rep, pin, problems)
        summary["runs"]["A"] = {"exit": code, "worldforge": rep and rep.get("worldforge")}
        if code != 0:
            problems.append(f"A: exit {code}")
    if "B" in only:
        code, rep, _ = run("B", world, out, a.backend, "loweswater_b_restart.json", 34)
        common_checks("B", rep, pin, problems)
        summary["runs"]["B"] = {"exit": code, "worldforge": rep and rep.get("worldforge")}
        a_save = (summary["runs"].get("A", {}).get("worldforge") or {}).get("save", {})
        b_save = (rep or {}).get("worldforge", {}).get("save", {})
        same = bool(a_save) and a_save.get("committed") == b_save.get("opened_ops") and \
            a_save.get("committed_hash") == b_save.get("opened_hash")
        summary["restart_identical"] = same
        if not same:
            problems.append(f"B: restart differs: A {a_save.get('committed')}/{a_save.get('committed_hash')}, "
                            f"B {b_save.get('opened_ops')}/{b_save.get('opened_hash')}")
        if code != 0:
            problems.append(f"B: exit {code}")
    if "S" in only:
        # A different, fully valid production pack (same tiles, re-encoded manifest) pinned over A's save.
        w = out / "substituted"
        shutil.copytree(world, w)
        m = w / "terrain" / "height" / "manifest.json"
        doc = json.loads(m.read_text(encoding="utf-8"))
        doc["source"]["substitution_test"] = "re-encoded manifest, same tiles"
        m.write_bytes((json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8"))
        write_world(w, a.anchor, sha256(m))
        expect_refusal("S-substituted-pack", w, out, a.backend, "template digest mismatch", problems, summary)
        code, _, log = run("S-original-still-opens", world, out, a.backend, headless=True, timeout=300)
        summary["refusals"]["S-original-still-opens"] = {"exit": code}
        if code != 0:
            problems.append(f"S: the original world no longer opens (exit {code})")

    summary["problems"] = problems
    summary["result"] = "PASS" if not problems else "FAIL"
    (out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps({"result": summary["result"], "problems": problems}, indent=1))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
