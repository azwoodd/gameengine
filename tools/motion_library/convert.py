"""FBX sources: guarded, headless Blender batches (blender_dump.py) turn each downloaded FBX into an .npz under
intermediate/<source>/<stem>/, and its catalogue record gets extracted_to, so `process` finds it as it finds an
extracted archive. Blender runs under scripts/guard.py (CPU, memory and time bounded), one batch at a time; the
written bytes are reserved in the ledger first.

    python -B tools/motion_library/convert.py --source rocketbox-motions [--blender PATH] [--batch 16]
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))

import collect  # noqa: E402
import ledger as ledger_mod  # noqa: E402

BLENDER = r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
OK = re.compile(r"^dump ok (.+?) -> (\S+\.npz) (\d+) frames at ([\d.]+) fps", re.M)
FAIL = re.compile(r"^dump fail (.+?): (.*)$", re.M)


def _stem(key):
    return Path(key).name.split(".")[0]


def convert(lib, source_id, blender=None, batch=16):
    blender = blender or os.environ.get("BLENDER") or BLENDER
    if not Path(blender).is_file():
        raise SystemExit(f"Blender not found at {blender} (pass --blender or set BLENDER)")
    cat = lib.catalogue()
    todo = []
    for key, rec in sorted(cat.items()):
        if rec.get("source_id") != source_id or not key.lower().endswith(".fbx"):
            continue
        dest = lib.root / "intermediate" / source_id / _stem(key)
        if rec.get("extracted_to") and (dest / f"{_stem(key)}.npz").exists():
            continue
        todo.append((key, rec, dest))
    lib.log(f"convert {source_id}: {len(todo)} FBX files to read with Blender")
    led = lib.ledger()
    stage = lib.root / "intermediate" / source_id / "_blender"
    done, failed = 0, {}
    for k in range(0, len(todo), batch):
        chunk = todo[k:k + batch]
        ledger_mod.wait_for_headroom(lib.config()["machine_limit_percent"], lib.log)
        est = sum(3 * (lib.root / key).stat().st_size for key, _, _ in chunk) + (8 << 20)
        with led.reserve(est, f"convert {len(chunk)} FBX files"):
            stage.mkdir(parents=True, exist_ok=True)
            cmd = [sys.executable, "-B", str(REPO / "scripts" / "guard.py"), "--timeout", "900", "--cpu-percent", "30",
                   "--memory-mib", "2048", "--", blender, "-b", "--factory-startup", "--python",
                   str(HERE / "blender_dump.py"), "--", str(stage)] + [str(lib.root / key) for key, _, _ in chunk]
            run = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, encoding="utf-8", errors="replace")
            out = run.stdout + run.stderr
            ok = {Path(m.group(1)).name: (m.group(2), int(m.group(3)), float(m.group(4))) for m in OK.finditer(out)}
            updates = {}
            for key, rec, dest in chunk:
                hit = ok.get(Path(key).name)
                if not hit:
                    why = next((m.group(2) for m in FAIL.finditer(out) if Path(m.group(1)).name == Path(key).name),
                               f"Blender batch exit {run.returncode} (guard stop or crash)")
                    failed[key] = why
                    lib.log(f"  {Path(key).name}: FAILED {why}")
                    continue
                name, frames, fps = hit
                dest.mkdir(parents=True, exist_ok=True)
                shutil.move(str(stage / name), str(dest / name))
                updates[key] = dict(rec, extracted_to=str(dest.relative_to(lib.root)), extracted_members=1,
                                    converted_with="Blender 5.3 headless, tools/motion_library/blender_dump.py",
                                    source_frames=frames, source_fps=fps)
                done += 1
            lib.merge_catalogue(updates)
            lib.log(f"  batch {k // batch + 1}: {len(updates)} of {len(chunk)} read"
                    + (f"; guard or Blender exit {run.returncode}" if run.returncode else ""))
    if stage.exists() and not any(stage.iterdir()):
        stage.rmdir()
    lib.log(f"convert {source_id}: {done} written, {len(failed)} failed")
    return done, failed


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=r"D:\Downloads\AyseMotionLibrary")
    ap.add_argument("--source", required=True)
    ap.add_argument("--blender")
    ap.add_argument("--batch", type=int, default=16)
    a = ap.parse_args(argv)
    lib = collect.Library(Path(a.root))
    _, failed = convert(lib, a.source, a.blender, a.batch)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
