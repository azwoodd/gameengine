"""The compiler's validation of a Window material's `window` record, with and without an interior picture."""
import json
from pathlib import Path
import re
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
        picture = {"columns": 3, "rows": 2, "depth": 0.6}
        self.assertEqual(textures.window_record(dict(DRAWN, picture=picture)), dict(DRAWN, picture=picture))

    def test_bad_pictures_are_refused(self):
        good = {"columns": 1, "rows": 1, "depth": 0.6}
        for bad in ({}, dict(good, columns=0), dict(good, columns=9), dict(good, columns=1.5), dict(good, rows=0),
                    dict(good, depth=0.0), dict(good, depth=2.0), dict(good, projection="dome"), dict(good, extra=1)):
            with self.subTest(bad=bad), self.assertRaises(Exception):
                textures.window_record(dict(DRAWN, picture=bad))


class SurfaceListTests(unittest.TestCase):
    """The engine, compiler, add-on and schemas each keep the surface names; collision stores the position."""

    @staticmethod
    def names(path, pattern):
        block = re.search(pattern, (ROOT / path).read_text(encoding="utf-8"), re.S).group(1)
        return re.findall(r'"([a-z_]+)"', block)

    def test_every_list_has_the_engine_names(self):
        engine = self.names("engine/assets/Payloads.cpp", r"kSurfaceNames[^{]*\{(.*?)\}")
        self.assertIn("window", engine)
        self.assertEqual(self.names("tools/assetc/payloads.py", r"\nSURFACES = \[(.*?)\]"), engine)
        self.assertEqual(self.names("blender_addon/services/common.py", r"\nSURFACES = \((.*?)\)"), engine)
        self.assertEqual(sorted(self.names("geo_worker/assemble.py", r"\nSURFACES = \{(.*?)\}")), sorted(engine))
        for folder in ("schemas", "blender_addon/schemas"):
            for name in ("revision.v3.schema.json", "source.v2.schema.json"):
                found = []

                def walk(node):
                    if isinstance(node, dict):
                        if "water_edge" in node.get("enum", []):
                            found.append(node["enum"])
                        for value in node.values():
                            walk(value)
                    elif isinstance(node, list):
                        for value in node:
                            walk(value)

                walk(json.loads((ROOT / folder / name).read_text(encoding="utf-8")))
                self.assertEqual(found, [engine], f"{folder}/{name}")


if __name__ == "__main__":
    unittest.main()
