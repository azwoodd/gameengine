"""V1.4 brief §12: lightweight overview meshes (no Blender). Uses the committed Castlefield chunk when present."""
import importlib.util
import json
from pathlib import Path
import struct
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wb_overview_t", ROOT / "blender_addon/services/overview.py")
OV = importlib.util.module_from_spec(spec)
spec.loader.exec_module(OV)
CASTLEFIELD = ROOT / "worlds/castlefield/source"


def tiny_glb(points):
    blob = b"".join(struct.pack("<3f", *p) for p in points)
    doc = {"asset": {"version": "2.0"}, "buffers": [{"byteLength": len(blob)}],
           "bufferViews": [{"buffer": 0, "byteLength": len(blob)}],
           "accessors": [{"bufferView": 0, "componentType": 5126, "count": len(points), "type": "VEC3"}],
           "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}]}
    js = json.dumps(doc).encode()
    js += b" " * (-len(js) % 4)
    return (b"glTF" + struct.pack("<II", 2, 12 + 8 + len(js) + 8 + len(blob)) + struct.pack("<I", len(js)) + b"JSON"
            + js + struct.pack("<I", len(blob)) + b"BIN\0" + blob)


class Overview(unittest.TestCase):
    def test_glb_and_frames(self):
        pts = [(1.0, 2.0, 3.0), (-1.0, 0.5, 0.0)]
        self.assertEqual(OV.glb_positions(tiny_glb(pts)), pts)
        self.assertEqual(OV.to_authoring([(1.0, 2.0, 3.0)], [10, 20, 30]), [(11.0, 17.0, 32.0)])
        with self.assertRaises(ValueError):
            OV.glb_positions(b"nope")

    def test_grid_fills_and_averages(self):
        pts = [(x + 0.2, y + 0.1, 5.0 + x * 0.1) for x in range(0, 21) for y in range(0, 21)
               if not (5 <= x < 15 and 5 <= y < 15)]                      # a hole around node (10, 10)
        verts, faces = OV.grid_mesh(pts, (0, 0, 20, 20), 10.0)
        self.assertEqual((len(verts), len(faces)), (9, 4))
        z = {(round(v[0]), round(v[1])): v[2] for v in verts}
        self.assertAlmostEqual(z[(20, 0)], 6.75)                # mean of x = 15..20 -> 5 + 1.75
        self.assertIn((10, 10), z)                             # empty node filled from neighbours
        self.assertAlmostEqual(z[(10, 10)], (5.2 + 6.75 + 5.95 + 5.95) / 4)   # mean of its 4 neighbours

    def test_boxes(self):
        verts, faces = OV.box_mesh([[0, 0, 0, 1, 2, 3]], base=5)
        self.assertEqual((len(verts), len(faces)), (8, 6))
        self.assertEqual(min(min(f) for f in faces), 5)

    @unittest.skipUnless((CASTLEFIELD / "chunks/c_0_0/chunk.json").is_file(), "Castlefield fixture absent")
    def test_castlefield_chunk_is_small(self):
        doc = json.loads((CASTLEFIELD / "chunks/c_0_0/chunk.json").read_text(encoding="utf-8"))
        verts, faces, stats = OV.chunk_overview(CASTLEFIELD, doc, 10.0)
        self.assertGreater(stats["terrain_source_vertices"], 50000)
        self.assertLess(stats["overview_vertices"], 2000)          # >25x lighter
        self.assertEqual(stats["structures"], sum(1 for r in doc["records"]
                                                  if r["kind"] in ("building", "bridge", "water_wall")))
        zs = [v[2] for v in verts[:26 * 26]]
        terr = [r for r in doc["records"] if r["kind"] == "terrain"]
        lo = min(r["bounds_m"][2] for r in terr)
        hi = max(r["bounds_m"][5] for r in terr)
        self.assertTrue(all(lo - 0.01 <= z <= hi + 0.01 for z in zs), (lo, hi, min(zs), max(zs)))


if __name__ == "__main__":
    unittest.main()
