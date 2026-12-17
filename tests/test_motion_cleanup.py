"""V1.3 motion capture clean-up (blender_addon/services/motion_cleanup.py): smoothing, foot contacts, foot locking
(two-bone IK), grounding and loop trimming on a synthetic captured walk with sliding, jittery feet."""
import importlib.util
import math
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
for name in ("wb_addon", "wb_addon.services"):
    sys.modules.setdefault(name, types.ModuleType(name))


def load(name):
    spec = importlib.util.spec_from_file_location(f"wb_addon.services.{name}", ROOT / f"blender_addon/services/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


H = load("humanoid")
M = load("motion_cleanup")
ORDER = [n for n, _, _ in H.STANDARD]
PARENTS = {n: p for n, p, _ in H.STANDARD}
REST = {n: [[1.0, 0, 0, h[0]], [0, 1.0, 0, h[1]], [0, 0, 1.0, h[2]], [0, 0, 0, 1.0]] for n, _, h in H.STANDARD}
FPS = 60.0
SPEED = 0.8           # m/s towards -Y (the standard faces -Y)
PERIOD = 60           # frames per gait cycle
STANCE = 0.6          # fraction of the cycle a foot is planted


def noise(k, salt):
    """Deterministic pseudo-random value in [-1, 1]."""
    x = math.sin(k * 12.9898 + salt * 78.233) * 43758.5453
    return 2 * (x - math.floor(x)) - 1


def ankle_target(side, k, slide_m, jitter_m, lift_m=0.0):
    """Captured ankle position: planted (with an injected slide and jitter, and the heel rising `lift_m` by the end
    of the plant) or swinging forward."""
    x0 = REST["foot_l" if side == 0 else "foot_r"][0][3]
    phase = ((k / PERIOD) + (0.5 if side else 0.0)) % 1.0
    cycle = math.floor((k / PERIOD) + (0.5 if side else 0.0))
    step = SPEED * PERIOD / FPS
    plant_y = -((cycle - (0.5 if side else 0.0)) * step) - 0.24   # 0.24 m ahead of the hip when planted
    if phase < STANCE:
        u = phase / STANCE
        y = plant_y - slide_m * u + jitter_m * noise(k, side + 1)
        return [x0 + jitter_m * noise(k, side + 5), y, 0.08 + lift_m * u * u + abs(jitter_m * noise(k, side + 9))]
    u = (phase - STANCE) / (1 - STANCE)
    y0, y1 = plant_y - slide_m, plant_y - step
    return [x0, y0 + (y1 - y0) * u, 0.08 + 0.10 * math.sin(math.pi * u)]


def walk(frames=150, slide_m=0.06, jitter_m=0.0015, spine_jitter=0.0, lift_m=0.0, hips_m=0.08):
    out = []
    for k in range(frames):
        y = -SPEED * k / FPS
        base = {}
        for n in ORDER:
            m = [row[:] for row in REST[n]]
            m[1][3] += y
            if n != "root":
                m[2][3] -= hips_m        # hips lowered: knees bent
            base[n] = m
        if spine_jitter:
            a = spine_jitter * noise(k, 42)
            c, s = math.cos(a), math.sin(a)
            L = M.locals_of(base, ORDER, PARENTS)
            r = L["spine_01"]
            L["spine_01"] = [[c * r[0][0] - s * r[1][0], c * r[0][1] - s * r[1][1], c * r[0][2] - s * r[1][2], r[0][3]],
                             [s * r[0][0] + c * r[1][0], s * r[0][1] + c * r[1][1], s * r[0][2] + c * r[1][2], r[1][3]],
                             r[2][:], r[3][:]]
            base = M.fk(L, ORDER, PARENTS)
        L = M.locals_of(base, ORDER, PARENTS)
        over = {}
        for side, (thigh, calf, foot, _) in enumerate(M.LEGS):
            t = ankle_target(side, k, slide_m, jitter_m, lift_m)
            over.update(M.solve_leg(base, thigh, calf, foot, t))
        out.append(M.fk(L, ORDER, PARENTS, over))
    return out


def dist(a, b):
    return math.dist([a[i][3] for i in range(3)], [b[i][3] for i in range(3)])


class FootLock(unittest.TestCase):
    def test_planted_feet_stop_sliding(self):
        frames = walk()
        segs = M.contacts(frames, FPS)
        for foot in ("foot_l", "foot_r"):
            self.assertGreaterEqual(len(segs[foot]), 2, segs)
            self.assertGreater(M.slide(frames, segs[foot], foot), 0.04)       # the capture slides ~6 cm
        fixed = M.lock_feet(frames, ORDER, PARENTS, segs)
        for foot in ("foot_l", "foot_r"):
            self.assertLess(M.slide(fixed, segs[foot], foot), 0.002)          # pinned
        for f0, f1 in zip(frames, fixed):
            for thigh, calf, foot, ball in M.LEGS:
                self.assertAlmostEqual(dist(f1[thigh], f1[calf]), dist(REST[thigh], REST[calf]), places=6)
                self.assertAlmostEqual(dist(f1[calf], f1[foot]), dist(REST[calf], REST[foot]), places=6)
                self.assertAlmostEqual(dist(f1[foot], f1[ball]), dist(REST[foot], REST[ball]), places=6)
                for i in range(3):     # the foot keeps its orientation
                    for j in range(3):
                        self.assertAlmostEqual(f1[foot][i][j], f0[foot][i][j], places=6)
            for n in ("pelvis", "spine_03", "head", "hand_l"):
                self.assertEqual(f1[n], f0[n])                                 # upper body untouched

    def test_height_can_follow_the_capture(self):
        """Pinning a plant at its lowest height makes a nearly straight leg reach for it as the heel rises, so the
        hips drop. With lock_height off only the slide is removed and the captured height is kept, which takes away
        that part of the drop (what is left comes from the horizontal pin at the ends of a plant)."""
        frames = walk(slide_m=0.03, lift_m=0.03, hips_m=0.02)
        segs = M.contacts(frames, FPS)
        pinned = {}
        M.lock_feet(frames, ORDER, PARENTS, segs, report=pinned)
        self.assertGreater(pinned["hip_drop_max_m"], 0.015)                  # the old way, still the default
        kept = {}
        fixed = M.lock_feet(frames, ORDER, PARENTS, segs, height=False, report=kept)
        self.assertLess(kept["hip_drop_max_m"], 0.6 * pinned["hip_drop_max_m"])
        for foot in ("foot_l", "foot_r"):
            self.assertLess(M.slide(fixed, segs[foot], foot), 0.002)          # still pinned across the ground
            for s, e in segs[foot]:
                for k in range(s, e + 1):
                    self.assertAlmostEqual(fixed[k][foot][2][3], frames[k][foot][2][3], places=6)
        _, default = M.cleanup(frames, ORDER, PARENTS, FPS, REST, {"smooth": 1})
        _, off = M.cleanup(frames, ORDER, PARENTS, FPS, REST, {"smooth": 1, "lock_height": False})
        self.assertEqual(default["hip_drop_max_m"], pinned["hip_drop_max_m"])
        self.assertEqual(off["hip_drop_max_m"], kept["hip_drop_max_m"])

    def test_ik_reaches_and_keeps_knee_side(self):
        frame = walk(1)[0]
        target = [0.12, -0.10, 0.12]
        new = M.solve_leg(frame, "thigh_l", "calf_l", "foot_l", target)
        self.assertLess(math.dist([new["foot_l"][i][3] for i in range(3)], target), 1e-6)
        knee_before = frame["calf_l"][1][3] - frame["thigh_l"][1][3]
        knee_after = new["calf_l"][1][3] - new["thigh_l"][1][3]
        self.assertGreater(knee_before * knee_after, 0)   # knee still bends forward


class Smoothing(unittest.TestCase):
    def test_jitter_reduced_and_clean_pose_kept(self):
        clean = walk(60, slide_m=0.0, jitter_m=0.0)
        same = M.smooth(clean[:1] * 9, ORDER, PARENTS, 5)
        for n in ORDER:
            for i in range(4):
                for j in range(4):
                    self.assertAlmostEqual(same[4][n][i][j], clean[0][n][i][j], places=9)
        noisy = walk(60, slide_m=0.0, jitter_m=0.0, spine_jitter=0.05)

        def wobble(frames):
            hx = [f["head"][0][3] for f in frames]
            return sum(abs(hx[k + 1] - hx[k]) for k in range(len(hx) - 1))
        smoothed = M.smooth(noisy, ORDER, PARENTS, 7)
        self.assertLess(wobble(smoothed), 0.5 * wobble(noisy))
        for f in smoothed:     # bone lengths kept
            self.assertAlmostEqual(dist(f["spine_01"], f["spine_02"]), dist(REST["spine_01"], REST["spine_02"]), places=6)


class GroundAndLoop(unittest.TestCase):
    def test_ground_puts_planted_balls_on_the_floor(self):
        frames = M.shift(walk(), 0.37)            # captured 37 cm too high
        segs = M.contacts(frames, FPS)
        dz = M.ground_offset(frames, segs, REST)
        self.assertAlmostEqual(dz, -0.37, delta=0.01)

    def test_loop_trim_finds_the_cycle(self):
        frames = walk(150, slide_m=0.0, jitter_m=0.0)
        i, j, d = M.loop_trim(frames, ORDER, PARENTS)
        self.assertEqual((j - i) % PERIOD, 0, (i, j))
        self.assertLess(d, 1e-6)

    def test_cleanup_report(self):
        frames, report = M.cleanup(walk(), ORDER, PARENTS, FPS, REST, {"smooth": 5, "loop": True})
        self.assertGreaterEqual(report["contacts"]["foot_l"], 2)
        self.assertGreater(report["slide_before_m"]["foot_l"], 0.03)
        self.assertLess(report["slide_after_m"]["foot_l"], 0.002)
        self.assertEqual(report["frames_out"], len(frames))
        self.assertLess(report["frames_out"], report["frames_in"])


if __name__ == "__main__":
    unittest.main()
