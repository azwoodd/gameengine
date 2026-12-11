"""Read-only check of a third_party/checkouts tree against dependencies/lock.json.

Usage: python -B verify_checkouts.py <repo root with lock.json> <checkouts dir>
Uses the same tree digest as scripts/fetch_deps.py, but never writes: GIT_OPTIONAL_LOCKS=0 stops
`git status` refreshing the index, and nothing else is written.
"""
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")


def git(*args, cwd):
    return subprocess.run(["git", "-c", "core.longpaths=true", *args], cwd=cwd, check=True,
                          capture_output=True, text=True, timeout=600, env=env).stdout


root, checkouts = Path(sys.argv[1]), Path(sys.argv[2])
lock = json.loads((root/"dependencies/lock.json").read_text(encoding="utf-8"))
pins = json.loads((root/"dependencies/pins.json").read_text(encoding="utf-8"))
bad = 0
for entry in lock["entries"]:
    t = checkouts/entry["name"]
    if not t.exists():
        print(f"MISSING {entry['name']}")
        bad += 1
        continue
    head = git("rev-parse", "HEAD", cwd=t).strip()
    want = entry["resolved"].split("@")[1]
    listing = git("ls-tree", "-r", "HEAD", cwd=t)
    listing += git("submodule", "foreach", "--recursive", "--quiet", "echo \"$displaypath\"; git ls-tree -r HEAD", cwd=t)
    digest = hashlib.sha256(listing.encode()).hexdigest()
    dirty = git("status", "--porcelain", "--ignore-submodules=none", cwd=t).strip()
    ok = head == want and digest == entry["source_sha256"] and not dirty
    bad += not ok
    print(f"{'OK  ' if ok else 'FAIL'} {entry['name']:<14} head={head[:12]} digest={'match' if digest == entry['source_sha256'] else 'DIFF'}"
          f" status={'clean' if not dirty else 'DIRTY: ' + dirty.splitlines()[0]}")
names = {e["name"] for e in lock["entries"]}
for p in pins["entries"]:
    if p["name"] not in names:
        print(f"note: pinned but not locked: {p['name']}")
extra = sorted(d.name for d in checkouts.iterdir() if d.name not in names)
if extra:
    print("note: extra directories:", extra)
print("RESULT", "PASS" if not bad else f"FAIL ({bad})")
sys.exit(1 if bad else 0)
