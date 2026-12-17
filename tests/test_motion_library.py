"""Ayse motion & asset collector (tools/motion_library): storage cap and floor, process-safe reservations,
links and junctions, unsafe archives, resumable verified downloads and licence gating. Small fixtures only:
the 30 GB cap is simulated with byte-sized limits and a fake free-space probe."""
import hashlib
import http.server
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "motion_library"))
import archive  # noqa: E402
import collect  # noqa: E402
import fetch  # noqa: E402
import ledger  # noqa: E402


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "lib"
        (self.root / "catalogue").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_cap_counts_owned_bytes_and_reservations(self):
        # bookkeeping (ledger.json) is owned too, so the fixture leaves it a few kilobytes
        (self.root / "a.bin").write_bytes(b"x" * 30000)
        led = ledger.Ledger(self.root, cap=100000, floor=0, free_fn=lambda: 10 ** 12)
        with led.reserve(60000, "first"):
            with self.assertRaises(ledger.BudgetError):
                with led.reserve(20000, "second"):
                    pass
        with led.reserve(65000, "after release"):
            pass

    def test_floor_refuses_and_stops_new_writes(self):
        led = ledger.Ledger(self.root, cap=10 ** 9, floor=1000, free_fn=lambda: 1100)
        with self.assertRaises(ledger.BudgetError):
            with led.reserve(200, "too big for the floor"):
                pass
        with led.reserve(50, "fits"):
            pass
        led2 = ledger.Ledger(self.root, cap=10 ** 9, floor=1000, free_fn=lambda: 1000)
        with self.assertRaises(ledger.BudgetError):
            with led2.reserve(1, "at the floor"):
                pass

    def test_reservation_of_another_live_process_is_respected_and_dead_one_dropped(self):
        code = ("import sys,time; sys.path.insert(0,%r); import ledger; "
                "led=ledger.Ledger(%r,cap=100000,floor=0,free_fn=lambda:10**12)\n"
                "with led.reserve(80000,'child'):\n print('held',flush=True); time.sleep(4)\n") % (
            str(ROOT / "tools" / "motion_library"), str(self.root))
        child = subprocess.Popen([sys.executable, "-I", "-c", code], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(child.stdout.readline().strip(), "held")
            led = ledger.Ledger(self.root, cap=100000, floor=0, free_fn=lambda: 10 ** 12)
            with self.assertRaises(ledger.BudgetError):
                with led.reserve(30000, "parent"):
                    pass
        finally:
            child.wait(10)
            child.stdout.close()
        state = json.loads((self.root / "catalogue" / "ledger.json").read_text())
        state["reservations"]["ghost"] = {"bytes": 90000, "pid": 999999, "what": "crashed", "at": "x"}
        (self.root / "catalogue" / "ledger.json").write_text(json.dumps(state))
        led = ledger.Ledger(self.root, cap=100000, floor=0, free_fn=lambda: 10 ** 12)
        self.assertEqual(led.status()["reserved_bytes"], 0)
        with led.reserve(90000, "after the child and the ghost"):
            pass
        self.assertGreaterEqual(led.status()["peak_bytes"], 90000)

    def test_paths_outside_root_and_junctions_are_refused_and_not_counted(self):
        led = ledger.Ledger(self.root, cap=1000, floor=0, free_fn=lambda: 10 ** 12)
        with self.assertRaises(ledger.BudgetError):
            led.check_path(Path(self.tmp.name) / "elsewhere" / "x.bin")
        outside = Path(self.tmp.name) / "outside"
        outside.mkdir()
        (outside / "big.bin").write_bytes(b"y" * 5000)
        if sys.platform == "win32":
            import _winapi
            _winapi.CreateJunction(str(outside), str(self.root / "alias"))
            self.assertLess(ledger.tree_bytes(self.root), 5000)  # the junction is not followed
            with self.assertRaises(ledger.BudgetError):
                led.check_path(self.root / "alias" / "x.bin")


def make_zip(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data, mode in entries:
            info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_DEFLATED
            if mode:
                info.external_attr = mode << 16
            z.writestr(info, data)
    return buf.getvalue()


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, entries):
        p = self.dir / f"t{len(list(self.dir.iterdir()))}.zip"
        p.write_bytes(make_zip(entries))
        return p

    def test_unsafe_members_refused(self):
        for bad in ("../evil.bvh", "/abs.bvh", "C:/win.bvh", "a/../../b.bvh"):
            with self.assertRaises(archive.ArchiveError, msg=bad):
                archive.inspect(self.put([(bad, b"x", 0)]))
        with self.assertRaises(archive.ArchiveError):
            archive.inspect(self.put([("link.bvh", b"target", 0o120777)]))
        with self.assertRaises(archive.ArchiveError):
            archive.inspect(self.put([("bomb.bvh", b"\0" * (4 << 20), 0)]))
        bad = self.dir / "html.zip"
        bad.write_bytes(b"<html>not found</html>")
        with self.assertRaises(archive.ArchiveError):
            archive.inspect(bad)

    def test_selective_budgeted_extraction_skips_nested_archives(self):
        z = self.put([("Set/Neutral/walk.bvh", b"HIERARCHY a", 0), ("Set/Zombie/walk.bvh", b"HIERARCHY b", 0),
                      ("Set/inner.zip", b"PK..", 0), ("readme.txt", b"hi", 0)])
        plan = archive.inspect(z, ["*/Neutral/*", "*.txt", "*.zip"])
        self.assertEqual(sorted(str(r) for _, r in plan["members"]), ["Set/Neutral/walk.bvh", "readme.txt"])
        self.assertEqual(plan["nested_skipped"], ["Set/inner.zip"])
        root = self.dir / "lib"
        (root / "catalogue").mkdir(parents=True)
        led = ledger.Ledger(root, cap=200, floor=0, free_fn=lambda: 10 ** 12)
        (root / "filler.bin").write_bytes(b"f" * 190)
        with self.assertRaises(ledger.BudgetError):  # 13 bytes expanded on top of 190 owned > 200 byte cap
            archive.extract(z, root / "out", ["*/Neutral/*", "*.txt"], ledger=led)
        led = ledger.Ledger(root, cap=10 ** 6, floor=0, free_fn=lambda: 10 ** 12)
        (root / "filler.bin").unlink()
        written, _ = archive.extract(z, root / "out", ["*/Neutral/*", "*.txt"], ledger=led)
        self.assertEqual((root / "out" / "Set" / "Neutral" / "walk.bvh").read_bytes(), b"HIERARCHY a")
        self.assertEqual(len(written), 2)


class Server:
    """Tiny HTTP server with ETag and byte-range support; content and ETag can change mid-test."""
    def __init__(self):
        self.files = {}
        self.nosize = set()
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, head):
                body, etag, ctype = outer.files[self.path]
                rng = self.headers.get("Range")
                start = 0
                if rng and rng.startswith("bytes="):
                    start = int(rng[6:].split("-")[0])
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{len(body) - 1}/{len(body)}")
                else:
                    self.send_response(200)
                if self.path not in outer.nosize:
                    self.send_header("Content-Length", str(len(body) - start))
                self.send_header("ETag", etag)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Type", ctype)
                self.end_headers()
                if not head:
                    self.wfile.write(body[start:])

            def do_HEAD(self):
                self._send(True)

            def do_GET(self):
                self._send(False)
        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.httpd.server_port}"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class FetchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "lib"
        (self.root / "catalogue").mkdir(parents=True)
        self.led = ledger.Ledger(self.root, cap=10 ** 7, floor=0, free_fn=lambda: 10 ** 12)
        self.srv = Server()
        self.body = make_zip([("a.bvh", os.urandom(200000), 0)])
        self.srv.files["/a.zip"] = (self.body, '"v1"', "application/zip")

    def tearDown(self):
        self.srv.close()
        self.tmp.cleanup()

    def test_download_verifies_size_signature_and_checksum(self):
        dest = self.root / "raw" / "a.zip"
        md5 = hashlib.md5(self.body).hexdigest()
        rec = fetch.download(self.srv.base + "/a.zip", dest, "zip", len(self.body), "md5:" + md5, self.led, log=lambda m: None)
        self.assertEqual(rec["sha256"], hashlib.sha256(self.body).hexdigest())
        self.assertFalse(dest.with_name("a.zip.part").exists())
        with self.assertRaises(fetch.FetchError):
            fetch.download(self.srv.base + "/a.zip", self.root / "raw" / "b.zip", "zip", len(self.body), "md5:" + "0" * 32,
                           self.led, log=lambda m: None)
        self.assertFalse((self.root / "raw" / "b.zip").exists())
        with self.assertRaises(fetch.FetchError):  # the registry's size disagrees with the server
            fetch.download(self.srv.base + "/a.zip", self.root / "raw" / "c.zip", "zip", len(self.body) + 1, None,
                           self.led, log=lambda m: None)

    def test_resume_only_when_etag_matches(self):
        dest = self.root / "raw" / "a.zip"
        dest.parent.mkdir(parents=True)
        part, meta = dest.with_name("a.zip.part"), dest.with_name("a.zip.part.json")
        part.write_bytes(self.body[:70000])
        meta.write_text(json.dumps({"url": self.srv.base + "/a.zip", "etag": '"v1"'}))
        logs = []
        fetch.download(self.srv.base + "/a.zip", dest, "zip", len(self.body), None, self.led, log=logs.append)
        self.assertTrue(any("resuming" in m for m in logs))
        self.assertEqual(dest.read_bytes(), self.body)
        dest.unlink()
        part.write_bytes(b"stale bytes from an older version")
        meta.write_text(json.dumps({"url": self.srv.base + "/a.zip", "etag": '"v0"'}))
        logs = []
        fetch.download(self.srv.base + "/a.zip", dest, "zip", len(self.body), None, self.led, log=logs.append)
        self.assertFalse(any("resuming" in m for m in logs))
        self.assertEqual(dest.read_bytes(), self.body)

    def test_html_error_page_and_oversized_stream_rejected(self):
        self.srv.files["/err.zip"] = (b"<!DOCTYPE html><html>Quota exceeded</html>", '"e"', "text/html")
        with self.assertRaises(fetch.FetchError):
            fetch.download(self.srv.base + "/err.zip", self.root / "raw" / "err.zip", "zip", None, None, self.led,
                           log=lambda m: None)
        self.assertFalse((self.root / "raw" / "err.zip").exists())
        self.srv.files["/nosize.zip"] = (self.body, '"n"', "application/zip")
        self.srv.nosize.add("/nosize.zip")
        with self.assertRaises(fetch.FetchError):  # no size from the server: the byte cap stops the stream
            fetch.download(self.srv.base + "/nosize.zip", self.root / "raw" / "d.zip", "zip", None, None, self.led,
                           log=lambda m: None, max_bytes=1000)
        with self.assertRaises(fetch.FetchError):  # no size and no cap: refused before reading
            fetch.download(self.srv.base + "/nosize.zip", self.root / "raw" / "e.zip", "zip", None, None, self.led,
                           log=lambda m: None)


