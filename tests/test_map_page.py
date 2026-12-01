"""V1.4 brief §9: the optional area-picker page (no Blender). The JavaScript conversion embedded in the page must
agree with services/geocoords.py (run with Node.js when installed)."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GC = load("wb_geocoords_m", "blender_addon/services/geocoords.py")
MP = load("wb_map_page_m", "blender_addon/services/map_page.py")
NODE = shutil.which("node")


class MapPage(unittest.TestCase):
    def test_page_and_bounds(self):
        html = MP.page((383000, 397500, 384500, 399000), 250, "Manchester <test>")
        self.assertIn("383000 397500 384500 399000", html)
        self.assertIn("leaflet@1.9.4", html)
        self.assertIn('integrity="sha256-', html)
        self.assertIn("OpenStreetMap</a> contributors", html)
        self.assertIn("Manchester &lt;test&gt;", html)                       # escaped
        self.assertEqual(MP.parse_bounds("384500, 399000 ; 383000 397500"), (383000.0, 397500.0, 384500.0, 399000.0))
        self.assertIsNone(MP.parse_bounds("383000 397500"))

    @unittest.skipUnless(NODE, "Node.js not installed")
    def test_js_matches_python(self):
        pts = [(53.4757, -2.2549), (51.5007, -0.1246), (54.9783, -1.6178), (50.0657, -5.7132)]
        script = MP.CONVERT_JS + "\nconst P=" + json.dumps(pts) + ";\nconsole.log(JSON.stringify(P.map(p=>{" \
            "const b=latlonToBng(p[0],p[1]);return [b, bngToLatlon(b[0],b[1])];})));"
        out = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        for (lat, lon), (bng, back) in zip(pts, json.loads(out.stdout)):
            e, n = GC.latlon_to_bng(lat, lon)
            self.assertAlmostEqual(bng[0], e, delta=1e-4)
            self.assertAlmostEqual(bng[1], n, delta=1e-4)
            self.assertAlmostEqual(back[0], lat, places=7)
            self.assertAlmostEqual(back[1], lon, places=7)


if __name__ == "__main__":
    unittest.main()
