"""V1.4 Phase T: texture naming profiles, DDS header inspection and the material browser's DDS / legacy scanning.
Synthetic files only (tests/ddsgen.py) - game-style names, original content."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ddsgen  # noqa: E402


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


TN = load("wb_texture_naming_t", "blender_addon/services/texture_naming.py")
MB = load("wb_material_browser_t", "blender_addon/services/material_browser.py")


class Profiles(unittest.TestCase):
    def test_legacy_suffixes(self):
        self.assertEqual(TN.classify("im_road_001.dds", "legacy")["role"], "base")       # no suffix = base
        self.assertEqual(TN.classify("im_road_001_d.dds", "legacy")["role"], "base")
        n = TN.classify("im_road_001_n.dds", "legacy")
        self.assertEqual((n["set"], n["role"]), ("im_road_001", "normal"))
        s = TN.classify("im_road_001_s.dds", "legacy")
        self.assertEqual(s["role"], "unassigned")                                         # never guessed
        self.assertIn("ambiguous", s["note"])
        self.assertEqual(TN.classify("IM_Road_001_N.DDS", "legacy")["set"], "IM_Road_001")  # case kept for display

    def test_custom_rules_win(self):
        rules = [{"suffix": "_s", "role": "specular"}, {"suffix": "_gl", "role": "gloss"}]
        self.assertEqual(TN.classify("kerb_s.dds", "custom", rules)["role"], "specular")
        self.assertEqual(TN.classify("kerb_gl.png", "legacy", rules)["role"], "gloss")
        self.assertEqual(TN.classify("kerb_s.dds", "custom", [{"suffix": "_s", "role": "bogus"}])["role"],
                         "unassigned")

    def test_standard_and_auto(self):
        self.assertEqual(TN.classify("brick_wall_001_diff_2k.jpg", "standard")["role"], "base")
        dx = TN.classify("Tiles012_2K-JPG_NormalDX.jpg", "standard")
        self.assertEqual((dx["role"], dx["directx"]), ("normal", True))
        self.assertIsNone(TN.classify("im_road_001_n.dds", "standard"))   # legacy names are not standard
        self.assertEqual(TN.classify("im_road_001_n.dds", "auto")["role"], "normal")
        self.assertEqual(TN.classify("rock_4K_Gloss.jpg", "auto")["role"], "gloss")
        self.assertEqual(TN.classify("rock_preview.jpg", "auto")["role"], "unassigned")

    def test_colorspace(self):
        self.assertEqual(TN.suggested_colorspace("base"), "sRGB")
        for role in ("normal", "roughness", "orm", "gloss", "ao"):
            self.assertEqual(TN.suggested_colorspace(role), "Non-Color")


class DdsHeader(unittest.TestCase):
    def test_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            want = {"DXT1": ("BC1", "maybe", 3), "DXT5": ("BC3", True, 4), "ATI1": ("BC4", False, 1),
                    "ATI2": ("BC5", False, 2), "BC1_SRGB": ("BC1_SRGB", "maybe", 3), "BC5": ("BC5", False, 2),
                    "RGBA8": ("RGBA8", True, 4), "ARGB8": ("ARGB8", True, 4)}
            for fmt, (name, alpha, ch) in want.items():
                info = TN.dds_info(ddsgen.write(d / f"{fmt}.dds", 8, 16, lambda x, y: (1, 2, 3, 255), fmt))
                self.assertEqual((info["format"], info["alpha"], info["channels"], info["width"], info["height"]),
                                 (name, alpha, ch, 8, 16), fmt)
                self.assertTrue(info["supported"], fmt)
            bad = TN.dds_info(ddsgen.write(d / "sky.dds", 8, 8, lambda x, y: (0, 0, 0, 0), "BC6H"))
            self.assertFalse(bad["supported"])
            self.assertIn("HDR", bad["problem"])
            (d / "fake.dds").write_bytes(b"PNG not really")
            self.assertIsNone(TN.dds_info(d / "fake.dds"))
            self.assertEqual(MB.image_size(d / "DXT1.dds"), (8, 16))


class LegacyFolder(unittest.TestCase):
    """The Phase T acceptance folder: an existing DDS library with game-style names, used as-is."""

    def test_scan_legacy_dds_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "roads"
            d.mkdir()
            px = lambda x, y: (90, 90, 95, 255)   # noqa: E731
            for name, fmt in (("im_road_001.dds", "DXT1"), ("im_road_001_n.dds", "ATI2"),
                              ("im_road_001_s.dds", "DXT5"), ("im_kerb_02.dds", "DXT5"),
                              ("im_kerb_02_n.dds", "DXT5"), ("sky_hdr.dds", "BC6H")):
                ddsgen.write(d / name, 16, 16, px, fmt)
            before = sorted(p.name for p in d.iterdir())
            self.assertEqual(MB.scan_folder(d), [])                 # the standard profile finds no role words
            sets = {s["name"]: s for s in MB.scan_folder(d, profile="legacy")}
            self.assertEqual(sorted(sets), ["im_kerb_02", "im_road_001", "sky_hdr"])
            road = sets["im_road_001"]
            self.assertEqual({r: Path(p).name for r, p in road["files"].items()},
                             {"base": "im_road_001.dds", "normal": "im_road_001_n.dds"})
            self.assertEqual(sorted((e["name"], e["role"]) for e in road["entries"]),
                             [("im_road_001.dds", "base"), ("im_road_001_n.dds", "normal"),
                              ("im_road_001_s.dds", "unassigned")])
            self.assertTrue(any("ambiguous" in n for n in road["notes"]))
            self.assertEqual(road["problems"], [])
            self.assertIn("HDR", " ".join(sets["sky_hdr"]["problems"]))
            problems, _ = MB.texture_problems(road["files"])
            self.assertEqual(problems, [])
            problems, _ = MB.texture_problems({"base": d / "sky_hdr.dds"})
            self.assertTrue(problems and "BC6H" in problems[0], problems)
            self.assertEqual(sorted(p.name for p in d.iterdir()), before)   # nothing renamed or written

    def test_gloss_set_becomes_inverted_roughness(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for f in ("rock_4K_Albedo.jpg", "rock_4K_Gloss.jpg", "rock_4K_Normal.jpg"):
                (d / f).write_bytes(b"x")
            s = MB.scan_folder(d)[0]
            self.assertEqual(sorted(s["files"]), ["base", "gloss", "normal"])
            self.assertTrue(any("1 - gloss" in n for n in s["notes"]))


if __name__ == "__main__":
    unittest.main()