class LicenceTests(unittest.TestCase):
    def test_unknown_or_rejected_sources_are_never_fetched(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "lib"
            lib = collect.Library(root)
            lib.init()
            reg = json.loads((root / "config" / "sources.json").read_text())
            reg["sources"] = [
                {"id": "mystery", "title": "?", "licence": "unknown", "review_status": "approved_source",
                 "profiles": ["t"], "files": [{"name": "x.zip", "url": "http://127.0.0.1:9/x.zip", "size": 1, "kind": "zip"}]},
                {"id": "nc", "title": "nc", "licence": "cc-by-nc-nd-4.0", "review_status": "approved_source",
                 "profiles": ["t"], "files": [{"name": "y.zip", "url": "http://127.0.0.1:9/y.zip", "size": 1, "kind": "zip"}]}]
            (root / "config" / "sources.json").write_text(json.dumps(reg))
            plan = lib.plan("t")
            self.assertEqual(plan["download_bytes"], 0)
            self.assertTrue(all("skipped" in r for r in plan["rows"]))
            self.assertEqual(lib.download("t"), [])  # nothing attempted, nothing failed
            self.assertFalse(any((root / "raw" / "motion").rglob("*.zip")))


if __name__ == "__main__":
    unittest.main()


def synthetic_bvh(facing=1.0, unit=1.0, mirror=False, frames=90, fps=30.0, posed=False):
    """A small T-pose rig in centimetres (x unit) facing +Z (facing=1) or -Z (-1), walking 1.2 m/s with leg swing.
    posed: everything above the Spine joint is stored lying along -X (offsets turned 90 degrees about Z) and stood
    back up by the Spine's rotation channel every frame, like ACCAD's Male1/Male2: the same motion, another rest."""
    L, R = ("Right", "Left") if mirror else ("Left", "Right")
    f, u = facing, unit
    upper = [False]

    def off(x, y, z):
        X, Y, Z = x * u * f, y * u, z * u * f
        if posed and upper[0]:
            X, Y = -Y, X
        return f"OFFSET {X:.4f} {Y:.4f} {Z:.4f}"
    joints = []

    def joint(name, offset, children, end=None, root=False):
        joints.append(name)
        s = ("ROOT " if root else "JOINT ") + name + " {\n" + offset + "\n"
        s += ("CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation\n" if root
              else "CHANNELS 3 Zrotation Xrotation Yrotation\n")
        for c in children:
            s += c
        if end:
            s += "End Site {\n" + end + "\n}\n"
        return s + "}\n"
    def arm(side, sx):
        return joint(side + "Shoulder", off(sx * 3, 18, 0), [joint(side + "Arm", off(sx * 15, 0, 0), [
            joint(side + "ForeArm", off(sx * 28, 0, 0), [joint(side + "Hand", off(sx * 25, 0, 0), [], end=off(sx * 8, 0, 0))])])])
    def leg(side, sx):
        return joint(side + "UpLeg", off(sx * 10, -5, 0), [joint(side + "Leg", off(0, -43, 0), [
            joint(side + "Foot", off(0, -42, 0), [joint(side + "ToeBase", off(0, -6, 12), [], end=off(0, 0, 5))])])])
    legs = [leg(L, 1), leg(R, -1)]
    spine_off = off(0, 12, 0)
    upper[0] = True
    above = [joint("Spine1", off(0, 22, 0), [
        joint("Neck", off(0, 20, 0), [joint("Head", off(0, 9, 0), [], end=off(0, 15, 0))]),
        arm(L, 1), arm(R, -1)])]
    upper[0] = False
    tree = joint("Hips", off(0, 98, 0), [joint("Spine", spine_off, above)] + legs, root=True)
    order = re.findall(r"(?:ROOT|JOINT) (\w+)", tree)  # file order (children are built before their parents)
    rows = []
    for k in range(frames):
        t = k / fps
        vals = []
        for name in order:
            if name == "Hips":
                vals += [0.0, 98 * u + 2 * u * math.sin(4 * math.pi * t), 120 * u * t * f, 0.0, 0.0, 0.0]
            # X and Z rotations change sign when the rig faces -Z (a 180-degree turn about Y), so the motion is the same
            elif name.endswith("UpLeg"):
                ph = 0 if name.startswith(L) else math.pi
                vals += [0.0, f * 25 * math.sin(2 * math.pi * t + ph), 0.0]
            elif name.endswith("Leg") and not name.endswith("UpLeg"):  # knees bend: the shin swings back
                vals += [0.0, f * 20 * max(0.0, math.sin(2 * math.pi * t)), 0.0]
            elif name == "Spine":
                vals += [-90.0 if posed else 0.0, 0.0, 0.0]
            elif name.endswith("Arm") and "Fore" not in name:
                vals += [f * (-1 if name.startswith(L) else 1) * 60, 0.0, 0.0]  # arms down from the T-pose
            else:
                vals += [0.0, 0.0, 0.0]
        rows.append(" ".join(f"{v:.4f}" for v in vals))
    return "HIERARCHY\n" + tree + f"MOTION\nFrames: {frames}\nFrame Time: {1 / fps:.6f}\n" + "\n".join(rows) + "\n"


import math  # noqa: E402
import numpy as np  # noqa: E402
import re  # noqa: E402
import bvh  # noqa: E402


class BvhTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def load(self, text):
        p = self.dir / f"t{len(list(self.dir.iterdir()))}.bvh"
        p.write_text(text)
        return bvh.read(p)

    def test_mapping_units_and_facing(self):
        for facing, unit, scale in ((1.0, 1.0, 0.01), (-1.0, 1.0, 0.01), (1.0, 1 / 2.54, 0.0254)):
            sk, data, ft = self.load(synthetic_bvh(facing, unit))
            m = bvh.map_structure(sk)
            self.assertEqual(sk.names[m["clavicle_l"]], "LeftShoulder")
            self.assertEqual(sk.names[m["upperarm_l"]], "LeftArm")
            self.assertEqual(sk.names[m["ball_r"]], "RightToeBase")
            rest, frames, units = bvh.blender_frames(sk, data, m)
            self.assertAlmostEqual(units, scale)
            self.assertGreater(rest["hand_l"][0][3], 0.5)       # the character's left is +X
            self.assertLess(rest["ball_l"][1][3], rest["foot_l"][1][3])  # toes ahead: facing -Y
            self.assertAlmostEqual(rest["head"][2][3], 1.61, delta=0.02)  # metres, Z up
            travel = frames[-1]["pelvis"][1][3] - frames[0]["pelvis"][1][3]
            self.assertLess(travel, -3.0)  # walked forward, i.e. towards -Y

    def test_posed_rest_matches_upright(self):
        sk0, d0, _ = self.load(synthetic_bvh())
        sk1, d1, _ = self.load(synthetic_bvh(posed=True))
        self.assertGreater(abs(sk1.offsets[sk1.names.index("Neck")][0]), 10)  # the rest really is lying down
        _, p0, _ = bvh.forward(sk0, d0)
        _, p1, _ = bvh.forward(sk1, d1)
        self.assertLess(np.abs(p0 - p1).max(), 1e-6)  # same motion in the world
        r0, f0, u0 = bvh.blender_frames(sk0, d0, bvh.map_structure(sk0))
        r1, f1, u1 = bvh.blender_frames(sk1, d1, bvh.map_structure(sk1))
        self.assertEqual(u0, u1)
        for name in ("hand_l", "head", "ball_r", "pelvis"):
            for k in (0, 45, 89):
                self.assertLess(max(abs(f0[k][name][i][3] - f1[k][name][i][3]) for i in range(3)), 1e-6, name)

    def test_end_bones_and_twist_transfer(self):
        """The fixture keeps its head still and lowers its arms 60 degrees about the forward axis; legs swing."""
        import process
        H = process.H

        def angle(R):
            return math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(np.array(R)[:3, :3]) - 1) / 2))))
        tr = {n: np.array(m)[:3, 3] for n, m in process.TARGET_REST.items()}
        arm = tr["lowerarm_l"] - tr["upperarm_l"]
        droop = math.degrees(math.atan2(-arm[2], math.hypot(arm[0], arm[1])))
        outs = []
        for posed in (False, True):
            sk, d, _ = self.load(synthetic_bvh(posed=posed))
            rest, frames, _ = bvh.blender_frames(sk, d, bvh.map_structure(sk))
            rest, frames = process.standardise(rest, frames)
            std = H.retarget_frames(process.ORDER, process.PARENTS, rest, frames, process.TARGET_REST, align_rest=True)
            outs.append(std)
            for k in (0, 10, 45):
                # still trunk: only the rest differences (the standard's spine and neck lean up to 5.7 degrees where
                # the fixture's are vertical); before standardise() the head came out 90 degrees off
                self.assertLess(angle(std[k]["pelvis"]), 1.0, (posed, k))
                for n in ("spine_01", "spine_03", "neck_01", "head"):
                    self.assertLess(angle(std[k][n]), 7.0, (posed, k, n))
                # arms 60 degrees down from a T-pose; the standard rest is an A-pose, so less than that from its rest
                hand = np.array(std[k]["hand_l"])[:3, :3]
                self.assertAlmostEqual(angle(hand), 60.0 - droop, delta=4.0)
                axis = np.array([hand[2, 1] - hand[1, 2], hand[0, 2] - hand[2, 0], hand[1, 0] - hand[0, 1]])
                self.assertGreater(abs(axis[1]) / np.linalg.norm(axis), 0.85)  # mostly about forward, not pitched
                for end, parent in (("hand_l", "lowerarm_l"), ("hand_r", "lowerarm_r"), ("head", "neck_01"),
                                    ("ball_l", "foot_l")):  # no wrist, neck or toe motion in the fixture
                    rel = np.array(std[k][parent])[:3, :3].T @ np.array(std[k][end])[:3, :3]
                    self.assertLess(angle(rel), 1.0, (posed, k, end))
        for k in (0, 10, 45):
            for n in process.ORDER:
                self.assertLess(np.abs(np.array(outs[0][k][n]) - np.array(outs[1][k][n])).max(), 1e-3, (k, n))

    def test_mirrored_rig_rejected(self):
        sk, data, ft = self.load(synthetic_bvh(mirror=True))
        m = bvh.map_structure(sk)
        with self.assertRaises(bvh.BvhError):
            bvh.blender_frames(sk, data, m)

    def test_whole_pipeline_round_trips(self):
        root = self.dir / "lib"
        lib = collect.Library(root)
        lib.init()
        src_dir = root / "intermediate" / "accad-open-motion" / "T"
        src_dir.mkdir(parents=True)
        (src_dir / "Walk_fixture.bvh").write_text(synthetic_bvh(frames=240))
        (src_dir / "Walk_posed.bvh").write_text(synthetic_bvh(frames=240, posed=True, facing=-1.0))
        cat = {"raw/motion/accad-open-motion/T.zip": {"source_id": "accad-open-motion", "asset_id": "accad-open-motion/T.zip",
               "sha256": "0" * 64, "licence_id": "cc-by-3.0", "commercial_runtime_ok": True, "open_sdk_ok": True,
               "bytes": 1, "extracted_to": "intermediate/accad-open-motion/T"}}
        lib.save_catalogue(cat)
        import process
        summary = process.run(lib, "accad-open-motion")
        clips = json.loads((root / "catalogue" / "clips.json").read_text())
        self.assertTrue(clips, summary)
        seqs = [c for c in clips.values() if c["kind"] == "sequence"]
        self.assertEqual(len(seqs), 2, summary)
        for seq in seqs:
            self.assertLess(seq["qa"]["metrics"]["round_trip_error_m"], 0.001)
            self.assertLess(seq["retarget_direction_error_deg"][0], 2.0, seq["id"])
            self.assertLess(seq["retarget_direction_error_deg"][1], 10.0, seq["id"])
            self.assertAlmostEqual(seq["mean_speed_mps"], 1.2, delta=0.15)
            doc = json.loads((root / seq["file"]).read_text())
            self.assertEqual(len(doc["root_track"]), len(doc["samples"]))
            self.assertAlmostEqual(math.dist(doc["root_track"][0][:2], doc["root_track"][-1][:2]) /
                                   ((len(doc["samples"]) - 1) / doc["fps"]), 1.2, delta=0.15)
            self.assertEqual(seq["events"], doc["events"])   # this fixture's feet never stop, so there are none
            self.assertEqual(doc["skeleton"], "bobbin_humanoid_v1")
            self.assertEqual(len(doc["joints"]), 23)
        a, b = (json.loads((root / s["file"]).read_text())["samples"] for s in sorted(seqs, key=lambda c: c["id"]))
        worst = max(abs(x - y) for fa, fb in zip(a, b) for ja, jb in zip(fa, fb) for x, y in zip(ja, jb))
        self.assertLess(worst, 0.02)  # upright and posed-rest rigs (facing either way) give the same clip


class CatalogueAndJunkTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "lib"
        collect.Library(self.root).init()

    def tearDown(self):
        self.tmp.cleanup()

    def test_side_by_side_commands_keep_each_others_records(self):
        slow = collect.Library(self.root)          # e.g. a download that loaded the catalogue long ago
        stale = slow.catalogue()
        collect.Library(self.root).merge_catalogue({"raw/a.zip": {"extracted_to": "intermediate/a"}})
        stale["raw/b.zip"] = {"sha256": "1"}
        slow.merge_catalogue({"raw/b.zip": stale["raw/b.zip"]})
        cat = collect.Library(self.root).catalogue()
        self.assertEqual(cat["raw/a.zip"]["extracted_to"], "intermediate/a")
        self.assertIn("raw/b.zip", cat)

    def test_macos_junk_is_never_extracted(self):
        z = Path(self.tmp.name) / "styles.zip"
        with zipfile.ZipFile(z, "w") as w:
            w.writestr("100STYLE/Neutral/Neutral_FW.bvh", "HIERARCHY\n")
            w.writestr("__MACOSX/100STYLE/Neutral/._Neutral_FW.bvh", "\x00\x05\x16\x07")
            w.writestr("100STYLE/.DS_Store", "x")
            w.writestr("100STYLE/Neutral/._Neutral_BW.bvh", "x")
        plan = archive.inspect(z, ["*/Neutral/*", "*.csv"])
        self.assertEqual([str(r).replace("\\", "/") for _, r in plan["members"]], ["100STYLE/Neutral/Neutral_FW.bvh"])
        self.assertEqual(plan["junk_skipped"], 3)


