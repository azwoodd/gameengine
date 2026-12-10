# BobbinMill engine MCP (V1.5)

A local MCP server (stdio) that lets Claude Code, or any MCP client, inspect a BobbinMill world, drive a running Studio and ask WorldBuilder to publish. It has no dependencies beyond Python 3.11+: `server.py` implements the MCP JSON-RPC itself, and the official SDK is needed only for `tests/studio_mcp_smoke.py`.

## Safety model

- **One world, fixed executables.** `--world`, `--catalogue` and `--studio-exe` are set when the server starts. No tool takes a path, a command line or code.
- **Read-only by default.** Without `--allow-write` the server has exactly three tools: `world_status`, `world_search` and `world_inspect_entity`.
- **Opt-in at both ends.**
  - Studio answers only when it was started with `--studio-inbox`, and runs only whitelisted steps. These are: select, camera, frame, view, inspect, transform/drop to ground/undo/revert, send edits, screenshot, status and geographic preview. It accepts no input injection and cannot quit. Captures are bare names under `<world>/studio_captures/`.
  - WorldBuilder answers only while **Accept Engine MCP Requests** is on in Blender. The setting is off by default and never saved with the file.
- **WorldBuilder stays the only publisher.** Studio edits are previews until WorldBuilder applies them. Publishing is always *Publish Selected (Delta)* of the named placement UUIDs. With `expect_revision`, it is refused if the world changed after validation. Rollback is WorldBuilder's own Roll Back operator.
- **Not a network service.** Requests and answers are files in `<world>/store/studio_inbox/` and `<world>/store/worldbuilder_inbox/`, written atomically. Each side writes a heartbeat once a second so the server can tell whether it is listening.

## Tools (with `--allow-write`)

| Area | Tools |
|---|---|
| World (read) | `world_status`, `world_search` (assets, placements, materials, cells, and `names` to find objects by their Blender name), `world_inspect_entity`, `world_history` |
| Studio | `studio_open`, `studio_select` (with inspection), `studio_inspect`, `studio_frame`, `studio_camera`, `studio_view` (debug views, bounds, grid, collision, map, time of day), `studio_screenshot` (returns the image), `studio_status` (cells, culling, streaming, GPU memory), `studio_geographic_preview` |
| Staging | `studio_stage_transform`, `studio_drop_to_ground`, `studio_staged_edits`, `studio_undo`, `studio_revert_edits`, `studio_send_edits`, `studio_send_selection` |
| WorldBuilder | `worldbuilder_apply_studio_edits`, `worldbuilder_validate`, `worldbuilder_publish_selected`, `worldbuilder_rollback`, `worldbuilder_open_session`, `worldbuilder_import_session`, `worldbuilder_apply_session` |
| Runtime | `wait_for_ack` |

A typical edit runs in this order:
1. `studio_select`
2. `studio_stage_transform`
3. `studio_screenshot`
4. `studio_send_edits`
5. `worldbuilder_apply_studio_edits`
6. `worldbuilder_validate`
7. `worldbuilder_publish_selected` (passing `expect_revision` = validate's `active_revision`)
8. `wait_for_ack`

To undo the change, use `world_history` and then `worldbuilder_rollback`.

**A building made of several parts:** `world_search` (kind `names`, e.g. "1830 Warehouse") gives the part UUIDs; `studio_select` and `studio_stage_transform` take them as `placement_ids`, and a group moves about its centre. To change geometry or materials: `studio_select` the group, `studio_send_selection`, then `worldbuilder_open_session` (returns a `session` id). Edit and save in the window that opens; it starts with no other add-ons, so Blender MCP does not reach it. Then `worldbuilder_import_session`, review, `worldbuilder_apply_session` (returns the placements changed), `worldbuilder_validate` and `worldbuilder_publish_selected` for those placements only.

## Setting it up for Claude Code

1. Build the runtime (`build\windows-runtime\engine\BobbinMill.exe` and `bobbin_catalogue.exe`).
2. Register the server. Use a test copy of the world while you get used to it:

   ```powershell
   .\scripts\windows\Register-BobbinMcp.ps1 -World C:\path\to\Castlefield-V15-Test -AllowWrite
   ```

   The script prints the `claude mcp add` command it runs (project scope, `.mcp.json`). [`claude-mcp.example.json`](claude-mcp.example.json) shows the same entry for hand editing. Leave out `-AllowWrite` for read-only access.
3. Start Studio for the world. Either let Claude call `studio_open` (available with `-AllowWrite`), or run it yourself:

   ```powershell
   .\scripts\windows\Run-StudioScript.ps1 -World C:\path\to\world -Inbox -OutDir build\runtime-evidence\studio
   ```

   Both run Studio under the resource guard: the preflight refuses to start on a busy machine, and `scripts/guard.py` applies the CPU and memory caps, the 89% whole-system ceiling and the one-heavy-job lock. The guard ends a Studio session after one hour (its limit for any job); open it again to continue.
4. In Blender, open the world's `.blend` and choose the world. Then press **WorldBuilder › Bobbin Mill › Accept Engine MCP Requests**. Press it again to stop.

## Using it with Blender MCP

`blender_mcp` (the Blender add-on MCP) and `bobbinmill` do different jobs, and can both be registered ([`claude-mcp.example.json`](claude-mcp.example.json) holds both entries; the Blender MCP path is this machine's existing install):

- **Blender MCP** inspects and edits the live Blender scene: objects, node graphs, materials, viewport screenshots. Use it for authoring work inside a session.
- **BobbinMill MCP** inspects the compiled world and the running engine, and sends WorldBuilder the few requests above. Use it to look at the result in Studio, stage placement moves, and publish or roll back through WorldBuilder.

Never publish by running Python through Blender MCP. Publish with `worldbuilder_publish_selected`, so the same validation, revision checks and acknowledgement apply as when a person presses the button.

## Tests

- `python -m unittest tests.test_engine_mcp`: protocol, schema and whitelist checks. Needs no engine.
- End to end, each step run on its own (heavy steps are never concurrent):
  1. `tests/blender_engine_mcp.py setup`
  2. Studio `-Inbox -AllowQuit` together with `tests/engine_mcp_client.py studio`
  3. `tests/blender_engine_mcp.py worldbuilder`
  4. Studio `-Inbox -AllowQuit` together with `tests/engine_mcp_client.py ack`

  See `docs/v1.5/ENGINE_MCP.md`.
- `build\mcp-venv\Scripts\python.exe tests/studio_mcp_smoke.py --world W --catalogue C`: the official MCP SDK client against this server (read-only; checks the world is unmodified).
