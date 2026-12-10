"""The art tool (scripts/window_fisheye.py) agrees with the engine: same lens numbers, pictures land where the dome
shows them, and the template's floor and ceiling meet its corner lines."""
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import window_fisheye as fisheye
    from PIL import Image, ImageDraw
except ImportError:                      # numpy and Pillow are only needed to make art
    fisheye = None


@unittest.skipIf(fisheye is None, "needs numpy and Pillow")
class FisheyeArtTests(unittest.TestCase):
    def test_lens_matches_the_shader(self):
        shader = (ROOT / "engine" / "render" / "Shaders.hpp").read_text(encoding="utf-8")
        radius, lens = re.search(r"DOME_RADIUS = ([\d.]+), LENS = ([\d.]+);", shader).groups()
        self.assertEqual((float(radius), float(lens)), (fisheye.DOME_RADIUS, fisheye.LENS))

    def test_converted_picture_lands_where_the_dome_shows_it(self):
        side, R = 900, fisheye.DOME_RADIUS
        for x, y in ((0.0, 0.0), (0.8, 0.6), (-0.9, -0.2)):
            source = Image.new("RGB", (side, side), (0, 0, 0))
            u, v = (x / R * 0.5 + 0.5) * side, (0.5 - y / R * 0.5) * side
            ImageDraw.Draw(source).ellipse([u - 12, v - 12, u + 12, v + 12], fill=(255, 255, 255))
            out = fisheye.convert(source, 512)
            at = tuple(int(c) for c in fisheye.fisheye_pixel(x, y, 512))
            self.assertGreater(out.getpixel(at)[0], 200, f"window point {(x, y)} -> {at}")

    def test_template_floor_and_ceiling_meet_the_corner_lines(self):
        image = fisheye.template(1024)
        for sign in (-1, 1):                              # floor, then ceiling
            wall = image.getpixel(tuple(int(c) for c in fisheye.fisheye_pixel(1.05, 0.97 * sign, 1024)))
            self.assertGreater(wall[2], 135, f"just outside the corner line is side wall, got {wall}")


if __name__ == "__main__":
    unittest.main()
