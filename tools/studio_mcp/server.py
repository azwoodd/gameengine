"""BobbinMill local MCP server (stdio, MCP JSON-RPC; no SDK or other dependency).

    python tools/studio_mcp/server.py --world WORLD --catalogue bobbin_catalogue.exe
        [--allow-write [--studio-exe BobbinMill.exe]]

Read-only by default: world status, catalogue search, entity inspection. With --allow-write it can also read the
revision history, drive a running Studio (started with --studio-inbox) and ask WorldBuilder (with "Accept Engine
MCP Requests" on) to apply edits, validate, publish selected placements, roll back or open an isolated session.
One fixed world, fixed executables, whitelisted requests: no paths, shell, or code execution. STDIO only.
"""
import argparse
import base64
import json
from pathlib import Path
import re
import sys
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bridge import WorldBridge, WriteBridge  # noqa: E402

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
MAX_LINE = 4 * 1024 * 1024
MAX_IMAGE = 6 * 1024 * 1024

S = {"type": "string"}
N = {"type": "number"}
B = {"type": "boolean"}
UUID = {"type": "string", "pattern": "^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"}
DIGEST = {"type": "string", "pattern": "^[0-9a-f]{64}$"}
VEC3 = {"type": "array", "items": N, "minItems": 3, "maxItems": 3}
PLACEMENTS = {"type": "array", "items": UUID, "minItems": 1, "maxItems": 256}


def schema(props=None, required=()):
    return {"type": "object", "properties": props or {}, "required": list(required), "additionalProperties": False}


def check_args(sch, args):
    """Enough JSON schema for these tools: object, required, no extra keys, primitive and array types, enums."""
    if not isinstance(args, dict):
        raise ValueError("arguments must be an object")
    extra = set(args) - set(sch["properties"])
    if extra:
        raise ValueError(f"unknown arguments: {sorted(extra)}")
    for k in sch["required"]:
        if k not in args:
            raise ValueError(f"missing argument: {k}")
    types = {"string": str, "number": (int, float), "boolean": bool, "array": list, "integer": int, "object": dict}
    for k, v in args.items():
        spec = sch["properties"][k]
        t = spec.get("type")
        if t and (not isinstance(v, types[t]) or (t in ("number", "integer") and isinstance(v, bool))):
            raise ValueError(f"{k} must be {t}")
        if "pattern" in spec and not re.fullmatch(spec["pattern"], v):
            raise ValueError(f"{k} is not in the expected form")
        if t == "array" and spec.get("items", {}).get("pattern") and not all(
                isinstance(i, str) and re.fullmatch(spec["items"]["pattern"], i) for i in v):
            raise ValueError(f"{k} has an item not in the expected form")
        if t == "array" and spec.get("items", {}).get("type") == "number" and not all(
                isinstance(i, (int, float)) and not isinstance(i, bool) for i in v):
            raise ValueError(f"{k} must contain numbers")
        if "enum" in spec and v not in spec["enum"]:
            raise ValueError(f"{k} must be one of {spec['enum']}")
        if t == "array" and ("minItems" in spec and len(v) < spec["minItems"] or "maxItems" in spec and len(v) > spec["maxItems"]):
            raise ValueError(f"{k} has the wrong number of items")


