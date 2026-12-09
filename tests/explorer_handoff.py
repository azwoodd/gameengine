"""Studio + Explorer acceptance inside ONE guarded process tree (fixture world only).

Run through scripts/guard.py so both UI processes share its CPU, memory, timeout and mutex limits.
"""
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import subprocess
import sys
import time
import uuid
from engine_mcp_client import raw_request

ROOT = Path(__file__).resolve().parents[1]
world, out = (Path(p).resolve() for p in sys.argv[1:3])
assert (world / "mcp_fixture.json").is_file(), "Use the disposable MCP fixture"
in_job = wintypes.BOOL()
kernel = ctypes.WinDLL("kernel32", use_last_error=True)
kernel.GetCurrentProcess.restype = wintypes.HANDLE
kernel.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
assert kernel.IsProcessInJob(kernel.GetCurrentProcess(), None, ctypes.byref(in_job)) and in_job.value, "Run under guard.py"
out.mkdir(parents=True, exist_ok=True)
placement = json.loads((world / "mcp_fixture.json").read_text())["placement"]
head = (world / "store/active").read_text().strip()
revision = json.loads((world / "store/revisions" / head).read_text())
asset = next(p["asset"] for p in revision["placements"] if p["id"] == placement)
box = world / "store/studio_inbox"
exe = ROOT / "build/windows-runtime/engine"
started = time.time()
with (out / "studio-console.txt").open("w") as log:
    studio = subprocess.Popen([str(exe / "BobbinMill.exe"), "--studio", "--world", str(world), "--backend", "d3d11",
                               "--studio-inbox", "--studio-inbox-allow-quit", "--settings", str(out / "settings.json"),
                               "--log", str(out / "studio.log"), "--width", "1280", "--height", "720"], stdout=log, stderr=log)
    try:
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            assert studio.poll() is None, "Studio exited before heartbeat"
            try:
                hb = json.loads((box / "heartbeat.json").read_text())
                if hb["time"] >= started and hb["revision"] == head:
                    break
            except (OSError, ValueError, KeyError):
                pass
            time.sleep(.1)
        else:
            raise TimeoutError("Studio did not listen")
        previous = set(box.glob("explorer-*.result.json"))
        with (out / "explorer-console.txt").open("w") as el:
            p = subprocess.run([str(exe / "BobbinMillExplorer.exe"), str(world / "store"), "d3d11", "--placement", placement,
                                "--locate-studio", "--open-blender", "--report", str(out / "explorer.json")],
                               stdout=el, stderr=el, timeout=30)
        assert p.returncode == 0, p.returncode
        deadline = time.monotonic() + 20
        result = None
        while time.monotonic() < deadline:
            for path in set(box.glob("explorer-*.result.json")) - previous:
                result = json.loads(path.read_text())
                if result.get("completed"):
                    break
            if result and result.get("completed"):
                break
            time.sleep(.1)
        assert result and result["completed"] and not result["failed"], result
        assert [s["do"] for s in result["steps"]] == ["select", "frame"]
        assert all(s["pass"] for s in result["steps"])
        selection = json.loads((world / "store/studio_selection.json").read_text())
        assert selection == {"version": 1, "world": revision["world"], "revision": head, "placement": placement, "asset": asset}
        assert (world / "store/active").read_text().strip() == head
        (out / "handoff-result.json").write_text(json.dumps({"studio": result, "blender_selection": selection,
                                                            "revision_unchanged": True}, indent=2), encoding="utf-8")
        print("PASS: Explorer select+frame acknowledged by Studio; exact WorldBuilder selection; revision unchanged")
    finally:
        if studio.poll() is None:
            try:
                raw_request(world, "handoff-quit-" + uuid.uuid4().hex, [{"do": "quit"}])
                studio.wait(10)
            except Exception:
                studio.terminate()
                studio.wait(5)
    assert studio.returncode == 0, studio.returncode
