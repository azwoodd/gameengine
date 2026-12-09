"""Optional real STDIO SDK/catalogue integration; run in the isolated MCP venv.

python tests/studio_mcp_smoke.py --world COPIED_WORLD --catalogue BUILT_EXE
Does not register a server in any user's MCP host configuration.

The official SDK publishes `structuredContent` only for typed tool returns
(TypedDict, BaseModel, dict[str, T]); an unparameterised `-> dict` result is
sent as one JSON text block instead. Both representations are accepted here;
when a server sends both they must agree.
"""
import argparse
import asyncio
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

from mcp import Client, MCPError
from mcp.client.stdio import StdioServerParameters

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / "tools/studio_mcp/server.py"
TOOLS = {"world_status", "world_search", "world_inspect_entity"}


def payload(result):
    """Return the tool's JSON object from structured content, text JSON, or both."""
    structured = result.structured_content
    texts = [block.text for block in result.content if getattr(block, "type", None) == "text"]
    parsed = None
    if texts:
        assert len(texts) == 1, f"expected one JSON text block, got {len(texts)}"
        parsed = json.loads(texts[0])
    if structured is not None and parsed is not None:
        assert structured == parsed, "structured and text content disagree"
    data = structured if structured is not None else parsed
    assert isinstance(data, dict), f"tool result is not a JSON object: {result!r}"
    return data, ("structured" if structured is not None else "") + ("+" if structured is not None and parsed is not None else "") + ("text" if parsed is not None else "")


def error_text(result):
    return " ".join(block.text for block in result.content if getattr(block, "type", None) == "text")


def snapshot(world):
    """Path, size and mtime of every file in the world tree (cheap; no payload reads)."""
    out = {}
    for path in sorted(world.rglob("*")):
        if path.is_file():
            st = path.stat()
            out[path.relative_to(world).as_posix()] = (st.st_size, st.st_mtime_ns)
    return out


def server_processes():
    """PIDs of live processes running this checkout's server.py (Windows CIM query, read-only)."""
    needle = str(SERVER).replace("'", "''")
    cmd = ("Get-CimInstance Win32_Process -Filter \"Name like 'python%'\" | "
           f"Where-Object {{ $_.CommandLine -and $_.CommandLine.Contains('{needle}') }} | "
           "ForEach-Object { $_.ProcessId }")
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd],
                         capture_output=True, text=True, timeout=60)
    return {int(x) for x in out.stdout.split() if x.strip().isdigit()}