def tools_for(bridge, allow_write):
    t = []

    def tool(name, desc, sch, fn, image=False):
        t.append({"name": name, "description": desc, "inputSchema": sch, "fn": fn, "image": image})

    tool("world_status", "Desired revision, last runtime status, and whether Studio / WorldBuilder are listening.",
         schema(), lambda: bridge.status())
    tool("world_search", "Search the active revision's catalogue (assets, placements, materials, cells/chunks), or "
                         "kind 'names' to find placement UUIDs by their Blender object name.",
         schema({"kind": {"type": "string", "enum": ["assets", "placements", "materials", "cells", "names"]},
                 "query": S, "limit": {"type": "integer"}}, ["kind"]),
         lambda kind, query="", limit=50: bridge.search(kind, query, limit))
    tool("world_inspect_entity", "One placement (by UUID) in the active revision: asset, transform, cell.",
         schema({"placement_id": UUID}, ["placement_id"]), lambda placement_id: bridge.entity(placement_id))
    if not allow_write:
        return t
    tool("world_history", "Recent revisions in the store (for rollback) and the active one.",
         schema({"limit": {"type": "integer"}}), lambda limit=20: bridge.history(limit))
    tool("studio_open", "Start Studio on this world with the MCP inbox (only if it is not already running).",
         schema({"backend": {"type": "string", "enum": ["d3d11", "d3d12", "vulkan"]}}),
         lambda backend="d3d11": bridge.studio_open(backend))

    def st(steps, timeout=60.0):
        return bridge.studio(steps, timeout)
    def selecting(placement_id=None, placement_ids=None):
        if (placement_id is None) == (placement_ids is None):
            raise ValueError("give either placement_id or placement_ids")
        if placement_id is not None:
            return {"do": "select", "placement": placement_id, "delay": 0.1}
        return {"do": "select", "placements": placement_ids, "delay": 0.1}
    tool("studio_select", "Select one placement (placement_id) or a group such as all parts of a building "
                          "(placement_ids) in Studio and return the inspection (asset, mesh, collision, materials, "
                          "group members and size).",
         schema({"placement_id": UUID, "placement_ids": PLACEMENTS}),
         lambda **kw: st([selecting(**kw), {"do": "inspect", "delay": 0.1}]))
    tool("studio_frame", "Frame the current selection in the viewport.", schema(),
         lambda: st([{"do": "frame", "delay": 0.1}]))
    tool("studio_camera", "Place the Studio camera (runtime metres, yaw/pitch degrees; yaw 0 looks along -Z).",
         schema({"position": VEC3, "yaw": N, "pitch": N}, ["position"]),
         lambda position, yaw=0.0, pitch=0.0: st([{"do": "camera", "pos": position, "yaw": yaw, "pitch": pitch,
                                                   "delay": 0.1}]))
    tool("studio_screenshot", "Capture the Studio window to studio_captures/<name>.png and return the image.",
         schema({"name": {"type": "string", "pattern": "^[0-9A-Za-z][0-9A-Za-z_-]{0,63}$"}, "wait_streaming": B},
                ["name"]),
         lambda name, wait_streaming=True: st(([{"do": "wait_streaming", "timeout": 20, "delay": 0.1}]
                                               if wait_streaming else []) +
                                              [{"do": "screenshot", "path": f"{name}.png", "delay": 0.3},
                                               {"do": "status", "delay": 0.3}]), image=True)
    tool("studio_view", "Viewport toggles: debug_view (0 lit, 1 normals, 2 albedo...), bounds, grid, collision "
                        "overlay, map, diagnostics, time of day (hours).",
         schema({"debug_view": {"type": "integer"}, "bounds": B, "grid": B, "collision": B, "map": B,
                 "diagnostics": B, "time": N}),
         lambda **kw: st([dict(kw, do="view", delay=0.1)]))
    tool("studio_inspect", "Inspect the current Studio selection (asset, mesh, collision, materials, LODs).", schema(),
         lambda: st([{"do": "inspect", "delay": 0.1}]))
    tool("studio_status", "Studio telemetry: revision, camera, cells, visible/culled, streaming, GPU memory.", schema(),
         lambda: st([{"do": "status", "delay": 0.1}]))
    tool("studio_geographic_preview", "Show or hide the geographic preview around the world (and its layers).",
         schema({"enabled": B, "show_blocks": B, "show_lines": B}),
         lambda **kw: st([dict(kw, do="geographic_preview", delay=0.1)]))

    def stage(placement_id=None, placement_ids=None, translate=None, rotate_axis=None, rotate_deg=None, scale=None):
        select = selecting(placement_id, placement_ids)
        step = {"do": "transform", "delay": 0.1}
        if translate:
            step["translate"] = translate
        if rotate_deg is not None:
            step["rotate"] = {"axis": rotate_axis or [0, 1, 0], "deg": rotate_deg}
        if scale is not None:
            step["scale"] = scale
        return st([select, step, {"do": "edits", "delay": 0.1}])
    tool("studio_stage_transform", "Stage (preview only) a transform of one placement or a whole group (about its "
                                   "centre): translate (runtime metres, +Y up), rotate about an axis (degrees), "
                                   "uniform scale factor.",
         schema({"placement_id": UUID, "placement_ids": PLACEMENTS, "translate": VEC3, "rotate_axis": VEC3,
                 "rotate_deg": N, "scale": N}), stage)
    tool("studio_drop_to_ground", "Stage the current selection resting on the surface below it (a group moves as one).",
         schema(), lambda: st([{"do": "drop_to_ground", "delay": 0.3}, {"do": "edits", "delay": 0.1}]))
    def window_picture(placement_id=None, placement_ids=None, picture="", mix=False, windows_on_object=False):
        steps = [selecting(placement_id, placement_ids)] if placement_id or placement_ids else []
        if windows_on_object:
            steps.append({"do": "select_windows", "delay": 0.2})
        return st(steps + [{"do": "window_picture", "picture": picture, "mix": mix, "delay": 0.3}])
    tool("studio_window_picture", "Choose the picture the selected windows show (or those of placement_id(s); "
                                  "windows_on_object first selects the windows on a building). picture '' puts back "
                                  "the published one; mix gives each window a different one. Returns the picture names. "
                                  "Saved beside the world at once; nothing is published.",
         schema({"placement_id": UUID, "placement_ids": PLACEMENTS, "picture": S, "mix": B,
                 "windows_on_object": B}), window_picture)
    def stage_delete(placement_id=None, placement_ids=None):
        count = len(placement_ids) if placement_ids else 1
        return st([selecting(placement_id, placement_ids), {"do": "stage_delete", "expect": count, "delay": 0.2},
                   {"do": "edits", "delay": 0.1}])
    tool("studio_stage_delete", "Stage (preview only) deleting one placement or a group. WorldBuilder applies and "
                                "publishes it like any other staged edit.",
         schema({"placement_id": UUID, "placement_ids": PLACEMENTS}), stage_delete)

    def stage_duplicate(translate, placement_id=None, placement_ids=None):
        count = len(placement_ids) if placement_ids else 1
        return st([selecting(placement_id, placement_ids), {"do": "transform", "translate": translate, "delay": 0.2},
                   {"do": "stage_duplicate", "expect": count, "delay": 0.2}, {"do": "edits", "delay": 0.1}])
    tool("studio_stage_duplicate", "Stage (preview only) a copy of one placement or a group, offset by translate "
                                   "[x, up, z] metres; the originals stay.",
         schema({"translate": VEC3, "placement_id": UUID, "placement_ids": PLACEMENTS}, ("translate",)),
         stage_duplicate)
    tool("studio_staged_edits", "List the staged (unpublished) Studio edits.", schema(),
         lambda: st([{"do": "edits", "delay": 0.1}]))
    tool("studio_undo", "Undo the last staged Studio edit.", schema(), lambda: st([{"do": "undo", "delay": 0.1}]))
    tool("studio_revert_edits", "Discard every staged Studio edit.", schema(),
         lambda: st([{"do": "revert_edits", "delay": 0.1}]))
    tool("studio_send_edits", "Send the staged edits to WorldBuilder (store/studio_edits.json). Does not publish.",
         schema(), lambda: st([{"do": "send_edits", "delay": 0.1}]))
    tool("studio_send_selection", "Send Studio's selection to WorldBuilder (for Select Studio Entity or a session).",
         schema(), lambda: st([{"do": "send_to_blender", "delay": 0.1}]))
    tool("worldbuilder_apply_studio_edits", "WorldBuilder: apply the sent Studio edits to the scene (no publish).",
         schema(), lambda: bridge.worldbuilder("apply_studio_edits", {}, 120))
    tool("worldbuilder_validate", "WorldBuilder: check placements before publishing (present, status vs the active "
                                  "revision, world target, scale, sent edits).",
         schema({"placements": PLACEMENTS}, ["placements"]),
         lambda placements: bridge.worldbuilder("validate", {"placements": placements}, 120))
    tool("worldbuilder_publish_selected", "WorldBuilder: Publish Selected (Delta) for exactly these placements. "
                                          "Pass expect_revision (from validate) to refuse if the world changed.",
         schema({"placements": PLACEMENTS, "expect_revision": DIGEST}, ["placements"]),
         lambda placements, expect_revision=None: bridge.worldbuilder(
             "publish_selected", dict({"placements": placements},
                                      **({"expect_revision": expect_revision} if expect_revision else {})), 900))
    tool("worldbuilder_rollback", "WorldBuilder: roll back to an earlier revision of this world.",
         schema({"revision": DIGEST}, ["revision"]),
         lambda revision: bridge.worldbuilder("rollback", {"revision": revision}, 600))
    tool("worldbuilder_open_session", "WorldBuilder: open Studio's selected building in an isolated Blender session "
                                      "(guides; geometry only unless allow_materials).",
         schema({"allow_materials": B, "surroundings": B}),
         lambda **kw: bridge.worldbuilder("open_session", kw, 120))
    tool("worldbuilder_import_session", "WorldBuilder: bring a saved isolated session back as non-publishing "
                                        "previews (session = the id worldbuilder_open_session returned).",
         schema({"session": UUID}, ["session"]),
         lambda session: bridge.worldbuilder("import_session", {"session": session}, 300))
    tool("worldbuilder_apply_session", "WorldBuilder: apply an imported session preview to the original objects "
                                       "(does not publish; returns the placements changed).",
         schema({"session": UUID}, ["session"]),
         lambda session: bridge.worldbuilder("apply_session", {"session": session}, 300))
    tool("wait_for_ack", "Wait until the running engine/Studio reports a revision active (or rejected).",
         schema({"revision": DIGEST, "timeout": N}, ["revision"]),
         lambda revision, timeout=120.0: bridge.wait_for_ack(revision, timeout))
    return t


