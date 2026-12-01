"""Re-acquire the starter PBR source maps listed in assets/starter_materials.json and verify SHA-256.

Usage: python -B scripts/fetch_materials.py [--only NAME ...]
Source maps are not committed to git (size); this script restores them byte-identically.
"""
import argparse
import hashlib
import json
from pathlib import Path
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    args = ap.parse_args()
    manifest = json.loads((ROOT / "assets/starter_materials.json").read_text(encoding="utf-8"))
    bad = 0
    for m in manifest["materials"]:
        if args.only and m["name"] not in args.only:
            continue
        for role, url in (m.get("download_urls") or {}).items():
            target = ROOT / m["files"][role]
            want = m["sha256"][role]
            if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == want:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            for attempt in range(3):
                try:
                    # Poly Haven refuses Python's default User-Agent (403); a generic client name is enough.
                    req = urllib.request.Request(url, headers={"User-Agent": "bobbin-mill-asset-fetch/1.0"})
                    with urllib.request.urlopen(req, timeout=120) as r:
                        data = r.read(64 << 20)
                    break
                except OSError as e:
                    print(f"retry {attempt + 1} {url}: {e}")
                    time.sleep(2 ** attempt)
            else:
                bad += 1
                continue
            got = hashlib.sha256(data).hexdigest()
            if got != want:
                print(f"DIGEST MISMATCH {m['name']} {role}: {got}")
                bad += 1
                continue
            target.write_bytes(data)
            print(f"ok {m['name']} {role}")
    raise SystemExit(1 if bad else 0)

if __name__ == "__main__":
    main()
