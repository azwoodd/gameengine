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
        walk = json.loads((ROOT / "fixtures/character/standard/clips/walk.json").read_text())
        self.assertEqual(walk["motion_source"], "pelvis")
        self.assertAlmostEqual(walk["root_speed_mps"], 1.4, places=3)
        doc = json.loads((ROOT / "fixtures/character/standard/character.json").read_text())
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
                self.assertEqual((Path(tmp) / rel).read_text(), (ROOT / "fixtures/character/standard" / rel).read_text(), rel)
            self.assertEqual((Path(tmp) / "body.skm").read_bytes(), (ROOT / "fixtures/character/standard/body.skm").read_bytes())


if __name__ == "__main__":
    unittest.main()
