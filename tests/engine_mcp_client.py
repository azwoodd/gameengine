"""V1.5 engine MCP end to end: a real MCP stdio client talking to tools/studio_mcp/server.py, as Claude Code does.

    python tests/engine_mcp_client.py studio WORLD   # Studio running with --studio-inbox --studio-inbox-allow-quit
    python tests/engine_mcp_client.py ack WORLD      # after WorldBuilder published (tests/blender_engine_mcp.py)

Uses the fixture written by tests/blender_engine_mcp.py setup (WORLD/mcp_fixture.json). Never touches any other
world.
"""
import json
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "tools" / "studio_mcp" / "server.py"
CATALOGUE = ROOT / "build" / "windows-runtime" / "engine" / "bobbin_catalogue.exe"


def check(value, message):
    if not value:
        raise AssertionError(message)
    print("PASS:", message, flush=True)


class Client:
    def __init__(self, world, write=True):
        args = [sys.executable, "-B", str(SERVER), "--world", str(world), "--catalogue", str(CATALOGUE)]
        if write:
            args.append("--allow-write")
        self.p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        self.n = 0

    def rpc(self, method, params=None):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}}) + "\n")
        self.p.stdin.flush()
        msg = json.loads(self.p.stdout.readline())
        assert msg["id"] == self.n, msg
        return msg

    def notify(self, method):
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method}) + "\n")
        self.p.stdin.flush()

    def call(self, tool, **args):
        r = self.rpc("tools/call", {"name": tool, "arguments": args})["result"]
        return r, r.get("structuredContent")

    def handshake(self):
        init = self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                       "clientInfo": {"name": "bobbinmill-test", "version": "1"}})["result"]
        self.notify("notifications/initialized")
        tools = {t["name"] for t in self.rpc("tools/list")["result"]["tools"]}
        return init, tools

    def close(self):
        self.p.stdin.close()
        self.p.wait(10)


def raw_request(world, rid, steps):
    box = Path(world) / "store" / "studio_inbox"
    (box / f"{rid}.tmp").write_text(json.dumps({"version": 1, "id": rid, "steps": steps}))
    (box / f"{rid}.tmp").replace(box / f"{rid}.json")
    path = box / f"{rid}.result.json"
    deadline = time.time() + 30
    while time.time() < deadline:
        if path.is_file():
            try:
                doc = json.loads(path.read_text())
                if doc.get("completed") or doc.get("failed"):
                    path.unlink()
                    return doc
            except ValueError:
                pass
        time.sleep(0.1)
    raise TimeoutError(rid)


def wait_alive(c, timeout=90):
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, s = c.call("world_status")
        if s and s.get("studio") and s["studio"].get("alive"):
            return s
        time.sleep(0.5)
    raise TimeoutError("Studio inbox heartbeat")