def content_for(result, image):
    out = [{"type": "text", "text": json.dumps(result, indent=1, default=str)}]
    if image and isinstance(result, dict):
        for p in result.get("captures") or []:
            if p and Path(p).suffix == ".png" and Path(p).stat().st_size <= MAX_IMAGE:
                out.append({"type": "image", "mimeType": "image/png",
                            "data": base64.b64encode(Path(p).read_bytes()).decode("ascii")})
    return out


def serve(tools, instructions, inp=None, out=None):
    inp = inp or sys.stdin.buffer
    out = out or sys.stdout
    by_name = {t["name"]: t for t in tools}

    def send(msg):
        out.write(json.dumps(msg) + "\n")
        out.flush()
    while True:
        line = inp.readline(MAX_LINE + 1)
        if not line:
            return
        if len(line) > MAX_LINE:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "message too large"}})
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
            continue
        if not isinstance(msg, dict) or "id" not in msg:
            continue                                  # notifications (initialized, cancelled) need no answer
        mid, method, params = msg["id"], msg.get("method"), msg.get("params") or {}
        try:
            if method == "initialize":
                asked = params.get("protocolVersion")
                result = {"protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                          "capabilities": {"tools": {"listChanged": False}},
                          "serverInfo": {"name": "bobbinmill", "version": "1.5"}, "instructions": instructions}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": [{k: t[k] for k in ("name", "description", "inputSchema")} for t in tools]}
            elif method == "tools/call":
                t = by_name.get(params.get("name"))
                if t is None:
                    send({"jsonrpc": "2.0", "id": mid,
                          "error": {"code": -32602, "message": f"unknown tool {params.get('name')!r}"}})
                    continue
                args = params.get("arguments") or {}
                try:
                    check_args(t["inputSchema"], args)
                    value = t["fn"](**args)
                    result = {"content": content_for(value, t["image"]), "isError": False}
                    if isinstance(value, dict):
                        result["structuredContent"] = value
                except Exception as exc:  # noqa: BLE001 - tool errors go back to the model, not the protocol
                    result = {"content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}], "isError": True}
            else:
                send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"unknown method {method}"}})
                continue
            send({"jsonrpc": "2.0", "id": mid, "result": result})
        except Exception as exc:  # noqa: BLE001
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": str(exc)}})
            traceback.print_exc(file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--world", required=True, help="One fixed local world folder")
    parser.add_argument("--catalogue", required=True, help="Trusted compiled bobbin_catalogue executable")
    parser.add_argument("--allow-write", action="store_true", help="Enable Studio control and WorldBuilder requests")
    parser.add_argument("--studio-exe", help="Trusted BobbinMill executable for studio_open (optional)")
    args = parser.parse_args(argv)
    if args.allow_write:
        bridge = WriteBridge(args.world, args.catalogue, args.studio_exe)
    else:
        bridge = WorldBridge(args.world, args.catalogue)
    instructions = ("BobbinMill world " + str(bridge.root) + ". Studio edits are previews; only WorldBuilder "
                    "publishes. Typical edit: studio_select -> studio_stage_transform -> studio_send_edits -> "
                    "worldbuilder_apply_studio_edits -> worldbuilder_validate -> worldbuilder_publish_selected "
                    "(expect_revision) -> wait_for_ack. Roll back with world_history + worldbuilder_rollback.")
    serve(tools_for(bridge, args.allow_write), instructions)


if __name__ == "__main__":
    main()
