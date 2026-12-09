"""Optional BobbinMill read-only local MCP server (official Python SDK v2)."""
import argparse
from typing import Literal
from bridge import WorldBridge

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", required=True, help="One fixed local world folder")
    parser.add_argument("--catalogue", required=True, help="Trusted compiled bobbin_catalogue executable")
    args = parser.parse_args()
    bridge = WorldBridge(args.world, args.catalogue)
    from mcp.server import MCPServer
    server = MCPServer("BobbinMill Studio (read-only)")

    @server.tool()
    def world_status() -> dict:
        """Read the desired revision and the last runtime acknowledgement/status telemetry. Check freshness."""
        return bridge.status()

    @server.tool()
    def world_search(kind: Literal["assets", "placements", "materials", "cells"],
                     query: str = "", limit: int = 50) -> dict:
        """Query the active world catalogue without loading GPU resources or changing assets."""
        return bridge.search(kind, query, limit)

    @server.tool()
    def world_inspect_entity(placement_id: str) -> dict:
        """Inspect one stable placement UUID in the active published revision."""
        return bridge.entity(placement_id)

    # Local host owns this process; no listening sockets and no editing or command-execution tools.
    server.run(transport="stdio")

if __name__ == "__main__":
    main()
