"""Ayse Asset & Motion Collector (Free World / Ayse Engine development tool; never part of the game runtime).

  python collect.py [--root D:\\Downloads\\AyseMotionLibrary] COMMAND [options]

  init                      create the folder layout and config (safe to repeat)
  status                    storage budget, sources and what is on disk
  scan                      inventory the library and the local tools (Blender, MPFB, Python)
  plan [--profile P]        what a profile would fetch and expand, checked against the budget; writes nothing big
  download --profile P      fetch the profile's files (resumable; --source ID for one source; --dry-run)
  verify                    re-hash every downloaded file against the catalogue; pick up manual drop-ins
  extract --source ID       selective, budgeted extraction into intermediate/
  process --source ID       BVH to bobbin_humanoid_v1 clips with QA into processed/motions/ (no game changes)
  report                    reports/collector-report.md and .json, THIRD_PARTY_NOTICES.md
  clean [--apply]           list (default) or delete the collector's own leftovers: stale .part files

Profiles: essential, survival, social. Limits: a 30 GB cap on everything the collector owns and a 70 GB
free-space floor on the drive (both decimal GB, both checked before every write; config/collector.json)."""
import argparse
import fnmatch
import json
import os
import shutil
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import archive  # noqa: E402
import fetch  # noqa: E402
import ledger as ledger_mod  # noqa: E402

DEFAULT_ROOT = Path(os.environ.get("AYSE_LIBRARY", r"D:\Downloads\AyseMotionLibrary"))
LAYOUT = ["config", "catalogue", "licences", "raw/motion", "raw/humans", "raw/face", "raw/tools", "captures/sessions",
          "intermediate", "processed/humans", "processed/motions", "processed/facial", "processed/cinematics",
          "previews", "runtime_staging", "reports", "logs", "temp"]
DEFAULT_CONFIG = {"version": 1, "cap_bytes": ledger_mod.DEFAULT_CAP, "floor_bytes": ledger_mod.DEFAULT_FLOOR,
                  "machine_limit_percent": 85, "download_workers": 1, "processing_workers": 1,
                  "extra_owned_paths": [], "user_agent": fetch.USER_AGENT}


