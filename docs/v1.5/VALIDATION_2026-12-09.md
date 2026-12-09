# V1.5 Windows integration validation — 2026-12-09

Starting source: `0929db677620d63ceb6b2736f1d91ef9adf25cfc` on
`bobbinmill/v1.5`. This is development evidence, not release acceptance.

## Preservation and environment

- Created an independent repository and attached V1.5 worktree. The existing
  V1.4 checkout remains at `ed568123651e3d83bfdb658226f935ca486c5feb` with its
  pre-existing local Diagnostics/AssetManager edits; those edits were not imported
  into V1.5 or changed. No branch reset, force push or original-scene save.
- Copied all 4,008 files (1.506 GiB) of the local `Castlefield-V14-World`, including
  blend backups, source, store, checkpoints and provenance, to `Castlefield-V15-Test`
  under this chat's work directory. All integration writes target disposable data.
- Windows 11 x64, MSVC 19.51.36246, Python 3.14.5, Blender 5.3, NVIDIA RTX 3070.
  Host/GPU information is recorded in `docs/evidence/v1.5/windows/`.
  This GPU does not establish GTX 1660/RTX 3050 performance acceptance.
- Copied the V1.4 third-party cache and verified every applicable pinned commit
  and recursive tree digest using `scripts/fetch_deps.py`; no dependency upgrade.
- The first guard attempt refused less than 4 GiB free RAM. A subsequent audit
  was also interrupted while RAM fluctuated around that threshold. After the
  user freed memory, guard self-test and all four assurance tests passed. The
  build uses one worker, the unchanged 4 GiB reserve, 6 GiB job cap and 60% CPU cap.

## Commands and evidence

Run from the V1.5 checkout in x64 VS Developer PowerShell with Python 3.14 on PATH.
Heavy commands run sequentially through the existing `scripts/guard.py`.

```powershell
python -B -m unittest discover -s tests -p 'test_studio*.py' -v
python -B scripts/guard_selftest.py
python -B scripts/guard_audit.py
python -B scripts/fetch_deps.py
python -B scripts/guard.py --timeout 600 -- (Get-Command cmake.exe).Source --preset windows-runtime
python -B scripts/guard.py --timeout 3600 -- (Get-Command cmake.exe).Source --build --preset windows-runtime --parallel 1
```

The 24 original isolated protocol/backend tests passed. They do not substitute
for native, Blender or SDK integration tests. Native build results follow below.

## Added integration checks

- `tests/blender_studio_sessions.py`: three fresh Blender processes exercise
  source-library export, the actual isolated-session bootstrap and an edit,
  append/import, refusal of a moved preview, and application to the original
  placement. Checks original transforms, collection membership, stable placement
  identity, unique replacement asset, preserved shared neighbour/old mesh, and
  absence of implicit publication. Uses generated geometry and disposable files.
  Only the interactive process launch is intercepted during export; the actual
  bootstrap is then executed in a fresh process.
- `tests/studio_mcp_smoke.py`: actual SDK STDIO client/server negotiation, the
  exact read-only tool list, each native catalogue query, entity inspection,
  rejected excessive query limit, and unchanged active pointer. Does not change
  Claude or other host configuration. Optional SDK installed in `build/mcp-venv`;
  resolved MCP SDK version: 2.3.0.

## Architecture review and gate order

Reviewed `CONTINUATION.md` and
`research/BobbinMill_V1.5_Final_Architecture_and_Build_Plan.md`. Retain the existing
C++/Diligent/SDL3/Jolt/ozz engine and publisher. Studio, Blender and MCP should
share typed operations; the immutable revision store stays authoritative.

Full-world preview must reuse the overview/chunk generation path, preserve the
BNG origin and vertical datum, and remain separate from authored Castlefield.
An occupied-cell map is not full geographical terrain. Road work should extend
the existing profile/junction machinery and preserve artist terrain edits.
Neither those features nor a broad renderer rewrite should outrun the native
and one-asset round-trip gates. Record unmet gates explicitly rather than
promoting source-only work to validated functionality.

## Phase A integration gate — Claude Code takeover (2026-12-09)

