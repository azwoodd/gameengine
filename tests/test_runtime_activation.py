"""V1.1 runtime-level regression tests (audit B03 revision activation, B04 texture retention, B08 settings).

A real BobbinMill process runs against a disposable world built in a temp dir; revisions are published
with tools/assetc/revision.py or forged on disk, and the runtime's acknowledgement (store/runtime_ack.json)
and live status (store/runtime_status.json) are checked. Skipped when the Linux engine or the native
asset tools are not built. The rendered B04 test also needs xvfb-run and is opt-in via BOBBIN_RENDER_TESTS=1.
"""
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import uuid

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/assetc"))
from glbwrite import grid, write_glb, write_png  # noqa: E402
from toolchain import tools_available  # noqa: E402

ENGINE = ROOT / "build/linux/engine/BobbinMill"
PY = sys.executable
SKIP = not (ENGINE.exists() and tools_available())


def uid(n):
    return str(uuid.UUID(int=0xb0bb1e11_0000_4000_8000_000000000000 + n))


WORLD, MAT, MAT_TEX, GROUND, BOX, P_GROUND, P_BOX, SPAWN = (uid(i) for i in range(1, 9))


def build_source(root, box_x=4.0, textured=False, seed=0):
    (root / "meshes").mkdir(exist_ok=True)
    gp, gn, guv, gi = grid(4, 40.0, offset=(-20, -20))
    write_glb(root / "meshes/ground.glb", [dict(positions=gp, normals=gn, uv=guv, indices=gi)])
    bp, bn, buv, bi = grid(1, 1.0, offset=(-0.5, -0.5))
    write_glb(root / "meshes/plate.glb", [dict(positions=bp, normals=bn, uv=buv, indices=bi)])
    materials = [{"id": MAT, "name": "plain", "base_color": [0.6, 0.6, 0.6, 1], "metallic": 0, "roughness": 0.8,
                  "alpha": "opaque", "alpha_cutoff": 0.5, "surface": "concrete", "textures": {}}]
    if textured:
        (root / "tex").mkdir(exist_ok=True)
        rng = np.random.default_rng(seed)
        write_png(root / "tex/base.png", rng.integers(0, 255, (32, 32, 3), dtype=np.uint8))
        materials.append({"id": MAT_TEX, "name": "painted", "base_color": [1, 1, 1, 1], "metallic": 0, "roughness": 1,
                          "alpha": "opaque", "alpha_cutoff": 0.5, "surface": "concrete", "max_size": 32,
                          "textures": {"base": "tex/base.png"}})
    manifest = {
        "version": 2, "id": WORLD, "cell_m": 125, "materials": materials,
        "assets": [{"id": GROUND, "glb": "meshes/ground.glb", "materials": [MAT], "collision": "mesh", "lod": None, "cast_shadow": True},
                   {"id": BOX, "glb": "meshes/plate.glb", "materials": [MAT_TEX if textured else MAT],
                    "collision": "box", "lod": None, "cast_shadow": True}],
        "placements": [{"id": P_GROUND, "asset": GROUND, "position_m": [0, 0, 0], "rotation_xyzw": [0, 0, 0, 1], "scale": 1},
                       {"id": P_BOX, "asset": BOX, "position_m": [box_x, 2, 1], "rotation_xyzw": [0, 0, 0, 1], "scale": 1}],
        "collections": {},
        "features": {"spawns": [{"id": SPAWN, "position_m": [0, 0, 0.5], "yaw_deg": 0}]},
    }
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8", newline="\n")
    return root / "manifest.json"


def publish(store, src, expected=None):
    expected = expected or ((store / "active").read_text(encoding="utf-8").strip() if (store / "active").exists() else "none")
    out = subprocess.run([PY, "-B", str(ROOT / "tools/assetc/revision.py"), str(store), expected, "--source", str(src)],
                         capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stdout + out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])["active"]


