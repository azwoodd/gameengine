"""Every street preset is audited against its own road class, so a road built exactly to its preset is never reported
as too narrow, and bigger roads are held to their larger turning radius."""
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "blender_addon" / "services" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class PresetClassTests(unittest.TestCase):
    def test_each_preset_fits_its_audit_class(self):
        presets = load("road_presets")
        profiles = json.loads((ROOT / "data" / "roads" / "engineering.json").read_text(encoding="utf-8"))["profiles"]
        for name, preset in presets.PRESETS.items():
            with self.subTest(preset=name):
                kind = presets.audit_class(name)
                self.assertIn(kind, profiles)
                self.assertGreaterEqual(preset["width"] + 1e-6, profiles[kind]["width_m"])
        self.assertGreater(profiles[presets.audit_class("main")]["min_radius_m"],
                           profiles[presets.audit_class("residential")]["min_radius_m"])
        self.assertEqual(presets.audit_class(None), "residential")


if __name__ == "__main__":
    unittest.main()
