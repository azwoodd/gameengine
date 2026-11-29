"""bobbin_meshtool / bobbin_texc command-line contracts: malformed input is rejected with exit 2, IO failures exit 6,
and every failure prints a single JSON error object. Skips when the native tools are not built."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools/assetc"))

from glbwrite import grid, write_png  # noqa: E402
from toolchain import find_tool, tools_available  # noqa: E402

NATIVE = tools_available()
SKIP = "native tools not built: cmake -S tools/native -B build/tools -G Ninja && cmake --build build/tools -j2"


def run(tool, *args):
    proc = subprocess.run([str(find_tool(tool)), *map(str, args)], capture_output=True, timeout=300)
    lines = proc.stdout.decode().strip().splitlines()
    return proc.returncode, (json.loads(lines[-1]) if lines else None)


def bmi(vertices, submeshes, ratios=(), max_error=0.01, header=None):
    head = header or (b"BMI1", 1, len(vertices), len(submeshes), len(ratios), max_error, 0, 0)
    data = struct.pack("<4sIIIIfII", *head) + struct.pack(f"<{len(ratios)}f", *ratios)
    data += np.asarray(vertices, "<f4").tobytes()
    for idx in submeshes:
        data += struct.pack("<I", len(idx)) + np.asarray(idx, "<u4").tobytes()
    return data


@unittest.skipUnless(NATIVE, SKIP)
class MeshTool(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        p, n, uv, i = grid(4)
        self.v = np.concatenate([p, n, np.tile([1.0, 0, 0, 1], (len(p), 1)), uv], axis=1)
        self.i = i

    def call(self, data):
        (self.dir/"in.bmi").write_bytes(data)
        return run("bobbin_meshtool", self.dir/"in.bmi", self.dir/"out.bmo")

    def test_valid_and_version(self):
        code, report = self.call(bmi(self.v, [self.i], ratios=(0.5,)))
        self.assertEqual(code, 0, report)
        self.assertEqual(report["lods"][0]["indices"], len(self.i))
        self.assertEqual(run("bobbin_meshtool", "--version")[1]["meshoptimizer"], 1030)

    def test_malformed_inputs(self):
        bad_v = self.v.copy()
        bad_v[0, 0] = np.nan
        good = bmi(self.v, [self.i])
        cases = {
            "magic": b"XMI1" + good[4:],
            "truncated": good[:-2],
            "trailing": good + b"\0"*4,
            "index range": bmi(self.v, [np.append(self.i[:-1], 999)]),
            "not triangles": bmi(self.v, [self.i[:-1]]),
            "empty submesh": bmi(self.v, [[]]),
            "nonfinite": bmi(bad_v, [self.i]),
            "ratios increase": bmi(self.v, [self.i], ratios=(0.5, 0.7)),
            "ratio one": bmi(self.v, [self.i], ratios=(1.0,)),
            "eight targets": bmi(self.v, [self.i], ratios=tuple(0.9 - 0.1*k for k in range(8))),
            "max error": bmi(self.v, [self.i], max_error=2.0),
            "zero vertices": bmi(np.zeros((0, 12)), [self.i]),
            "65 submeshes": bmi(self.v, [self.i]*65),
            "reserved": struct.pack("<4sIIIIfII", b"BMI1", 1, len(self.v), 1, 0, 0.01, 1, 0) + good[32:],
        }
        for name, data in cases.items():
            with self.subTest(name=name):
                code, report = self.call(data)
                self.assertEqual(code, 2, report)
                self.assertIn("error", report)

    def test_usage_and_io(self):
        self.assertEqual(run("bobbin_meshtool")[0], 2)
        code, report = run("bobbin_meshtool", self.dir/"missing.bmi", self.dir/"out.bmo")
        self.assertEqual((code, "error" in report), (6, True))


@unittest.skipUnless(NATIVE, SKIP)
class TexTool(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        write_png(self.dir/"ok.png", np.full((8, 8, 3), 100, np.uint8))
        (self.dir/"corrupt.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0"*40)

    def test_rejections(self):
        out = ["--out", self.dir/"x.dds"]
        ok = self.dir/"ok.png"
        cases = {
            "no role": ["--base", ok, *out],
            "no out": ["--role", "base", "--base", ok],
            "unknown argument": ["--role", "base", "--base", ok, "--wat", *out],
            "wrong map for role": ["--role", "normal", "--base", ok, *out],
            "orm and channel": ["--role", "orm", "--orm", ok, "--ao", ok, *out],
            "bad format": ["--role", "base", "--base", ok, "--format", "bc5", *out],
            "bc1 with alpha": ["--role", "base", "--base", ok, "--alpha", "blend", "--format", "bc1", *out],
            "max size": ["--role", "base", "--base", ok, "--max-size", 8192, *out],
            "constant range": ["--role", "orm", "--ao", ok, "--metallic-const", 2, *out],
            "bad number": ["--role", "orm", "--ao", ok, "--metallic-const", "x", *out],
            "corrupt image": ["--role", "base", "--base", self.dir/"corrupt.png", *out],
            "duplicate map": ["--role", "orm", "--ao", ok, "--ao", ok, *out],
        }
        for name, args in cases.items():
            with self.subTest(name=name):
                code, report = run("bobbin_texc", *args)
                self.assertEqual(code, 2, report)
                self.assertIn("error", report)
        code, report = run("bobbin_texc", "--role", "base", "--base", self.dir/"missing.png", *out)
        self.assertEqual((code, "error" in report), (6, True))
        self.assertFalse((self.dir/"x.dds").exists())

    def test_version(self):
        report = run("bobbin_texc", "--version")[1]
        self.assertEqual((report["tool"], report["directxtex"]), ("bobbin_texc", 211))


if __name__ == "__main__":
    unittest.main()
