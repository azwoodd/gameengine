"""Camera motion smoothness from a BobbinMill --camera-trace CSV (V1.3, defect E03).

Average FPS says nothing about how smoothly the camera moves. This reports, per trace and optionally per movement
state (swim, walk, ...):
  * frame interval: mean, p50/p95/p99 and max (ms) and how many frames ran 0, 1, 2+ simulation ticks;
  * camera speed and jerk (second difference of the camera position per frame, m/frame^2): rms, p99, max;
  * view-direction step per frame (degrees): mean and standard deviation (with steady mouse input the step
    should be steady; spikes mean uneven input sampling or uneven frame pacing);
  * boom (camera distance) changes and obstruction toggles (collision pull-ins);
  * camera height above the character's feet.

    BobbinMill --world W --camera-trace swim.csv [...]          # play normally, swim and look around
    python -B scripts/camera_smoothness.py swim.csv [--from 5 --to 60] [--by-state]

Uses only the Python standard library.
"""
import argparse
import csv
import math
import statistics


def percentile(values, q):
    if not values:
        return float("nan")
    s = sorted(values)
    k = (len(s) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def rms(values):
    return math.sqrt(sum(v * v for v in values) / len(values)) if values else float("nan")


def summarise(rows, label):
    if len(rows) < 3:
        print(f"{label}: fewer than 3 frames")
        return
    pos = [(float(r["cam_x"]), float(r["cam_y"]), float(r["cam_z"])) for r in rows]
    fwd = [(float(r["fwd_x"]), float(r["fwd_y"]), float(r["fwd_z"])) for r in rows]
    dt = [float(r["frame_dt"]) * 1000.0 for r in rows]
    ticks = [int(r["ticks"]) for r in rows]
    boom = [float(r["boom"]) for r in rows]
    obs = [int(r["obstructed"]) for r in rows]
    step = [math.dist(a, b) for a, b in zip(pos, pos[1:])]
    jerk = [math.dist((2 * b[0] - a[0] - c[0], 2 * b[1] - a[1] - c[1], 2 * b[2] - a[2] - c[2]), (0, 0, 0))
            for a, b, c in zip(pos, pos[1:], pos[2:])]
    ang = [math.degrees(math.acos(max(-1.0, min(1.0, sum(p * q for p, q in zip(a, b)))))) for a, b in zip(fwd, fwd[1:])]
    print(f"{label}: {len(rows)} frames")
    print(f"  frame interval ms: mean {statistics.fmean(dt):.2f} p50 {percentile(dt, .5):.2f} p95 {percentile(dt, .95):.2f} "
          f"p99 {percentile(dt, .99):.2f} max {max(dt):.2f}; ticks per frame 0:{ticks.count(0)} 1:{ticks.count(1)} "
          f"2+:{sum(1 for t in ticks if t >= 2)}")
    print(f"  camera speed m/frame: mean {statistics.fmean(step):.4f} max {max(step):.4f}")
    print(f"  camera jerk m/frame^2: rms {rms(jerk):.5f} p99 {percentile(jerk, .99):.5f} max {max(jerk):.5f}")
    print(f"  view step deg/frame: mean {statistics.fmean(ang):.4f} std {statistics.pstdev(ang):.4f} max {max(ang):.4f}")
    changes = sum(1 for a, b in zip(boom, boom[1:]) if abs(a - b) > 0.01)
    toggles = sum(1 for a, b in zip(obs, obs[1:]) if a != b)
    print(f"  boom m: min {min(boom):.2f} max {max(boom):.2f}, changes >1 cm {changes}; obstructed {sum(obs)} frames, "
          f"{toggles} toggles")
    above = [float(r["cam_y"]) - float(r["char_y"]) for r in rows]
    print(f"  camera height above the feet m: min {min(above):.2f} max {max(above):.2f}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("trace", nargs="+")
    ap.add_argument("--from", dest="t0", type=float, default=0.0, help="ignore frames before this sim time (s)")
    ap.add_argument("--to", dest="t1", type=float, default=1e18)
    ap.add_argument("--by-state", action="store_true", help="also summarise each movement state separately")
    args = ap.parse_args()
    for path in args.trace:
        with open(path, newline="", encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if args.t0 <= float(r["sim_t"]) <= args.t1]
        summarise(rows, path)
        if args.by_state:
            for state in sorted({r["state"] for r in rows}):
                # Contiguous runs only would be stricter; a state's frames are summarised together here.
                summarise([r for r in rows if r["state"] == state], f"  [{state}]")


if __name__ == "__main__":
    main()