async def expect_error(client, tool, arguments, label):
    """A refusal may be a tool result with is_error or a protocol-level MCP error; both are rejections."""
    try:
        result = await client.call_tool(tool, arguments)
    except MCPError as exc:
        print(f"PASS: {label} refused at protocol level ({str(exc)[:90]!r})")
        return
    assert result.is_error, f"{label}: expected tool error, got {result!r}"
    print(f"PASS: {label} refused ({error_text(result)[:90]!r})")


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", type=Path, required=True)
    parser.add_argument("--catalogue", type=Path, required=True)
    args = parser.parse_args()
    world = args.world.resolve(strict=True)
    pre_existing = server_processes()
    assert not pre_existing, f"another server.py from this checkout is already running: {pre_existing}"
    before = snapshot(world)
    active = (world / "store/active").read_text().strip()
    # -B keeps the server from writing bytecode beside the checked-in sources.
    server = StdioServerParameters(command=sys.executable, args=[
        "-B", str(SERVER), "--world", str(world), "--catalogue", str(args.catalogue.resolve())])
    formats = set()
    async with Client(server, read_timeout_seconds=40) as client:
        caps = client.server_capabilities
        assert caps.tools is not None, caps
        print(f"PASS: initialise; protocol {client.protocol_version}, server "
              f"{client.server_info.name if client.server_info else '?'}; capabilities "
              f"tools={caps.tools is not None} resources={caps.resources is not None} prompts={caps.prompts is not None}")
        # MCPServer advertises resource/prompt capabilities by default; none may actually be exposed.
        if caps.resources is not None:
            resources = await client.list_resources()
            templates = await client.list_resource_templates()
            assert not resources.resources and not templates.resource_templates, (resources, templates)
        if caps.prompts is not None:
            prompts = await client.list_prompts()
            assert not prompts.prompts, prompts
        print("PASS: no resources, resource templates or prompts exposed")
        # A Windows venv python.exe is a launcher that re-executes the base interpreter, so the
        # server can legitimately appear as two processes with the same command line.
        live = server_processes()
        assert 1 <= len(live) <= 2, f"expected one server (plus venv launcher), found {live}"
        print(f"PASS: server process detected ({len(live)} process(es) incl. venv launcher)")
        tools = await client.list_tools()
        names = {tool.name for tool in tools.tools}
        assert names == TOOLS, names
        print("PASS: real STDIO handshake and exact read-only tool set", sorted(names))

        status = await client.call_tool("world_status", {})
        assert not status.is_error, status
        data, fmt = payload(status)
        formats.add(fmt)
        assert data["desired_revision"] == active, data
        assert isinstance(data["runtime_status_stale"], bool), data
        if data.get("runtime_status") is not None and data["runtime_status_stale"]:
            assert data["status_file_age_seconds"] > 5.0, data
        print(f"PASS: world_status [{fmt}] desired={active[:12]} stale_runtime={data['runtime_status_stale']} "
              f"revision_matches={data['revision_matches']}")

        first_placement = None
        for kind in ("assets", "materials", "cells", "placements"):
            result = await client.call_tool("world_search", {"kind": kind, "limit": 2})
            assert not result.is_error, result
            data, fmt = payload(result)
            formats.add(fmt)
            assert data["ok"] is True and data["returned"] <= 2 and data["payloads_verified"] is False, data
            assert data["revision"] == active, data
            print(f"PASS: world_search {kind} [{fmt}] total {data['total']} returned {data['returned']}")
            if kind == "placements" and data["entries"]:
                first_placement = data["entries"][0]
        assert first_placement is not None, "copied world has no placements to inspect"

        ident = first_placement["id"]
        named = await client.call_tool("world_search", {"kind": "placements", "query": ident, "limit": 5})
        assert not named.is_error, named
        data, _ = payload(named)
        assert any(row.get("id") == ident for row in data["entries"]), data
        print("PASS: world_search by placement UUID finds the same entity")

        entity = await client.call_tool("world_inspect_entity", {"placement_id": ident})
        assert not entity.is_error, entity
        data, fmt = payload(entity)
        formats.add(fmt)
        assert data["placement"]["id"] == ident and data["revision"] == active, data
        assert data["payloads_verified"] is False, data
        print(f"PASS: world_inspect_entity [{fmt}] {ident} -> {json.dumps(data['placement'])[:160]}")

        await expect_error(client, "world_search", {"kind": "assets", "limit": 101}, "limit above 100")
        await expect_error(client, "world_search", {"kind": "assets", "limit": 0}, "limit below 1")
        await expect_error(client, "world_search", {"kind": "textures", "limit": 2}, "unknown catalogue kind")
        await expect_error(client, "world_search", {"kind": "assets", "query": "x" * 257, "limit": 2},
                           "overlong query")
        await expect_error(client, "world_inspect_entity", {"placement_id": "../store/active"},
                           "non-UUID placement path")
        await expect_error(client, "world_inspect_entity", {"placement_id": ident.upper()},
                           "non-canonical UUID")
        await expect_error(client, "world_inspect_entity", {"placement_id": str(uuid.uuid4())},
                           "unknown placement")
        try:
            missing = await client.call_tool("world_publish", {})
        except MCPError as exc:  # protocol-level refusal is also acceptable
            print(f"PASS: unadvertised tool refused at protocol level ({type(exc).__name__})")
        else:
            assert missing.is_error, missing
            print("PASS: unadvertised mutation tool refused")

        # Still healthy after refusals.
        again = await client.call_tool("world_status", {})
        assert not again.is_error and payload(again)[0]["desired_revision"] == active
        print("PASS: server remains healthy after refused requests")

    deadline = time.monotonic() + 10
    while (left := server_processes()) and time.monotonic() < deadline:
        time.sleep(0.5)
    assert not left, f"server process still running after client exit: {left}"
    print("PASS: server process exited cleanly with the client")

    after = snapshot(world)
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    assert not changed, f"world files changed: {changed[:10]}"
    assert (world / "store/active").read_text().strip() == active
    print(f"PASS: no world modification ({len(after)} files compared, active revision unchanged)")
    print("RESULT FORMATS:", ", ".join(sorted(formats)))


if __name__ == "__main__":
    asyncio.run(main())
