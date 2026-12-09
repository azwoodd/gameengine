# Engine MCP write access (V1.5)

`tools/studio_mcp/server.py` is a local stdio MCP server. Setup, the tool list and how it works alongside Blender MCP are in [tools/studio_mcp/README.md](../../tools/studio_mcp/README.md). This note records the design and the evidence.

## Design

```
Claude Code ──stdio──> server.py ──files──> <world>/store/studio_inbox/        Studio (--studio-inbox)
                                  ──files──> <world>/store/worldbuilder_inbox/  WorldBuilder ("Accept Engine MCP Requests")
                                  ──exec───> bobbin_catalogue.exe (read-only catalogue, as before)
```

**Studio inbox** (`engine/studio/StudioInbox.hpp`)
- Each frame while idle, Studio takes the oldest request (at most 64 KiB) and checks it against a whitelist of automation steps (`sanitise`). The checks are:
  - at most 32 steps, each with a delay of 0–30 s;
  - no input injection (click, drag, key, wheel);
  - no `quit` unless started with `--studio-inbox-allow-quit` (tests only);
  - outputs must be bare `name.png` / `name.json` files, written under `<world>/studio_captures/`.
- The steps run through the existing `Automation` runner (`load_inline`). That is the same code as the scripted Studio tests, so there is no second implementation of select, transform or send edits.
- The result is written atomically. Refusals are answered with the reason.
- Studio writes `heartbeat.json` once a second, with the revision it is showing.

**WorldBuilder inbox** (`blender_addon/services/mcp_inbox.py`)
- A Blender timer runs while the panel toggle is on. The toggle is off by default and is not saved with the `.blend`.
- It accepts only five request kinds. Each one calls the operator a person would press, after checking its arguments:

| Kind | What it checks or does |
|---|---|
| `apply_studio_edits` | Calls Apply Studio Edits. |
| `validate` | Checks presence, status against the active revision (the Source Status classifier), world target and scale. Also confirms the sent edits are readable and not stale. |
| `publish_selected` | Selects exactly the named placements, then runs Publish Selected (Delta). It is refused if `expect_revision` is no longer active. |
| `rollback` | Rolls back to the given 64-hex digest, which must be in the store. |
| `open_session` | Runs Select Studio Entity, then opens an isolated session (geometry only unless `allow_materials`). |

- Publish and rollback run as the normal WorldBuilder tasks. The result is written when the task finishes, with the new active revision.

**Server**
- The server implements MCP 2025-06-18, 2025-03-26 and 2024-11-05 over stdio, and has no dependencies.
- Arguments are checked against each tool's schema (types, patterns, enums, no extra keys) before anything is written.
- Without `--allow-write` it is the original three-tool read-only server.
- `studio_open` starts Studio only through the preflight and `scripts/guard.py`. That gives the same CPU and memory caps, the 89% ceiling and the one-heavy-job lock. Sessions last at most one hour, the guard's limit.

**Not offered:**
- arbitrary shell, Python or Blender code;
- file paths;
- input injection;
- publishing whole scenes or chunks;
- editing materials over MCP;
- any network listener.

## Evidence (Windows, 2026-12-09, `docs/evidence/v1.5/windows/engine-mcp/`)

The run used a throwaway world, `build/mcp-world`, created by the test. No other world was touched. Heavy steps ran one at a time under the guard.

| Step | Result |
|---|---|
| `blender_engine_mcp.py setup` | fixture world published (revision fc3b3102493a) |
| Studio `-Inbox -AllowQuit` + `engine_mcp_client.py studio` | handshake; 25 write tools and 3 read-only tools, none for shell or code; select+inspect; camera; screenshot returned as an MCP image; status; stage +2 m; send edits; bad UUID and path-like screenshot names refused by the schema; a forged `click` step and a `C:/Windows/x.png` screenshot refused by Studio itself |
| `blender_engine_mcp.py worldbuilder` | heartbeat; apply edits; validate (status `moved`, no problems); publish refused for a stale `expect_revision`; Publish Selected → new revision 820d7b7980db; history; rollback to fc3b… and forward again; malformed and unknown digests refused |
| Studio `-Inbox -AllowQuit` + `engine_mcp_client.py ack` | `wait_for_ack` reports 820d7b… active; catalogue shows the placement moved (0,0,-30) → (2,0,-30) |
| `studio_open` | started through preflight and the guard, heartbeat seen, a second call reused the running Studio, stopping the guard closed Studio |
| `tests/studio_mcp_smoke.py` (official MCP SDK client, `build/mcp-venv`) | 22 checks passed against the new server; world unmodified (235 files compared) |
| `python -m unittest tests.test_engine_mcp tests.test_studio_sessions_and_mcp tests.test_road_audit` | 34 tests passed |

`mcp-before-after.png`:
- **Left:** Studio with the +2 m edit staged (a preview). The capture was taken during the third client run, and the edit had been staged by an earlier, interrupted run.
- **Right:** after WorldBuilder published, the same view on the new revision with nothing staged.

`studio-runtime-steps.txt` holds the Studio log lines for every inbox request.

## Limits and follow-ups

- Studio answers one request at a time. A long `wait_streaming` delays the next request, up to the request timeout (60 s by default).
- WorldBuilder must have the world's `.blend` open with the placements loaded. `validate` reports any that are missing.
- A guarded Studio session holds the one-heavy-job lock, so guarded builds and Blender tests wait until Studio is closed. This is deliberate.
