"""Repair a world's text files written in the Windows code page by V1.3 (defect U01), outside Blender.

    python -B scripts/repair_text_encoding.py WORLD_DIR [--dry-run]

Same checks and backups as WorldBuilder's Repair Text Encoding (blender_addon/services/text_repair.py)."""
import argparse
import importlib.util
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("text_repair", ROOT / "blender_addon/services/text_repair.py")
TR = importlib.util.module_from_spec(spec)
spec.loader.exec_module(TR)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("world")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    root = Path(a.world)
    found = TR.scan(root)
    if a.dry_run:
        for path, kind in found:
            print(f"{kind:10} {path.relative_to(root)}")
        print(f"{len(found)} file(s) need attention")
        return 0
    repaired, messages = TR.repair_all(root)
    for m in messages:
        print(m)
    print(f"repaired {repaired} of {len(found)}")
    return 0 if repaired == len(found) else 1


if __name__ == "__main__":
    sys.exit(main())
