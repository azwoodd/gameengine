"""V1.4 automatic identities: which duplicate keeps an ID (blender_addon/services/auto_identity.resolve)."""
import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("auto_identity", ROOT / "blender_addon/services/auto_identity.py")
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)


class Resolve(unittest.TestCase):
    def test_previous_holder_keeps_it_even_after_renames(self):
        self.assertEqual(A.resolve([(1, "Wall renamed", "Wall"), (2, "Wall.001", "Wall")], previous_uid=1), 1)
        self.assertEqual(A.resolve([(1, "Wall", "Wall"), (2, "Wall.001", "Wall")], previous_uid=2), 2)

    def test_anchor_name_decides_without_session_memory(self):
        self.assertEqual(A.resolve([(5, "Wall.001", "Wall"), (4, "Wall", "Wall")]), 4)    # Shift+D copy
        self.assertEqual(A.resolve([(5, "Bridge", "Bridge"), (4, "Bridge.002", "Bridge")]), 5)

    def test_plainest_name_when_nothing_else_tells(self):
        self.assertEqual(A.resolve([(1, "Wall.003", None), (2, "Wall", None), (3, "Wall.001", None)]), 2)
        self.assertEqual(A.resolve([(1, "Kerb A.001", "x"), (2, "Kerb A.002", "y")]), 1)

    def test_anchor_keys(self):
        self.assertEqual(A.anchor_key("bobbin_placement_id"), "bobbin_id_anchor:placement")
        self.assertEqual(A.anchor_key("bobbin_asset_id"), "bobbin_id_anchor:asset")


if __name__ == "__main__":
    unittest.main()
