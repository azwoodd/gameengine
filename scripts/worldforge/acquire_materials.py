"""Acquire the starter material textures (P-005, owner-approved 2026-12-11) without touching the source checkout.

For every material in assets/starter_materials.json that names texture files and has a provider_record.json,
each file is verified against the size and MD5 in that record, then taken from (in order):
  1. the worktree itself (already present and valid),
  2. a reference checkout (--reference, read only: files are copied out, never written there),
  3. the URL in the provider record, if --download is given and the host is dl.polyhaven.org (Poly Haven, CC0).
Downloads go to a staging folder first (--staging) and are copied into the worktree only after verification.
A file that cannot be verified is never installed. Writes a JSON report (--report).

  python -B scripts/worldforge/acquire_materials.py --reference <V1.4>/assets/materials \
      --staging D:/WorldForge/downloads/materials --download --report D:/WorldForge/logs/materials.json
"""
import argparse
import hashlib
import json
import shutil
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OFFICIAL_HOST = "dl.polyhaven.org"


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def expected_files(record):
    """filename -> (size, md5, url) for every 2k file listed in a Poly Haven provider record."""
    out = {}
    for maps in record.get("files_2k", {}).values():
        for entry in maps.values():
            url = entry.get("url", "")
            if url:
                out[Path(urllib.parse.urlparse(url).path).name] = (int(entry["size"]), entry["md5"], url)
    return out


def valid(path, size, digest):
    return path.is_file() and path.stat().st_size == size and md5(path) == digest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reference", type=Path, help="read-only materials folder of another checkout")
    ap.add_argument("--staging", type=Path, required=True)
    ap.add_argument("--download", action="store_true")
    ap.add_argument("--report", type=Path, required=True)
    a = ap.parse_args()

    starter = json.loads((ROOT / "assets/starter_materials.json").read_text(encoding="utf-8"))["materials"]
    report = {"materials": [], "downloaded_bytes": 0, "copied_bytes": 0, "failures": []}
    for m in starter:
        files = [f for f in (m.get("files") or {}).values() if f]
        if not files:
            continue
        name = m["name"]
        rec_path = ROOT / "assets/materials" / name / "provider_record.json"
        entry = {"name": name, "licence": m.get("licence") or m.get("license"), "files": []}
        report["materials"].append(entry)
        if not rec_path.is_file():
            entry["status"] = "no provider record in this worktree: skipped (not verifiable)"
            continue
        record = json.loads(rec_path.read_text(encoding="utf-8"))
        entry["asset"] = record.get("info", {}).get("name")
        exp = expected_files(record)
        for rel in files:
            dst = ROOT / rel
            fname = dst.name
            item = {"file": rel}
            entry["files"].append(item)
            if fname not in exp:
                item["status"] = "FAIL: not listed in the provider record"
                report["failures"].append(rel)
                continue
            size, digest, url = exp[fname]
            item.update(size=size, md5=digest, url=url)
            if valid(dst, size, digest):
                item["source"] = "present"
                continue
            ref = a.reference / name / fname if a.reference else None
            if ref is not None and valid(ref, size, digest):
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ref, dst)  # reads the reference only
                item["source"] = f"copied from {ref}"
                report["copied_bytes"] += size
            elif a.download and urllib.parse.urlparse(url).hostname == OFFICIAL_HOST:
                stage = a.staging / name / fname
                stage.parent.mkdir(parents=True, exist_ok=True)
                if not valid(stage, size, digest):
                    req = urllib.request.Request(url, headers={"User-Agent": "material-fetch/1.0"})
                    with urllib.request.urlopen(req, timeout=120) as r, open(stage, "wb") as f:
                        shutil.copyfileobj(r, f, 1 << 20)
                    report["downloaded_bytes"] += stage.stat().st_size
                if not valid(stage, size, digest):
                    item["status"] = "FAIL: download does not match the record"
                    report["failures"].append(rel)
                    continue
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(stage, dst)
                item["source"] = f"downloaded from {url}"
            else:
                item["status"] = "FAIL: not available"
                report["failures"].append(rel)
                continue
            if not valid(dst, size, digest):
                item["status"] = "FAIL: installed copy does not verify"
                report["failures"].append(rel)
            else:
                item["status"] = "OK"
        print(f"{name}: " + ", ".join(i.get("source", i.get("status", "?")).split(" from ")[0] for i in entry["files"]))
    a.report.parent.mkdir(parents=True, exist_ok=True)
    a.report.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(f"copied {report['copied_bytes']} B, downloaded {report['downloaded_bytes']} B, failures {len(report['failures'])}")
    return 1 if report["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