def studio(world):
    fx = json.loads((Path(world) / "mcp_fixture.json").read_text())
    c = Client(world)
    init, tools = c.handshake()
    check(init["serverInfo"]["name"] == "bobbinmill" and init["protocolVersion"] == "2025-06-18", "MCP handshake")
    check({"studio_select", "studio_stage_transform", "worldbuilder_publish_selected", "wait_for_ack"} <= tools
          and not any("shell" in t or "exec" in t or "python" in t for t in tools), f"{len(tools)} tools, no shell/code")
    ro = Client(world, write=False)
    _, ro_tools = ro.handshake()
    ro.close()
    check(ro_tools == {"world_status", "world_search", "world_inspect_entity"}, "read-only server has 3 tools")
    st = wait_alive(c)
    check(st["desired_revision"] == fx["revision"], "Studio alive on the fixture revision")
    r, s = c.call("world_inspect_entity", placement_id=fx["placement"])
    fx["position"] = s["placement"]["position"]
    (Path(world) / "mcp_fixture.json").write_text(json.dumps(fx))
    r, s = c.call("studio_select", placement_id=fx["placement"])
    check(not r["isError"] and not s["failed"] and s["steps"][1]["detail"].get("placement"), "select + inspect")
    insp = s["steps"][1]["detail"]
    print("   inspect keys:", sorted(insp)[:12])
    r, s = c.call("studio_camera", position=[0, 7, -2], yaw=0, pitch=-5)
    check(not r["isError"] and not s["failed"], "camera placed")
    r, s = c.call("studio_view", time=13.0)
    r, s = c.call("studio_screenshot", name="mcp-before")
    check(not r["isError"] and any(b["type"] == "image" for b in r["content"]) and s["captures"][0],
          "screenshot returned as an image")
    r, s = c.call("studio_status")
    check(s["steps"][0]["detail"]["revision"] == fx["revision"], "status reports the revision")
    c.call("studio_revert_edits")
    pair = [fx["placement"], fx["second"]]
    r, s = c.call("studio_select", placement_ids=pair)
    check(not r["isError"] and s["steps"][-1]["detail"]["group"]["count"] == 2, "several parts selected as a group")
    r, s = c.call("studio_stage_transform", placement_ids=pair, translate=[1.0, 0.0, 0.0])
    check(not s["failed"] and len(s["steps"][-1]["detail"]["edits"]) == 2, "group move staged for both")
    c.call("studio_revert_edits")
    c.call("studio_select", placement_id=fx["placement"])
    r, s = c.call("studio_drop_to_ground")
    check(not r["isError"], "drop to ground accepted")
    c.call("studio_revert_edits")
    r, s = c.call("studio_stage_transform", placement_id=fx["placement"], translate=[2.0, 0.0, 0.0])
    check(not s["failed"] and s["steps"][-1]["detail"]["edits"], "transform staged (preview only)")
    r, s = c.call("studio_send_edits")
    check(not s["failed"] and (Path(world) / "store" / "studio_edits.json").is_file(), "edits sent to WorldBuilder")
    r, _ = c.call("studio_select", placement_id="not-a-uuid")
    check(r["isError"], "schema refuses a bad placement id")
    r, _ = c.call("studio_screenshot", name="../escape")
    check(r["isError"], "screenshot names cannot be paths")
    doc = raw_request(world, "00000000000000000001-forged", [{"do": "click", "at": [0.5, 0.5]}])
    check(doc.get("refused") and "not allowed" in doc["refused"], "Studio refuses a non-whitelisted step")
    doc = raw_request(world, "00000000000000000002-forged", [{"do": "screenshot", "path": "C:/Windows/x.png"}])
    check(doc.get("refused"), "Studio refuses a screenshot path")
    check((Path(world) / "store").exists() and not (Path("C:/Windows/x.png")).exists(), "nothing written outside")
    c.close()
    raw_request(world, "99999999999999999999-quit", [{"do": "quit"}])     # test-only allow_quit
    print("PASS: engine MCP studio phase")


def ack(world):
    fx = json.loads((Path(world) / "mcp_fixture.json").read_text())
    wb = json.loads((Path(world) / "mcp_published.json").read_text())
    c = Client(world)
    c.handshake()
    wait_alive(c)
    r, s = c.call("wait_for_ack", revision=wb["revision"], timeout=60)
    check(s["acknowledged"], f"runtime acknowledged {wb['revision'][:12]}")
    r, s = c.call("world_inspect_entity", placement_id=fx["placement"])
    before, after = fx["position"], s["placement"]["position"]
    check(abs(after[0] - before[0] - 2.0) < 0.01 and abs(after[2] - before[2]) < 0.01,
          f"published placement moved +2 m in x ({before} -> {after})")
    c.call("studio_camera", position=[0, 7, -2], yaw=0, pitch=-5)
    c.call("studio_view", time=13.0)
    r, s = c.call("studio_screenshot", name="mcp-after")
    check(s["captures"][0], "screenshot after publishing")
    c.close()
    raw_request(world, "99999999999999999999-quit", [{"do": "quit"}])
    print("PASS: engine MCP ack phase")


if __name__ == "__main__":
    {"studio": studio, "ack": ack}[sys.argv[1]](Path(sys.argv[2]).resolve())
