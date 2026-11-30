"""V1.3 publish log / diagnostics helpers (blender_addon/services/publish_log.py), no Blender needed.

    python3 -B -m unittest tests.test_publish_log -v
"""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wb_publish_log", ROOT / "blender_addon/services/publish_log.py")
PL = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = PL
spec.loader.exec_module(PL)


class PublishLogTests(unittest.TestCase):
    def test_append_read_and_trim(self):
        with tempfile.TemporaryDirectory() as tmp:
            for k in range(3):
                PL.append(tmp, {"status": "published", "k": k})
            self.assertEqual([e["k"] for e in PL.read(tmp)], [0, 1, 2])
            old = PL.MAX_LOG_BYTES
            try:
                PL.MAX_LOG_BYTES = 200
                for k in range(3, 20):
                    PL.append(tmp, {"status": "failed", "k": k, "pad": "x" * 20})
            finally:
                PL.MAX_LOG_BYTES = old
            entries = PL.read(tmp, limit=100)
            self.assertEqual(entries[-1]["k"], 19)
            self.assertLess(len(entries), 20)

    def test_output_files_rotate(self):
        with tempfile.TemporaryDirectory() as tmp:
            for k in range(PL.KEEP_OUTPUT_FILES + 5):
                PL.save_output(tmp, f"2026{k:04d}", ["out"], ["err"])
            self.assertEqual(len(list((Path(tmp) / "source/worldbuilder/logs").glob("*.log"))), PL.KEEP_OUTPUT_FILES)

    def test_names_in_problems(self):
        meshes, mats = PL.names_in_problems([
            "mesh Wall.003 slot 2: material Frame2 Metallic: a TEX_NOISE node is not supported here",
            "mesh Roof: no material slots (assign a library or PBR material)",
            "material Brick wall: Base Color image file 'x.png' does not exist"])
        self.assertEqual(meshes, {"Wall.003", "Roof"})
        self.assertEqual(mats, {"Frame2", "Brick wall"})

    def test_stage_durations(self):
        marks = {"preflight passed": (1.5, 1.5), "texture": (2.0, 10.0), "asset": (10.5, 12.0)}
        self.assertEqual(PL.stage_durations(marks, 1.0, 13.0),
                         {"total": 12.0, "preflight": 0.5, "textures": 8.0, "meshes": 1.5})

    def test_report_and_wrap(self):
        entry = {"status": "failed", "exit": 6, "mode": "DELTA", "scope": "ALL", "message": "material X (Brick): " + "y" * 300,
                 "subject": {"kind": "material", "id": "x", "name": "Brick"}, "objects": ["Wall"], "stages": {"total": 3.0},
                 "stderr_tail": ["Traceback", "ValueError: bad"]}
        text = PL.report_text(entry)
        for needle in ("status: failed (exit 6)", "concerns: material x (Brick)", "Blender objects: Wall", "ValueError: bad"):
            self.assertIn(needle, text)
        lines = PL.wrap_lines("a " * 400, 40, limit=5)
        self.assertEqual(len(lines), 5)
        self.assertIn("Copy Report", lines[-1])


if __name__ == "__main__":
    unittest.main()
