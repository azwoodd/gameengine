"""Run the entire process tree once under guard.py. Exercise a fresh test world only."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_nature as pilot

EXE = pilot.runs.EXE
TESTS = pilot.ROOT/"tests"


def check(out, reference):
    if out.resolve().parent != TESTS or out.exists():
        raise ValueError("fresh folder directly under tests required")
    pilot.prepare(out)
    world = out/"world.json"
    original = world.read_bytes()
    data = json.loads(original)
    if original != (reference/"world.json").read_bytes():
        raise ValueError("repeated bake differs")

    def run(name, backend="d3d11", actions=None, expect=0):
        stem = out/name
        args = [str(EXE), "--worldforge", str(out), "--report", str(stem), "--log", str(stem)+".log"]
        if actions:
            steps = [dict(t0=t, t1=t+.3, action=a) for t, a in actions]
            path = out/(name+".route.json")
            path.write_text(json.dumps(dict(description=name, steps=steps)), encoding="utf-8")
            args += ["--backend", backend, "--width", "1280", "--height", "720", "--duration", "12", "--script", str(path)]
        else:
            args += ["--headless", "--duration", "1"]
        rc = subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, check=False).returncode
        print(name, rc, flush=True)
        if rc != expect:
            raise ValueError(f"{name} exited {rc}, expected {expect}, see {stem}.log")
        if expect:
            if "worldforge: cannot open" not in Path(str(stem)+".log").read_text(encoding="utf-8"):
                raise ValueError("unexpected refusal")
            return
        rep = json.loads(Path(str(stem)+".json").read_bytes())
        wf = rep["worldforge"]
        if (rep.get("script_failed") or wf["tiles"]["seam_max_gap_m"] >= .0001 or
                wf["ground_under_player"]["holes"] or wf["ground_under_player"]["below_ground"] or
                wf["terrain"]["pack_manifest_sha256"] != pilot.PACK or wf["nature_manifest_sha256"] != data["nature"]):
            raise ValueError(f"{name} failed its terrain checks")
        return wf["save"]

    try:
        world.write_text(json.dumps({**data, "nature": "0"*64}), encoding="utf-8")
        run("wrong-pin", expect=6)
        world.write_text(json.dumps({**data, "anchor": {**data["anchor"], "lat_deg": 54.}}), encoding="utf-8")
        run("wrong-anchor", expect=6)
    finally:
        world.write_bytes(original)
    leaf = out/"nature"/"12.rgba"
    with leaf.open("rb") as f:
        byte = f.read(1)
    try:
        with leaf.open("r+b") as f:
            f.write(bytes([byte[0] ^ 1]))
        run("changed-texture", expect=6)
    finally:
        with leaf.open("r+b") as f:
            f.write(byte)
    checks = [(9, "wf expect_player_on_ground 0.3"), (9.5, "wf expect_ground xz:14,-14 0.02"),
              (10, "wf expect_consistent"), (10.5, "wf expect_saved"), (11, "wf expect_ops_ge 1")]
    saved = run("edit", "d3d11", [(6, "wf brush raise xz:14,-14 8 2.5")]+checks)
    opened = run("restart", "d3d12", checks)
    if (saved["committed"] != 1 or opened["opened_ops"] != 1 or
            saved["committed_hash"] != opened["opened_hash"] or saved["failed"] or opened["failed"]):
        raise ValueError("edit was not preserved")
    print("Repeated nature digest", data["nature"], "edit state", saved["committed_hash"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--reference", type=Path, required=True)
    a = ap.parse_args()
    check(a.out.resolve(), a.reference.resolve(strict=True))
