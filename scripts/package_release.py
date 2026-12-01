"""Assemble the G7 release archives.

    python -B scripts/package_release.py [--bin-dir build/mingw/engine] [--out release]

Produces <out>/Engine_V1.0.zip (layout per docs/RELEASE_REQUIREMENTS.md) and copies
dist/WorldBuilder_V1.0.zip next to it, then writes <out>/SHA256SUMS.txt. Every file in the Engine
archive is listed with its SHA-256 in Engine_V1.0/release_manifest.json. Nothing outside the
repository, no caches, credentials or raw GIS downloads are included.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
TP = ROOT / "third_party/checkouts"

THIRD_PARTY_LICENCES = {
    "DiligentCore": ["License.txt", "LICENSE"],
    "SDL": ["LICENSE.txt"],
    "JoltPhysics": ["LICENSE"],
    "ozz-animation": ["LICENSE.md", "LICENSE"],
    "imgui": ["LICENSE.txt"],
    "json": ["LICENSE.MIT"],
    "meshoptimizer": ["LICENSE.md"],
    "DirectXTex": ["LICENSE"],
    "stb": ["LICENSE"],
}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def copy(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)


def copy_tree(src, dst, skip=()):
    for p in sorted(src.rglob("*")):
        if p.is_file() and not any(s in p.parts for s in skip):
            copy(p, dst / p.relative_to(src))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin-dir", default=str(ROOT / "build/mingw/engine"))
    ap.add_argument("--tools-bin", default=str(ROOT / "build/mingw-tools"))
    ap.add_argument("--out", default=str(ROOT / "release"))
    ap.add_argument("--status", default=str(ROOT / "docs/IMPLEMENTATION_STATUS.md"))
    ap.add_argument("--version", default="1.1")
    args = ap.parse_args()
    out = Path(args.out)
    stage = out / "stage" / f"Engine_V{args.version}"
    if stage.parent.exists():
        shutil.rmtree(stage.parent)
    stage.mkdir(parents=True)

    # Launchers and binaries.
    for name in ("Launch_Game.cmd", "Launch_Synthetic_City.cmd"):
        copy(ROOT / "release_kit" / name, stage / name)
    if (ROOT / "release_kit/WINDOWS_VALIDATION.md").exists():
        copy(ROOT / "release_kit/WINDOWS_VALIDATION.md", stage / "WINDOWS_VALIDATION.md")
    if (ROOT / "scripts/windows").exists():
        copy_tree(ROOT / "scripts/windows", stage / "tools/scripts/windows")
    bins = Path(args.bin_dir)
    for exe in ("BobbinMill.exe", "bobbin_probe.exe", "runtime_tests.exe"):
        if not (bins / exe).exists():
            sys.exit(f"missing {bins / exe}: build the Windows binaries first")
        copy(bins / exe, stage / "bin" / exe)
    tools_bin = Path(args.tools_bin)
    for exe in ("bobbin_meshtool.exe", "bobbin_texc.exe"):
        if (tools_bin / exe).exists():
            copy(tools_bin / exe, stage / "tools" / "bin" / exe)

    # Tools (pure Python compiler, revision store, geographic worker, guard) and schemas.
    copy_tree(ROOT / "tools/assetc", stage / "tools/assetc", skip=("__pycache__",))
    copy_tree(ROOT / "geo_worker", stage / "tools/geo_worker", skip=("__pycache__",))
    for s in ("guard.py", "guard_selftest.py", "guard_audit.py", "fetch_materials.py", "run_routes.py",
              "backend_bakeoff.ps1", "summarize_bakeoff.py"):
        copy(ROOT / "scripts" / s, stage / "tools/scripts" / s)
    copy_tree(ROOT / "schemas", stage / "tools/schemas")
    copy_tree(ROOT / "data", stage / "data", skip=("cache",))
    # Root-level layout used by WorldBuilder's "engine location" and the original bake-off script
    # (V1.1 validation finding 3/4): geo_worker/, assets/starter_materials.json, benchmarks/, scripts/guard*.py.
    copy_tree(ROOT / "geo_worker", stage / "geo_worker", skip=("__pycache__",))
    copy(ROOT / "assets/starter_materials.json", stage / "assets/starter_materials.json")
    copy_tree(ROOT / "benchmarks", stage / "benchmarks", skip=("results",))
    for s_ in ("guard.py", "guard_selftest.py", "guard_audit.py", "backend_bakeoff.ps1", "summarize_bakeoff.py", "fetch_materials.py"):
        copy(ROOT / "scripts" / s_, stage / "scripts" / s_)
    copy_tree(ROOT / "schemas", stage / "schemas")
    copy_tree(ROOT / "tools/assetc", stage / "tools/assetc", skip=("__pycache__",))

    # Worlds: compiled stores plus provenance (raw GIS downloads are not redistributed).
    for world in ("castlefield", "synthetic"):
        wsrc = ROOT / "worlds" / world
        if not (wsrc / "store/active").exists():
            sys.exit(f"worlds/{world}/store has no active revision; publish it first")
        # Editable source for WorldBuilder (git-tracked parts; textures are restored by fetch_materials.py
        # + geo_worker/assemble.py, see docs).
        tracked = subprocess.run(["git", "ls-files", f"worlds/{world}/source"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.split()
        for t in tracked:
            copy(ROOT / t, stage / t)
        for f in ("world.json", "provenance.json", "geo.json", "README.md"):
            if (wsrc / f).exists():
                copy(wsrc / f, stage / "worlds" / world / f)
        active = (wsrc / "store/active").read_text(encoding="utf-8").strip()
        copy(wsrc / "store/active", stage / "worlds" / world / "store/active")
        # Only the active revision chain and the objects it references.
        index = json.loads((wsrc / "store/revisions" / active).read_text(encoding="utf-8"))
        copy(wsrc / "store/revisions" / active, stage / "worlds" / world / "store/revisions" / active)
        objects = set()
        for a in index["assets"].values():
            if isinstance(a, str):
                objects.add(a)
            else:
                objects.add(a["mesh"])
                if a.get("collision"):
                    objects.add(a["collision"])
        for m in index.get("materials", {}).values():
            objects.update(t for t in m["textures"].values() if t)
        for o in sorted(objects):
            copy(wsrc / "store/objects" / o, stage / "worlds" / world / "store/objects" / o)

    # Source snapshot of the exact commit (reproducible build setup; third-party sources are fetched
    # by scripts/fetch_deps.py from the pinned lock).
    commit = git("rev-parse", "HEAD")
    src_zip = out / "stage" / "source.zip"
    subprocess.run(["git", "archive", "--format=zip", "-o", str(src_zip), "--prefix=source/", "HEAD"], cwd=ROOT, check=True)
    with zipfile.ZipFile(src_zip) as z:
        z.extractall(stage)
    src_zip.unlink()

    # Documentation, evidence and licences.
    for name in ("QUICKSTART_WINDOWS.md", "CONTROLS.md", "BUILD_WINDOWS.md"):
        copy(ROOT / "release_kit" / name, stage / "docs" / name)
    for d in ("V1.1_AUDIT_CORRECTIONS.md", "RELEASE_REPORT_V1.1.md", "IMPLEMENTATION_STATUS.md", "KNOWN_LIMITATIONS.md", "IMPLEMENTATION_GATES.md", "ASSET_CONTRACT_V1.md",
              "TOOLS_V1.md", "WORLDBUILDER_V1.md", "CASTLEFIELD_DATA.md", "SYNTHETIC_WORLD.md", "WAREHOUSE_INTERIOR.md",
              "REQUIREMENTS_TRACEABILITY.md"):
        if (ROOT / "docs" / d).exists():
            copy(ROOT / "docs" / d, stage / "docs" / d)
    copy(ROOT / "docs/decisions/REGISTER.md", stage / "docs/DECISIONS.md")
    copy_tree(ROOT / "docs/evidence/v1", stage / "tests/evidence/v1.0-historical")
    if (ROOT / "docs/evidence/v1.1").exists():
        copy_tree(ROOT / "docs/evidence/v1.1", stage / "tests/evidence/v1.1")
    copy_tree(ROOT / "tests/routes", stage / "tests/routes")
    copy_tree(ROOT / "benchmarks", stage / "tests/benchmarks", skip=("results",))
    lic = stage / "LICENSES"
    for dep, names in THIRD_PARTY_LICENCES.items():
        for n in names:
            if (TP / dep / n).exists():
                copy(TP / dep / n, lic / "third_party" / f"{dep}-{n}")
                break
    for sub in sorted((TP / "DiligentCore/ThirdParty").iterdir()) if (TP / "DiligentCore/ThirdParty").exists() else []:
        for n in ("LICENSE", "LICENSE.txt", "LICENSE.md", "License.txt"):
            if (sub / n).exists():
                copy(sub / n, lic / "third_party" / f"DiligentCore-ThirdParty-{sub.name}-{n}")
                break
    copy(ROOT / "release_kit/NOTICE.md", lic / "NOTICE.md")
    copy(ROOT / "assets/starter_materials.json", lic / "materials/starter_materials.json")
    for w in ("castlefield",):
        if (ROOT / "worlds" / w / "provenance.json").exists():
            copy(ROOT / "worlds" / w / "provenance.json", lic / "data" / f"{w}-provenance.json")

    # Manifest with every file's digest.
    files = []
    for p in sorted(stage.rglob("*")):
        if p.is_file():
            files.append({"path": p.relative_to(stage).as_posix(), "bytes": p.stat().st_size, "sha256": sha256(p)})
    status = json.loads((ROOT / "release_kit/status.json").read_text(encoding="utf-8")) if (ROOT / "release_kit/status.json").exists() else {}
    manifest = {"product": "Bobbin Mill", "version": f"{args.version}.0-preview", "commit": commit,
                "built_with": "x86_64-w64-mingw32 GCC 13 (posix), static; Diligent Vulkan backend",
                "worlds": {w: (ROOT / "worlds" / w / "store/active").read_text(encoding="utf-8").strip() for w in ("castlefield", "synthetic")},
                "status": status, "files": files}
    (stage / "release_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")

    engine_zip = out / f"Engine_V{args.version}.zip"
    if engine_zip.exists():
        engine_zip.unlink()
    with zipfile.ZipFile(engine_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(stage.rglob("*")):
            if p.is_file():
                z.write(p, Path(f"Engine_V{args.version}") / p.relative_to(stage))
    wb = ROOT / f"dist/WorldBuilder_V{args.version}.zip"
    if wb.exists():
        shutil.copy2(wb, out / f"WorldBuilder_V{args.version}.zip")
    else:
        print(f"warning: {wb} missing; build it with scripts/package_worldbuilder.py")
    with zipfile.ZipFile(engine_zip) as z:
        bad = z.testzip()
        if bad:
            sys.exit(f"corrupt member {bad}")
    sums = [f"{sha256(p)}  {p.name}" for p in sorted(out.glob("*.zip"))]
    (out / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8", newline="\n")
    shutil.rmtree(out / "stage")
    print("\n".join(sums))
    print(f"files in Engine archive: {len(files)}; commit {commit}")


if __name__ == "__main__":
    main()
