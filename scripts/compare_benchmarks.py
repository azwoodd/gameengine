"""Compare two Bobbin Mill benchmark reports (V1.3, brief §15: identical scenes, cameras, resolution, settings).

    python -B scripts/compare_benchmarks.py BEFORE.json AFTER.json

Each report is the <stem>.json written by `BobbinMill --report <stem>`. Refuses to compare runs whose
backend, resolution, vsync or camera differ (a comparison of unlike runs is not evidence), unless --force.
Prints CPU/GPU frame time (mean, p50, p95), the GPU passes, frame interval percentiles, draws, triangles,
material changes and memory, with the change from BEFORE to AFTER, and says what bounds the frame.
"""
import argparse
import json
import sys

ROWS = [("average_fps", "FPS (presented)", "{:.1f}"), ("median_ms", "frame interval p50 ms", "{:.2f}"),
        ("p95_ms", "frame interval p95 ms", "{:.2f}"), ("p99_ms", "frame interval p99 ms", "{:.2f}"),
        ("cpu_frame_ms", "CPU frame ms (mean)", "{:.2f}"), ("cpu_frame_ms_p95", "CPU frame ms p95", "{:.2f}"),
        ("gpu_frame_ms", "GPU frame ms (mean)", "{:.2f}"), ("gpu_frame_ms_p95", "GPU frame ms p95", "{:.2f}"),
        ("gpu_shadow_ms", "  GPU shadows ms", "{:.2f}"), ("gpu_scene_ms", "  GPU scene ms", "{:.2f}"),
        ("gpu_transparent_ui_ms", "  GPU transparent + UI ms", "{:.2f}"), ("draws", "draw calls", "{:.0f}"),
        ("triangles", "triangles", "{:.0f}"), ("material_changes", "material changes", "{:.0f}"),
        ("resident_geometry_bytes", "resident geometry MiB", "MiB"), ("resident_texture_bytes", "resident textures MiB", "MiB"),
        ("over_33_3_ms", "frames > 33.3 ms", "{:.0f}")]
SAME = ("backend", "resolution", "vsync", "adapter", "world")


def fmt(v, f):
    if v is None:
        return "-"
    if f == "MiB":
        return f"{v / 1048576:.1f}"
    return f.format(v)


def bound(m, vsync):
    cpu, gpu, interval = m.get("cpu_frame_ms", 0), m.get("gpu_frame_ms", 0), m.get("median_ms", 0)
    if vsync:
        return "display (vsync on: FPS is the refresh rate or a fraction of it - compare CPU/GPU ms, not FPS)"
    if gpu and gpu > 0.85 * interval:
        return "GPU"
    if cpu > 0.85 * interval:
        return "CPU"
    return "neither clearly (waiting / pacing)"


def compare(a, b, force=False):
    problems = [f"{k}: {a.get(k)!r} vs {b.get(k)!r}" for k in SAME if a.get(k) != b.get(k)]
    if problems and not force:
        raise SystemExit("not comparable (use --force to compare anyway):\n  " + "\n  ".join(problems))
    lines = [f"{'metric':28} {'before':>12} {'after':>12} {'change':>10}"]
    ma, mb = a.get("metrics", {}), b.get("metrics", {})
    for key, label, f in ROWS:
        va, vb = ma.get(key), mb.get(key)
        change = ""
        if isinstance(va, (int, float)) and isinstance(vb, (int, float)) and va:
            change = f"{(vb - va) / va * 100:+.0f}%"
        lines.append(f"{label:28} {fmt(va, f):>12} {fmt(vb, f):>12} {change:>10}")
    lines.append(f"bound before: {bound(ma, a.get('vsync'))}")
    lines.append(f"bound after:  {bound(mb, b.get('vsync'))}")
    if problems:
        lines.append("WARNING: runs differ in " + "; ".join(problems))
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("before")
    p.add_argument("after")
    p.add_argument("--force", action="store_true")
    a = p.parse_args(argv)
    with open(a.before, encoding="utf-8") as f:
        before = json.load(f)
    with open(a.after, encoding="utf-8") as f:
        after = json.load(f)
    print(compare(before, after, a.force))


if __name__ == "__main__":
    sys.exit(main())