class Library:
    def __init__(self, root):
        self.root = Path(root)
        self.log_path = self.root / "logs" / f"collector-{time.strftime('%Y%m%d')}.log"

    # -- plumbing ------------------------------------------------------------------------------------------
    def log(self, msg):
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        print(line, flush=True)
        if self.log_path.parent.exists():
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    def config(self):
        path = self.root / "config" / "collector.json"
        cfg = dict(DEFAULT_CONFIG)
        if path.exists():
            cfg.update(json.loads(path.read_text(encoding="utf-8")))
        return cfg

    def registry(self):
        path = self.root / "config" / "sources.json"
        return json.loads((path if path.exists() else HERE / "sources.json").read_text(encoding="utf-8"))

    def ledger(self):
        cfg = self.config()
        return ledger_mod.Ledger(self.root, cfg["cap_bytes"], cfg["floor_bytes"], cfg.get("extra_owned_paths", []))

    def catalogue(self):
        path = self.root / "catalogue" / "assets.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def save_catalogue(self, cat):
        """Replace the whole catalogue (init and tests). Commands use merge_catalogue."""
        with ledger_mod.file_lock(self.root / "catalogue" / "assets.lock"):
            self._write_json(self.root / "catalogue" / "assets.json", cat)

    def merge_catalogue(self, updates):
        """Write these records into the catalogue, re-reading it under a lock first, so commands running side by side
        (a long download and an extraction) never undo each other's records. (A download that loaded the catalogue
        before an extraction once saved its stale copy over the extraction's records.)"""
        with ledger_mod.file_lock(self.root / "catalogue" / "assets.lock"):
            cat = self.catalogue()
            cat.update(updates)
            self._write_json(self.root / "catalogue" / "assets.json", cat)
        return cat

    @staticmethod
    def _write_json(path, doc):
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.partial")
        tmp.write_text(json.dumps(doc, indent=1, sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)

    def redirect_temp(self):
        temp = self.root / "temp"
        temp.mkdir(parents=True, exist_ok=True)
        for key in ("TEMP", "TMP", "TMPDIR", "PIP_CACHE_DIR", "HF_HOME", "XDG_CACHE_HOME"):
            os.environ[key] = str(temp / key.lower()) if key not in ("TEMP", "TMP", "TMPDIR") else str(temp)
        os.environ["PIP_NO_CACHE_DIR"] = "1"

    # -- sources -------------------------------------------------------------------------------------------
    def sources(self, profile=None, source_id=None):
        reg = self.registry()
        out = []
        for s in reg["sources"]:
            if source_id and s["id"] != source_id:
                continue
            if profile and profile not in s.get("profiles", []):
                continue
            out.append(s)
        return reg, out

    def licence_ok(self, reg, src):
        lic = reg["licences"].get(src.get("licence", "unknown"), reg["licences"]["unknown"])
        ok = lic["commercial_runtime_ok"] and src.get("review_status") in ("approved_source", "approved_runtime_only")
        return ok, lic

    def resolve_files(self, src):
        """The source's file list; a github_dir is listed through the GitHub contents API (cached a day)."""
        files = list(src.get("files", []))
        gd = src.get("github_dir")
        if not gd:
            return files
        cache = self.root / "catalogue" / f"index-{src['id']}.json"
        if cache.exists() and time.time() - cache.stat().st_mtime < 86400:
            listing = json.loads(cache.read_text(encoding="utf-8"))
        else:
            url = f"https://api.github.com/repos/{gd['repo']}/contents/{gd['path']}?ref={gd['ref']}"
            req = urllib.request.Request(url, headers={"User-Agent": fetch.USER_AGENT, "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(req, timeout=60) as r:
                listing = json.loads(r.read())
            cache.write_text(json.dumps(listing), encoding="utf-8")
        chosen, total = [], 0
        for e in listing:
            if e.get("type") != "file" or not any(fnmatch.fnmatch(e["name"], pat) for pat in gd["include"]):
                continue
            if len(chosen) >= gd["max_files"] or total + e["size"] > gd["max_bytes"]:
                break
            chosen.append({"name": e["name"], "url": f"https://raw.githubusercontent.com/{gd['repo']}/{gd['ref']}/{gd['path']}/{e['name']}",
                           "size": e["size"], "kind": e["name"].rsplit(".", 1)[-1].lower(), "git_blob": e.get("sha")})
            total += e["size"]
        return files + chosen

    def raw_dir(self, src):
        return self.root / "raw" / "motion" / src["id"]

    # -- commands ------------------------------------------------------------------------------------------
    def init(self):
        for d in LAYOUT:
            (self.root / d).mkdir(parents=True, exist_ok=True)
        cfg = self.root / "config" / "collector.json"
        if not cfg.exists():
            cfg.write_text(json.dumps(DEFAULT_CONFIG, indent=1), encoding="utf-8")
        reg = self.root / "config" / "sources.json"
        if not reg.exists():
            shutil.copy2(HERE / "sources.json", reg)
        elif reg.read_bytes() != (HERE / "sources.json").read_bytes():
            self.log("config/sources.json differs from the tool's registry; the config copy is used. "
                     "Delete it and run init to take the tool's version.")
        st = self.ledger().status()
        self.log(f"library ready at {self.root}; owned {st['owned_bytes'] / 1e9:.3f} GB, D: free {st['free_bytes'] / 1e9:.1f} GB")

    def status(self):
        st = self.ledger().status()
        cat = self.catalogue()
        reg, srcs = self.sources()
        print(f"Root {self.root}")
        print(f"  owned {st['owned_bytes'] / 1e9:.3f} GB of {st['cap_bytes'] / 1e9:.0f} GB cap; reserved {st['reserved_bytes'] / 1e9:.3f} GB;"
              f" peak {st['peak_bytes'] / 1e9:.3f} GB")
        print(f"  drive free {st['free_bytes'] / 1e9:.1f} GB (floor {st['floor_bytes'] / 1e9:.0f} GB); headroom {st['headroom_bytes'] / 1e9:.2f} GB")
        for s in srcs:
            have = [k for k, v in cat.items() if v.get("source_id") == s["id"]]
            ok, lic = self.licence_ok(reg, s)
            flag = "ok" if ok else lic["class"]
            print(f"  {s['id']:<20} {s.get('review_status', ''):<22} {flag:<22} files on disk {len(have)}")
        return st

    def scan(self):
        found = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "python": sys.version.split()[0], "tools": {}}
        for name, path in {"blender": r"C:\Program Files\Blender Foundation\Blender 5.3\blender.exe",
                           "mpfb_profile": r"D:\WorldForge\Factory\profile",
                           "character_factory": r"D:\WorldForge\Factory\Tools\bobbinmill_character_factory",
                           "opensew": r"D:\WorldForge\Factory\Tools\opensew-2-main",
                           "character_textures": r"D:\Downloads\CharacterTextures"}.items():
            found["tools"][name] = {"path": path, "exists": Path(path).exists()}
        inv, total = {}, 0
        for p in sorted(self.root.rglob("*")):
            if p.is_file() and not ledger_mod.is_link(p):
                top = p.relative_to(self.root).parts[0]
                inv[top] = inv.get(top, 0) + p.stat().st_size
                total += p.stat().st_size
        found["library_bytes_by_folder"] = inv
        found["library_bytes"] = total
        found["budget"] = self.ledger().status()
        out = self.root / "reports" / "scan.json"
        out.write_text(json.dumps(found, indent=1), encoding="utf-8")
        self.log(f"scan: library {total / 1e9:.3f} GB; written {out}")
        return found

    def plan(self, profile):
        reg, srcs = self.sources(profile=profile)
        st = self.ledger().status()
        rows, total = [], 0
        cat = self.catalogue()
        for s in srcs:
            ok, lic = self.licence_ok(reg, s)
            if not ok:
                rows.append({"source": s["id"], "skipped": f"licence {lic['class']} / {s.get('review_status')}"})
                continue
            if s.get("manual"):
                rows.append({"source": s["id"], "manual": s["manual"]["steps"]})
                continue
            for f in self.resolve_files(s):
                dest = self.raw_dir(s) / f["name"]
                done = str(dest.relative_to(self.root)) in cat and dest.exists()
                need = 0 if done else f["size"]
                total += need
                rows.append({"source": s["id"], "file": f["name"], "bytes": f["size"], "have": done})
        fits = total <= st["headroom_bytes"]
        doc = {"profile": profile, "download_bytes": total, "headroom_bytes": st["headroom_bytes"], "fits": fits,
               "rows": rows, "note": "Extraction is budgeted separately, member by member, before it runs."}
        (self.root / "reports" / f"plan-{profile}.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
        self.log(f"plan {profile}: {total / 1e9:.3f} GB to fetch, headroom {st['headroom_bytes'] / 1e9:.2f} GB -> "
                 f"{'fits' if fits else 'DOES NOT FIT'}")
        for r in rows:
            if "manual" in r:
                self.log(f"  manual: {r['source']}: {r['manual']}")
            elif "skipped" in r:
                self.log(f"  skipped: {r['source']}: {r['skipped']}")
        return doc

    def download(self, profile, source_id=None, dry_run=False):
        reg, srcs = self.sources(profile=profile, source_id=source_id)
        led = self.ledger()
        cat = self.catalogue()
        failures = []
        for s in srcs:
            ok, lic = self.licence_ok(reg, s)
            if not ok or s.get("manual"):
                continue
            self.write_licence(reg, s)
            for f in self.resolve_files(s):
                dest = self.raw_dir(s) / f["name"]
                key = str(dest.relative_to(self.root))
                if key in cat and dest.exists() and dest.stat().st_size == cat[key]["bytes"]:
                    continue
                if dry_run:
                    self.log(f"  would fetch {s['id']}/{f['name']} ({f['size'] / 1e6:.1f} MB) from {f['url']}")
                    continue
                self.log(f"fetch {s['id']}/{f['name']} ({f['size'] / 1e6:.1f} MB)")
                try:
                    with led.reserve(f["size"], f"download {f['name']}"):
                        rec = fetch.download(f["url"], dest, f["kind"], expected_size=f["size"],
                                             checksum=f.get("checksum"), ledger=led, log=self.log)
                except (fetch.FetchError, ledger_mod.BudgetError, OSError) as e:
                    self.log(f"  FAILED {f['name']}: {e}")
                    failures.append({"file": f["name"], "error": str(e)})
                    if isinstance(e, ledger_mod.BudgetError):
                        break
                    continue
                if f.get("etag") and rec["etag"] and rec["etag"] != f["etag"]:
                    self.log(f"  note: {f['name']} ETag {rec['etag']} differs from the registry's {f['etag']} (re-published?)")
                cat[key] = dict(rec, source_id=s["id"], asset_id=f"{s['id']}/{f['name']}", licence_id=s["licence"],
                                licence_url=lic["url"], terms_url=s.get("terms_url"), author=s.get("publisher"),
                                attribution=s.get("attribution"), commercial_runtime_ok=lic["commercial_runtime_ok"],
                                open_sdk_ok=lic["open_sdk_ok"], review_status=s.get("review_status"), format=f["kind"],
                                skeleton_id=s.get("skeleton"), git_blob=f.get("git_blob"), quality_status="unprocessed")
                self.merge_catalogue({key: cat[key]})
                self.log(f"  ok {f['name']} sha256 {rec['sha256'][:16]}...")
        return failures

    def write_licence(self, reg, s):
        lic = reg["licences"][s["licence"]]
        path = self.root / "licences" / f"{s['id']}.md"
        path.write_text(f"# {s['title']}\n\nPublisher: {s.get('publisher', '')}\nSource: {s.get('homepage', '')}\n"
                        f"Terms read from: {s.get('terms_url', '')} on {reg.get('verified')}\n\nLicence: {lic['name']} ({lic['url']})\n"
                        f"Class: {lic['class']}; commercial runtime use: {lic['commercial_runtime_ok']}; public SDK / raw "
                        f"redistribution: {lic['open_sdk_ok']}\nObligations: {lic['obligations']}\n\nAttribution to use:\n"
                        f"{s.get('attribution', '')}\n" + (f"\nNote: {s['note']}\n" if s.get("note") else ""), encoding="utf-8")

    def verify(self):
        cat = self.catalogue()
        bad = []
        for key, rec in sorted(cat.items()):
            p = self.root / key
            if not p.exists():
                bad.append((key, "missing"))
                continue
            got = fetch.digest(p)
            if got != rec["sha256"]:
                bad.append((key, "hash differs"))
        reg, srcs = self.sources()
        added = {}
        for s in srcs:
            if not s.get("manual"):
                continue
            d = self.raw_dir(s)
            for p in sorted(d.glob("*")) if d.exists() else []:
                key = str(p.relative_to(self.root))
                if p.is_file() and key not in cat and not p.name.endswith((".part", ".json")):
                    fetch.sniff(p, "zip" if p.suffix.lower() == ".zip" else "txt")
                    ok, lic = self.licence_ok(reg, s)
                    cat[key] = {"bytes": p.stat().st_size, "sha256": fetch.digest(p), "source_id": s["id"],
                                "asset_id": f"{s['id']}/{p.name}", "licence_id": s["licence"], "licence_url": lic["url"],
                                "attribution": s.get("attribution"), "commercial_runtime_ok": lic["commercial_runtime_ok"],
                                "open_sdk_ok": lic["open_sdk_ok"], "review_status": s.get("review_status"),
                                "downloaded_at": "manual", "format": p.suffix.lstrip(".").lower(), "quality_status": "unprocessed"}
                    added[key] = cat[key]
                    self.log(f"verify: recorded manual file {key}")
                    self.write_licence(reg, s)
        if added:
            self.merge_catalogue(added)
        self.log(f"verify: {len(cat)} files, {len(bad)} problems" + "".join(f"\n  {k}: {why}" for k, why in bad))
        return bad

    def extract(self, source_id):
        reg, srcs = self.sources(source_id=source_id)
        cat = self.catalogue()
        led = self.ledger()
        ledger_mod.wait_for_headroom(self.config()["machine_limit_percent"], self.log)
        for s in srcs:
            files = {f["name"]: f for f in s.get("files", [])}
            for key, rec in sorted(cat.items()):
                if rec.get("source_id") != s["id"] or not key.lower().endswith(".zip"):
                    continue
                spec = files.get(Path(key).name, {})
                pats = spec.get("extract", ["*"])
                dest = self.root / "intermediate" / s["id"] / Path(key).stem
                plan = archive.inspect(self.root / key, pats)
                self.log(f"extract {key}: {plan['count']} members, {plan['expanded_bytes'] / 1e6:.0f} MB"
                         + (f"; nested archives left closed: {len(plan['nested_skipped'])}" if plan["nested_skipped"] else ""))
                written, _ = archive.extract(self.root / key, dest, pats, ledger=led)
                rec["extracted_to"] = str(dest.relative_to(self.root))
                rec["extracted_members"] = len(written)
                self.merge_catalogue({key: rec})

    def clean(self, apply=False):
        stale = [p for p in self.root.rglob("*.part") if time.time() - p.stat().st_mtime > 7 * 86400]
        stale += [p for p in self.root.rglob("*.partial") if time.time() - p.stat().st_mtime > 86400]
        for p in stale:
            self.log(("delete " if apply else "would delete ") + str(p.relative_to(self.root)))
            if apply:
                led = self.ledger()
                led.check_path(p)
                p.unlink()
        if not stale:
            self.log("clean: nothing of the collector's own to remove")
        return stale


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    sub = ap.add_subparsers(dest="cmd")
    for name in ("init", "status", "scan", "verify", "report", "features"):
        sub.add_parser(name)
    p = sub.add_parser("plan")
    p.add_argument("--profile", default="essential")
    p = sub.add_parser("download")
    p.add_argument("--profile", default="essential")
    p.add_argument("--source")
    p.add_argument("--dry-run", action="store_true")
    p = sub.add_parser("extract")
    p.add_argument("--source", required=True)
    p = sub.add_parser("convert", help="read a source's FBX files with guarded headless Blender")
    p.add_argument("--source", required=True)
    p.add_argument("--blender")
    p = sub.add_parser("process")
    p.add_argument("--source", required=True)
    p.add_argument("--limit", type=int, default=0, help="process at most N files (0 = all)")
    p = sub.add_parser("clean")
    p.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    lib = Library(args.root)
    if args.cmd is None:
        ap.print_help()
        return 0
    if args.cmd != "init" and not (args.root / "config" / "collector.json").exists():
        print(f"{args.root} is not set up yet: run 'init' first.")
        return 2
    lib.redirect_temp()
    if args.cmd == "init":
        lib.init()
    elif args.cmd == "status":
        lib.status()
    elif args.cmd == "scan":
        lib.scan()
    elif args.cmd == "plan":
        lib.plan(args.profile)
    elif args.cmd == "download":
        return 1 if lib.download(args.profile, args.source, args.dry_run) else 0
    elif args.cmd == "verify":
        return 1 if lib.verify() else 0
    elif args.cmd == "extract":
        lib.extract(args.source)
    elif args.cmd == "process":
        import process
        process.run(lib, args.source, args.limit)
    elif args.cmd == "report":
        import report
        report.write(lib)
    elif args.cmd == "convert":
        import convert
        return 1 if convert.convert(lib, args.source, args.blender)[1] else 0
    elif args.cmd == "features":
        import features
        features.build(lib, lib.log)
    elif args.cmd == "clean":
        lib.clean(args.apply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
