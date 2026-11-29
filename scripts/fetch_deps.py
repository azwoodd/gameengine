"""Fetch pinned third-party sources into third_party/checkouts/ and write dependencies/lock.json.

Usage: python -B scripts/fetch_deps.py [--only NAME ...] [--record]
Each entry is cloned at its exact tag (depth 1, recursive submodules where pinned). The peeled tag
commit must equal the pinned commit; --record fills in a missing commit on first acquisition.
Nothing is fetched during CMake configure. Sources are never modified after checkout.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PINS = ROOT/"dependencies/pins.json"
LOCK = ROOT/"dependencies/lock.json"
CHECKOUTS = ROOT/"third_party/checkouts"

def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                          timeout=1800).stdout

def tree_digest(path):
    """SHA-256 over the recursive tree listing (mode, type, blob id, path) of HEAD and submodules."""
    listing = git("ls-tree", "-r", "HEAD", cwd=path)
    listing += git("submodule", "foreach", "--recursive", "--quiet",
                   "echo \"$displaypath\"; git ls-tree -r HEAD", cwd=path)
    return hashlib.sha256(listing.encode()).hexdigest()

def fetch(entry, record):
    target = CHECKOUTS/entry["name"]
    if not target.exists():
        CHECKOUTS.mkdir(parents=True, exist_ok=True)
        if entry["tag"] is None:  # commit-only pin (upstream publishes no tags)
            target.mkdir()
            git("init", "-q", cwd=target)
            git("fetch", "--depth", "1", entry["url"], entry["commit"], cwd=target)
            git("-c", "advice.detachedHead=false", "checkout", "-q", "FETCH_HEAD", cwd=target)
        else:
            args = ["clone", "--depth", "1", "--branch", entry["tag"], "-c", "advice.detachedHead=false"]
            if entry["submodules"]:
                args += ["--recurse-submodules", "--shallow-submodules", "-j", "2"]
            git(*args, entry["url"], str(target))
    head = git("rev-parse", "HEAD", cwd=target).strip()
    if entry["commit"] is None:
        if not record:
            raise SystemExit(f"{entry['name']}: no pinned commit; rerun with --record after review")
        entry["commit"] = head
    if head != entry["commit"]:
        raise SystemExit(f"{entry['name']}: HEAD {head} differs from pinned {entry['commit']}")
    if git("status", "--porcelain", cwd=target).strip():
        raise SystemExit(f"{entry['name']}: checkout has local modifications")
    subs = []
    if entry["submodules"]:
        for line in git("submodule", "status", "--recursive", cwd=target).splitlines():
            commit, path = line[1:].split()[:2]
            subs.append({"path": path, "commit": commit})
    return {"name": entry["name"], "source": entry["url"], "acquisition": "git",
            "resolved": f"{entry['tag'] or 'commit'}@{head}", "source_sha256": tree_digest(target),
            "submodules": subs, "licence": entry["licence"],
            "toolchain": "see docs/evidence/v1/toolchain.txt",
            "crt": "MSVC dynamic CRT (/MD) on Windows; system libstdc++ on Linux dev builds",
            "options": [], "clean_build_evidence": "docs/evidence/v1/", "fixture_evidence": "docs/evidence/v1/"}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--record", action="store_true")
    args = ap.parse_args()
    pins = json.loads(PINS.read_text())
    lock = json.loads(LOCK.read_text()) if LOCK.exists() else {"version": 1, "entries": []}
    locked = {e["name"]: e for e in lock["entries"]}
    for entry in pins["entries"]:
        if args.only and entry["name"] not in args.only:
            continue
        if sys.platform not in entry.get("platforms", [sys.platform]):
            print(f"skip {entry['name']} (platforms {entry['platforms']})")
            continue
        result = fetch(entry, args.record)
        previous = locked.get(entry["name"])
        if previous:
            result["options"] = previous["options"]
        locked[entry["name"]] = result
        print(f"ok {entry['name']} {result['resolved']} submodules={len(result['submodules'])}")
    if args.record:
        PINS.write_text(json.dumps(pins, indent=2) + "\n")
    lock["entries"] = [locked[e["name"]] for e in pins["entries"] if e["name"] in locked]
    LOCK.write_text(json.dumps(lock, indent=2) + "\n")

if __name__ == "__main__":
    main()
