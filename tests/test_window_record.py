"""The compiler's validation of a Window material's `window` record, with and without an interior picture."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "assetc"))
import textures  # noqa: E402

DRAWN = {"type": "residential", "room_depth_m": 4.5, "room_width_m": 3.6, "room_height_m": 2.8,
         "lit_fraction": 0.55, "seed": 3, "mapping": "uv"}


class WindowRecordTests(unittest.TestCase):
    def test_drawn_rooms_record_is_unchanged(self):
        self.assertEqual(textures.window_record(dict(DRAWN)), DRAWN)

    def test_picture_record_is_kept(self):
        for projection in ("dome", "flat"):
            picture = {"columns": 3, "rows": 2, "depth": 0.6, "projection": projection}
            got = textures.window_record(dict(DRAWN, picture=picture))
            self.assertEqual(got, dict(DRAWN, picture=picture))

    def test_bad_pictures_are_refused(self):
        good = {"columns": 1, "rows": 1, "depth": 0.6, "projection": "dome"}
        for bad in ({}, dict(good, columns=0), dict(good, columns=9), dict(good, columns=1.5), dict(good, rows=0),
                    dict(good, depth=0.0), dict(good, depth=2.0), dict(good, projection="cube"), dict(good, extra=1)):
            with self.subTest(bad=bad), self.assertRaises(Exception):
                textures.window_record(dict(DRAWN, picture=bad))


if __name__ == "__main__":
    unittest.main()
