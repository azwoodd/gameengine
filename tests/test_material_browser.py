"""V1.3 material browser services (blender_addon/services/material_browser.py), no Blender needed."""
import importlib.util
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wb_material_browser", ROOT / "blender_addon/services/material_browser.py")
MB = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = MB
spec.loader.exec_module(MB)


def png(w, h):
    raw = b"".join(b"\x00" + b"\x80\x80\x80" * w for _ in range(h))

    def chunk(k, d):
        return struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + \
        chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def jpeg_header(w, h):
    """Enough of a baseline JPEG for the header parser: SOI, APP0, SOF0."""
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, h, w, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app0 + sof + b"\xff\xd9"


class Classify(unittest.TestCase):
    def test_provider_naming_conventions(self):
        cases = {
            "brick_wall_001_diff_2k.jpg": ("brick_wall_001", "base", 2),
            "brick_wall_001_nor_gl_2k.png": ("brick_wall_001", "normal", 2),
            "brick_wall_001_nor_dx_2k.png": ("brick_wall_001", "normal_dx", 2),
            "brick_wall_001_arm_2k.jpg": ("brick_wall_001", "orm", 2),
            "Bricks076_2K-JPG_Color.jpg": ("bricks076", "base", 2),
            "Bricks076_2K-JPG_NormalGL.jpg": ("bricks076", "normal", 2),
            "Bricks076_2K-JPG_NormalDX.jpg": ("bricks076", "normal_dx", 2),
            "Bricks076_2K-JPG_AmbientOcclusion.jpg": ("bricks076", "ao", 2),
            "Bricks076_2K-JPG_Roughness.jpg": ("bricks076", "roughness", 2),
            "Bricks076_2K-JPG_Displacement.jpg": ("bricks076", "ignored", 2),
            "rock_4K_Albedo.jpg": ("rock", "base", 4),
            "rock_4K_Gloss.jpg": ("rock", "gloss", 4),
            "Metal_Plate_metallic.png": ("metal_plate", "metallic", None),
        }
        for name, want in cases.items():
            self.assertEqual(MB.classify(name), want, name)
        self.assertIsNone(MB.classify("readme.png"))


class Scan(unittest.TestCase):
    def test_sets_roles_resolutions_and_conventions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ph = root / "polyhaven" / "brick"
            ph.mkdir(parents=True)
            for f in ("brick_wall_001_diff_1k.jpg", "brick_wall_001_diff_2k.jpg", "brick_wall_001_diff_4k.jpg",
                      "brick_wall_001_nor_gl_2k.png", "brick_wall_001_nor_dx_2k.png", "brick_wall_001_arm_2k.jpg",
                      "brick_wall_001_disp_2k.png"):
                (ph / f).write_bytes(b"x")
            acg = root / "ambientcg" / "Tiles"
            acg.mkdir(parents=True)
            for f in ("Tiles012_2K-JPG_Color.jpg", "Tiles012_2K-JPG_NormalDX.jpg", "Tiles012_2K-JPG_Roughness.jpg",
                      "Tiles012_2K-JPG_Metalness.tif"):
                (acg / f).write_bytes(b"x")
            sets = {s["name"]: s for s in MB.scan_folder(root)}
            self.assertEqual(sorted(sets), ["brick_wall_001", "tiles012"])
            b = sets["brick_wall_001"]
            self.assertEqual(Path(b["files"]["base"]).name, "brick_wall_001_diff_2k.jpg")  # preferred 2k
            self.assertEqual(sorted(b["files"]), ["base", "normal", "orm"])
            self.assertEqual(b["problems"], [])
            t = sets["tiles012"]
            self.assertEqual(sorted(t["files"]), ["base", "metallic", "normal", "roughness"])
            # V1.4 Phase T: a DirectX-only set is no longer refused - it imports with the green flip
            self.assertEqual(Path(t["files"]["normal"]).name, "Tiles012_2K-JPG_NormalDX.jpg")
            self.assertTrue(t["flip_green"])
            self.assertFalse(b["flip_green"])                               # GL normal preferred over DX
            self.assertTrue(any("converted to PNG" in n for n in t["notes"]))
            big = MB.scan_folder(root, preferred_k=8)
            self.assertEqual(Path({s["name"]: s for s in big}["brick_wall_001"]["files"]["base"]).name,
                             "brick_wall_001_diff_4k.jpg")                     # no 8k: largest


class Diagnostics(unittest.TestCase):
    def test_sizes_missing_damaged_and_oversize(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "a.png").write_bytes(png(8, 4))
            (d / "b.jpg").write_bytes(jpeg_header(2048, 1024))
            (d / "c.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 10)
            (d / "d.gif").write_bytes(b"GIF89a")
            self.assertEqual(MB.image_size(d / "a.png"), (8, 4))
            self.assertEqual(MB.image_size(d / "b.jpg"), (2048, 1024))
            self.assertIsNone(MB.image_size(d / "c.png"))
            problems, notes = MB.texture_problems({"base": d / "b.jpg", "normal": d / "a.png", "orm": d / "missing.png",
                                                   "ao": d / "c.png", "roughness": d / "d.gif", "metallic": None},
                                                  max_size=1024, label="Wall")
            text = "\n".join(problems)
            self.assertIn("Wall: orm texture missing", text)
            self.assertIn("ao c.png: unreadable", text)
            self.assertIn("roughness d.gif: unsupported format", text)
            self.assertTrue(any("compiled down to 1024" in n for n in notes))
            self.assertTrue(any("differ in size" in n for n in notes))
            self.assertEqual(MB.texture_problems({"base": d / "a.png"})[0], [])


class Browse(unittest.TestCase):
    def test_library_categories_and_search(self):
        library = {e["name"]: e for e in json.loads((ROOT / "assets/starter_materials.json").read_text(encoding="utf-8"))["materials"]}
        items = MB.library_items(library)
        cats = {i["name"]: i["category"] for i in items}
        self.assertEqual(cats["brick"], "BUILDING")
        self.assertEqual(cats["gravel"], "GROUND")
        self.assertEqual(cats["asphalt"], "ROAD")
        self.assertEqual(cats["lamp_glow"], "LIGHT")
        self.assertNotIn("CUSTOM", set(cats.values()))       # every starter material has a category
        ground = [i["name"] for i in MB.filter_items(items, "", "GROUND")]
        self.assertIn("rock", ground)
        self.assertNotIn("brick", ground)
        self.assertEqual([i["name"] for i in MB.filter_items(items, "poly haven tracks", "ALL")], ["gravel"])
        self.assertEqual([i["name"] for i in MB.filter_items(items, "rock face")], ["rock"])   # provider title
        self.assertEqual(MB.filter_items(items, "no such thing"), [])

    def test_duplicates_and_variation_names(self):
        groups = MB.duplicate_groups([("Brick", ("lib", "brick"), 3), ("Brick.001", ("lib", "brick"), 5),
                                      ("Wall.002", ("img", "w.png"), 1), ("Wall.003", ("img", "w.png"), 4),
                                      ("Glass", ("lib", "glass"), 1), ("Odd", None, 2), ("Odd.001", None, 2)])
        self.assertEqual(groups, [("Brick", ["Brick.001"]), ("Wall.003", ["Wall.002"])])
        self.assertEqual(MB.variation_name("Brick.001", set()), "Brick variation")
        self.assertEqual(MB.variation_name("Brick", {"Brick variation", "Brick variation 2"}), "Brick variation 3")


if __name__ == "__main__":
    unittest.main()