class ValidationTests(unittest.TestCase):
    def test_turned_far_off_source_validates(self):
        """The add-on's side check compares absolute X; it now reads the standardised rest of any source."""
        import process
        heads = {n: np.array(m)[:3, 3] for n, m in process.TARGET_REST.items()}
        c, s_ = math.cos(1.1), math.sin(1.1)
        Rz = np.array([[c, -s_, 0], [s_, c, 0], [0, 0, 1.0]])
        frame = {}
        for n, h in heads.items():
            p = Rz @ h + np.array([40.0, -25.0, 0.0])
            frame[n] = [list(Rz[0]) + [p[0]], list(Rz[1]) + [p[1]], list(Rz[2]) + [p[2]], [0.0, 0.0, 0.0, 1.0]]
        rest, _ = process.standardise(frame, [frame])
        bones = process._bones_for_validation(rest, {n: 0 for n in process.ORDER if n != "root"})
        self.assertEqual(process.H.validate_animation_source(bones), [])

    def test_upside_down_take_rejected(self):
        sk, d, _ = bvh.read(_write_tmp(synthetic_bvh()))
        rot, pos, rest = bvh.forward(sk, d)
        flip = np.diag([1.0, -1.0, -1.0])   # a proper rotation: 180 degrees about X turns Y up into Y down
        with self.assertRaises(bvh.BvhError):
            bvh.convert(sk, rest @ flip.T, np.einsum("ab,fjbc->fjac", flip, rot), pos @ flip.T, bvh.map_structure(sk))


def _write_tmp(text):
    f = tempfile.NamedTemporaryFile("w", suffix=".bvh", delete=False)
    f.write(text)
    f.close()
    return f.name


CMU_BONES = [  # name, parent, direction (Y up, faces +Z), length (x 0.45 inch), axis
    ("lhipjoint", "root", (0.66, -0.65, 0.37), 2.4, (0, 0, 0)), ("lfemur", "lhipjoint", (0.34, -0.94, 0), 7.2, (0, 0, 20)),
    ("ltibia", "lfemur", (0.34, -0.94, 0), 7.3, (0, 0, 20)), ("lfoot", "ltibia", (0.0, -0.2, 0.98), 2.3, (-90, 7, 20)),
    ("ltoes", "lfoot", (0, 0, 1), 1.1, (-90, 7, 20)),
    ("rhipjoint", "root", (-0.66, -0.65, 0.37), 2.4, (0, 0, 0)), ("rfemur", "rhipjoint", (-0.34, -0.94, 0), 7.2, (0, 0, -20)),
    ("rtibia", "rfemur", (-0.34, -0.94, 0), 7.3, (0, 0, -20)), ("rfoot", "rtibia", (0.0, -0.2, 0.98), 2.3, (-90, -7, -20)),
    ("rtoes", "rfoot", (0, 0, 1), 1.1, (-90, -7, -20)),
    ("lowerback", "root", (0, 1, -0.05), 2.0, (0, 0, 0)), ("upperback", "lowerback", (0, 1, 0.02), 2.0, (0, 0, 0)),
    ("thorax", "upperback", (0, 1, 0.02), 2.0, (0, 0, 0)), ("lowerneck", "thorax", (0, 1, -0.05), 1.6, (0, 0, 0)),
    ("upperneck", "lowerneck", (0, 1, 0.07), 1.6, (0, 0, 0)), ("head", "upperneck", (0, 1, 0.01), 1.6, (0, 0, 0)),
    ("lclavicle", "thorax", (0.9, 0.3, -0.1), 3.4, (0, 0, -20)), ("lhumerus", "lclavicle", (1, 0, 0), 5.1, (0, 0, -90)),
    ("lradius", "lhumerus", (1, 0, 0), 3.4, (0, 0, -90)), ("lwrist", "lradius", (1, 0, 0), 1.7, (0, 0, -90)),
    ("rclavicle", "thorax", (-0.9, 0.3, -0.1), 3.4, (0, 0, 20)), ("rhumerus", "rclavicle", (-1, 0, 0), 5.1, (0, 0, 90)),
    ("rradius", "rhumerus", (-1, 0, 0), 3.4, (0, 0, 90)), ("rwrist", "rradius", (-1, 0, 0), 1.7, (0, 0, 90)),
]


