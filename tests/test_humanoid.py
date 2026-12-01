"""V1.2 humanoid standard (blender_addon/services/humanoid.py): validation, name mapping, the Blender ->
runtime character frame (no mirroring, faces -Z), and clip packing (in-place drift removal, gait speed)."""
import importlib.util
import json
import math
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
for name in ("wb_addon", "wb_addon.services"):
    sys.modules.setdefault(name, types.ModuleType(name))
spec = importlib.util.spec_from_file_location("wb_addon.services.humanoid", ROOT / "blender_addon/services/humanoid.py")
H = importlib.util.module_from_spec(spec)
spec.loader.exec_module(H)


def bones(transform=lambda p: p, rename=lambda n: n):
    return [{"name": rename(n), "parent": rename(p) if p else None, "head": transform(h)} for n, p, h in H.STANDARD]


class Validation(unittest.TestCase):
    def test_standard_is_valid(self):
        self.assertEqual(H.validate_skeleton(bones()), [])

    def test_facing_scale_sides_hierarchy(self):
        p = H.validate_skeleton(bones(lambda h: (-h[0], -h[1], h[2])))  # rotated 180: faces +Y
        self.assertTrue(any("faces +Y" in x for x in p), p)
        p = H.validate_skeleton(bones(lambda h: (-h[0], h[1], h[2])))  # mirrored: left on -X
        self.assertTrue(any("left/right" in x for x in p), p)
        p = H.validate_skeleton(bones(lambda h: tuple(100 * c for c in h)))  # centimetres
        self.assertTrue(any("metres" in x for x in p), p)
        b = bones()
        next(x for x in b if x["name"] == "calf_l")["parent"] = "pelvis"
        self.assertTrue(any("calf_l: parent must be thigh_l" in x for x in H.validate_skeleton(b)))

    def test_mixamo_and_rigify_names_map(self):
        inv = {v: k for k, v in H.MIXAMO.items()}
        mix = bones(rename=lambda n: "mixamorig:" + inv[n] if n in inv else n)
        p = H.validate_skeleton(mix)
        self.assertTrue(any("Map Bone Names" in x for x in p), p)
        mapped = [dict(b, name=H.map_name(b["name"]) or b["name"],
                       parent=(H.map_name(b["parent"]) or b["parent"]) if b["parent"] else None) for b in mix]
        self.assertEqual(H.validate_skeleton(mapped), [])
        self.assertEqual(H.map_name("DEF-thigh.L"), "thigh_l")


class Frames(unittest.TestCase):
    def test_conversion_is_a_rotation_facing_minus_z(self):
        m = [row[:3] for row in H.P[:3]]
        det = (m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1]) - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
               + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0]))
        self.assertEqual(det, 1.0)                                   # proper rotation: nothing is mirrored
        self.assertEqual(H.point_to_runtime([0, -1, 0]), [0.0, 0.0, -1.0])  # Blender forward -> runtime forward
        self.assertEqual(H.point_to_runtime([0, 0, 1]), [0.0, 1.0, 0.0])
        self.assertEqual(H.point_to_runtime([1, 0, 0]), [-1.0, 0.0, 0.0])   # character's left stays its left

    def test_decompose_compose_roundtrip(self):
        q = [0.1, -0.3, 0.2, math.sqrt(1 - 0.14)]
        m = H.compose([1, 2, 3], q)
        t, q2, s = H.decompose(m)
        self.assertTrue(all(abs(a - b) < 1e-9 for a, b in zip(q, q2)) and all(abs(c - 1) < 1e-9 for c in s))


class Clips(unittest.TestCase):
    def test_fixture_walk_is_in_place_with_measured_speed(self):
        walk = json.loads((ROOT / "fixtures/character/standard/clips/walk.json").read_text(encoding="utf-8"))
        self.assertEqual(walk["motion_source"], "pelvis")
        self.assertAlmostEqual(walk["root_speed_mps"], 1.4, places=3)
        doc = json.loads((ROOT / "fixtures/character/standard/character.json").read_text(encoding="utf-8"))
        sk = doc["skeleton"]
        first = H.forward_kinematics(sk, walk["samples"][0])
        last = H.forward_kinematics(sk, walk["samples"][-1])
        pelvis = [j["name"] for j in sk["joints"]].index("pelvis")
        self.assertLess(math.dist(first[pelvis], last[pelvis]), 1e-4)  # loop closes in place

    def test_character_document_requires_locomotion(self):
        with self.assertRaisesRegex(ValueError, "walk"):
            H.character_document({}, {}, {"idle": "idle", "run": "run"})

    def test_fixture_is_current(self):
        """The committed fixture equals what tools/character/make_fixture.py produces now."""
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, "-B", str(ROOT / "tools/character/make_fixture.py"), tmp], check=True,
                           capture_output=True)
            for rel in ("character.json", "golden_fk.json", "clips/walk.json", "clips/seated.json", "golden_skin.json"):
                self.assertEqual((Path(tmp) / rel).read_text(encoding="utf-8"), (ROOT / "fixtures/character/standard" / rel).read_text(encoding="utf-8"), rel)
            self.assertEqual((Path(tmp) / "body.skm").read_bytes(), (ROOT / "fixtures/character/standard/body.skm").read_bytes())