Continued from ChatGPT Work's uncommitted state in this worktree (no reset, no discarded changes). All
integration writes went to the disposable `Castlefield-V15-Test` copy (now marked with `BOBBINMILL_TEST_COPY`);
the V1.4 checkout and the original Castlefield worlds were not written (original `Castlefield-V14-World` newest
file 2026-12-02; `Castlefield_Cleanup.blend` unchanged since 2026-12-03 — that folder also holds an 83 MB
`Castlefield_Cleanup.blend@` partial-save file stamped 11:43 today, not written by any run here and left alone).
Every heavy step (build, Blender, GPU) ran sequentially after `scripts/windows/Test-Preflight.ps1` (refuses at
80% CPU or memory; workstation ceiling 89%) and inside the unchanged `scripts/guard.py` (4 GiB floor, job commit
cap, 60% CPU, one heavy job). Observed peaks: Blender with the full Castlefield scene 1.36–1.65 GiB working set;
Studio 0.2 GiB (D3D11) / 0.93 GiB (D3D12) working set; the live round-trip job tree 1.07 GB commit.

### Verified (this machine: RTX 3070, Windows 11, Blender 5.3 — not min-spec acceptance)

| Gate | Result | Evidence (`docs/evidence/v1.5/windows/`) |
|---|---|---|
| MCP SDK 2.3.0 STDIO smoke | PASS: negotiation, capabilities, exact 3-tool list, status/search (4 kinds)/inspect, 8 refusals, healthy after refusals, clean exit, 4,008 world files unchanged | `mcp-smoke.txt` |
| Studio D3D11 / D3D12, copied world | PASS 35/35 scripted steps each (final binary): catalogue select, inspect, frame, viewport pick, bounds/collision/normals/albedo/cell views, send to WorldBuilder, map navigation, camera, editor⇄play | `studio-phase-a/` |
| Standalone Asset Explorer D3D11/D3D12 | PASS: mesh, collision, DDS (mips) and placement inspection with screenshots | `explorer/` |
| Non-editor runtime regression | 8 Castlefield routes: identical status, assertions and simulation state hash to the V1.4 binary on the same world (3 pass, 5 fail on both: the copy has 0 interiors/doors and the swim point is not over water) | `routes-final-vs-v14.txt` |
| Real-asset Studio → Blender → Delta → hot reload → rollback | PASS, twice (second run via the committed script) | `roundtrip-lantern/` |
| Synthetic three-process session test | PASS incl. new material-identity checks | `blender-studio-sessions.txt` |
| Native asset tools (`bobbin_meshtool`, `bobbin_texc`) | built (needed by the publisher) | `tools-build.txt` |

Studio telemetry (1280×720, all 34 render cells resident): D3D11 CPU 5.6 ms p50 / GPU 5.2 ms p50, 288 MB VRAM;
D3D12 CPU 5.6 ms / GPU 1.9 ms, 305 MB VRAM. Streaming was **not** stressed (the copied world is fully resident).

### Round trip detail

Placement `b61a4d97-83d7-41ca-9a9b-8a5742a91bfd` ("Atherton Street | LAG lantern"), a published asset whose
mesh is shared by 94 placements. Studio selected it and wrote `store/studio_selection.json`; WorldBuilder
Select Studio Entity found it; an isolated session raised the 38 top vertices by exactly 3 m; preview import
and explicit apply produced a unique asset; the plan review in the authoring scene showed exactly one asset and
one placement (no material, collection, feature or deletion change); 93 neighbours kept the old mesh. With
Studio running, **Publish Selected (Delta)** activated `300a61bcec87` (run 2: `488d283a9d4d`) in ~52–56 s; the
runtime acknowledged it 1.2–1.5 s later and Studio inspected the new asset (1 instance, local height 7.572 →
10.572 m, mesh and collision payloads verified). Index diff: only that placement changed among 1,427; one asset
added; all 1,330 prior asset records, materials, features and collections identical. WorldBuilder rollback
restored `b0ce5ad01e82` in ~27 s, acknowledged and hot reloaded; Studio showed the original asset again
(94 instances, 7.572 m). The edited revision remains in the store.