def cmu_files(folder, frames=240, seed=0, walk=True):
    """A CMU-like ASF and AMC (subject 99, trial 01): walking along +Z at 1.2 m/s, legs swinging, random arm and
    spine wobble (exercising bone axes)."""
    rng = np.random.default_rng(seed)
    asf = [":version 1.10", ":name VICON", ":units", "  mass 1.0", "  length 0.45", "  angle deg", ":root",
           "   order TX TY TZ RX RY RZ", "   axis XYZ", "   position 0 0 0", "   orientation 0 0 0", ":bonedata"]
    for k, (n, _, d, ln, ax) in enumerate(CMU_BONES):
        dof = "" if n.endswith("hipjoint") else "   dof rx ry rz\n"
        asf.append(f"  begin\n   id {k + 1}\n   name {n}\n   direction {d[0]} {d[1]} {d[2]}\n   length {ln}\n"
                   f"   axis {ax[0]} {ax[1]} {ax[2]} XYZ\n{dof}  end")
    asf.append(":hierarchy\n  begin")
    kids = {}
    for n, p, *_ in CMU_BONES:
        kids.setdefault(p, []).append(n)
    asf += [f"    {p} {' '.join(c)}" for p, c in kids.items()]
    asf.append("  end")
    unit = 0.0254 / 0.45
    amc = ["#!OML:ASF 99.asf", ":FULLY-SPECIFIED", ":DEGREES"]
    for f in range(frames):
        t = f / 120.0
        amc.append(str(f + 1))
        z = (1.2 * t / unit) if walk else 0.0
        amc.append(f"root 0 {17.0 + 0.3 * math.sin(4 * math.pi * t):.4f} {z:.4f} 0 0 0")
        for n, *_ in CMU_BONES:
            if n.endswith("hipjoint"):
                continue
            if n in ("lfemur", "rfemur"):
                v = [(1 if n[0] == "l" else -1) * 25 * math.sin(2 * math.pi * t), 0, 0]
            elif n in ("ltibia", "rtibia"):
                v = [20 * max(0.0, math.sin(2 * math.pi * t + (0 if n[0] == "l" else math.pi))), 0, 0]
            elif n in ("lhumerus", "rhumerus"):
                v = [0, 0, 0]
            else:
                v = list(rng.normal(0, 4, 3))
            amc.append(n + " " + " ".join(f"{x:.4f}" for x in v))
    (folder / "99.asf").write_text("\n".join(asf) + "\n")
    (folder / "99_01.amc").write_text("\n".join(amc) + "\n")
    return folder / "99.asf", folder / "99_01.amc"


import asfamc  # noqa: E402


class AsfAmcTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_forward_kinematics_matches_acclaim_formula(self):
        from scipy.spatial.transform import Rotation
        asf_p, amc_p = cmu_files(self.dir, frames=12, seed=3)
        sk, rot, pos, rest, fps, units = asfamc.load(asf_p, amc_p)
        self.assertEqual(fps, 120.0)
        self.assertAlmostEqual(units, 0.0254 / 0.45)
        asf = asfamc.read_asf(asf_p)
        motion = asfamc.read_amc(amc_p, {n: b["dof"] for n, b in asf["bones"].items()})
        E = lambda a: Rotation.from_euler("xyz", a, degrees=True).as_matrix()  # noqa: E731  extrinsic: Rz Ry Rx
        for f in (0, 5, 11):
            R = {"root": E(motion["root"][f, 3:6])}
            end = {"root": motion["root"][f, :3]}
            for n, p, *_ in CMU_BONES:   # parents come first in the table
                b = asf["bones"][n]
                C = E(b["axis"])
                M = E(motion[n][f]) if n in motion else np.eye(3)
                R[n] = R[p] @ C @ M @ C.T
                d = b["direction"] / np.linalg.norm(b["direction"])
                end[n] = end[p] + b["length"] * R[n] @ d
            for n, *_ in CMU_BONES:
                j = sk.names.index(n)
                kids = [c for c in range(len(sk.names)) if sk.parents[c] == j]
                for c in kids:  # each child (or end site) starts where this bone ends
                    self.assertLess(np.abs(pos[f, c] - end[n]).max(), 1e-9, (f, n, sk.names[c]))
                self.assertLess(np.abs(rot[f, j] - R[n]).max(), 1e-9, (f, n))

    def test_cmu_names_map_to_the_standard(self):
        asf_p, amc_p = cmu_files(self.dir, frames=4)
        sk, *_ = asfamc.load(asf_p, amc_p)
        m = {k: sk.names[v] for k, v in bvh.map_structure(sk).items()}
        self.assertEqual((m["pelvis"], m["thigh_l"], m["calf_r"], m["foot_l"], m["ball_r"]),
                         ("root", "lfemur", "rtibia", "lfoot", "rtoes"))
        self.assertEqual((m["spine_01"], m["spine_02"], m["spine_03"], m["neck_01"], m["head"]),
                         ("lowerback", "upperback", "thorax", "lowerneck", "head"))
        self.assertEqual((m["clavicle_l"], m["upperarm_l"], m["lowerarm_r"], m["hand_r"]),
                         ("lclavicle", "lhumerus", "rradius", "rwrist"))

    def test_cmu_walk_through_the_pipeline(self):
        import process
        root = self.dir / "lib"
        lib = collect.Library(root)
        lib.init()
        sub = root / "intermediate" / "cmu-mocap" / "allasfamc" / "subjects" / "99"
        sub.mkdir(parents=True)
        cmu_files(sub, frames=720)
        reg = json.loads((root / "config" / "sources.json").read_text())
        src = next(s for s in reg["sources"] if s["id"] == "cmu-mocap")
        src["trials"] = {"99_01": "walk"}
        (root / "config" / "sources.json").write_text(json.dumps(reg))
        lib.save_catalogue({"raw/motion/cmu-mocap/allasfamc.zip": {
            "source_id": "cmu-mocap", "asset_id": "cmu-mocap/allasfamc.zip", "sha256": "0" * 64,
            "licence_id": "cmu-mocap-terms", "commercial_runtime_ok": True, "open_sdk_ok": False, "bytes": 1,
            "extracted_to": "intermediate/cmu-mocap/allasfamc"}})
        summary = process.run(lib, "cmu-mocap")
        clips = json.loads((root / "catalogue" / "clips.json").read_text())
        seqs = [c for c in clips.values() if c["kind"] == "sequence"]
        self.assertTrue(seqs, summary)
        c = seqs[0]
        self.assertIn("assumed 120 Hz", c["timebase"])
        self.assertEqual(c["description"], "walk")
        self.assertFalse(c["open_sdk_ok"])
        self.assertAlmostEqual(c["mean_speed_mps"], 1.2, delta=0.15)
        self.assertLess(c["qa"]["metrics"]["round_trip_error_m"], 0.001)
        self.assertLess(c["retarget_direction_error_deg"][0], 3.0)


