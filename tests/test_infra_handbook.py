"""V1.4 brief §31: the modelling handbook and dimension register are generated from the machine-readable data
and must be regenerated when the data changes (scripts/build_infra_handbook.py)."""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Handbook(unittest.TestCase):
    def test_generated_docs_are_current(self):
        r = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/build_infra_handbook.py"), "--check"],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_every_profile_has_a_sheet_and_diagram(self):
        text = (ROOT / "docs/v1.4/handbook/INFRASTRUCTURE_HANDBOOK.md").read_text(encoding="utf-8")
        for p in sorted((ROOT / "data/infrastructure/profiles").glob("*.json")):
            self.assertIn(f"(`{p.stem}`)", text, p.stem)
            self.assertTrue((ROOT / f"docs/v1.4/handbook/img/{p.stem}.svg").is_file(), p.stem)
        for sheet in ("Roads", "Kerbs", "Pavements", "Railway track", "Sleepers", "Ballast", "Railway turnouts",
                      "Brick viaducts", "Steel bridges", "Concrete bridges", "Canal walls", "Towpaths",
                      "Retaining walls"):
            self.assertIn(f"\n# {sheet}\n", text, sheet)
        self.assertIn("First-kit checklist", text)


if __name__ == "__main__":
    unittest.main()
