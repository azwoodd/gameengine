"""B06: scripts/run_routes.py root discovery, mandatory routes and exit-code handling.

Real-engine cases skip when build/linux/engine/BobbinMill is missing. Fake-engine cases (POSIX shell
scripts) skip on Windows.
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "scripts" / "run_routes.py"
ENGINE = ROOT / "build" / "linux" / "engine" / "BobbinMill"
ROUTES = ROOT / "tests" / "routes"
WORLD = ROOT / "worlds" / "castlefield"
MANDATORY = ["castlefield_walk_run_jump", "castlefield_swim", "castlefield_drive",
             "castlefield_exit_blocked", "castlefield_save_load", "castlefield_interior", "castlefield_canal_exit"]
HAVE_ENGINE = ENGINE.is_file() and os.access(ENGINE, os.X_OK) and (WORLD / "store" / "active").is_file()
POSIX = os.name != "nt"


def run(runner, *args, cwd=None):
    proc = subprocess.run([sys.executable, "-B", str(runner), *map(str, args)], cwd=cwd or tempfile.gettempdir(),
                          capture_output=True, text=True, timeout=600)
    return proc.returncode, proc.stdout + proc.stderr


def make_release(base, routes=MANDATORY, engine=ENGINE):
    """Extracted-release layout: Engine_V1.0/{tools/scripts,tests/routes,bin,worlds/castlefield,data}."""
    rel = base / "Engine V1.0 extracted" / "Engine_V1.0"
    (rel / "tools" / "scripts").mkdir(parents=True)
    shutil.copy2(RUNNER, rel / "tools" / "scripts" / "run_routes.py")
    (rel / "tests" / "routes").mkdir(parents=True)
    for r in routes:
        shutil.copy2(ROUTES / f"{r}.json", rel / "tests" / "routes" / f"{r}.json")
    (rel / "bin").mkdir()
    os.symlink(engine, rel / "bin" / "BobbinMill")
    w = rel / "worlds" / "castlefield"
    w.mkdir(parents=True)
    for f in ("world.json", "geo.json", "provenance.json"):
        if (WORLD / f).exists():
            shutil.copy2(WORLD / f, w / f)
    os.symlink(WORLD / "store", w / "store", target_is_directory=True)
    if (ROOT / "data").is_dir():
        os.symlink(ROOT / "data", rel / "data", target_is_directory=True)
    return rel


def write_route(path, steps):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"description": "test", "steps": steps}), encoding="utf-8", newline="\n")


def summary(out):
    return json.loads((Path(out) / "summary.json").read_text(encoding="utf-8"))


class RealEngine(unittest.TestCase):
    def setUp(self):
        if not HAVE_ENGINE or not POSIX:
            self.skipTest("build/linux/engine/BobbinMill or worlds/castlefield store missing")
        self.tmp = Path(tempfile.mkdtemp(prefix="run routes "))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_source_single_route_partial(self):
        out = self.tmp / "out"
        code, log = run(RUNNER, "--pattern", "castlefield_save_load", "--allow-partial", "--out", out)
        self.assertEqual(code, 0, log)
        s = summary(out)
        self.assertEqual(s["passed"], ["castlefield_save_load"])
        self.assertEqual(s["total_assertions"], 3)
        self.assertIn("castlefield_swim", s["skipped"])

    def test_source_all_mandatory(self):
        out = self.tmp / "out"
        code, log = run(RUNNER, "--out", out)
        self.assertEqual(code, 0, log)
        s = summary(out)
        # Every mandatory route, and every other route in tests/routes (V1.3 added castlefield_swim_camera), passed.
        self.assertLessEqual(set(MANDATORY), set(s["passed"]))
        self.assertEqual(sorted(s["passed"]), sorted(s["executed"]))
        self.assertEqual((s["failed"], s["errored"]), ([], []))
        self.assertEqual(s["failed_assertions"], 0)
        self.assertGreaterEqual(s["total_assertions"], len(MANDATORY))

    def test_extracted_release_with_spaces_any_cwd(self):
        rel = make_release(self.tmp)
        elsewhere = self.tmp / "some other cwd"
        elsewhere.mkdir()
        code, log = run(rel / "tools" / "scripts" / "run_routes.py", cwd=elsewhere)
        self.assertEqual(code, 0, log)
        s = summary(rel / "validation_evidence" / "routes")
        self.assertEqual(Path(s["root"]), rel.resolve())
        self.assertEqual(sorted(s["passed"]), sorted(MANDATORY))
        self.assertTrue((rel / "worlds" / "castlefield" / "saves" / "route_slot.json").exists(),
                        "saves must land in the release world, not the source tree")

    def test_extracted_release_cwd_discovery(self):
        # Runner copied somewhere without routes above it; CWD is inside the release.
        rel = make_release(self.tmp)
        loose = self.tmp / "loose dir"
        loose.mkdir()
        shutil.copy2(RUNNER, loose / "run_routes.py")
        code, log = run(loose / "run_routes.py", "--pattern", "castlefield_drive", "--allow-partial",
                        cwd=rel / "worlds")
        self.assertEqual(code, 0, log)
        self.assertEqual(summary(rel / "validation_evidence" / "routes")["passed"], ["castlefield_drive"])

    def test_missing_mandatory_route(self):
        rel = make_release(self.tmp, routes=[r for r in MANDATORY if r != "castlefield_swim"])
        code, log = run(rel / "tools" / "scripts" / "run_routes.py")
        self.assertEqual(code, 2, log)
        self.assertIn("castlefield_swim", log)
        self.assertEqual(summary(rel / "validation_evidence" / "routes")["executed"], [])

    def test_pattern_without_allow_partial_is_rejected(self):
        code, log = run(RUNNER, "--pattern", "castlefield_save_load", "--out", self.tmp / "out")
        self.assertEqual(code, 2, log)
        self.assertIn("mandatory", log)

    def test_failing_expectation(self):
        steps = json.loads((ROUTES / "castlefield_save_load.json").read_text(encoding="utf-8"))["steps"]
        steps.append({"t0": 5.1, "action": "expect moved_from_mark_gt 1000000"})
        rd = self.tmp / "routes"
        write_route(rd / "castlefield_save_load.json", steps)
        out = self.tmp / "out"
        code, log = run(RUNNER, "--routes-dir", rd, "--pattern", "castlefield_*", "--allow-partial", "--out", out)
        self.assertEqual(code, 1, log)
        s = summary(out)
        self.assertEqual(s["failed"], ["castlefield_save_load"])
        self.assertEqual(s["failed_assertions"], 1)
        self.assertEqual(s["results"][0]["exit_code"], 10)

    def test_zero_assertion_route_is_error(self):
        rd = self.tmp / "routes"
        write_route(rd / "castlefield_idle.json", [{"t0": 0.0, "action": "yaw 0"}, {"t0": 0.5, "t1": 1.0, "move_y": 1.0}])
        out = self.tmp / "out"
        code, log = run(RUNNER, "--routes-dir", rd, "--pattern", "castlefield_idle", "--allow-partial", "--out", out)
        self.assertEqual(code, 1, log)
        s = summary(out)
        self.assertEqual(s["errored"], ["castlefield_idle"])
        self.assertIn("zero assertions", s["results"][0]["error"])


class SetupErrors(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="run routes "))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.fake = self.tmp / "fake engine.sh"
        self.fake.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8", newline="\n")
        self.fake.chmod(0o755)
        self.world = self.tmp / "world"
        (self.world / "store").mkdir(parents=True)
        (self.world / "store" / "active").write_text("x\n", encoding="utf-8", newline="\n")

    def test_no_root_found(self):
        loose = self.tmp / "loose"
        loose.mkdir()
        shutil.copy2(RUNNER, loose / "run_routes.py")
        code, log = run(loose / "run_routes.py", cwd=loose)
        self.assertEqual(code, 2, log)
        self.assertIn("tests/routes", log)

    def test_wrong_route_dir(self):
        out = self.tmp / "out"
        code, log = run(RUNNER, "--routes-dir", self.tmp / "does not exist", "--engine", self.fake,
                        "--world", self.world, "--out", out)
        self.assertEqual(code, 2, log)
        self.assertIn("no route files", log)
        self.assertEqual(summary(out)["executed"], [])

    def test_empty_route_dir(self):
        empty = self.tmp / "empty routes"
        empty.mkdir()
        code, log = run(RUNNER, "--routes-dir", empty, "--engine", self.fake, "--world", self.world,
                        "--out", self.tmp / "out")
        self.assertEqual(code, 2, log)

    def test_pattern_matches_nothing(self):
        code, log = run(RUNNER, "--pattern", "nope_*", "--allow-partial", "--engine", self.fake,
                        "--world", self.world, "--out", self.tmp / "out")
        self.assertEqual(code, 2, log)
        self.assertIn("matches pattern", log)

    def test_missing_engine(self):
        code, log = run(RUNNER, "--engine", self.tmp / "nope.exe", "--world", self.world, "--out", self.tmp / "out")
        self.assertEqual(code, 2, log)

    @unittest.skipUnless(POSIX, "fake engine is a POSIX shell script")
    def test_engine_exit_codes(self):
        rd = self.tmp / "routes"
        write_route(rd / "castlefield_save_load.json", [{"t0": 0.0, "action": "expect possession on_foot"}])
        for code_in, expect_status in ((5, "ERROR"), (0, "ERROR"), (10, "ERROR"), (1, "ERROR")):
            # 0/10 without a report are ERROR too: a report is required for PASS/FAIL.
            eng = self.tmp / f"engine {code_in}.sh"
            eng.write_text(f"#!/bin/sh\nexit {code_in}\n", encoding="utf-8", newline="\n")
            eng.chmod(0o755)
            out = self.tmp / f"out{code_in}"
            code, log = run(RUNNER, "--routes-dir", rd, "--pattern", "castlefield_save_load", "--allow-partial",
                            "--engine", eng, "--world", self.world, "--out", out)
            self.assertEqual(code, 1, log)
            s = summary(out)
            self.assertEqual(s["results"][0]["status"], expect_status)
            self.assertEqual(s["passed"], [])

    @unittest.skipUnless(POSIX, "fake engine is a POSIX shell script")
    def test_exit_code_contradicting_report(self):
        rd = self.tmp / "routes"
        write_route(rd / "castlefield_save_load.json", [{"t0": 0.0, "action": "expect possession on_foot"}])
        # Engine exits 0 but its report shows a failed assertion -> ERROR, not PASS.
        eng = self.tmp / "liar.sh"
        eng.write_text('#!/bin/sh\nwhile [ $# -gt 1 ]; do [ "$1" = --report ] && R="$2"; shift; done\n'
                       'printf \'{"state_hash":"0","script_results":[{"t":0,"check":"x","pass":false,"detail":{}}]}\' '
                       '> "$R.json"\nexit 0\n', encoding="utf-8", newline="\n")
        eng.chmod(0o755)
        out = self.tmp / "out"
        code, log = run(RUNNER, "--routes-dir", rd, "--pattern", "castlefield_save_load", "--allow-partial",
                        "--engine", eng, "--world", self.world, "--out", out)
        self.assertEqual(code, 1, log)
        self.assertEqual(summary(out)["errored"], ["castlefield_save_load"])


if __name__ == "__main__":
    unittest.main()
