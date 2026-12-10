"""V1.5 engine MCP, WorldBuilder side (see tests/engine_mcp_client.py for the Studio side).

    Run-BlenderTest.ps1 -Test tests/blender_engine_mcp.py setup <new world>        fixture world + world.blend
    Run-BlenderTest.ps1 -Test tests/blender_engine_mcp.py worldbuilder <world>     after the Studio phase

worldbuilder: opens world.blend, turns on "Accept Engine MCP Requests" and, while this process pumps the inbox and
the publish task, a real MCP client (tools/studio_mcp/server.py --allow-write over stdio, in a thread) applies the
Studio edits, validates, publishes the one placement, lists history, rolls back and forward again, and is refused
for stale and malformed requests. Nothing outside the world folder is touched.
"""
import json
import os
from pathlib import Path
import sys
import threading
import time

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("BOBBIN_ENGINE_DIR", str(ROOT))
PHASE, WORLD = sys.argv[sys.argv.index("--") + 1:][:2]
WORLD = Path(WORLD).resolve()
import blender_addon  # noqa: E402
blender_addon.register()
from blender_addon.services import tasks  # noqa: E402
from blender_addon.services.identity import PLACEMENT  # noqa: E402


def check(value, message):
    if not value:
        raise AssertionError(message)
    print("PASS:", message, flush=True)


def revision():
    head = (WORLD / "store" / "active").read_text().strip()
    return head, json.loads((WORLD / "store" / "revisions" / head).read_bytes())


if PHASE == "setup":
    from blender_fixture_building import building
    check(not WORLD.exists(), "world folder is new")
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    assert bpy.ops.bobbin.new_world(directory=str(WORLD), origin_e=383000, origin_n=397500) == {"FINISHED"}
    scene = bpy.context.scene
    scene.bobbin_world.world_dir = str(WORLD)
    assert bpy.ops.bobbin.create_test_world() == {"FINISHED"}
    scene.bobbin_world.wait_for_ack = False
    b, *_ = building()
    b.location = (0, 30, 0)
    for o in bpy.context.selected_objects:
        o.select_set(False)
    b.select_set(True)
    bpy.context.view_layer.objects.active = b
    assert bpy.ops.bobbin.identify() == {"FINISHED"}
    assert bpy.ops.bobbin.publish(scope="ALL", mode="SCENE") == {"FINISHED"}
    task = tasks.current()
    tasks.run_until_idle(900)
    check(task.state == "done", "fixture published")
    head, rev = revision()
    (WORLD / "mcp_fixture.json").write_text(json.dumps({"revision": head, "placement": b[PLACEMENT],
                                                       "second": next(p["id"] for p in rev["placements"]
                                                                      if p["id"] != b[PLACEMENT])}))
    bpy.ops.wm.save_as_mainfile(filepath=str(WORLD / "world.blend"))
    check(True, f"world.blend saved, revision {head[:12]}")

elif PHASE == "worldbuilder":
    from blender_addon.services import mcp_inbox
    sys.path.insert(0, str(ROOT / "tests"))
    from engine_mcp_client import Client
    bpy.ops.wm.open_mainfile(filepath=str(WORLD / "world.blend"))
    scene = bpy.context.scene
    scene.bobbin_world.world_dir = str(WORLD)
    scene.bobbin_world.wait_for_ack = False
    fx = json.loads((WORLD / "mcp_fixture.json").read_text())
    r1 = fx["revision"]
    mcp_inbox.state["on"] = True                 # what the "Accept Engine MCP Requests" button does (timer pumped here)
    outcome = {}

    def client():
        try:
            c = Client(WORLD)
            c.handshake()
            deadline = time.time() + 30
            while time.time() < deadline:
                _, s = c.call("world_status")
                if s["worldbuilder"] and s["worldbuilder"]["alive"]:
                    break
                time.sleep(0.2)
            out = outcome
            out["status"] = s
            _, out["apply"] = c.call("worldbuilder_apply_studio_edits")
            _, out["validate"] = c.call("worldbuilder_validate", placements=[fx["placement"]])
            _, out["stale"] = c.call("worldbuilder_publish_selected", placements=[fx["placement"]],
                                     expect_revision="0" * 64)
            _, out["publish"] = c.call("worldbuilder_publish_selected", placements=[fx["placement"]],
                                       expect_revision=out["validate"]["active_revision"])
            _, out["history"] = c.call("world_history", limit=5)
            r2 = out["publish"]["active_revision"]
            _, out["back"] = c.call("worldbuilder_rollback", revision=r1)
            _, out["forward"] = c.call("worldbuilder_rollback", revision=r2)
            out["bad"], _ = c.call("worldbuilder_rollback", revision="not-a-digest")
            _, out["unknown"] = c.call("worldbuilder_rollback", revision="f" * 64)
            c.close()
        except Exception as exc:  # noqa: BLE001
            outcome["error"] = repr(exc)
    th = threading.Thread(target=client, daemon=True)
    th.start()
    deadline = time.time() + 600
    while th.is_alive() and time.time() < deadline:
        mcp_inbox.poll(bpy.context)
        tasks.tick_once()
        time.sleep(0.05)
    check("error" not in outcome, f"client ran: {outcome.get('error', '')}")
    o = outcome
    check(o["status"]["worldbuilder"]["alive"], "WorldBuilder inbox heartbeat seen by the MCP server")
    check(o["apply"]["ok"] and fx["placement"] in o["apply"]["selected"], "Studio edits applied in WorldBuilder")
    check(o["validate"]["ok"] and o["validate"]["status"][fx["placement"]] == "moved",
          f"validate: placement moved, no problems ({o['validate']['problems']})")
    check(not o["stale"]["ok"] and "changed" in o["stale"]["refused"], "publish refused for a stale expect_revision")
    check(o["publish"]["ok"] and o["publish"]["active_revision"] != r1, "Publish Selected via MCP made a new revision")
    r2 = o["publish"]["active_revision"]
    check(o["history"]["active"] == r2 and {r1, r2} <= {h["revision"] for h in o["history"]["revisions"]},
          "history lists both revisions")
    check(o["back"]["ok"] and o["back"]["active_revision"] == r1, "rolled back to the fixture revision")
    check(o["forward"]["ok"] and o["forward"]["active_revision"] == r2, "rolled forward to the published revision")
    check(o["bad"]["isError"], "schema refuses a malformed digest")
    check(not o["unknown"]["ok"], "rollback to an unknown revision refused")
    (WORLD / "mcp_published.json").write_text(json.dumps({"revision": r2}))
    check(revision()[0] == r2, "store active is the published revision")
else:
    raise ValueError(PHASE)
blender_addon.unregister()
print("PASS: engine MCP phase", PHASE)