if __name__ == "__main__":
    unittest.main()


class Retarget(unittest.TestCase):
    def rig(self, scale=1.0, roll=0.0):
        """Rest matrices: bone frames at the heads, rotated by `roll` about Z (different bone rolls)."""
        c, s = math.cos(roll), math.sin(roll)
        R = [[c, -s, 0], [s, c, 0], [0, 0, 1]]
        return {n: [R[0] + [h[0] * scale], R[1] + [h[1] * scale], R[2] + [h[2] * scale], [0, 0, 0, 1]] for n, p, h in H.STANDARD}

    def walk(self, rest, k):
        """A pose: left thigh swings forward by 0.4 rad about the world X axis, pelvis moves 0.1*k forward."""
        import copy
        pose = copy.deepcopy(rest)
        a = 0.4
        rx = [[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]]
        parents = {n: p for n, p, _ in H.STANDARD}
        order = [n for n, _, _ in H.STANDARD]
        def desc(root):
            out = []
            for n in order:
                q = n
                while q is not None:
                    if q == root:
                        out.append(n)
                        break
                    q = parents[q]
            return out
        hip = [rest["thigh_l"][i][3] for i in range(3)]
        for n in desc("thigh_l"):
            m = pose[n]
            rot = H._mul3(rx, H._rot3(m))
            p = [m[i][3] - hip[i] for i in range(3)]
            p = [hip[i] + sum(rx[i][j] * p[j] for j in range(3)) for i in range(3)]
            pose[n] = [rot[0] + [p[0]], rot[1] + [p[1]], rot[2] + [p[2]], [0, 0, 0, 1]]
        for n in desc("pelvis"):
            pose[n][1][3] -= 0.1 * k
        return pose

    def test_identity_and_proportions(self):
        order = [n for n, _, _ in H.STANDARD]
        parents = {n: p for n, p, _ in H.STANDARD}
        src = self.rig()
        frames = [self.walk(src, k) for k in range(3)]
        same = H.retarget_frames(order, parents, src, frames, src)
        for f, g in zip(frames, same):
            for n in order:
                self.assertLess(max(abs(f[n][i][j] - g[n][i][j]) for i in range(3) for j in range(4)), 1e-9, n)
        tgt = self.rig(scale=0.85, roll=0.7)   # smaller character, every bone rolled differently
        out = H.retarget_frames(order, parents, src, frames, tgt)
        for n in order:
            p = parents[n]
            if p is None or n == "pelvis":
                continue
            rest_len = math.dist([tgt[n][i][3] for i in range(3)], [tgt[p][i][3] for i in range(3)])
            pose_len = math.dist([out[2][n][i][3] for i in range(3)], [out[2][p][i][3] for i in range(3)])
            self.assertAlmostEqual(rest_len, pose_len, places=9)        # target bone lengths kept
        # the motion transfers: left foot forward (-Y) relative to the hip by the same angle, scaled
        def rel(f, rig):
            return [f["foot_l"][i][3] - f["thigh_l"][i][3] for i in range(3)]
        a, b = rel(frames[1], src), rel(out[1], tgt)
        self.assertAlmostEqual(math.atan2(-a[1], -a[2]), math.atan2(-b[1], -b[2]), places=9)
        self.assertAlmostEqual(out[2]["pelvis"][1][3] - out[0]["pelvis"][1][3], -0.2 * 0.85, places=9)  # travel scaled

    def test_t_pose_animation_on_a_pose_rig(self):
        """V1.2: a T-pose source (arms horizontal) drives the standard A-pose rig: arms follow the source
        directions instead of keeping the 42-degree rest difference; legs (same rest) are unchanged."""
        order = [n for n, _, _ in H.STANDARD]
        parents = {n: p for n, p, _ in H.STANDARD}
        a_pose = self.rig()
        t_pose = self.rig()
        for side, sign in (("l", 1), ("r", -1)):
            shoulder = [a_pose[f"upperarm_{side}"][i][3] for i in range(3)]
            hand = [a_pose[f"hand_{side}"][i][3] for i in range(3)]
            ang = -math.atan2(hand[2] - shoulder[2], abs(hand[0] - shoulder[0])) * sign  # raise to horizontal
            ry = [[math.cos(ang), 0, math.sin(ang)], [0, 1, 0], [-math.sin(ang), 0, math.cos(ang)]]
            for n in (f"upperarm_{side}", f"lowerarm_{side}", f"hand_{side}"):
                m = t_pose[n]
                d = [m[i][3] - shoulder[i] for i in range(3)]
                q = [shoulder[i] + sum(ry[i][j] * d[j] for j in range(3)) for i in range(3)]
                rot = H._mul3(ry, H._rot3(m))
                t_pose[n] = [rot[0] + [q[0]], rot[1] + [q[1]], rot[2] + [q[2]], [0, 0, 0, 1]]

        def direction(f, a, b):
            d = [f[b][i][3] - f[a][i][3] for i in range(3)]
            n = math.sqrt(sum(x * x for x in d))
            return [x / n for x in d]

        out = H.retarget_frames(order, parents, t_pose, [t_pose], a_pose)[0]
        for side in ("l", "r"):
            for a, b in ((f"upperarm_{side}", f"lowerarm_{side}"), (f"lowerarm_{side}", f"hand_{side}")):
                src, got = direction(t_pose, a, b), direction(out, a, b)
                self.assertGreater(sum(x * y for x, y in zip(src, got)), 1 - 1e-9, (a, src, got))
        for n in ("thigh_l", "calf_l", "foot_l"):  # same rest: unchanged
            self.assertLess(max(abs(out[n][i][3] - a_pose[n][i][3]) for i in range(3)), 1e-9)
        old = H.retarget_frames(order, parents, t_pose, [t_pose], a_pose, align_rest=False)[0]
        d_old = direction(old, "upperarm_l", "lowerarm_l")
        self.assertLess(d_old[2], -0.5)  # without alignment the arm keeps hanging in the A pose