Why a lantern, not a building: every published Castlefield building in `Castlefield_V14_LAG_Review.blend` has
unpublished LAG-review material changes (306 meshes of the 1,426 session-eligible placements differ from their published export). A probe of the
Studio-selected building `1445183d…` showed that publishing it — even unedited — would also publish a new
material (`Wharf | engineering brick`) and change its asset's material. Publishing that would ship unrelated
review work, which the gate forbids, so the strict gate used an in-sync real asset found by the real planner
(`Run-StudioRoundTrip.ps1 -Stage Candidates`). A building round trip needs the review materials published (or
reverted) first — an authoring decision.

### Defects found and fixed during the gate

1. **Studio edit duplicated materials (recovered Work code).** Appending the edited session mesh brought copies
   of its materials (`street_light_trim.003`); WorldBuilder's auto-identity re-IDs such copies on the next
   update, so apply + publish would have added a duplicate material per edit. Import now maps each slot back to
   the original material while the copy still carries its identity, removes unused copies, and refuses sessions
   that changed materials (geometry-only sessions). Regression checks added to `tests/blender_studio_sessions.py`.
2. **No way to publish one object.** Castlefield's buildings are in no WorldBuilder collection; a Delta of the whole
   review scene is refused with 415 problems (59 objects without IDs, 356 meshes to re-export) and would also
   carry every pending tombstone. Added a `SELECTED` scope to the
   existing Publish operator (button "Publish Selected (Delta)"): same planner, `delta_packet` and
   `revision.py`; Delta only (refuses Full/first publish); pending deletions stay pending with a note.
3. **Viewport picking chose terrain** (bounding-sphere ranking): now Jolt collision raycast first, then an
   oriented local-AABB slab test for render-only placements.
4. **Stray input changed scripted runs**: a viewport click during a scripted run cleared the selection.
   Viewport picks are ignored while `--studio-script` runs; a failed step now ends the run (results written)
   unless the script sets `continue_on_failure`.
5. Studio collision overlay centred on the player while inspecting (now the camera); start camera inside a
   building (now an elevated overview); `frame` cropped tall objects (now fits the bounding sphere, with
   optional yaw/pitch/margin/screen offset).

### Added for repeatable verification

- `BobbinMill --studio --studio-script SCRIPT --studio-results OUT.json`: Studio command scripts using the same
  Panel functions as the UI (`select`, `pick_screen`, `inspect`, `frame`, `camera`, `map_cell`, `view`, `play`,
  `send_to_blender`, `wait_streaming`, `wait_revision`, `screenshot`, `status`, `quit`). Scripts in `tests/studio/`.
- `BobbinMillExplorer STORE [backend] --asset|--material|--placement ID [--object] [--screenshot] [--report]`.
- `scripts/windows/Test-Preflight.ps1`, `Run-StudioScript.ps1`, `Run-StudioRoundTrip.ps1`;
  `tests/blender_studio_roundtrip_real.py` (phases candidates/probe/export/edit/apply/publish/rollback).
- Why the live publish runs from a light scene: Studio plus a full-scene Blender would cross the guard's 4 GiB
  floor here, and the guard allows one heavy job, so the live step is one guarded job tree and the publish
  Blender holds only the applied object. It must produce a Delta document identical to the plan reviewed in the
  authoring scene (this check once caught an unevaluated transform and refused to publish).

Python unit suite (`python -B -m unittest discover -s tests -p "test_*.py"`): 476 run, 25 skipped, 5 fail for
environment reasons only — the fetched material textures under `assets/materials/` and the reference
`worlds/castlefield` are absent from this worktree (`test_synthetic_world` setup, two `bobbin_texc` texture
tests that now run because the native tools exist, two Castlefield library/world path tests). The 24 Studio
protocol tests pass.

### Not verified / open

- Building round trip (blocked by unpublished review materials, above); streaming under camera travel; GTX 1660 /
  RTX 3050 / 8 GB targets; reference `worlds/castlefield` routes (store not built here); interactive (human)
  Blender UI use of the session operators; Vulkan.
- Phases B–I not started: docked editor viewport and toolbar/gizmos, Explorer previews, geographic guides,
  full-world preview, roads/terrain, engine/Lua/Rust work, window material, MCP write transactions.
