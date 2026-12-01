"""bobbin_texc DDS output: real acquired material round trip, colour space, mip chain, alpha coverage, ORM packing
and the content-hash texture cache. Skips when the native tools are not built."""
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

from glbwrite import write_png  # noqa: E402
from payloads import validate_dds  # noqa: E402
from toolchain import Context, find_tool, tools_available  # noqa: E402

NATIVE = tools_available()
SKIP = "native tools not built: cmake -S tools/native -B build/tools -G Ninja && cmake --build build/tools -j2"
MATERIALS = ROOT/"assets/materials"


def texc(*args):
    proc = subprocess.run([str(find_tool("bobbin_texc")), *map(str, args)], capture_output=True, timeout=1200)
    return proc.returncode, json.loads(proc.stdout.decode().strip().splitlines()[-1])


@unittest.skipUnless(NATIVE, SKIP)
class TextureCompiler(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def compile(self, *args):
        out = self.dir/"out.dds"
        code, report = texc(*args, "--out", out, "--decode-check", "--quality", "quick", "--threads", "2")
        self.assertEqual(code, 0, report)
        data = out.read_bytes()
        info = validate_dds(data)
        self.assertEqual((info["format"], info["width"], info["height"], info["mips"]),
                         (report["format"], report["width"], report["height"], report["mips"]))
        self.assertEqual(len(data), report["bytes"])
        return report

    @unittest.skipUnless((MATERIALS/"brick").is_dir(), "starter materials not acquired")
    def test_real_material_round_trip(self):
        brick = json.loads((ROOT/"assets/starter_materials.json").read_text(encoding="utf-8"))["materials"][0]
        self.assertEqual(brick["name"], "brick")
        files = {k: ROOT/v for k, v in brick["files"].items() if v}
        base = self.compile("--role", "base", "--base", files["base"], "--max-size", 1024)
        self.assertEqual((base["format"], base["width"], base["mips"]), (99, 1024, 11))
        self.assertGreater(base["decode_check"]["psnr_rgb_db"], 30)
        normal = self.compile("--role", "normal", "--normal", files["normal"], "--max-size", 1024)
        self.assertEqual(normal["format"], 83)
        self.assertLess(normal["decode_check"]["mean_angle_deg"], 5)
        orm = self.compile("--role", "orm", "--orm", files["arm"], "--max-size", 1024)
        self.assertEqual(orm["format"], 98)
        self.assertGreater(orm["decode_check"]["psnr_rgb_db"], 30)
        # Source hashes recorded at acquisition match what the tool read.
        self.assertEqual(base["sources"][0]["sha256"], brick["sha256"]["base"])

    @unittest.skipUnless((MATERIALS/"wood").is_dir(), "starter materials not acquired")
    def test_sixteen_bit_normal_map(self):
        path = MATERIALS/"wood/wood_floor_worn_nor_gl_2k.png"
        report = self.compile("--role", "normal", "--normal", path, "--max-size", 256)
        self.assertEqual(report["sources"][0]["bits"], 16)
        self.assertLess(report["decode_check"]["mean_angle_deg"], 5)

    def test_base_colour_filtered_in_linear_space(self):
        y, x = np.mgrid[0:64, 0:64]
        checker = np.where((x + y) % 2 == 0, 255, 0).astype(np.uint8)
        write_png(self.dir/"checker.png", np.stack([checker]*3, axis=2))
        report = self.compile("--role", "base", "--base", self.dir/"checker.png", "--max-size", 64)
        levels = report["decode_check"]["levels"]
        self.assertEqual(len(levels), 7)
        self.assertAlmostEqual(levels[0]["mean"][0], 127.5, delta=3)   # mip 0: unfiltered black/white
        # 1x1 mip: linear average 0.5 encodes to sRGB ~188. Gamma-space filtering or a double conversion
        # would give ~128 or ~225 respectively.
        self.assertAlmostEqual(levels[-1]["mean"][0], 188, delta=3)
        write_png(self.dir/"grey.png", np.full((16, 16, 3), 128, np.uint8))
        grey = self.compile("--role", "base", "--base", self.dir/"grey.png", "--max-size", 16)
        for level in grey["decode_check"]["levels"]:
            self.assertAlmostEqual(level["mean"][0], 128, delta=1)

    def test_alpha_mask_coverage_preserved(self):
        y, x = np.mgrid[0:128, 0:128]
        alpha = (np.sin(x/3.0)*np.sin(y/5.0) > 0.2).astype(np.float64)*255
        rgba = np.stack([np.full_like(alpha, 90), np.full_like(alpha, 160), np.full_like(alpha, 60), alpha], axis=2)
        write_png(self.dir/"leaf.png", rgba.astype(np.uint8))
        report = self.compile("--role", "base", "--base", self.dir/"leaf.png", "--alpha", "mask",
                              "--alpha-cutoff", 0.5, "--max-size", 128)
        levels = report["decode_check"]["levels"]
        target = levels[0]["coverage"]
        for level in levels[1:6]:  # down to 4x4
            self.assertAlmostEqual(level["coverage"], target, delta=0.08, msg=level)

    def test_orm_packing_with_constants(self):
        write_png(self.dir/"rough.png", np.full((32, 32), 64, np.uint8))
        report = self.compile("--role", "orm", "--roughness", self.dir/"rough.png", "--metallic-const", 1,
                              "--ao-const", 1, "--max-size", 32)
        mean = report["decode_check"]["levels"][0]["mean"]
        self.assertAlmostEqual(mean[0], 255, delta=1)   # AO constant 1
        self.assertAlmostEqual(mean[1], 64, delta=1)    # roughness map, linear (no sRGB conversion)
        self.assertAlmostEqual(mean[2], 255, delta=1)   # metallic constant 1

    def test_odd_sizes_round_to_blocks(self):
        write_png(self.dir/"odd.png", np.full((23, 37, 3), 200, np.uint8))
        report = self.compile("--role", "base", "--base", self.dir/"odd.png", "--max-size", 1024)
        self.assertEqual((report["width"], report["height"], report["mips"]), (36, 20, 6))

    def test_cache_reuses_identical_inputs(self):
        from textures import compile_texture
        ctx = Context(cache=self.dir/"cache")
        write_png(self.dir/"a.png", np.full((16, 16, 3), 50, np.uint8))
        first, r1 = compile_texture(ctx, "base", {"base": self.dir/"a.png"}, {"max_size": 16, "alpha": "opaque"})
        second, r2 = compile_texture(ctx, "base", {"base": self.dir/"a.png"}, {"max_size": 16, "alpha": "opaque"})
        self.assertEqual((first, r1["cache"], r2["cache"]), (second, "miss", "hit"))
        self.assertEqual(ctx.stats["texture_compiles"], 1)
        _, r3 = compile_texture(ctx, "base", {"base": self.dir/"a.png"}, {"max_size": 8, "alpha": "opaque"})
        self.assertEqual(r3["cache"], "miss")                       # different settings
        write_png(self.dir/"a.png", np.full((16, 16, 3), 51, np.uint8))
        _, r4 = compile_texture(ctx, "base", {"base": self.dir/"a.png"}, {"max_size": 16, "alpha": "opaque"})
        self.assertEqual(r4["cache"], "miss")                       # different bytes
        for entry in (self.dir/"cache/texture").rglob("*.bin"):
            entry.write_bytes(entry.read_bytes()[:-1])              # torn entries are recompiled, not trusted
        _, r5 = compile_texture(ctx, "base", {"base": self.dir/"a.png"}, {"max_size": 16, "alpha": "opaque"})
        self.assertEqual(r5["cache"], "miss")

    def test_dds_header_is_dx10(self):
        write_png(self.dir/"n.png", np.full((8, 8, 3), [128, 128, 255], np.uint8))
        self.compile("--role", "normal", "--normal", self.dir/"n.png", "--max-size", 8)
        data = (self.dir/"out.dds").read_bytes()
        self.assertEqual((data[:4], data[84:88]), (b"DDS ", b"DX10"))
        self.assertEqual(struct.unpack_from("<5I", data, 128)[:4], (83, 3, 0, 1))


if __name__ == "__main__":
    unittest.main()