class FeatureDatabaseTests(unittest.TestCase):
    def test_walk_features_and_search(self):
        import features
        import process
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / "lib"
        lib = collect.Library(root)
        lib.init()
        d = root / "intermediate" / "accad-open-motion" / "T"
        d.mkdir(parents=True)
        (d / "Walk_fixture.bvh").write_text(synthetic_bvh(frames=300))
        lib.save_catalogue({"raw/motion/accad-open-motion/T.zip": {
            "source_id": "accad-open-motion", "asset_id": "accad-open-motion/T.zip", "sha256": "0" * 64,
            "licence_id": "cc-by-3.0", "commercial_runtime_ok": True, "open_sdk_ok": True, "bytes": 1,
            "extracted_to": "intermediate/accad-open-motion/T"}})
        process.run(lib, "accad-open-motion")
        meta = features.build(lib, log=lambda *_: None)
        meta, Z = features.load(root)
        self.assertEqual(Z.shape, (meta["rows"], 27))
        self.assertGreater(meta["rows"], 100)
        mean, std, w = (np.array(meta[k]) for k in ("mean", "std", "weights"))
        raw = Z.astype(np.float64) / w * std + mean
        n = {name: i for i, name in enumerate(meta["names"])}
        mid = raw[len(raw) // 2]
        # walking straight ahead at 1.2 m/s: one second ahead is 1.2 m forward (-Z), still facing forward
        self.assertAlmostEqual(mid[n["traj30_pz"]], -1.2, delta=0.15)
        self.assertLess(abs(mid[n["traj30_px"]]), 0.05)
        self.assertAlmostEqual(mid[n["traj30_dz"]], -1.0, delta=0.02)
        self.assertLess(mid[n["pelvis_vz"]], -0.9)
        row, cid, frame, cost = features.search(meta, Z, mid)
        self.assertLess(cost, 1e-6)             # the fixture repeats every 30 frames: any in-phase row is exact
        self.assertEqual((row - len(raw) // 2) % 30, 0)
        self.assertEqual(frame, row + 1)        # one clip; rows start at frame 1
        row2, *_ = features.search(meta, Z, mid, exclude=[row])
        self.assertNotEqual(row2, row)


class StrideCheckTests(unittest.TestCase):
    """The cadence check, given left heel strikes every 30 frames (the synthetic fixture never plants a foot)."""

    def _frames(self, speed, fps, n=181):
        import process
        rest = {k: [list(r) for r in v] for k, v in process.TARGET_REST.items()}
        out = []
        for k in range(n):
            y = -speed * k / fps
            out.append({b: [m[0], [m[1][0], m[1][1], m[1][2], m[1][3] + y], m[2], m[3]] for b, m in rest.items()})
        return process, out

    def _flags(self, speed, fps):
        process, frames = self._frames(speed, fps)
        real = process._left_strikes
        process._left_strikes = lambda f, r: list(range(0, len(f), 30))
        try:
            return process.quality(frames, fps, {}, "locomotion", ("walk",))
        finally:
            process._left_strikes = real

    def test_right_timebase_passes_and_half_rate_is_caught(self):
        q = self._flags(1.2, 30.0)                  # 1 stride a second at 1.2 m/s: a walk
        self.assertAlmostEqual(q["metrics"]["stride_hz"], 1.0, delta=0.01)
        self.assertFalse([f for f in q["flags"] if "stride" in f])
        q = self._flags(0.6, 15.0)                  # the same take read at half its rate: half cadence, half speed
        self.assertTrue([f for f in q["flags"] if "stride" in f])

    def test_stepping_on_the_spot_is_not_judged(self):
        q = self._flags(0.05, 15.0)                 # cadence 0.5 Hz but barely moving: a start, stop or turn
        self.assertFalse([f for f in q["flags"] if "stride" in f])
        self.assertIn("skipped", q["metrics"]["stride_check"])


class KneeRollTests(unittest.TestCase):
    """A knee is a hinge: the shin bends in the thigh's own forward plane. A thigh rolled about its length keeps every
    joint where it was (so the limb-direction check cannot see it) but would twist a skinned leg."""

    def _quality(self, roll_deg, legs="lr"):
        import process
        return process.quality(self.frames(roll_deg, legs), 30.0, {}, "action", ())

    @staticmethod
    def frames(roll_deg, legs="lr"):
        import process
        rest = {k: np.array(v, dtype=float) for k, v in process.TARGET_REST.items()}
        a = math.radians(60)                     # knees bent 60 degrees: the ankle swings back (+Y; forward is -Y)
        bend = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
        out = []
        for _ in range(20):
            f = {b: m.copy() for b, m in rest.items()}
            for s in "lr":
                knee = rest[f"calf_{s}"][:3, 3]
                for b in (f"calf_{s}", f"foot_{s}", f"ball_{s}"):
                    f[b][:3, 3] = knee + bend @ (f[b][:3, 3] - knee)
                    f[b][:3, :3] = bend @ f[b][:3, :3]
                if s in legs:                    # roll the thigh about its own length; no joint moves
                    u = knee - rest[f"thigh_{s}"][:3, 3]
                    u /= np.linalg.norm(u)
                    t = math.radians(roll_deg)
                    K = np.array([[0, -u[2], u[1]], [u[2], 0, -u[0]], [-u[1], u[0], 0]])
                    f[f"thigh_{s}"][:3, :3] = (np.eye(3) + math.sin(t) * K + (1 - math.cos(t)) * K @ K) @ f[f"thigh_{s}"][:3, :3]
            out.append({b: m.tolist() for b, m in f.items()})
        return out

    def test_rolled_thigh_is_flagged_and_a_true_hinge_passes(self):
        q = self._quality(0)
        self.assertLess(max(abs(v) for v in q["metrics"]["knee_roll_deg"].values()), 3)   # the thigh splays a little
        self.assertFalse([f for f in q["flags"] if "roll" in f])
        q = self._quality(80, legs="l")          # one leg is enough, and the other must not hide it
        self.assertAlmostEqual(abs(q["metrics"]["knee_roll_deg"]["l"]), 80, delta=3)
        self.assertLess(abs(q["metrics"]["knee_roll_deg"]["r"]), 3)
        self.assertTrue([f for f in q["flags"] if "roll" in f])
        self.assertEqual(q["status"], "flagged")


class KneeHingeTests(unittest.TestCase):
    """A source whose rest pose carries its thigh rolled about its length, while its knees really bend forward (ACCAD
    Male1/Male2): standardise() alone keeps the roll; given the hinge measured from the motion, it turns it out."""

    def _source(self, roll_deg):
        import process
        frames = KneeRollTests.frames(0)                     # knees bend forward, in the true plane
        rest = {k: np.array(v, dtype=float) for k, v in process.TARGET_REST.items()}
        u = rest["calf_l"][:3, 3] - rest["thigh_l"][:3, 3]
        u /= np.linalg.norm(u)
        t = math.radians(roll_deg)
        K = np.array([[0, -u[2], u[1]], [u[2], 0, -u[0]], [-u[1], u[0], 0]])
        rest["thigh_l"][:3, :3] = (np.eye(3) + math.sin(t) * K + (1 - math.cos(t)) * K @ K) @ rest["thigh_l"][:3, :3]
        return {k: m.tolist() for k, m in rest.items()}, frames

    def test_rolled_rest_is_turned_onto_the_measured_hinge(self):
        import process
        import rootmotion
        rest, frames = self._source(80)
        _, plain = process.standardise(rest, frames)
        q = process.quality(plain, 30.0, {}, "action", ())
        self.assertAlmostEqual(abs(q["metrics"]["knee_roll_deg"]["l"]), 80, delta=3)   # the fault, reproduced
        hinges = {f"thigh_{s}": rootmotion.hinge_local(frames, s) for s in "lr"}
        twists = {}
        _, fixed = process.standardise(rest, frames, hinges, twists)
        q = process.quality(fixed, 30.0, {}, "action", ())
        self.assertLess(max(abs(v) for v in q["metrics"]["knee_roll_deg"].values()), 3, q["metrics"]["knee_roll_deg"])
        self.assertFalse([f for f in q["flags"] if "roll" in f])
        self.assertAlmostEqual(abs(twists["thigh_l"]), 80, delta=3)
        self.assertLess(abs(twists["thigh_r"]), 3)
        for a, b in zip(plain, fixed):                       # no joint moves
            for n in a:
                self.assertLess(np.abs(np.array(a[n])[:3, 3] - np.array(b[n])[:3, 3]).max(), 1e-9)

    def test_straight_legged_take_shows_no_hinge(self):
        import process
        import rootmotion
        rest = {k: v for k, v in process.TARGET_REST.items()}
        self.assertIsNone(rootmotion.hinge_local([rest] * 30, "l"))

    def test_one_hinge_per_performer_outvotes_a_glitch(self):
        import rootmotion
        x, y = np.array([1.0, 0, 0]), np.array([0, 1.0, 0])
        tilt = np.array([1.0, 0.1, 0]) / np.linalg.norm([1.0, 0.1, 0])
        axis, agree, total = rootmotion.consensus([x, tilt, -x, None])     # a flipped glitch take is outvoted
        self.assertEqual((agree, total), (2, 3))
        self.assertGreater(float(np.dot(axis, x)), 0.99)
        self.assertIsNone(rootmotion.consensus([x, -x]))                   # no majority: leave the rest alone
        self.assertIsNone(rootmotion.consensus([x, y, -x]))
        self.assertIsNone(rootmotion.consensus([None, None]))

    def test_twisting_take_gives_no_hinge(self):
        import rootmotion
        frames = KneeRollTests.frames(0)
        self.assertIsNotNone(rootmotion.hinge_local(frames, "l"))
        mixed = frames + KneeRollTests.frames(90)[:len(frames)]             # half the bends a quarter turn apart
        self.assertIsNone(rootmotion.hinge_local(mixed, "l"))

    def test_performer_names(self):
        import rootmotion
        self.assertEqual(rootmotion.performer("accad-open-motion", "MartialArtsWalksTurns/Male1_A9_LieDown.bvh"),
                         "accad-open-motion:male1")
        self.assertEqual(rootmotion.performer("cmu-mocap", "79/79_01.amc"), "cmu-mocap:79")


class FootstepAndRootTrackTests(unittest.TestCase):
    def test_events_from_planted_spans(self):
        import rootmotion
        ev = rootmotion.events({"foot_l": [(0, 9), (30, 39)], "foot_r": [(15, 24), (45, 59)]}, 30.0, 60)
        self.assertEqual([(e["frame"], e["event"], e["foot"]) for e in ev],
                         [(10, "lift", "foot_l"), (15, "strike", "foot_r"), (25, "lift", "foot_r"),
                          (30, "strike", "foot_l"), (40, "lift", "foot_l"), (45, "strike", "foot_r")])
        self.assertAlmostEqual(ev[1]["time_s"], 0.5)

    def test_root_track_follows_travel_and_turn(self):
        import process
        import rootmotion
        rest = {k: np.array(v, dtype=float) for k, v in process.TARGET_REST.items()}
        frames = []
        for k in range(90):                                  # 1.5 m/s along -Y, turning 90 degrees left over 3 s
            yaw = math.radians(90) * k / 89
            c, s = math.cos(yaw), math.sin(yaw)
            T = np.array([[c, -s, 0, 0], [s, c, 0, -1.5 * k / 30], [0, 0, 1, 0], [0, 0, 0, 1.0]])
            frames.append({n: (T @ m).tolist() for n, m in rest.items()})
        track = rootmotion.root_track(frames, 30.0)
        self.assertAlmostEqual(track[45][1], -1.5 * 45 / 30 + rest["pelvis"][1, 3], delta=0.02)
        self.assertAlmostEqual(math.degrees(track[-1][2] - track[0][2]), 90, delta=3)
        self.assertAlmostEqual(rootmotion.mean_speed(track, 30.0), 1.5, delta=0.05)
        rel = rootmotion.relative_to(frames, track)          # the pose seen from its track stays put
        p = [np.array(f["pelvis"])[:3, 3] for f in rel]
        self.assertLess(max(np.linalg.norm(q[:2] - p[0][:2]) for q in p[10:-10]), 0.03)
        rt = rootmotion.to_runtime(track)                    # runtime frame: Blender -Y (forward) is runtime -Z
        self.assertAlmostEqual(rt[45][1], track[45][1], places=4)
        self.assertAlmostEqual(rt[45][0], -track[45][0], places=4)


class PlantedFootTests(unittest.TestCase):
    def test_running_foot_is_down_on_its_ball(self):
        """A runner's ankle rolls forward over the planted ball: the ankle test alone finds no contact."""
        import process
        import rootmotion
        M = process.M
        rest = {k: np.array(v, dtype=float) for k, v in process.TARGET_REST.items()}
        ball0 = rest["ball_l"][:3, 3].copy()
        frames = []
        for k in range(40):
            f = {n: m.copy() for n, m in rest.items()}
            for n in f:                                  # the body runs at 4.5 m/s along -Y
                f[n][1, 3] -= 4.5 * k / 30
            if 12 <= k <= 18:                            # stance: the ball stays put, the ankle rolls on at 1.5 m/s
                f["ball_l"][:3, 3] = ball0 + [0, -4.5 * 12 / 30, 0]
                f["foot_l"][:3, 3] = f["ball_l"][:3, 3] + (rest["foot_l"][:3, 3] - ball0) + [0, -1.5 * (k - 12) / 30, 0]
            else:                                        # swing: the foot is up
                for n in ("foot_l", "ball_l"):
                    f[n][2, 3] += 0.15
            frames.append({n: m.tolist() for n, m in f.items()})
        self.assertEqual(M.contacts(frames, 30.0).get("foot_l"), [])
        spans = rootmotion.planted(frames, 30.0, M)["foot_l"]
        self.assertEqual(len(spans), 1)
        self.assertLessEqual(abs(spans[0][0] - 12), 1)
        self.assertLessEqual(abs(spans[0][1] - 18), 1)


class LoopChoiceTests(unittest.TestCase):
    def _loop(self, strikes):
        import process
        frames = [process.TARGET_REST] * 200
        keep = process._left_strikes
        process._left_strikes = lambda f, fps: strikes
        try:
            return process._best_loop(frames, 30.0)
        finally:
            process._left_strikes = keep

    def test_long_takes_loop_two_strides_and_short_runs_one(self):
        self.assertEqual(self._loop([10, 40, 70, 100, 130, 160])[1:], (40, 100))   # two strides, ends skipped
        self.assertEqual(self._loop([10, 30, 50, 70])[1:], (30, 50))              # three strides: the middle one
        self.assertEqual(self._loop([10, 30, 50])[1:], (10, 30))                  # two strides: either
        self.assertEqual(self._loop([10, 30])[1:], (10, 30))                      # two strikes: the stride between
        self.assertIsNone(self._loop([10]))                                       # one strike: no loop
        self.assertIsNone(self._loop([10, 12, 14]))                               # too quick for a stride


class EngineContractTests(unittest.TestCase):
    def test_library_clip_meets_the_loader_rules_and_faults_are_caught(self):
        import contract
        import process
        sk, d, ft = bvh.read(_write_tmp(synthetic_bvh(frames=60)))
        rest, fr, _ = bvh.blender_frames(sk, d, bvh.map_structure(sk), 1)
        rest, fr = process.standardise(rest, fr)
        std = process.H.retarget_frames(process.ORDER, process.PARENTS, rest, fr, process.TARGET_REST, align_rest=True)
        clip = process.H.clip_record("t", 30.0, std, process.ORDER, process.PARENTS, in_place=False, loop=False)
        names = [j["name"] for j in process.library_skeleton()["joints"]]
        self.assertEqual(contract.check_clip(clip, names), [])
        import copy
        for change, words in ((lambda c: c.update(skeleton="other"), "skeleton"),
                              (lambda c: c.update(fps=300), "fps"),
                              (lambda c: c["samples"][3].pop(), "values for"),
                              (lambda c: c["samples"][2][4].__setitem__(3, 5.0), "unit quaternion"),
                              (lambda c: c["samples"][2][4].__setitem__(0, float("nan")), "finite"),
                              (lambda c: c["joints"].__setitem__(5, "Spine2"), "silently")):
            bad = copy.deepcopy(clip)
            change(bad)
            problems = contract.check_clip(bad, names)
            self.assertTrue(any(words in x for x in problems), (words, problems))


BIPED = {"Hips": "Bip01 Pelvis", "Spine": "Bip01 Spine", "Spine1": "Bip01 Spine1", "Neck": "Bip01 Neck",
         "Head": "Bip01 Head", "LeftShoulder": "Bip01 L Clavicle", "LeftArm": "Bip01 L UpperArm",
         "LeftForeArm": "Bip01 L Forearm", "LeftHand": "Bip01 L Hand", "LeftUpLeg": "Bip01 L Thigh",
         "LeftLeg": "Bip01 L Calf", "LeftFoot": "Bip01 L Foot", "LeftToeBase": "Bip01 L Toe0"}
BIPED.update({k.replace("Left", "Right"): v.replace(" L ", " R ") for k, v in BIPED.items() if "Left" in k})


class NpzMotionTests(unittest.TestCase):
    """An FBX read by Blender (blender_dump.py) arrives as an .npz in metres with Blender bone tails instead of BVH
    end sites. The same take written that way, with 3ds Max Biped names, must give the same frames as the BVH."""

    def test_blender_dump_matches_bvh_with_biped_names(self):
        import npzmotion
        sk, d, ft = bvh.read(_write_tmp(synthetic_bvh(frames=40)))
        rot, pos, rest = bvh.forward(sk, d)
        keep = [i for i, e in enumerate(sk.end) if not e]
        new = {i: k for k, i in enumerate(keep)}
        tail_rest = np.zeros((len(keep), 3))
        tail = np.zeros((len(rot), len(keep), 3))
        for i in keep:
            kids = [c for c, p in enumerate(sk.parents) if p == i]
            c = kids[0]                          # the end site, or the first child: Blender's tail
            tail_rest[new[i]], tail[:, new[i]] = rest[c], pos[:, c]
        names = [BIPED[sk.names[i]] for i in keep]
        names.append("Bip01 HeadNub")            # a 3ds Max end marker: a leaf that must get no end joint
        parents = [new[sk.parents[i]] if sk.parents[i] >= 0 else -1 for i in keep] + [new[sk.names.index("Head")]]
        h = sk.names.index("Head")               # the Nub sits on the head, where the head sits
        rest_k = np.vstack([rest[keep], rest[[h]]]) * 0.01
        R = np.concatenate([rot[:, keep], rot[:, [h]]], axis=1)
        P = np.concatenate([pos[:, keep], pos[:, [h]]], axis=1) * 0.01
        T_rest = np.vstack([tail_rest, tail_rest[[new[h]]]]) * 0.01
        T = np.concatenate([tail, tail[:, [new[h]]]], axis=1) * 0.01
        path = Path(tempfile.mkdtemp()) / "take.npz"
        with open(path, "wb") as fh:
            np.savez_compressed(fh, names=np.array(names), parents=np.array(parents), rest=rest_k, rot=R, pos=P,
                                tail_rest=T_rest, tail=T, fps=np.array(30.0))
        sk2, rot2, pos2, rest2, fps, units = npzmotion.load(path)
        self.assertNotIn("Bip01 HeadNub_end", sk2.names)
        m2 = bvh.map_structure(sk2)
        self.assertEqual(sk2.names[m2["thigh_l"]], "Bip01 L Thigh")
        self.assertEqual(sk2.names[m2["ball_r"]], "Bip01 R Toe0")
        r2, f2, _ = bvh.convert(sk2, rest2, rot2, pos2, m2, units)
        r1, f1, _ = bvh.blender_frames(sk, d, bvh.map_structure(sk), 1)
        for n in ("pelvis", "thigh_l", "calf_r", "ball_l", "upperarm_r", "hand_l", "head"):
            for k in (0, 17, 39):
                self.assertTrue(np.allclose(np.array(f1[k][n]), np.array(f2[k][n]), atol=1e-6), (n, k))


class TaggingTests(unittest.TestCase):
    """Action words match whole words (with -s, -ing, -ed endings), never inside another word."""

    def test_whole_words_only(self):
        import process
        cat, tags = process.tags_for("accad-open-motion", "Male2_bvh/Male2_E5_Retreat.bvh")
        self.assertNotIn("eat", tags)
        cat, tags = process.tags_for("accad-open-motion", "Male2_bvh/Male2_G3_BoxingJab.bvh")
        self.assertNotIn("box", tags)
        cat, tags = process.tags_for("accad-open-motion", "Female1_bvh/Female1_A05_PickUpBox.bvh")
        self.assertIn("box", tags)
        self.assertIn("pick", tags)
        self.assertEqual(cat, "action")
        cat, tags = process.tags_for("accad-open-motion", "Female1_bvh/Female1_B10_WalkTurnLeft45.bvh")
        self.assertEqual(cat, "locomotion")
        self.assertTrue({"walk", "turn", "left"} <= set(tags))
        cat, tags = process.tags_for("cmu-mocap", "all_asfamc/subjects/79/79_01.amc", "chopping wood")
        self.assertIn("chop", tags)
        cat, tags = process.tags_for("cmu-mocap", "x/113/113_08.amc", "Lay down and get up")
        self.assertTrue({"lay", "get_up"} <= set(tags))
        cat, tags = process.tags_for("cmu-mocap", "x/125/125_01.amc", "Breast Stroke")
        self.assertIn("stroke", tags)
        cat, tags = process.tags_for("cmu-mocap", "x/80/80_72.amc", "swimming")
        self.assertIn("swim", tags)
        for rel, word in (("Female1_B22_SideStepLeft.bvh", "sidestep"), ("Male1_C21_RunToPickupBox.bvh", "pick"),
                          ("Male2_G1_SidekickLeadingLeft.bvh", "kick")):
            self.assertIn(word, process.tags_for("accad-open-motion", rel)[1], rel)
        self.assertNotIn("run", process.tags_for("accad-open-motion", "Male1_B16_WalkTrunChange.bvh")[1])
        self.assertNotIn("hop", process.tags_for("cmu-mocap", "x/79_01.amc", "chopping wood")[1])
        self.assertFalse(process.has_word("transition", "sit"))
        self.assertFalse(process.has_word("display", "lay"))
        self.assertTrue(process.has_word("sitting on ground", "sit"))
