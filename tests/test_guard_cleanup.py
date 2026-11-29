"""Guard cleanup failure paths (final audit). Uses fake kernel calls, so it runs on any host."""
import ctypes
import importlib.util
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]

def load_guard():
    spec = importlib.util.spec_from_file_location("guard_under_test", ROOT/"scripts/guard.py")
    module = importlib.util.module_from_spec(spec)
    if sys.platform == "win32":
        spec.loader.exec_module(module)
    else:
        with mock.patch.object(ctypes, "WinDLL", mock.MagicMock(), create=True), \
             mock.patch.object(ctypes, "WinError", lambda code=0: OSError(code, "fake"), create=True), \
             mock.patch.object(ctypes, "get_last_error", lambda: 5, create=True):
            spec.loader.exec_module(module)
        module.C = SimpleNamespace(**{k: getattr(ctypes, k) for k in dir(ctypes) if not k.startswith("__")},
                                   WinError=lambda code=0: OSError(code, "fake"), get_last_error=lambda: 5)
    return module

class FakeKernel:
    """Records calls; individual operations can be made to fail."""
    def __init__(self, guard, fail=()):
        self.calls, self.fail, self.guard = [], set(fail), guard
    def op(self, name, ok=1):
        def call(*args):
            self.calls.append((name, args[0] if args else None))
            if name in self.fail:
                if name == "query_job":
                    raise OSError(31, "accounting unavailable")
                return 0
            if name == "query_job":
                counts = args[2]._obj if hasattr(args[2], "_obj") else None
                if counts is not None:
                    counts[10] = 0
            return ok
        return call
    def install(self, stack):
        for name in ("terminate_job", "query_job", "close", "kill", "release_mutex"):
            stack.enter_context(mock.patch.object(self.guard, name, self.op(name)))
        stack.enter_context(mock.patch.object(self.guard, "wait", self.op("wait", 0)))
    def closed(self):
        return [handle for name, handle in self.calls if name == "close"]

class Cleanup(unittest.TestCase):
    def setUp(self):
        self.guard = load_guard()

    def process(self):
        pi = self.guard.Process()
        pi.process, pi.thread = 11, 12
        return pi

    def run_cleanup(self, fail, assigned=True, owned=True):
        from contextlib import ExitStack
        kernel = FakeKernel(self.guard, fail)
        with ExitStack() as stack:
            kernel.install(stack)
            problems = self.guard.cleanup(10, self.process(), assigned, 13, owned)
        return kernel, problems

    def test_terminate_failure_still_closes_every_handle(self):
        kernel, problems = self.run_cleanup({"terminate_job"})
        self.assertTrue(any(p.startswith("terminate job") for p in problems), problems)
        self.assertEqual(kernel.closed(), [10, 12, 11, 13])
        names = [n for n, _ in kernel.calls]
        # Job handle (kill-on-close backstop) is closed before the mutex is released.
        self.assertLess(names.index("close"), names.index("release_mutex"))

    def test_accounting_failure_still_closes_every_handle(self):
        kernel, problems = self.run_cleanup({"query_job"})
        self.assertTrue(any(p.startswith("process accounting") for p in problems), problems)
        self.assertEqual(kernel.closed(), [10, 12, 11, 13])
        self.assertIn(("release_mutex", 13), kernel.calls)

    def test_close_failure_continues(self):
        kernel, problems = self.run_cleanup({"close"})
        self.assertEqual(len([p for p in problems if p.startswith("close")]), 4)
        self.assertEqual(kernel.closed(), [10, 12, 11, 13])

    def test_unowned_mutex_is_not_released(self):
        kernel, problems = self.run_cleanup(set(), assigned=False, owned=False)
        self.assertNotIn("release_mutex", [n for n, _ in kernel.calls])
        self.assertIn(13, kernel.closed())

    def test_original_failure_preserved_when_cleanup_fails(self):
        from contextlib import ExitStack
        kernel = FakeKernel(self.guard, {"release_mutex"})
        args = SimpleNamespace(command=[sys.executable], memory_mib=64, cpu_percent=60,
                               timeout=5, cancel_file=None)
        with ExitStack() as stack:
            kernel.install(stack)
            stack.enter_context(mock.patch.object(self.guard, "new_mutex", lambda *a: 13))
            stack.enter_context(mock.patch.object(self.guard, "available", lambda: 1))
            with self.assertRaises(RuntimeError) as caught:
                self.guard.run(args)
        self.assertIn("Less than 4 GiB", str(caught.exception))
        self.assertTrue(any("release mutex" in n for n in caught.exception.__notes__))
        self.assertIn(13, kernel.closed())

if __name__ == "__main__":
    unittest.main()
