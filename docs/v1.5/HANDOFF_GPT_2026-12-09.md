# BobbinMill V1.5: handoff to GPT (2026-12-09)

Claude ran out of session time. This file is the state at hand-over and the remaining work, in order.

## Where things are

- Worktree: `C:\Users\Work\.codex\worktrees\bobbinmill-v15\gameengine`, branch `bobbinmill/v1.5`. Push with ordinary fast-forward pushes only.
- Disposable test world: `C:\Users\Work\Documents\Codex\2026-12-09\referenced-chatgpt-conversation-this-is-an\work\Castlefield-V15-Test`.
- Throwaway MCP fixture world: `build/mcp-world`. You can rebuild it with `tests/blender_engine_mcp.py setup`.
- **Protected:**
  - the V1.4 checkout, the Castlefield projects and the V1.4 cache (read only);
  - the partial file `Castlefield_Cleanup.blend@`: never touch it.
- **Resource rule (from the user):** CPU and memory must never go over 89%.
  - Run every heavy job through the guarded scripts:
    - Blender tests: `scripts\windows\Run-BlenderTest.ps1`;
    - Studio: `scripts\windows\Run-StudioScript.ps1`;
    - builds: the guarded build, using a single worker and one target at a time.
  - Run only one heavy job at a time.
  - Never disable the guard, the preflight, the 4 GiB floor or the mutex.
