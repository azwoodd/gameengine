"""V1.3 benchmark comparison (scripts/compare_benchmarks.py)."""
import importlib.util
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("compare_benchmarks", ROOT / "scripts/compare_benchmarks.py")
C = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = C
spec.loader.exec_module(C)


def report(**metrics):
    base = {"backend": "d3d11", "resolution": [1920, 1080], "vsync": False, "adapter": "GPU", "world": "castlefield",
            "metrics": {"average_fps": 176.0, "median_ms": 5.6, "cpu_frame_ms": 2.0, "gpu_frame_ms": 5.2, "draws": 300}}
    base["metrics"].update(metrics)
    return base


class Compare(unittest.TestCase):
    def test_table_and_bound(self):
        text = C.compare(report(), report(gpu_frame_ms=10.4, median_ms=11.0, average_fps=90.0, draws=900))
        self.assertIn("+100%", text)            # GPU ms doubled
        self.assertIn("+200%", text)            # draws tripled
        self.assertIn("bound after:  GPU", text)

    def test_refuses_unlike_runs(self):
        other = report()
        other["vsync"] = True
        with self.assertRaises(SystemExit) as ctx:
            C.compare(report(), other)
        self.assertIn("vsync", str(ctx.exception))
        self.assertIn("display (vsync on", C.compare(report(), other, force=True))


if __name__ == "__main__":
    unittest.main()
