"""Whole-system counter maths: kernel includes idle, and counters are cumulative."""
import importlib.util
from pathlib import Path
import sys
import unittest


@unittest.skipUnless(sys.platform == 'win32', 'Windows guard')
class GuardCpuTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('guard_cpu_test', Path(__file__).resolve().parents[1]/'scripts/guard.py')
        cls.guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.guard)

    def test_counts_idle_once(self):
        self.assertEqual(self.guard.cpu_load((10, 20, 30), (30, 70, 80)), 80)

    def test_no_counter_advance(self):
        self.assertEqual(self.guard.cpu_load((10, 20, 30), (10, 20, 30)), 0)

    def test_app_execution_alias_is_replaced(self):
        alias = 'C:/Users/x/AppData/Local/Microsoft/WindowsApps/python.exe'
        out = self.guard.resolve_alias([alias, '-c', 'pass'])
        self.assertEqual(out[1:], ['-c', 'pass'])
        self.assertNotIn('windowsapps', out[0].lower())
        with self.assertRaises(ValueError):
            self.guard.resolve_alias(['C:/Users/x/AppData/Local/Microsoft/WindowsApps/winget.exe'])
        self.assertEqual(self.guard.resolve_alias(['C:/tools/a.exe', 'b']), ['C:/tools/a.exe', 'b'])

    def test_ceiling_boundary(self):
        self.assertEqual(self.guard.cpu_load((0, 0, 0), (11, 50, 50)), 89)

    def test_counter_reset(self):
        self.assertEqual(self.guard.cpu_load((10, 20, 30), (0, 0, 0)), 0)
