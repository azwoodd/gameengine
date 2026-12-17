"""Collector report: storage, sources and licences, processing QA, action coverage, third-party notices.
Writes reports/collector-report.md, reports/collector-report.json and reports/THIRD_PARTY_NOTICES.md."""
import collections
import json
import re
import time
from pathlib import Path

# Actions the brief asks about, and the tags or words that would cover each one.
COVERAGE = {
    "walk (neutral)": ["walk"], "run / jog": ["run", "jog"], "idle / stand": ["idle", "stand"], "turn": ["turn"],
    "start / stop": ["start", "stop", "transition"], "backward": ["backward"], "sidestep / strafe": ["sidestep"],
    "crouch": ["crouch"], "pick up / lift / carry": ["pick", "lift", "carry", "box"], "jump / land": ["jump"],
    "sit / lie / rest": ["sit", "lie"], "axe chop": ["chop"], "saw": ["saw"], "hammer": ["hammer"],
    "dig / shovel / hoe": ["dig", "shovel", "hoe"], "swim": ["swim"], "climb / vault": ["climb", "vault"],
    "throw": ["throw"], "eat / drink": ["drink", "eat"], "gesture / talk": ["gesture", "talk", "wave", "shrug"],
}


def write(lib):
    reg = lib.registry()
    cat = lib.catalogue()
    clips_path = lib.root / "catalogue" / "clips.json"
    clips = json.loads(clips_path.read_text(encoding="utf-8")) if clips_path.exists() else {}
    st = lib.ledger().status()
    by_source = collections.defaultdict(lambda: {"files": 0, "bytes": 0})
    for rec in cat.values():
        by_source[rec["source_id"]]["files"] += 1
        by_source[rec["source_id"]]["bytes"] += rec["bytes"]
    proc = collections.defaultdict(lambda: collections.Counter())
    flags = collections.defaultdict(collections.Counter)
    words = collections.Counter()
    for c in clips.values():
        sid = c["source_asset_id"].split("/")[0]
        proc[sid][c["qa_status"]] += 1
        proc[sid][c["kind"]] += 1
        for f in c["qa"].get("flags", []):
            flags[sid][re.sub(r"-?\d+(\.\d+)?", "#", f)] += 1  # group "hips dropped 0.033 m" with "0.030 m"
    import process   # the tagger's whole-word matcher: "retreat" is not "eat", "transition" is not "sit"
    text_by_clip = {cid: " ".join([cid.replace("_", " "), " ".join(c.get("tags", [])).replace("_", " "),
                                   c.get("description") or ""]) for cid, c in clips.items()}
    coverage = {}
    for action, keys in COVERAGE.items():
        hits = [cid for cid, t in text_by_clip.items() if any(process.has_word(t, k) for k in keys)]
        good = [cid for cid in hits if clips[cid]["qa_status"] == "machine_pass"]
        coverage[action] = {"clips": len(hits), "machine_pass": len(good), "examples": sorted(good)[:4]}
    rejections = {}
    for p in sorted((lib.root / "reports").glob("process-*-rejections.json")):
        rejections[p.stem.replace("process-", "").replace("-rejections", "")] = json.loads(p.read_text(encoding="utf-8"))
    doc = {"generated": time.strftime("%Y-%m-%dT%H:%M:%S"), "storage": st, "sources": {}, "processing": {},
           "coverage": coverage, "rejections": rejections}
    for s in reg["sources"]:
        lic = reg["licences"].get(s.get("licence", "unknown"))
        doc["sources"][s["id"]] = {"title": s["title"], "licence": s.get("licence"), "class": lic["class"],
                                   "review_status": s.get("review_status"), "commercial_runtime_ok": lic["commercial_runtime_ok"],
                                   "open_sdk_ok": lic["open_sdk_ok"], "on_disk": by_source.get(s["id"], {"files": 0, "bytes": 0}),
                                   "manual": s.get("manual", {}).get("steps") if s.get("manual") else None, "note": s.get("note")}
        if s["id"] in proc:
            doc["processing"][s["id"]] = dict(proc[s["id"]], top_flags=flags[s["id"]].most_common(6))
    (lib.root / "reports" / "collector-report.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")

    gb = lambda b: f"{b / 1e9:.3f} GB"  # noqa: E731
    lines = [f"# Ayse motion & asset collector report", "", f"Generated {doc['generated']} from `{lib.root}`.", "",
             "## Storage (decimal GB)", "",
             f"- Owned by the collector now: {gb(st['owned_bytes'])} of the {gb(st['cap_bytes'])} cap; peak {gb(st['peak_bytes'])}; reserved now {gb(st['reserved_bytes'])}",
             f"- D: free {gb(st['free_bytes'])}; floor {gb(st['floor_bytes'])}; headroom {gb(st['headroom_bytes'])}",
             f"- Baseline: {st['baseline']}",
             "- C: is not used as a workspace. The tool's code lives in the repository (on C:, as the worktree already was); the collector's temp, caches and data are redirected to D:.",
             "", "## Sources", "", "| Source | Licence | Class | Runtime | Public SDK/raw | Status | On disk |", "|---|---|---|---|---|---|---|"]
    for sid, s in doc["sources"].items():
        lines.append(f"| {sid} | {s['licence']} | {s['class']} | {'yes' if s['commercial_runtime_ok'] else 'no'} | "
                     f"{'yes' if s['open_sdk_ok'] else 'no'} | {s['review_status']} | {s['on_disk']['files']} files, {gb(s['on_disk']['bytes'])} |")
    manual = [(sid, s["manual"]) for sid, s in doc["sources"].items() if s["manual"]]
    if manual:
        lines += ["", "## Manual steps (only these need Aaron)", ""] + [f"- **{sid}**: {m}" for sid, m in manual]
    lines += ["", "## Processing (BVH to bobbin_humanoid_v1, machine QA)", "",
              "Statuses: machine_pass = every automatic check passed; flagged = usable data with a named problem; rejected = not converted. "
              "Every output still needs a person to look at it (review: pending_visual) before it is called approved.", ""]
    for sid, p in doc["processing"].items():
        lines.append(f"- **{sid}**: {p.get('sequence', 0)} sequences, {p.get('loop', 0)} loops; machine_pass {p.get('machine_pass', 0)}, "
                     f"flagged {p.get('flagged', 0)}; rejected files {len(rejections.get(sid, {}))}")
        for f, n in p["top_flags"]:
            lines.append(f"  - {n} x {f}")
    lines += ["", "## Coverage of the brief's actions", "", "| Action | Clips | Machine pass | Examples |", "|---|---|---|---|"]
    for action, c in coverage.items():
        lines.append(f"| {action} | {c['clips']} | {c['machine_pass']} | {', '.join(c['examples'][:2]) or ('none passed' if c['clips'] else 'missing')} |")
    missing = [a for a, c in coverage.items() if c["machine_pass"] == 0]
    if missing:
        absent = [a for a in missing if coverage[a]["clips"] == 0]
        only_flagged = [a for a in missing if coverage[a]["clips"]]
        if absent:
            lines += ["", "Not in the approved libraries yet (record later with safe props, or look in Quaternius): "
                      + ", ".join(absent) + "."]
        if only_flagged:
            lines += ["", "Present but every clip flagged (needs a person to review or trim): "
                      + ", ".join(f"{a} ({coverage[a]['clips']})" for a in only_flagged) + "."]
    if (lib.root / "catalogue" / "clips.json").exists() and (lib.root / "processed" / "motions" / "skeleton.json").exists():
        import contract
        n, bad = contract.check_library(lib.root)
        doc["engine_loader_contract"] = {"clips": n, "failing": len(bad), "examples": dict(list(bad.items())[:10])}
        lines += ["", "## Engine loader rules", "",
                  f"- {n - len(bad)} of {n} clips meet every rule of `CharacterAnimator::load_package` "
                  "(skeleton, frame rate, frame count, row shape, finite unit quaternions, every joint name known)."]
        lines += [f"- {cid}: {'; '.join(p)}" for cid, p in list(bad.items())[:10]]
        (lib.root / "reports" / "collector-report.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
    mm = lib.root / "processed" / "motion_matching" / "index.json"
    if mm.exists():
        meta = json.loads(mm.read_text(encoding="utf-8"))
        restricted = sum(c["rows"][1] - c["rows"][0] for c in meta["clips"] if not c.get("open_sdk_ok"))
        doc["motion_matching"] = {"rows": meta["rows"], "clips": len(meta["clips"]), "restricted_rows": restricted}
        lines += ["", "## Motion-matching feature database (data only; not used by the game yet)", "",
                  f"- {meta['rows']} frames from {len(meta['clips'])} machine-pass locomotion and idle sequences, "
                  f"{meta['dims']} features each ({meta['version']}); `processed/motion_matching/`.",
                  f"- {restricted} rows come from sources that must stay out of public SDKs (open_sdk_ok false)."]
        (lib.root / "reports" / "collector-report.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
    if rejections:
        lines += ["", "## Rejected files", ""]
        for sid, items in rejections.items():
            for rel, why in list(items.items())[:20]:
                lines.append(f"- {sid}/{rel}: {why}")
    (lib.root / "reports" / "collector-report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    notices = ["# Third-party notices (motion data)", "",
               "Generated by the Ayse collector from catalogue/assets.json. Runtime files derived from these sources keep their lineage in catalogue/clips.json.", ""]
    used = sorted({rec["source_id"] for rec in cat.values()})
    for sid in used:
        s = next(x for x in reg["sources"] if x["id"] == sid)
        lic = reg["licences"][s["licence"]]
        notices += [f"## {s['title']}", "", s.get("attribution", ""), "", f"Licence: {lic['name']} - {lic['url']}",
                    f"Public SDK / raw redistribution allowed: {'yes' if lic['open_sdk_ok'] else 'NO - runtime use only'}", ""]
    (lib.root / "reports" / "THIRD_PARTY_NOTICES.md").write_text("\n".join(notices), encoding="utf-8")
    lib.log(f"report: {lib.root / 'reports' / 'collector-report.md'}")
    return doc
