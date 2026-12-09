# BobbinMill local MCP (read-only preview)

Requires the V1.5 native catalogue build, Python 3.11+ and the official MCP Python SDK v2 (https://py.sdk.modelcontextprotocol.io/). The adapter reuses the existing C++ revision parser through the catalogue CLI. It never reads arbitrary paths from tool arguments, launches shells, publishes, or modifies the world. STDIO only.

Create a separate virtual environment; do not install into Blender's bundled Python:

```powershell
python -m venv .venv-mcp
.\.venv-mcp\Scripts\python.exe -m pip install -r tools/studio_mcp/requirements.txt
```

Example Claude Code registration from PowerShell in the new V1.5 checkout, using a sandbox world path:

```powershell
$python = (Resolve-Path .\.venv-mcp\Scripts\python.exe).Path
$server = (Resolve-Path .\tools\studio_mcp\server.py).Path
$catalogue = (Resolve-Path .\build\windows-runtime\engine\bobbin_catalogue.exe).Path
$world = 'C:\path\to\Castlefield-V15-Test'
claude mcp add bobbinmill --transport stdio -- $python $server --world $world --catalogue $catalogue
```

Tools: world_status, world_search, world_inspect_entity. The runtime status can be stale when Studio/game is closed. A validated index is not proof that every payload is present. No edit capabilities yet. A future command service must add preview/approval and revision checks before exposing mutation. SDK installation, host handshake and Windows build have not been validated in the research environment.
