"""Checks every library clip against the rules of the engine's clip loader (engine/anim/CharacterAnim.cpp,
CharacterAnimator::load_package), so a clip the engine would refuse, or would load with bones silently left at rest,
is caught before anyone tries it in the game. A mirror of those rules, not the loader itself: the native test
`library clips (Ayse motion library)` in tests/native/runtime_tests.cpp loads real clips through the loader.
"""
import json
import math
from pathlib import Path

SKELETON = "bobbin_humanoid_v1"
MAX_BYTES = 64 << 20        # read_limited(dir / file, 64u << 20)
MAX_FRAMES = 2400


def check_clip(doc, joint_names, size=0):
    """Problems with one clip document (empty when the loader would take it and drive every joint)."""
    p = []
    if size > MAX_BYTES:
        p.append(f"{size} bytes is over the loader's 64 MiB limit")
    if doc.get("skeleton") != SKELETON:
        p.append(f"skeleton {doc.get('skeleton')!r} is not {SKELETON}")
    fps = doc.get("fps")
    if not isinstance(fps, (int, float)) or not 0 < fps <= 240:
        p.append(f"fps {fps!r} outside (0, 240]")
    joints, samples = doc.get("joints"), doc.get("samples")
    if not isinstance(joints, list) or not isinstance(samples, list) or not samples or len(samples) > MAX_FRAMES:
        p.append("joints or samples missing, or 0 or over 2400 frames")
        return p
    unknown = [j for j in joints if j not in joint_names]
    if unknown:
        p.append(f"joints the skeleton does not have (the loader skips them silently): {unknown[:5]}")
    missing = [j for j in joint_names if j not in joints]
    if missing:
        p.append(f"skeleton joints the clip does not drive (left at rest): {missing[:5]}")
    for f, row in enumerate(samples):
        if not isinstance(row, list) or len(row) != len(joints):
            p.append(f"frame {f}: {len(row) if isinstance(row, list) else '?'} values for {len(joints)} joints")
            break
        bad = None
        for k, v in enumerate(row):
            if not isinstance(v, list) or len(v) != 10 or not all(isinstance(x, (int, float)) and math.isfinite(x) for x in v):
                bad = f"frame {f} joint {joints[k]}: not 10 finite numbers (t3 r4 s3)"
            elif abs(math.sqrt(sum(x * x for x in v[3:7])) - 1) > 1e-3:
                bad = f"frame {f} joint {joints[k]}: rotation is not a unit quaternion"
            elif min(v[7:10]) <= 0:
                bad = f"frame {f} joint {joints[k]}: scale not positive"
            if bad:
                break
        if bad:
            p.append(bad)
            break
    speed = doc.get("root_speed_mps", 0)
    if not isinstance(speed, (int, float)) or not math.isfinite(speed) or speed < 0:
        p.append(f"root_speed_mps {speed!r}")
    return p


def check_library(root):
    """(clips checked, {clip id: problems}) for every clip in the catalogue."""
    root = Path(root)
    names = [j["name"] for j in json.loads((root / "processed" / "motions" / "skeleton.json").read_text(encoding="utf-8"))["joints"]]
    clips = json.loads((root / "catalogue" / "clips.json").read_text(encoding="utf-8"))
    bad = {}
    for cid, c in clips.items():
        path = root / c["file"]
        try:
            data = path.read_bytes()
            problems = check_clip(json.loads(data), names, len(data))
        except (OSError, ValueError) as e:
            problems = [f"unreadable: {e}"]
        if problems:
            bad[cid] = problems
    return len(clips), bad
