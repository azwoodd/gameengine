"""V1.4 Phase T: DDS source textures in bobbin_texc v3 (needs build/tools/bobbin_texc; skipped otherwise).

Synthetic fixtures (tests/ddsgen.py) in the layouts real libraries use: legacy DXT1/DXT5/ATI1/ATI2 FourCCs, DX10
BC1/BC3/BC4/BC5, RGBA8 and RGBA8_SRGB, legacy A8R8G8B8. Checks: DDS values are read exactly as stored (byte-identical
output to the same image as PNG), BC formats decode, two-channel normals rebuild Z, DXT5nm (AG) layout, DirectX
green flip, gloss -> roughness inversion, alpha kept for masking, unsupported formats named, sources untouched."""
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ddsgen  # noqa: E402

TEXC = next((p for p in (ROOT / "build/tools/bobbin_texc", ROOT / "build/tools/bobbin_texc.exe",
                         ROOT / "build/windows/tools/bobbin_texc.exe") if p.is_file()), None)


def png(path, w, h, pixel):
    raw = b"".join(b"\x00" + bytes(c for x in range(w) for c in pixel(x, y)) for y in range(h))

    def chunk(k, d):
        return struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d) & 0xFFFFFFFF)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) +
                           chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))
    return path


@unittest.skipUnless(TEXC, "bobbin_texc not built")
class DdsSources(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dds-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def texc(self, role, maps, *opts, expect_ok=True):
        out = self.tmp / f"out{len(list(self.tmp.glob('out*')))}.dds"
        cmd = [str(TEXC), "--role", role, "--out", str(out), "--quality", "quick", "--decode-check"]
        for k, v in maps.items():
            cmd += [f"--{k}", str(v)]
        cmd += list(opts)
        r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")
        if not expect_ok:
            self.assertNotEqual(r.returncode, 0)
            return r.stdout + r.stderr
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        rep = json.loads(r.stdout.strip().splitlines()[-1])
        return rep, out.read_bytes()

    def mean0(self, rep):
        return rep["decode_check"]["levels"][0]["mean"]

    def test_uncompressed_dds_reads_exactly_like_png(self):
        pat = lambda x, y: ((x * 37) % 256, (y * 53) % 256, (x * y) % 256, 255)   # noqa: E731
        p = png(self.tmp / "a.png", 32, 32, pat)
        ref_rep, ref = self.texc("base", {"base": p})
        for fmt in ("RGBA8", "RGBA8_SRGB", "ARGB8"):
            d = ddsgen.write(self.tmp / f"a_{fmt}.dds", 32, 32, pat, fmt)
            rep, data = self.texc("base", {"base": d})
            self.assertEqual(data, ref, f"{fmt}: DDS values must be read as stored, sRGB decoded once")
            self.assertTrue(rep["source_formats"][0].startswith("DDS"), rep["source_formats"])

    def test_bc_formats_decode(self):
        colour = (200, 100, 50, 255)
        for fmt in ("DXT1", "BC1", "BC1_SRGB", "DXT5", "BC3"):
            d = ddsgen.write(self.tmp / f"b_{fmt}.dds", 16, 16, lambda x, y: colour, fmt)
            rep, _ = self.texc("base", {"base": d})
            m = self.mean0(rep)
            for c in range(3):
                self.assertAlmostEqual(m[c], colour[c], delta=6, msg=f"{fmt} channel {c}: {m}")
            name = {"DXT1": "BC1", "DXT5": "BC3"}.get(fmt, fmt)
            self.assertIn(name, rep["source_formats"][0])

    def normal_png(self, nx, ny, name="n.png"):
        nz = (1 - nx * nx - ny * ny) ** 0.5
        enc = lambda v: int(round((v * 0.5 + 0.5) * 255))  # noqa: E731
        return png(self.tmp / name, 16, 16, lambda x, y: (enc(nx), enc(ny), enc(nz), 255))

    def test_two_channel_normals_rebuild_z(self):
        nx, ny = 0.3, -0.2
        enc = lambda v: int(round((v * 0.5 + 0.5) * 255))  # noqa: E731
        ref, _ = self.texc("normal", {"normal": self.normal_png(nx, ny)})
        for fmt in ("ATI2", "BC5"):
            d = ddsgen.write(self.tmp / f"n_{fmt}.dds", 16, 16, lambda x, y: (enc(nx), enc(ny), 0, 255), fmt)
            rep, _ = self.texc("normal", {"normal": d})
            self.assertEqual(rep["source_formats"][0], "DDS BC5")
            for c in range(2):
                self.assertAlmostEqual(self.mean0(rep)[c], self.mean0(ref)[c], delta=1.5)
        # forcing the 3-channel interpretation reads Z = -1 (a wrong, inward normal): XY then point the other way
        rep, _ = self.texc("normal", {"normal": d}, "--normal-layout", "rgb")
        self.assertGreater(abs(self.mean0(rep)[0] - self.mean0(ref)[0]), 20)

    def test_dxt5nm_and_directx_green(self):
        nx, ny = 0.25, 0.35
        enc = lambda v: int(round((v * 0.5 + 0.5) * 255))  # noqa: E731
        ref, _ = self.texc("normal", {"normal": self.normal_png(nx, ny)})
        ag = ddsgen.write(self.tmp / "n_ag.dds", 16, 16, lambda x, y: (255, enc(ny), 0, enc(nx)), "DXT5")
        rep, _ = self.texc("normal", {"normal": ag}, "--normal-layout", "ag")
        for c in range(2):
            self.assertAlmostEqual(self.mean0(rep)[c], self.mean0(ref)[c], delta=2)
        dx = self.normal_png(nx, -ny, "n_dx.png")                  # DirectX convention: green points down
        rep, _ = self.texc("normal", {"normal": dx}, "--normal-flip-green")
        for c in range(2):
            self.assertAlmostEqual(self.mean0(rep)[c], self.mean0(ref)[c], delta=1.5)

    def test_gloss_to_roughness_and_scale(self):
        gloss = ddsgen.write(self.tmp / "g.dds", 16, 16, lambda x, y: (64, 64, 64, 255), "ATI1")   # 0.25 gloss
        rep, _ = self.texc("orm", {"roughness": gloss}, "--ao-const", "1", "--roughness-const", "1",
                           "--metallic-const", "0", "--roughness-invert")
        self.assertAlmostEqual(self.mean0(rep)[1], 191, delta=2)                                   # 0.75 rough
        rep, _ = self.texc("orm", {"roughness": gloss}, "--ao-const", "1", "--roughness-const", "1",
                           "--metallic-const", "0", "--roughness-invert", "--roughness-scale", "0.5")
        self.assertAlmostEqual(self.mean0(rep)[1], 96, delta=2)
        self.assertEqual(rep["source_formats"][0], "DDS BC4")

    def test_alpha_is_kept_for_masking(self):
        d = ddsgen.write(self.tmp / "leaf.dds", 16, 16, lambda x, y: (40, 120, 30, 255 if x < 8 else 0), "DXT5")
        rep, _ = self.texc("base", {"base": d}, "--alpha", "mask", "--alpha-cutoff", "0.5")
        self.assertAlmostEqual(rep["decode_check"]["levels"][0]["coverage"], 0.5, delta=0.01)

    def test_unsupported_formats_are_named_and_sources_untouched(self):
        hdr = ddsgen.write(self.tmp / "sky.dds", 16, 16, lambda x, y: (0, 0, 0, 0), "BC6H")
        msg = self.texc("base", {"base": hdr}, expect_ok=False)
        self.assertIn("BC6H", msg)
        src = ddsgen.write(self.tmp / "keep.dds", 16, 16, lambda x, y: (10, 20, 30, 255), "DXT1")
        before = hashlib.sha256(src.read_bytes()).hexdigest()
        self.texc("base", {"base": src})
        self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(), before)


if __name__ == "__main__":
    unittest.main()
