"""V1.4 Phase T: texture folder import rows, remembered mappings and set -> material specs (no Blender)."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ddsgen  # noqa: E402

spec = importlib.util.spec_from_file_location("wb_texture_import_t", ROOT / "blender_addon/services/texture_import.py")
TI = importlib.util.module_from_spec(spec)
spec.loader.exec_module(TI)


def library(d):
    px = lambda x, y: (100, 100, 100, 255)   # noqa: E731
    for name, fmt in (("im_road_001.dds", "DXT1"), ("im_road_001_n.dds", "ATI2"), ("im_road_001_s.dds", "DXT5"),
                      ("im_kerb_02.dds", "DXT5"), ("im_kerb_02_n.dds", "BC5"), ("sky.dds", "BC6H"),
                      ("sign_arrow.dds", "RGBA8")):
        ddsgen.write(d / name, 16, 16, px, fmt)
    (d / "readme.txt").write_text("not a texture", encoding="utf-8")


class NormalLayouts(unittest.TestCase):
    """Two-channel normals: BC5 -> RG; a BC3 normal is told apart by its data (DXT5nm: X in alpha, no blue)."""

    def test_layouts_from_the_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            ddsgen.write(d / "wall_n.dds", 16, 16, lambda x, y: (128, 128, 250, 255), "DXT5")          # plain RGB
            ddsgen.write(d / "kerb_n.dds", 16, 16, lambda x, y: (255, 120 + x, 0, 100 + 5 * y), "DXT5")  # DXT5nm
            ddsgen.write(d / "road_n.dds", 16, 16, lambda x, y: (140, 120, 0, 255), "BC5")
            ddsgen.write(d / "road.dds", 16, 16, lambda x, y: (90, 90, 90, 255), "DXT1")
            rows, _ = TI.entries_for(d, "legacy")
            by = {r["name"]: r for r in rows}
            self.assertEqual(by["wall_n.dds"]["layout"], "rgb")
            self.assertEqual(by["kerb_n.dds"]["layout"], "ag")
            self.assertIn("DXT5nm", by["kerb_n.dds"]["note"])
            self.assertEqual(by["road_n.dds"]["layout"], "rg")
            self.assertEqual(by["road.dds"]["layout"], "rgb")
            specs = {s["name"]: s for s in TI.material_specs(rows)}
            self.assertEqual(specs["kerb"]["normal_layout"], "ag")
            self.assertEqual(specs["road"]["normal_layout"], "rg")
            self.assertEqual(specs["wall"]["normal_layout"], "rgb")

    def test_layout_remembered_and_validated(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            ddsgen.write(d / "wall_n.dds", 16, 16, lambda x, y: (128, 128, 250, 255), "DXT5")
            rows, _ = TI.entries_for(d, "legacy")
            rows[0]["layout"] = "ag"
            TI.save_mappings(d / "m.json", rows, d)
            fresh, _ = TI.entries_for(d, "legacy")
            TI.apply_mappings(fresh, TI.load_mappings(d / "m.json"), d)
            self.assertEqual(fresh[0]["layout"], "ag")
            data = TI.load_mappings(d / "m.json")
            next(iter(data["folders"].values()))["wall_n.dds"]["layout"] = "xyz"
            fresh, _ = TI.entries_for(d, "legacy")
            TI.apply_mappings(fresh, data, d)
            self.assertEqual(fresh[0]["layout"], "rgb")


class Rows(unittest.TestCase):
    def test_rows_and_header_facts(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            library(d)
            rows, truncated = TI.entries_for(d, "legacy")
            self.assertFalse(truncated)
            by = {r["name"]: r for r in rows}
            self.assertEqual(len(rows), 7)
            self.assertEqual((by["im_road_001.dds"]["role"], by["im_road_001.dds"]["format"]), ("base", "DDS BC1"))
            self.assertEqual(by["im_road_001_n.dds"]["channels"], 2)
            self.assertEqual(by["im_road_001_s.dds"]["role"], "unassigned")
            self.assertEqual(by["im_kerb_02.dds"]["alpha"], "yes")
            self.assertIn("BC6H", by["sky.dds"]["problem"])
            self.assertEqual(TI.colorspace(by["im_road_001.dds"]), "sRGB")
            self.assertEqual(TI.colorspace(by["im_road_001_n.dds"]), "Non-Color")
            rows, truncated = TI.entries_for(d, "legacy", limit=3)
            self.assertTrue(truncated)
            self.assertEqual(len(rows), 3)

    def test_rules(self):
        self.assertEqual(TI.parse_rules("_s=specular; _h = height, _x=nonsense; junk"),
                         [{"suffix": "_s", "role": "specular"}, {"suffix": "_h", "role": "height"},
                          {"suffix": "_x", "role": "unassigned"}])


class Specs(unittest.TestCase):
    def test_sets_to_materials(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            library(d)
            rows, _ = TI.entries_for(d, "legacy")
            specs = {s["name"]: s for s in TI.material_specs(rows)}
            self.assertEqual(sorted(specs), ["im_kerb_02", "im_road_001", "sign_arrow", "sky"])
            road = specs["im_road_001"]
            self.assertEqual(sorted(road["files"]), ["base", "normal"])
            self.assertEqual(road["problems"], [])
            self.assertTrue(any("im_road_001_s.dds" in n for n in road["notes"]))
            self.assertTrue(any("two-channel" in n for n in road["notes"]))
            self.assertTrue(specs["im_kerb_02"]["alpha_from_base"])
            self.assertEqual(sorted(specs["sign_arrow"]["files"]), ["base"])          # single-texture material
            self.assertTrue(specs["sky"]["problems"])

    def test_user_assigns_s_as_gloss_in_alpha_inverted(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            library(d)
            rows, _ = TI.entries_for(d, "legacy")
            s = next(r for r in rows if r["name"] == "im_road_001_s.dds")
            s.update(role="gloss", channel="A", scale=0.9)
            n = next(r for r in rows if r["name"] == "im_road_001_n.dds")
            n["convention"] = "DIRECTX"
            road = next(x for x in TI.material_specs(rows) if x["name"] == "im_road_001")
            self.assertEqual(road["files"]["gloss"], {"path": s["path"], "channel": "A", "invert": False,
                                                      "scale": 0.9})
            self.assertTrue(road["flip_green"])
            self.assertIn("roughness = 1 - gloss", road["notes"])
            for r in rows:
                if r["set"] == "sky":
                    r["include"] = False
            self.assertNotIn("sky", [x["name"] for x in TI.material_specs(rows)])

    def test_unused_roles_reported(self):
        rows = [{"path": "/x/a.png", "name": "a.png", "set": "a", "role": "base", "include": True, "channel": "L",
                 "invert": False, "scale": 1.0, "convention": "OPENGL", "channels": 3, "alpha": "", "problem": "",
                 "note": ""},
                {"path": "/x/a_op.png", "name": "a_op.png", "set": "a", "role": "opacity", "include": True,
                 "channel": "L", "invert": False, "scale": 1.0, "convention": "OPENGL", "channels": 1, "alpha": "",
                 "problem": "", "note": ""}]
        spec = TI.material_specs(rows)[0]
        self.assertEqual(sorted(spec["files"]), ["base"])
        self.assertTrue(any("opacity" in n for n in spec["notes"]))


class Mappings(unittest.TestCase):
    def test_remembered_per_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "lib"
            d.mkdir()
            library(d)
            cfg = Path(tmp) / "cfg" / "texture_mappings.json"
            rows, _ = TI.entries_for(d, "legacy")
            s = next(r for r in rows if r["name"] == "im_road_001_s.dds")
            s.update(role="specular")
            next(r for r in rows if r["name"] == "sky.dds")["include"] = False
            TI.save_mappings(cfg, rows, d)
            TI.save_mappings(cfg, [], Path(tmp))                 # another folder: kept separately
            fresh, _ = TI.entries_for(d, "legacy")
            self.assertEqual(TI.apply_mappings(fresh, TI.load_mappings(cfg), d), 7)
            by = {r["name"]: r for r in fresh}
            self.assertEqual(by["im_road_001_s.dds"]["role"], "specular")
            self.assertFalse(by["sky.dds"]["include"])
            self.assertEqual(len(TI.load_mappings(cfg)["folders"]), 2)
            cfg.write_text("{broken", encoding="utf-8")
            self.assertEqual(TI.load_mappings(cfg), {})


if __name__ == "__main__":
    unittest.main()
