"""V1.3 automatic rigging assistance (blender_addon/services/rig_fit.py) on synthetic humanoid meshes."""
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
R = load("rig_fit")


def box(c, half, step=0.03):
    """Points on a box's surface (a coarse 'mesh')."""
    out = []
    nx, ny, nz = (max(1, int(2 * h / step)) for h in half)
    for i in range(nx + 1):
        for j in range(ny + 1):
            for k in range(nz + 1):
                u, v, w = (-1 + 2 * i / nx, -1 + 2 * j / ny, -1 + 2 * k / nz)
                if max(abs(u), abs(v), abs(w)) > 0.999:
                    out.append((c[0] + u * half[0], c[1] + v * half[1], c[2] + w * half[2]))
    return out


def segment(a, b, r, step=0.03):
    """Points around a limb from a to b (a square tube of half-width r)."""
    out = []
    L = math.dist(a, b)
    n = max(2, int(L / step))
    for k in range(n + 1):
        t = k / n
        p = [a[i] + (b[i] - a[i]) * t for i in range(3)]
        for dx in (-r, r):
            for dy in (-r, r):
                for dz in (-r, 0, r):
                    out.append((p[0] + dx, p[1] + dy, p[2] + dz))
    return out


def humanoid(height=1.80, arms="T"):
    s = height / 1.80
    v = []
    v += box((0, 0, 1.25 * s), (0.17 * s, 0.10 * s, 0.30 * s))            # torso 0.95 .. 1.55
    v += box((0, 0, 1.68 * s), (0.09 * s, 0.10 * s, 0.12 * s))            # head 1.56 .. 1.80
    for side in (1, -1):
        hip = (side * 0.10 * s, 0, 0.92 * s)
        ankle = (side * 0.12 * s, 0.02 * s, 0.08 * s)
        v += segment(hip, ankle, 0.06 * s)
        v += box((side * 0.12 * s, -0.06 * s, 0.035 * s), (0.05 * s, 0.13 * s, 0.035 * s))   # foot, toes forward (-Y)
        shoulder = (side * 0.20 * s, 0, 1.48 * s)
        hand = (side * 0.85 * s, 0, 1.48 * s) if arms == "T" else (side * 0.62 * s, 0, 1.00 * s)
        v += segment(shoulder, hand, 0.04 * s)
    return v


def bones(fit):
    return [{"name": n, "parent": p, "head": fit[n]} for n, p, _ in H.STANDARD]


class Fit(unittest.TestCase):
    def test_t_pose_and_a_pose_validate(self):
        for arms in ("T", "A"):
            fit = R.fit_landmarks(humanoid(arms=arms))
            self.assertEqual(H.validate_skeleton(bones(fit)), [], arms)
            self.assertAlmostEqual(fit["pelvis"][2], 0.97, delta=0.08)     # crotch ~0.92 + 5 %
            self.assertGreater(fit["hand_l"][0], 0.45)
            self.assertLess(fit["hand_r"][0], -0.45)
            self.assertLess(fit["ball_l"][1], fit["foot_l"][1])           # toes forward (-Y)
            if arms == "A":
                self.assertLess(fit["hand_l"][2], 1.15)                    # hands follow the arms down

    def test_scales_with_the_character(self):
        small = R.fit_landmarks(humanoid(1.55))
        self.assertEqual(H.validate_skeleton(bones(small)), [])
        self.assertAlmostEqual(small["pelvis"][2] / R.fit_landmarks(humanoid())["pelvis"][2], 1.55 / 1.80, delta=0.05)

    def test_refusals(self):
        with self.assertRaises(ValueError):
            R.fit_landmarks([(0, 0, z / 100) for z in range(120)] * 2)       # a pole: no legs or arms
        with self.assertRaisesRegex(ValueError, "tall"):
            R.fit_landmarks([(x * 0.01, 0, x * 0.5) for x in range(200)])  # 100 m
        legs_together = [p for p in humanoid() if not (abs(p[0]) < 0.25 and 0.1 < p[2] < 0.9)] + \
            box((0, 0, 0.5), (0.17, 0.08, 0.42))
        with self.assertRaisesRegex(ValueError, "legs"):
            R.fit_landmarks(legs_together)


if __name__ == "__main__":
    unittest.main()
