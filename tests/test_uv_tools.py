"""V1.3 real-world UV projection (blender_addon/services/uv_tools.py), no Blender needed."""
import importlib.util
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wb_uv_tools", ROOT / "blender_addon/services/uv_tools.py")
UV = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = UV
spec.loader.exec_module(UV)

# A 1.5 m wide, 1 m high wall facing -Y (towards the viewer standing south of it), corners counter-clockwise.
WALL = ((0.0, -1.0, 0.0), [(0.0, 0.0, 0.0), (1.5, 0.0, 0.0), (1.5, 0.0, 1.0), (0.0, 0.0, 1.0)])


class Projection(unittest.TestCase):
    def test_brick_on_small_wall_is_real_size_and_upright(self):
        uv = UV.project([WALL], "BOX", tile=(3.0, 3.0))[0]
        us = [u for u, _ in uv]
        vs = [v for _, v in uv]
        self.assertAlmostEqual(max(us) - min(us), 0.5)       # 1.5 m of a 3 m texture
        self.assertAlmostEqual(max(vs) - min(vs), 1 / 3)
        self.assertGreater(uv[3][1], uv[0][1])                # v grows upwards: courses stay horizontal
        self.assertGreater(uv[1][0], uv[0][0])                # u grows left to right seen from the front

    def test_each_wall_reads_left_to_right_from_its_front(self):
        for normal in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0)):
            u_axis, v_axis = UV.box_axes(normal)
            right = UV._cross(tuple(-c for c in normal), (0, 0, 1))   # viewer looks along -normal
            self.assertAlmostEqual(UV._dot(u_axis, right), 1.0)
            self.assertEqual(v_axis, (0.0, 0.0, 1.0))

    def test_rotation_scale_offset(self):
        uv = UV.project([WALL], "BOX", tile=(1.0, 1.0), rotation_deg=90.0, scale=(2.0, 1.0), offset=(0.25, 0.0))[0]
        # (1.5, 0) along u -> rotated 90 deg -> (0, 1.5) -> scaled (0, 1.5) -> offset (0.25, 1.5)
        self.assertAlmostEqual(uv[1][0] - uv[0][0], 0.0, places=9)
        self.assertAlmostEqual(uv[1][1] - uv[0][1], 1.5, places=9)
        self.assertAlmostEqual(uv[0][0], UV.transform_uv(0.0, 0.0, 1, 1, 90, (2, 1), (0.25, 0))[0])

    def test_align_to_a_sloped_roof_face(self):
        roof = ((0.0, -0.7071, 0.7071), [(0, 0, 0), (4, 0, 0), (4, 1, 1), (0, 1, 1)])
        uv = UV.project([roof], "ALIGN", tile=(2.0, 2.0), reference=(roof[1], roof[0]))[0]
        self.assertAlmostEqual(uv[1][0] - uv[0][0], 2.0)                    # 4 m along the eaves
        self.assertAlmostEqual(abs(uv[3][1] - uv[0][1]), math.sqrt(2) / 2, places=4)  # 1.41 m up the slope

    def test_tile_size_sources(self):
        self.assertEqual(UV.tile_size({"tile_m": 3.0}), (3.0, 3.0))
        self.assertEqual(UV.tile_size({"tile_m": 3.0}, material_tile=0.5), (0.5, 0.5))
        self.assertEqual(UV.tile_size({"tile_m": None}), (1.0, 1.0))
        with self.assertRaises(ValueError):
            UV.project([WALL], tile=(0.0, 1.0))


if __name__ == "__main__":
    unittest.main()
