"""V1.3 Prepare Imported Asset rules (blender_addon/services/prepare.py), no Blender needed.

    python3 -B -m unittest tests.test_prepare -v
"""
import importlib.util
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wb_prepare", ROOT / "blender_addon/services/prepare.py")
P = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = P
spec.loader.exec_module(P)


class PrepareRules(unittest.TestCase):
    def test_collision_keeps_structure_and_drops_decoration(self):
        self.assertEqual(P.classify_collision("Brickwall", (10, 0.3, 6), 500)[0], "mesh")
        self.assertEqual(P.classify_collision("Stairs.001", (3, 1, 2.5), 80)[0], "mesh")
        self.assertEqual(P.classify_collision("Ivy_leaves_02", (2, 0.4, 3), 9000)[0], "none")
        self.assertEqual(P.classify_collision("bolt", (0.05, 0.05, 0.1), 40)[0], "none")
        self.assertEqual(P.classify_collision("Cable_run", (6, 0.05, 0.05), 300)[0], "none")
        self.assertEqual(P.classify_collision("Empty plane", (2, 2, 0), 0)[0], "none")

    def test_scale(self):
        self.assertFalse(P.needs_scale_bake((0.01, 0.01, 0.01)))
        self.assertTrue(P.needs_scale_bake((-1, 1, 1)))
        self.assertTrue(P.needs_scale_bake((1, 2, 1)))
        self.assertTrue(P.mirrored((-1, 1, 1)) and not P.mirrored((-1, -1, 1)))
        self.assertIn("another unit", P.scale_advice(0.03))
        self.assertIn("centimetres", P.scale_advice(4000))
        self.assertIsNone(P.scale_advice(12))

    def test_alpha_and_lods(self):
        self.assertEqual(P.alpha_mode("OPAQUE", False, 1.0), "opaque")
        self.assertEqual(P.alpha_mode("DITHERED", True, 1.0), "mask")
        self.assertEqual(P.alpha_mode("BLENDED", True, 1.0), "blend")
        self.assertEqual(P.alpha_mode("DITHERED", False, 0.4), "blend")
        self.assertEqual(P.lod_choice(50000), (True, "0.5, 0.25"))
        self.assertEqual(P.lod_choice(500), (False, None))
        self.assertEqual(P.triangle_count([3, 4, 5]), 6)


CUBE_V = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)]
CUBE_F = [[0, 3, 2, 1], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]   # outward (CCW)


class NormalDiagnostics(unittest.TestCase):
    def test_outward_cube_is_clean(self):
        r = P.winding_report(CUBE_V, CUBE_F)
        self.assertTrue(r["closed"])
        self.assertAlmostEqual(r["signed_volume"], 1.0)
        self.assertEqual((r["inconsistent_edges"], r["inside_out"], r["degenerate"]), (0, False, 0))
        self.assertEqual(P.normal_findings("cube", r), ([], []))

    def test_inside_out_cube(self):
        r = P.winding_report(CUBE_V, [list(reversed(f)) for f in CUBE_F])
        self.assertTrue(r["inside_out"])
        self.assertAlmostEqual(r["signed_volume"], -1.0)
        fix, warn = P.normal_findings("cube", r)
        self.assertTrue(any("inside out" in f for f in fix))
        self.assertEqual(warn, [])

    def test_one_flipped_face(self):
        faces = [list(f) for f in CUBE_F]
        faces[2].reverse()
        r = P.winding_report(CUBE_V, faces)
        self.assertEqual(r["inconsistent_edges"], 4)
        self.assertFalse(r["inside_out"])                # inconsistent first; orientation is decided after fixing
        fix, _ = P.normal_findings("cube", r)
        self.assertTrue(any("opposite directions" in f for f in fix))

    def test_open_mesh_degenerate_and_nonmanifold(self):
        v = [(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (2, 0, 0), (0.5, 0.5, 1), (3, 0, 0)]
        faces = [[0, 1, 2, 3], [1, 4, 2], [1, 2, 5], [4, 4, 6], [0, 6, 3]]   # [4,4,6] is degenerate
        r = P.winding_report(v, faces)
        self.assertFalse(r["closed"])
        self.assertEqual(r["nonmanifold_edges"], 1)        # edge 1-2 has three faces
        self.assertEqual(r["degenerate"], 1)
        fix, warn = P.normal_findings("plane", r, flipped_corner_fraction=0.4, has_custom_normals=True)
        self.assertEqual(len(warn), 3)
        self.assertTrue(any("custom (split) normals" in w for w in warn))
        _, warn = P.normal_findings("plane", r, flipped_corner_fraction=0.4, has_custom_normals=False)
        self.assertEqual(len(warn), 2)


if __name__ == "__main__":
    unittest.main()
