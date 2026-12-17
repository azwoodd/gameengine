"""Offline motion-matching feature database from the library's machine-pass sequences (data only; nothing in the
game reads it yet, and nothing here is a neural model).

Per frame, in the character's own frame (origin under the pelvis on the ground, facing -Z, Y up, as the runtime):
  foot_l, foot_r positions (3+3), foot_l, foot_r velocities (3+3), pelvis velocity (3),
  trajectory: ground positions (x, z) and facing (x, z) 10, 20 and 30 frames ahead (6+6)   -> 27 numbers.
Frames without 30 frames of future are left out. Output in processed/motion_matching/:
  features.f32  raw little-endian float32, rows x 27, already normalised (x - mean) / std * weight
  index.json    names, mean, std, weights, fps, and per clip its id, file and row range (row k = clip frame k - first)
search() is a plain nearest-neighbour scan for tests and tools; a runtime would keep the same layout.
"""
import json
import math
from pathlib import Path

import numpy as np

import process

H = process.H
NAMES = ([f"foot_l_p{a}" for a in "xyz"] + [f"foot_r_p{a}" for a in "xyz"] + [f"foot_l_v{a}" for a in "xyz"]
         + [f"foot_r_v{a}" for a in "xyz"] + [f"pelvis_v{a}" for a in "xyz"]
         + [f"traj{k}_p{a}" for k in (10, 20, 30) for a in "xz"] + [f"traj{k}_d{a}" for k in (10, 20, 30) for a in "xz"])
WEIGHTS = np.array([0.75] * 6 + [1.0] * 6 + [1.0] * 3 + [1.0] * 6 + [1.5] * 6, dtype=np.float64)
AHEAD = (10, 20, 30)
VERSION = "ayse-motion-features-1"


def positions(clip):
    """(F, J, 3) runtime-frame joint positions of a clip record."""
    skel = process.library_skeleton()
    n = len(process.ORDER)
    return np.array([H.forward_kinematics(skel, [row[k] for k in range(n)]) for row in clip["samples"]], dtype=np.float64)


def clip_features(P, fps):
    """(rows, 27) raw features and the first frame they start at, from (F, J, 3) positions."""
    J = {n: i for i, n in enumerate(process.ORDER)}
    F = len(P)
    if F <= max(AHEAD) + 2:
        return np.zeros((0, len(NAMES))), 0
    left = P[:, J["thigh_l"]] - P[:, J["thigh_r"]]
    left[:, 1] = 0
    up = np.array([0.0, 1.0, 0.0])
    fwd = np.cross(left, up)                      # runtime: left -X, up +Y -> forward -Z
    fwd /= np.maximum(np.linalg.norm(fwd, axis=1, keepdims=True), 1e-9)
    origin = P[:, J["pelvis"]].copy()
    origin[:, 1] = 0
    vel = np.gradient(P, axis=0) * fps
    rows = []
    for f in range(1, F - max(AHEAD)):
        # local frame: z' = -forward, x' = -left (so forward maps to -Z and left to -X, as the runtime)
        zf = -fwd[f]
        xf = np.cross(up, zf)
        R = np.stack([xf, up, zf])                # rows: world -> local
        loc = lambda v: R @ v                     # noqa: E731
        r = list(loc(P[f, J["foot_l"]] - origin[f])) + list(loc(P[f, J["foot_r"]] - origin[f]))
        r += list(loc(vel[f, J["foot_l"]])) + list(loc(vel[f, J["foot_r"]])) + list(loc(vel[f, J["pelvis"]]))
        for k in AHEAD:
            p = loc(origin[f + k] - origin[f])
            r += [p[0], p[2]]
        for k in AHEAD:
            d = loc(fwd[f + k])
            r += [d[0], d[2]]
        rows.append(r)
    return np.array(rows, dtype=np.float64), 1


def eligible(c):
    return (c.get("kind") == "sequence" and c.get("qa_status") == "machine_pass"
            and c.get("category") in ("locomotion", "idle"))


def build(lib, log=print):
    clips = json.loads((lib.root / "catalogue" / "clips.json").read_text(encoding="utf-8"))
    chosen = sorted(cid for cid, c in clips.items() if eligible(c))
    blocks, index, row = [], [], 0
    for cid in chosen:
        c = clips[cid]
        doc = json.loads((lib.root / c["file"]).read_text(encoding="utf-8"))
        X, first = clip_features(positions(doc), doc.get("fps", c["fps"]))
        if not len(X):
            continue
        blocks.append(X)
        index.append({"id": cid, "file": c["file"], "rows": [row, row + len(X)], "first_frame": first,
                      "open_sdk_ok": c.get("open_sdk_ok"), "licence_ref": c.get("licence_ref"), "tags": c.get("tags", [])})
        row += len(X)
    if not blocks:
        raise SystemExit("no machine-pass locomotion or idle sequences to build from")
    X = np.concatenate(blocks)
    mean, std = X.mean(axis=0), X.std(axis=0)
    std[std < 1e-6] = 1.0
    Z = ((X - mean) / std * WEIGHTS).astype("<f4")
    out = lib.root / "processed" / "motion_matching"
    led = lib.ledger()
    data = Z.tobytes()
    meta = {"version": VERSION, "rows": int(len(Z)), "dims": len(NAMES), "names": NAMES, "mean": mean.tolist(),
            "std": std.tolist(), "weights": WEIGHTS.tolist(), "fps": 30.0, "ahead_frames": list(AHEAD),
            "frame": "character: origin under the pelvis on the ground, facing -Z, Y up (runtime)",
            "clips": index, "restricted_rows_note": "rows from clips with open_sdk_ok false must stay out of public SDKs"}
    text = json.dumps(meta, indent=1).encode()
    with led.reserve(len(data) + len(text), "motion matching database"):
        out.mkdir(parents=True, exist_ok=True)
        for name, blob in (("features.f32", data), ("index.json", text)):
            tmp = out / (name + ".partial")
            tmp.write_bytes(blob)
            tmp.replace(out / name)
    log(f"motion matching: {len(Z)} rows from {len(index)} sequences -> {out}")
    return meta


def load(root):
    out = Path(root) / "processed" / "motion_matching"
    meta = json.loads((out / "index.json").read_text(encoding="utf-8"))
    Z = np.frombuffer((out / "features.f32").read_bytes(), dtype="<f4").reshape(meta["rows"], meta["dims"])
    return meta, Z


def normalise(meta, raw):
    return (np.asarray(raw, dtype=np.float64) - meta["mean"]) / np.asarray(meta["std"]) * np.asarray(meta["weights"])


def search(meta, Z, query_raw, exclude=None):
    """Best row for a raw (un-normalised) 27-number query: (row, clip id, clip frame, cost)."""
    q = normalise(meta, query_raw).astype(np.float32)
    d = np.sum((Z - q) ** 2, axis=1)
    if exclude is not None:
        d[exclude] = math.inf
    best = int(np.argmin(d))
    for c in meta["clips"]:
        a, b = c["rows"]
        if a <= best < b:
            return best, c["id"], c["first_frame"] + best - a, float(d[best])
    raise ValueError("row outside every clip")
