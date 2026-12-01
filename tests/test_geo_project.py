"""V1.3 New Geographic Project layout (blender_addon/services/geo_project.py), no Blender needed."""
import datetime
import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wb_geo_project", ROOT / "blender_addon/services/geo_project.py")
G = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = G
spec.loader.exec_module(G)


class GeoProject(unittest.TestCase):
    def test_manchester_test_area_matches_castlefield_layout(self):
        # The user's Manchester authoring area: E 383000-383500, N 397500-397750 -> 2 chunks, 8 tiles of 125 m.
        layout = G.plan_area(383000, 397500, 383500, 397750)
        self.assertEqual((layout["origin_e"], layout["origin_n"]), (383000, 397500))
        self.assertEqual(layout["chunks"], [[0, 0], [1, 0]])
        self.assertEqual(layout["tiles"], 8)
        world = G.world_record(layout, "b0682fd8-4ac7-4461-a097-a3cda8af455f")
        castlefield = json.loads((ROOT / "worlds/castlefield/world.json").read_text(encoding="utf-8"))
        for key in ("crs", "origin_e", "origin_n", "chunk_m", "cell_m", "buffer_m"):
            self.assertEqual(world[key], castlefield[key], key)
        geo = G.geo_record(layout, "Manchester", today=datetime.date(2026, 11, 30))
        cf = json.loads((ROOT / "worlds/castlefield/geo.json").read_text(encoding="utf-8"))
        for key in ("acquire_chunks", "acquire_margin_m", "ea_products", "overture_release", "overture_types",
                    "terrain_spacing_m", "driving_side"):
            self.assertEqual(geo[key], cf[key], key)
        self.assertTrue(geo["h0_pending"])

    def test_unaligned_area_snaps_to_the_chunk_grid(self):
        layout = G.plan_area(383120, 397610, 383380, 397900, chunk_m=250)
        self.assertEqual((layout["origin_e"], layout["origin_n"]), (383000, 397500))
        self.assertEqual(layout["chunks"], [[0, 0], [1, 0], [0, 1], [1, 1]])

    def test_rejections(self):
        for args in ((10, 10, 5, 20), (-10, 0, 100, 100), (0, 0, 800000, 10), (0, 0, 6000, 100)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                G.plan_area(*args)
        with self.assertRaises(ValueError):
            G.plan_area(0, 0, 100, 100, chunk_m=250, cell_m=100)
        with self.assertRaises(ValueError):
            G.geo_record(G.plan_area(0, 0, 100, 100), "x", surface="lidar")

    def test_world_record_is_schema_valid(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("jsonschema not installed")
        schema = json.loads((ROOT / "schemas/world.schema.json").read_text(encoding="utf-8"))
        jsonschema.validate(G.world_record(G.plan_area(383000, 397500, 383500, 397750)), schema)


if __name__ == "__main__":
    unittest.main()
