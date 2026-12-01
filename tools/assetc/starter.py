"""Compile assets/starter_materials.json to runtime DDS with bobbin_texc and decode-check every output.

    python tools/assetc/starter.py [--out build/starter-dds] [--only brick,slate] [--quality quick|default]

Writes <out>/<name>_<role>.dds and <out>/report.json, prints one summary line per texture, and exits 1 when a
texture misses the acceptance thresholds (base/ORM PSNR > 30 dB, normal mean angular error < 5 degrees).
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from payloads import validate_dds  # noqa: E402
from toolchain import REPO, CompileError, find_tool, run_tool  # noqa: E402

PSNR_MIN_DB = 30.0
NORMAL_MEAN_MAX_DEG = 5.0


def jobs(material):
    files = {k: REPO/v for k, v in material["files"].items() if v}
    size = material.get("runtime_max_size") or 1024
    out = []
    if "base" in files:
        out.append(("base", ["--base", files["base"], "--alpha", material.get("alpha", "opaque")]))
    if "normal" in files:
        out.append(("normal", ["--normal", files["normal"]]))
    if "arm" in files:
        out.append(("orm", ["--orm", files["arm"]]))
    elif any(k in files for k in ("ao", "roughness", "metallic")):
        consts = material.get("constants", {})
        args = [a for k in ("ao", "roughness", "metallic") if k in files for a in (f"--{k}", files[k])]
        args += ["--roughness-const", consts.get("roughness", 1.0), "--metallic-const", consts.get("metallic", 0.0)]
        out.append(("orm", args))
    return size, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=REPO/"build/starter-dds")
    ap.add_argument("--only", default="")
    ap.add_argument("--quality", default="quick", choices=("quick", "default"))
    ap.add_argument("--threads", type=int, default=2)
    ap.add_argument("--tools-dir", type=Path)
    args = ap.parse_args()
    manifest = json.loads((REPO/"assets/starter_materials.json").read_text(encoding="utf-8"))
    wanted = {n for n in args.only.split(",") if n}
    args.out.mkdir(parents=True, exist_ok=True)
    tool = find_tool("bobbin_texc", args.tools_dir)
    results, failures = [], 0
    for material in manifest["materials"]:
        if wanted and material["name"] not in wanted:
            continue
        for name, expected in material.get("sha256", {}).items():
            actual = hashlib.sha256((REPO/material["files"][name]).read_bytes()).hexdigest()
            if actual != expected:
                raise SystemExit(f"{material['name']}: {name} source hash differs from the acquisition record")
        size, todo = jobs(material)
        for role, extra in todo:
            target = args.out/f"{material['name']}_{role}.dds"
            try:
                report = run_tool([tool, "--role", role, *extra, "--max-size", size, "--quality", args.quality,
                                   "--threads", args.threads, "--decode-check", "--out", target], timeout=3600)
            except CompileError as error:
                print(f"{material['name']:<10} {role:<6} FAILED {error}")
                failures += 1
                continue
            validate_dds(target.read_bytes())
            check = report["decode_check"]
            if role == "normal":
                metric, ok = f"mean {check['mean_angle_deg']:.2f} deg p99 {check['p99_angle_deg']:.2f} deg", \
                    check["mean_angle_deg"] < NORMAL_MEAN_MAX_DEG
            else:
                metric, ok = f"PSNR {check['psnr_rgb_db']:.2f} dB ({check['space']})", check["psnr_rgb_db"] > PSNR_MIN_DB
            failures += not ok
            print(f"{material['name']:<10} {role:<6} fmt {report['format']:>2} {report['width']}x{report['height']} "
                  f"mips {report['mips']:>2} {report['bytes']:>8} B  {metric}  {'ok' if ok else 'FAIL'}  "
                  f"sha256 {report['sha256'][:16]}", flush=True)
            report.pop("sources", None)
            results.append(dict(report, material=material["name"], file=target.name, ok=ok))
    (args.out/"report.json").write_text(json.dumps({"quality": args.quality, "textures": results}, indent=1), encoding="utf-8", newline="\n")
    print(f"{len(results)} textures, {failures} failures")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