class MotionCaptureSources(unittest.TestCase):
    """V1.3: CMU-style BVH names and animation-source validation with extra mocap joints."""

    CMU = [("Hips", None, (0, 0, 0.98)), ("LHipJoint", "Hips", (0.05, 0, 0.95)), ("LeftUpLeg", "LHipJoint", (0.10, 0, 0.93)),
           ("LeftLeg", "LeftUpLeg", (0.11, -0.01, 0.50)), ("LeftFoot", "LeftLeg", (0.12, 0.03, 0.08)),
           ("LeftToeBase", "LeftFoot", (0.12, -0.11, 0.02)), ("RHipJoint", "Hips", (-0.05, 0, 0.95)),
           ("RightUpLeg", "RHipJoint", (-0.10, 0, 0.93)), ("RightLeg", "RightUpLeg", (-0.11, -0.01, 0.50)),
           ("RightFoot", "RightLeg", (-0.12, 0.03, 0.08)), ("LowerBack", "Hips", (0, 0, 1.02)),
           ("Spine", "LowerBack", (0, 0.01, 1.10)), ("Spine1", "Spine", (0, 0.01, 1.25)), ("Neck", "Spine1", (0, 0, 1.50)),
           ("Neck1", "Neck", (0, 0, 1.55)), ("Head", "Neck1", (0, -0.02, 1.62)),
           ("LeftShoulder", "Spine1", (0.03, 0, 1.45)), ("LeftArm", "LeftShoulder", (0.18, 0, 1.46)),
           ("LeftForeArm", "LeftArm", (0.38, 0, 1.28)), ("LeftHand", "LeftForeArm", (0.55, 0, 1.12)),
           ("LeftHandIndex1", "LeftHand", (0.60, 0, 1.08)),
           ("RightShoulder", "Spine1", (-0.03, 0, 1.45)), ("RightArm", "RightShoulder", (-0.18, 0, 1.46)),
           ("RightForeArm", "RightArm", (-0.38, 0, 1.28)), ("RightHand", "RightForeArm", (-0.55, 0, 1.12))]

    def rig(self, rename=True):
        out = []
        for n, p, h in self.CMU:
            m = (lambda x: H.map_name(x) or x) if rename else (lambda x: x)
            out.append({"name": m(n), "parent": m(p) if p else None, "head": h})
        return out

    def test_cmu_names_map_and_validate_as_source(self):
        names = {b["name"] for b in self.rig()}
        self.assertTrue({"pelvis", "thigh_l", "calf_r", "spine_01", "spine_02", "neck_01", "head", "hand_r"} <= names)
        self.assertIn("LHipJoint", names)                 # extra joints are kept
        self.assertEqual(H.validate_animation_source(self.rig()), [])
        self.assertTrue(H.validate_skeleton(self.rig()))  # not a full standard skeleton (cannot be the character)
        self.assertIn("Map Bone Names", H.validate_animation_source(self.rig(rename=False))[0])

    def test_source_checks_sides_and_hierarchy(self):
        mirrored = [dict(b, head=(-b["head"][0], b["head"][1], b["head"][2])) for b in self.rig()]
        self.assertTrue(any("swapped" in p for p in H.validate_animation_source(mirrored)))
        broken = [dict(b, parent="pelvis") if b["name"] == "calf_l" else b for b in self.rig()]
        self.assertTrue(any("calf_l" in p for p in H.validate_animation_source(broken)))
