"""A disposable engine character package from library clips, for the native loader test (no mesh: the engine draws
its generated box segments). Writes character.json (the library skeleton), clips/<state>.json (the library files
unchanged) and golden_fk.json (Python forward kinematics at chosen frames, in the fixture's golden format).
Nothing in the game reads it; set AYSE_MOTION_PACKAGE to the folder and run runtime_tests.
"""
import json
import shutil
from pathlib import Path

import process

H = process.H


def pick_clips(clips):
    """Default choice: the first (by id, so stable across runs) machine-pass idle sequence, forward walk loop and
    forward run loop."""
    def first(pred):
        ids = sorted(cid for cid, c in clips.items() if c.get("qa_status") == "machine_pass" and pred(c))
        return ids[0] if ids else None

    tags = lambda c: set(c.get("tags", []))  # noqa: E731
    return {"idle": first(lambda c: c["category"] == "idle" and c["kind"] == "sequence"),
            "walk": first(lambda c: c["kind"] == "loop" and "walk" in tags(c) and "backward" not in tags(c)),
            "run": first(lambda c: c["kind"] == "loop" and "run" in tags(c) and "backward" not in tags(c))}


def make(lib_root, out, picks=None, frames_per_clip=4):
    lib_root, out = Path(lib_root), Path(out)
    clips = json.loads((lib_root / "catalogue" / "clips.json").read_text(encoding="utf-8"))
    picks = picks or pick_clips(clips)
    missing = [s for s, cid in picks.items() if not cid]
    if missing:
        raise SystemExit(f"no machine-pass clip for {missing}")
    skeleton = json.loads((lib_root / "processed" / "motions" / "skeleton.json").read_text(encoding="utf-8"))
    (out / "clips").mkdir(parents=True, exist_ok=True)
    golden, docs = {}, {}
    for state, cid in picks.items():
        src = lib_root / clips[cid]["file"]
        shutil.copyfile(src, out / "clips" / f"{state}.json")
        doc = json.loads(src.read_text(encoding="utf-8"))
        docs[state] = doc
        n = len(doc["samples"])
        col = {nm: k for k, nm in enumerate(doc["joints"])}
        order = [j["name"] for j in skeleton["joints"]]
        for f in sorted({0, n // 3, (2 * n) // 3, n - 1})[:frames_per_clip]:
            rows = [doc["samples"][f][col[nm]] for nm in order]       # skeleton order, matched by name
            pos = H.forward_kinematics(skeleton, rows)
            golden[f"{state}@{f}"] = {"time_s": f / doc["fps"],
                                      "positions": {nm: [round(c, 6) for c in p] for nm, p in zip(order, pos)}}
    doc = H.character_document(skeleton, docs, {s: s for s in picks})
    (out / "character.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
    (out / "golden_fk.json").write_text(json.dumps({"frames": golden, "clips": picks}, indent=1), encoding="utf-8")
    return picks
