"""Opt-in real-GPU Explorer checks; generated texture/store, no user world writes.

python -B tests/explorer_gpu_smoke.py --backend d3d11 --out build/preview-check
Each Explorer child runs sequentially inside the Windows resource guard.
Requires Pillow, a built Explorer, and an interactive graphics session.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

from PIL import Image
import ddsgen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/assetc"))
from assetc import envelope

MATERIAL = str(uuid.UUID(int=2))


def fixture(store):
    (store / "objects").mkdir(parents=True)
    (store / "revisions").mkdir()
    pixels = bytearray()
    for mip, size in enumerate((64, 32, 16, 8)):
        for y in range(size):
            for x in range(size):
                colors = ((255, 0, 0, 0), (0, 255, 0, 255), (0, 0, 255, 128), (255, 255, 255, 64))
                pixels.extend(colors[(y >= size // 2) * 2 + (x >= size // 2)] if mip == 0 else (0, 255, 255, 255))
    dds = ddsgen.header(64, 64, ddsgen.pf_fourcc(b"DX10"), mips=4) + ddsgen.dx10(28) + pixels
    raw = envelope(dds)
    digest = hashlib.sha256(raw).hexdigest()
    (store / "objects" / digest).write_bytes(raw)
    revision = {"version": 3, "world": str(uuid.UUID(int=1)), "cell_m": 128,
                "assets": {}, "placements": [], "materials": {MATERIAL: {
                    "name": "Generated alpha quadrants", "base_color": [1, 1, 1, 1], "metallic": 0,
                    "roughness": 1, "alpha": "blend", "textures": {"base": digest, "normal": None, "orm": None}}}}
    raw = json.dumps(revision).encode()
    head = hashlib.sha256(raw).hexdigest()
    (store / "revisions" / head).write_bytes(raw)
    (store / "active").write_text(head, encoding="ascii")
    return store / "objects" / digest


def run(args):
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    exe = ROOT / "build/windows-runtime/engine/BobbinMillExplorer.exe"
    results = []
    with tempfile.TemporaryDirectory(prefix="explorer-fixture-", dir=out) as temp:
        store = Path(temp) / "store"
        obj = fixture(store)

        def case(name, mip=0, channel="rgba", expected=0, screenshot=True):
            report, shot = out / f"{name}.json", out / f"{name}.png"
            command = [sys.executable, "-B", str(ROOT / "scripts/guard.py"), "--timeout", "60", "--", str(exe),
                       str(store), args.backend, "--material", MATERIAL, "--object", "base", "--mip", str(mip),
                       "--channel", channel, "--report", str(report)]
            if screenshot:
                command += ["--screenshot", str(shot)]
            proc = subprocess.run(command, capture_output=True, text=True, timeout=75, cwd=ROOT)
            (out / f"{name}.log").write_text(proc.stdout + proc.stderr, encoding="utf-8")
            assert proc.returncode == expected, (name, proc.returncode, expected)
            data = json.loads(report.read_text())
            assert data["inspected"] == (expected == 0), data
            if expected == 0:
                t = data["texture"]
                assert (t["width"], t["height"], t["gpu_bytes"]) == (64 >> mip, 64 >> mip, 4 * (64 >> mip)**2), t
            else:
                assert data["error"], data
            results.append({"case": name, "exit": proc.returncode, "passed": True})
            if not screenshot or expected:
                return
            image = Image.open(shot).convert("RGB")
            x, y, w, h = data["texture"]["screen_rect"]
            return [image.getpixel((int(x + u * w), int(y + v * h))) for u, v in ((.25, .25), (.75, .25), (.25, .75), (.75, .75))]

        rgba = case("rgba")
        assert max(rgba[0]) - min(rgba[0]) <= 2 and 20 < rgba[0][0] < 180, rgba  # transparent red -> checker
        assert rgba[1] == (0, 255, 0), rgba
        rgb = case("rgb", channel="rgb")
        assert rgb == [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)], rgb
        alpha = case("alpha", channel="alpha")
        assert all(max(c) - min(c) <= 1 for c in alpha), alpha
        assert alpha[0] == (0, 0, 0) and alpha[1] == (255, 255, 255), alpha
        assert 0 < alpha[3][0] < alpha[2][0] < 255, alpha
        for mip in (1, 3):
            assert case(f"mip{mip}", mip=mip) == [(0, 255, 255)] * 4
        case("invalid-mip", mip=99, expected=10, screenshot=False)
        case("report-only", channel="alpha", screenshot=False)
        raw = bytearray(obj.read_bytes())
        raw[-1] ^= 1
        obj.write_bytes(raw)
        case("corrupt-payload", expected=10, screenshot=False)
    summary = {"backend": args.backend, "passed": len(results), "cases": results,
               "pixels": {"rgba": rgba, "rgb": rgb, "alpha": alpha}}
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("d3d11", "d3d12"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    run(parser.parse_args())
