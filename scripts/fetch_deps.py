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

# Windows: some pinned trees (SPIRV-Cross under DiligentCore) contain paths longer than MAX_PATH. Enable
# core.longpaths for these git invocations only (inherited by submodule clones via GIT_CONFIG_PARAMETERS);
# the user's global git configuration is never changed (V1.2 Windows correction W06).
GIT_PREFIX = ["git", "-c", "core.longpaths=true"] if sys.platform == "win32" else ["git"]

def git(*args, cwd=None):
    return subprocess.run([*GIT_PREFIX, *args], cwd=cwd, check=True, capture_output=True, text=True,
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
        hint = ""
        if sys.platform == "win32":
            hint = (" (files missing after a clone on Windows usually mean paths over 260 characters were not"
                    " restored: delete the checkout and rerun this script, which enables core.longpaths for its"
                    " own git calls, or use a shorter source path; see release_kit/BUILD_WINDOWS.md)")
        raise SystemExit(f"{entry['name']}: checkout has local modifications or missing files{hint}")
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
    pins = json.loads(PINS.read_text(encoding="utf-8"))
    lock = json.loads(LOCK.read_text(encoding="utf-8")) if LOCK.exists() else {"version": 1, "entries": []}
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
            if previous.get("source_sha256") != result["source_sha256"] and not args.record:
                raise SystemExit(f"{entry['name']}: tree digest {result['source_sha256']} differs from "
                                 f"locked {previous.get('source_sha256')}; review and rerun with --record")
            # Keep the reviewed, hand-recorded fields (build options, toolchain and evidence notes);
            # a verification run must not rewrite them (V1.2 Windows correction W07).
            for key in ("options", "toolchain", "crt", "clean_build_evidence", "fixture_evidence"):
                if key in previous:
                    result[key] = previous[key]
        locked[entry["name"]] = result
        print(f"ok {entry['name']} {result['resolved']} submodules={len(result['submodules'])}")
    if args.record:
        PINS.write_text(json.dumps(pins, indent=2) + "\n", encoding="utf-8", newline="\n")
    lock["entries"] = [locked[e["name"]] for e in pins["entries"] if e["name"] in locked]
    LOCK.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8", newline="\n")

if __name__ == "__main__":
    main()
