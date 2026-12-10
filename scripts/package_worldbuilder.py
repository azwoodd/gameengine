"""Build dist/WorldBuilder_V1.4.zip from blender_addon/ and print its SHA-256.

    python3 scripts/package_worldbuilder.py [--blender PATH] [--output dist/WorldBuilder_V1.4.zip] [--no-blender]

With a Blender executable (--blender or $BLENDER) the archive is built with `blender --command extension build`
and checked with `blender --command extension validate`. Without one, zipfile writes the same layout (extension
root = ZIP root, identical exclusions). Either way the archive layout is verified before the hash is printed."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "blender_addon"
REQUIRED = ("blender_manifest.toml", "__init__.py", "README.md", "LICENSES/GPL-3.0-or-later.txt",
            "operators/__init__.py", "panels/__init__.py", "properties/__init__.py", "services/__init__.py",
            "schemas/source.v2.schema.json", "textures/window/living.png", "textures/window/template.png")


def excluded(rel):
    parts = rel.split("/")
    return any(p == "__pycache__" or p.startswith(".") for p in parts) or rel.endswith(".pyc")


def zip_fallback(output):
    files = sorted(p for p in SOURCE.rglob("*") if p.is_file() and not excluded(p.relative_to(SOURCE).as_posix()))
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as z:
        for path in files:
            info = zipfile.ZipInfo(path.relative_to(SOURCE).as_posix(), date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, path.read_bytes())


def run(command):
    print("$", " ".join(str(c) for c in command), flush=True)
    proc = subprocess.run([str(c) for c in command], capture_output=True, text=True, timeout=600)
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    if proc.returncode:
        raise SystemExit(f"command failed with exit {proc.returncode}")


def verify(output, manifest):
    with zipfile.ZipFile(output) as z:
        names = set(z.namelist())
        missing = [r for r in REQUIRED if r not in names]
        if missing:
            raise SystemExit(f"archive is missing {missing}")
        bad = [n for n in names if excluded(n)]
        if bad:
            raise SystemExit(f"archive contains excluded files {bad[:5]}")
        packed = tomllib.loads(z.read("blender_manifest.toml").decode())
        if packed["id"] != manifest["id"] or packed["version"] != manifest["version"]:
            raise SystemExit("packed manifest differs from blender_addon/blender_manifest.toml")
        return sorted(names)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--blender", default=os.environ.get("BLENDER"))
    p.add_argument("--output", type=Path, default=ROOT / "dist" / "WorldBuilder_V1.4.zip")
    p.add_argument("--no-blender", action="store_true", help="always use the zipfile fallback")
    a = p.parse_args()
    manifest = tomllib.loads((SOURCE / "blender_manifest.toml").read_text(encoding="utf-8"))
    a.output.parent.mkdir(parents=True, exist_ok=True)
    if a.output.exists():
        a.output.unlink()
    if a.blender and not a.no_blender:
        run([a.blender, "--factory-startup", "--command", "extension", "build", "--source-dir", SOURCE,
             "--output-filepath", a.output])
        run([a.blender, "--factory-startup", "--command", "extension", "validate", a.output])
        method = "blender --command extension build + validate"
    else:
        zip_fallback(a.output)
        method = "zipfile fallback (no Blender given)"
    names = verify(a.output, manifest)
    digest = hashlib.sha256(a.output.read_bytes()).hexdigest()
    print(f"{len(names)} files, layout verified ({method})")
    print(f"{manifest['id']} {manifest['version']}")
    print(f"SHA-256 {digest}  {a.output}")


if __name__ == "__main__":
    main()