def envelope(payload):
    return struct.pack("<4sHHIIQQ32s", b"OWPK", 1, 0, 64, 0, 64, len(payload), hashlib.sha256(payload).digest()) + payload


def write_active(store, digest):
    tmp = store / "active.tmp"
    tmp.write_text(digest + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, store / "active")


def forge(store, base, mutate):
    """Write a new revision derived from `base` whose index is consistent (correct digests) but whose
    content is altered by `mutate(index, store) -> None`. Returns the new digest (active not changed)."""
    index = json.loads((store / "revisions" / base).read_bytes())
    index["parent"] = base
    mutate(index, store)
    raw = json.dumps(index, sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(raw).hexdigest()
    (store / "revisions" / digest).write_bytes(raw)
    return digest


def store_object(store, payload):
    data = envelope(payload)
    key = hashlib.sha256(data).hexdigest()
    (store / "objects" / key).write_bytes(data)
    return key


class Engine:
    def __init__(self, world, extra=(), rendered=False):
        cmd = [str(ENGINE), "--world", str(world), "--data", str(ROOT / "data"), "--duration", "600", *extra]
        if not rendered:
            cmd.insert(1, "--headless")
        else:
            cmd = ["xvfb-run", "-a", "-s", "-screen 0 640x480x24", *cmd, "--width", "320", "--height", "180", "--no-vsync"]
        env = dict(os.environ, SDL_VIDEO_DRIVER="x11", LP_NUM_THREADS="2")
        self.log = open(Path(world) / "engine.log", "w", encoding="utf-8")
        self.proc = subprocess.Popen(cmd, stdout=self.log, stderr=subprocess.STDOUT, env=env)
        self.store = Path(world) / "store"

    def ack(self, digest, timeout=40):
        end = time.time() + timeout
        while time.time() < end:
            if self.proc.poll() is not None:
                raise AssertionError(f"engine exited with {self.proc.returncode}")
            try:
                a = json.loads((self.store / "runtime_ack.json").read_text(encoding="utf-8"))
                if a["revision"] == digest:
                    return a
            except (OSError, ValueError):
                pass
            time.sleep(0.2)
        raise AssertionError(f"no acknowledgement for {digest[:12]}")

    def status(self):
        return json.loads((self.store / "runtime_status.json").read_text(encoding="utf-8"))

    def stop(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.log.close()


@unittest.skipIf(SKIP, "build/linux/engine/BobbinMill and native tools (build/tools) are required")
class RevisionActivation(unittest.TestCase):
    """B03: candidates are validated before they replace the active world; acks follow real activation."""

    def test_activation_rejection_rollback_and_rapid_candidates(self):
        with tempfile.TemporaryDirectory(prefix="bobbin activation ") as d:
            world = Path(d)
            store = world / "store"
            src = build_source(world)
            a = publish(store, src)
            eng = Engine(world)
            try:
                self.assertEqual(eng.ack(a)["state"], "active")
                # 2. valid new candidate -> activated and acknowledged.
                b = publish(store, build_source(world, box_x=6.0))
                self.assertEqual(eng.ack(b)["state"], "active")
                base = b
                index = json.loads((store / "revisions" / b).read_bytes())
                mesh_obj = index["assets"][BOX]["mesh"]
                col_obj = index["assets"][GROUND]["collision"]
                results = {}

                # 4. missing payload: new revision references an object that does not exist.
                def missing(ix, st):
                    ix["assets"][BOX]["mesh"] = "f" * 64
                # 5. corrupted payload: copy an object under a new name with a flipped byte (file digest wrong).
                def corrupt(ix, st):
                    data = bytearray((st / "objects" / mesh_obj).read_bytes())
                    data[100] ^= 0xFF
                    key = hashlib.sha256(bytes(data)).hexdigest()[:63] + "0"
                    (st / "objects" / key).write_bytes(bytes(data))
                    ix["assets"][BOX]["mesh"] = key
                # 6. invalid payload with a correct checksum (valid envelope, broken MSH2 semantics).
                def bad_semantics(ix, st):
                    payload = bytearray((st / "objects" / mesh_obj).read_bytes()[64:])
                    struct.pack_into("<I", payload, 8, 0xFFFFFF)  # vertex count no longer matches the length
                    ix["assets"][BOX]["mesh"] = store_object(st, bytes(payload))
                # 7. required collision near the player is invalid (degenerate triangle, correct checksum).
                def bad_collision(ix, st):
                    payload = bytearray((st / "objects" / col_obj).read_bytes()[64:])
                    n = struct.unpack_from("<I", payload, 12)[0]
                    struct.pack_into("<3f", payload, 64 + 12, *struct.unpack_from("<3f", payload, 64))  # vertex1 = vertex0
                    ix["assets"][GROUND]["collision"] = store_object(st, bytes(payload))
                    assert n >= 3
                for name, fn in [("missing", missing), ("corrupt", corrupt), ("semantic", bad_semantics), ("collision", bad_collision)]:
                    bad = forge(store, base, fn)
                    write_active(store, bad)
                    ack = eng.ack(bad)
                    results[name] = ack
                    self.assertEqual(ack["state"], "rejected", (name, ack))
                    st = eng.status()
                    self.assertEqual(st["active_revision"], base, name)  # 10. previous world preserved
                    self.assertTrue(st["spawned"])
                    write_active(store, base)  # publisher would roll the pointer back
                    time.sleep(1.2)
                # 9. multiple candidates arriving rapidly: only the newest is activated.
                c = publish(store, build_source(world, box_x=7.0))
                e = publish(store, build_source(world, box_x=8.0))
                self.assertEqual(eng.ack(e)["state"], "active")
                time.sleep(1.5)
                self.assertEqual(eng.status()["active_revision"], e)
                # 11. rollback to an earlier revision through the publisher.
                out = subprocess.run([PY, "-B", str(ROOT / "tools/assetc/revision.py"), str(store), e, "--rollback", a],
                                     capture_output=True, text=True, timeout=120)
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                self.assertEqual(eng.ack(a)["state"], "active")
                st = eng.status()
                self.assertGreater(st["focus"][1], -1.0, "player must not fall through during swaps")
                self.assertFalse(st["collision_hold"])
                print("\nB03 runtime results:", json.dumps({k: v["reason"][:80] for k, v in results.items()}, indent=1))
                del c
            finally:
                eng.stop()


@unittest.skipIf(SKIP, "build/linux/engine/BobbinMill and native tools (build/tools) are required")
class SettingsPersistence(unittest.TestCase):
    """B08: a changed setting survives a restart and is applied; malformed files never block launch."""

    def run_script(self, world, settings, steps, extra=()):
        script = world / "script.json"
        script.write_text(json.dumps({"steps": steps}), encoding="utf-8", newline="\n")
        report = world / "report"
        out = subprocess.run([str(ENGINE), "--headless", "--world", str(world), "--data", str(ROOT / "data"), "--settings",
                              str(settings), "--script", str(script), "--virtual-fps", "60", "--duration",
                              str(max(s["t0"] for s in steps) + 0.5), "--report", str(report), *extra],
                             capture_output=True, text=True, timeout=300)
        r = json.loads((world / "report.json").read_text(encoding="utf-8"))
        return out.returncode, r

    def test_settings_roundtrip_and_save_game(self):
        with tempfile.TemporaryDirectory(prefix="bobbin settings ") as d:
            world = Path(d)
            publish(world / "store", build_source(world))
            settings = world / "cfg dir" / "settings.json"
            rc, r = self.run_script(world, settings, [{"t0": 1.0, "action": "setting mouse_sensitivity 0.005"},
                                                      {"t0": 1.1, "action": "setting invert_y 1"},
                                                      {"t0": 1.2, "action": "setting fov_deg 75"}])
            self.assertEqual(rc, 0)
            saved = json.loads(settings.read_text(encoding="utf-8"))
            self.assertAlmostEqual(saved["mouse_sensitivity"], 0.005, places=6)
            # New process: values are loaded and applied.
            rc, r = self.run_script(world, settings, [{"t0": 1.0, "action": "expect setting mouse_sensitivity 0.005"},
                                                      {"t0": 1.0, "action": "expect setting invert_y 1"},
                                                      {"t0": 1.0, "action": "expect setting fov_deg 75"}])
            self.assertEqual(rc, 0, r["script_results"])
            # Save game carries invert-Y: save with 1, change to 0, load -> 1 again, and it is persisted.
            rc, r = self.run_script(world, settings, [{"t0": 2.0, "action": "save s.json"},
                                                      {"t0": 2.1, "action": "setting invert_y 0"},
                                                      {"t0": 2.2, "action": "load s.json"},
                                                      {"t0": 2.4, "action": "expect setting invert_y 1"}])
            self.assertEqual(rc, 0, r["script_results"])
            self.assertTrue(json.loads(settings.read_text(encoding="utf-8"))["invert_y"])
            # Malformed and unsupported files fall back to defaults and the engine still runs.
            for text in ["{not json", json.dumps({"version": 99, "invert_y": True}),
                         json.dumps({"version": 1, "fov_deg": 1e9, "mouse_sensitivity": "fast"})]:
                settings.write_text(text, encoding="utf-8", newline="\n")
                rc, r = self.run_script(world, settings, [{"t0": 1.0, "action": "expect setting invert_y 0"}])
                self.assertEqual(rc, 0, (text, r["script_results"]))
            # Out-of-range values are clamped (fov 1e9 -> 100), not rejected.
            rc, r = self.run_script(world, settings, [{"t0": 1.0, "action": "expect setting fov_deg 100"}])
            self.assertEqual(rc, 0, r["script_results"])


@unittest.skipUnless(not SKIP and os.environ.get("BOBBIN_RENDER_TESTS") == "1" and shutil.which("xvfb-run"),
                     "rendered texture test: set BOBBIN_RENDER_TESTS=1 (needs xvfb-run + software Vulkan)")
class TextureRetention(unittest.TestCase):
    """B04: republishing a material with new texture content many times converges to a bounded cache."""

    def test_repeated_material_revisions(self):
        counts = [int(x) for x in os.environ.get("BOBBIN_TEXTURE_REVISIONS", "10,25,50").split(",")]
        with tempfile.TemporaryDirectory(prefix="bobbin textures ") as d:
            world = Path(d)
            store = world / "store"
            a = publish(store, build_source(world, textured=True, seed=0))
            eng = Engine(world, rendered=True)
            samples = []
            try:
                eng.ack(a, timeout=120)
                n = 0
                for target in counts:
                    while n < target:
                        n += 1
                        dgst = publish(store, build_source(world, textured=True, seed=n))
                        self.assertEqual(eng.ack(dgst, timeout=120)["state"], "active")
                    time.sleep(3.0)  # let retirement drain
                    st = eng.status()
                    samples.append({"revisions": n, **{k: st.get(k) for k in st if k.startswith(("texture", "textures"))}})
                print("\nB04 texture cache after N material revisions:", json.dumps(samples, indent=1))
                (ROOT / "docs/evidence/v1.1").mkdir(parents=True, exist_ok=True)
                (ROOT / "docs/evidence/v1.1/b04-texture-retention.json").write_text(json.dumps(samples, indent=2), encoding="utf-8", newline="\n")
                for s in samples:
                    self.assertLessEqual(s["textures_ready"], 4, s)   # one material: a few mip levels at most
                    self.assertLessEqual(s["texture_bytes"], 64 * 1024, s)
            finally:
                eng.stop()


if __name__ == "__main__":
    unittest.main()