- **Other rules:**
  - Do not auto-publish or revert the 356-mesh LAG material changes in the Castlefield test copy.
  - Do not add a second publisher.
  - Do not copy CodeWalker source.
  - Keep `LICENSES/README.md` attribution up to date.
  - Commit trailer used so far: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` (use your own attribution).

## Done and pushed (validated, evidence under `docs/evidence/v1.5/windows/`)

| Commit | Milestone | Doc |
|---|---|---|
| 06f10b7, 2a2e822 | Geographic preview (GPT's work recovered and finished) | `GEOGRAPHIC_PREVIEW.md` |
| 928633e | Native parallax Window material | `WINDOW_MATERIAL.md` |
| 3f4e88f | Blender building workflow: guides, explicit material editing, source status, world-target guard | `BUILDING_WORKFLOW.md` |
| 5c1625b, 612da8b | Road engineering audit and ground layers, plus security hardening | `ROAD_ENGINEERING.md` |
| f42d88b | Engine MCP write access: Studio and WorldBuilder inboxes, dependency-free stdio server, `Register-BobbinMcp.ps1` | `ENGINE_MCP.md`, `tools/studio_mcp/README.md` |

## In the final commit: Asset Explorer essentials, **builds but is NOT yet validated**

Changed files:
- `engine/studio/explorer_main.cpp` (rewritten);
- `engine/render/Renderer.{hpp,cpp}` (`create_ui_image(..., bool wrap=false)`: the shader applies `frac(uv)` when wrap is set; the default behaviour is unchanged).

`BobbinMillExplorer` compiles: guarded build, exit 0. Nothing has been run yet.

What the new code adds:
- **Shaded model preview.** Triangles are projected on the CPU into the ImGui draw list:
  - flat key light, back-face culling, far-to-near sort, at most 40k triangles;
  - each material slot uses its base colour and one base-texture mip of 256 px or less, with wrap.
  - Modes: Shaded, Shaded + wire, Wire. Collision overlay in orange.
- **LOD table** (triangles and error per LOD). Clicking a row re-inspects at that LOD.
- **Readable names** from `<world>/source/worldbuilder/names.json`. They show in labels and are searchable.
- **Hierarchy view** (collections → placements).
- **Dependencies:**
  - for a model: its materials, and the placements that use it;
  - for a material: the models that use it.
- **Source provenance** from `source/worldbuilder/state.json`: GLB, collision mode, LOD settings, last revision.
- **Locate in Studio.** Writes one select+frame request into `store/studio_inbox`, and only when the Studio heartbeat is fresh.
- **Open in Blender.** Writes `store/studio_selection.json` in the same format as Studio's Send selection.
- **New command-line flags for evidence runs:** `--view shaded|wire|both`, `--no-collision`, `--yaw`, `--pitch`, `--hierarchy`, `--locate-studio`, `--open-blender`. The report gains `triangles`, `drawn_triangles`, `lods`, `slots`, `textured_slots`, `collision`, `label` and `handoff`.

The DDS texture viewer code is unchanged and must stay working.

### Remaining work for Explorer (step 8)

1. **Validate rendering.** Do one guarded GPU run at a time, for example:
   `BobbinMillExplorer.exe build\mcp-world\store d3d11 --asset <uuid> --object mesh --view shaded --screenshot x.png --report x.json`
   Look at the screenshot. Check in particular:
   - **Cull direction.** If models look hollow or inside-out, flip the `n.z<0` test in `Preview::draw`.
   - **Sort direction.** Near triangles must draw last. The view convention assumes +z toward the viewer.
   - **Textured slots.** They need a world with real textures. The worktree has no library textures, so Castlefield-V15-Test is the place to check.
2. **DDS viewer regression.** Run `python -B tests/explorer_gpu_smoke.py --backend d3d11 --out build/texture-test` (it is already guarded) and confirm it still passes.
3. **Write names.json from WorldBuilder.** This is not implemented yet. Add `blender_addon/services/explorer_names.py` with `update(scene, root)`, which merges and writes atomically to `<world>/source/worldbuilder/names.json`:

   ```json
   {"version":1,"placements":{id:{"name":obj.name,"collection":users_collection[0].name}},
    "assets":{asset_id:{"name":mesh/object name}},"collections":{bobbin_collection_id:collection.name}}
   ```

   - Call it from the `done()` callback in `services/publish.py`, after `state.save()`. Wrap the call in try/except: a names failure must never fail a publish.
   - Add a "Refresh Explorer Names" operator and a panel button next to Source Status.
   - Identity keys: `PLACEMENT="bobbin_placement_id"` and `ASSET="bobbin_asset_id"` (services/identity.py); collections use `bobbin_collection_id`.
   - Note that this file lives in `source/`, never in the store, so it does not affect revision digests.
4. **Locate and Open evidence.**
   - Start Studio with `Run-StudioScript.ps1 -World build\mcp-world -Inbox -AllowQuit -OutDir ...` in the background.
   - Run the Explorer with `--placement <id> --object mesh --locate-studio --open-blender --report`.
   - Confirm Studio's log shows `studio inbox ... select/frame PASS`. Then close Studio with a `{"do":"quit"}` inbox request (see `raw_request` in `tests/engine_mcp_client.py`).
5. **Evidence and docs.** Put the evidence in `docs/evidence/v1.5/windows/explorer-essentials/`. Update `docs/v1.5/EXPLORER.md`: remove the "Full shaded materials, hierarchy, source names... remain unfinished" line and describe what is now there, with its honest limits (orthographic CPU preview; no normal/ORM; no Window parallax).
6. Commit and push.

## Not started

### Step 9: engine improvements and a Lua foundation
- Use the research library: lighting probes, AO and culling. Pick one measurable improvement and record before/after GPU timings with the Studio `status` step.
- Lua foundation (nAIVE/VoxelForge-style):
  - a sandboxed state with no `os`, `io`, `package`, `debug`, `load`, `dofile` or `require` of files;
  - an instruction-count hook, a memory cap, and a small engine API.
- Rust is optional.
- Check vendoring and licence rules before adding Lua (MIT). Add it to `LICENSES/README.md`.

### Step 10: deliverables
- Launch scripts. A suggested `scripts\windows\Start-BobbinMill.ps1 -Studio|-Game|-Explorer -World` that wraps the guarded launchers. The Explorer's Locate message already mentions this script.
- WorldBuilder package and instructions (zip the `blender_addon`).
- Build outputs.
- A concise user guide.
- Update `docs/v1.5/CONTINUATION.md` and `VALIDATION_2026-12-09.md` with all milestones above.

### GUI improvements
Improve the GUI without rewriting the Phase B controls.

### Vault records (in `D:\Projects\Aarons Brain`, per its `AGENTS.md`)
Add Decision Register entries in `01 Registries/Decision Register.md` for:
- geographic preview sources;
- the guard fix;
- the Window material;
- the building workflow;
- the road audit (gameplay defaults, not standards);
- the MCP design (file inboxes, opt-in at both ends, WorldBuilder the only publisher, no shell/code).

Also update the project state.

## Known findings worth reporting to the user

- **Castlefield road audit (read-only):** 2 errors. Duke Street under the Manchester and Ordsall Lane Junction Branch tracks has 5.67 m and 5.78 m separation, against 6 m (5 m clearance plus an assumed 1 m deck). There are also 25 tight-radius warnings and 20 rail-over-road crossings. No water bodies are tagged.
- **Guard limit:** the guard caps any job at 3600 s, so `studio_open` sessions last one hour. A guarded Studio session holds the heavy-job lock, so builds and Blender tests wait until it closes.
- **Official MCP SDK:** it exists only in `build/mcp-venv` (installed earlier by GPT) and is used only by `tests/studio_mcp_smoke.py`. The server itself needs no SDK.
