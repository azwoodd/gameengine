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

## Phase B — Studio editing workspace (2026-12-09)

Requested by the user (CodeWalker-style: selection mode, right-click select, simple viewport movement, a
toolbar with move/rotate/scale gizmos, better GUI). Behaviour only; no CodeWalker code. The gizmo is BobbinMill
code (no new dependency). User guide: `docs/v1.5/STUDIO.md`.

Implemented: fixed toolbar, resizable docked Outliner and Inspector, status bar, editor theme; Selection mode
with right-click picking; drag-look with either button, WASD/QE, Shift, wheel dolly, speed slider, F frame
(fits between the panels); Move (axes + ground plane), Rotate (rings), uniform Scale gizmos with world/local
axes and snapping; Inspector transform fields; staged edits with undo/redo, revert, conflict handling after
a revision change; `World::set_preview` (render, bounds, picking, collision body rebuilt at the staged pose;
Studio only, cleared by every new revision); `store/studio_edits.json`; WorldBuilder **Apply Studio edits**.

| Gate | Result | Evidence (`docs/evidence/v1.5/windows/studio-phase-b/`) |
|---|---|---|
| Scripted Studio editing test (`tests/studio/phase_b_editing.json`) | 54/54 D3D11 and D3D12. Gizmo maths exact (2.000 m, [1.000, -1.500] m, 30.000 deg, x1.500); undo x4 / redo x4; the same edits by **injected mouse input** through Dear ImGui (arrow drag 2.03 m, ring 30.7 deg, handle x1.253 — whole-pixel rounding — each identical to the gizmo maths for those pixels, one undo step per drag); right-click selects the moved/scaled lamp at its staged pose (collision rebuilt) and the ground; selection mode off ignores right-clicks; drag-look yaw/pitch exact; W forward 1.40 m, E up 1.40 m, wheel 6.0 m; keys 3 = Rotate, Ctrl+Z undoes the scale; send edits; revert all | `phase-b-*`, `phase-b-gizmos-sheet.jpg` |
| Repeatability | 7 consecutive identical passes (D3D11). One earlier run reported a mouse scale drag of x3.96 that did not match the gizmo maths; not reproduced since; grab/release logging added to catch it (a real click on the Studio window during an injected drag would explain it, unverified) | runtime logs |
| WorldBuilder Apply Studio edits (`tests/blender_studio_edits.py`) | PASS: 12 refusals change nothing (stale revision, other world, protocol, extra key, duplicate, non-unit rotation, zero scale, NaN, wrong asset, unknown placement, one locked object = all-or-nothing, object moved in Blender); apply moves only the edited object (runtime -> authoring axes, heading, scale), selects it, keeps mesh/datablocks; re-applying refuses; the real packet Studio wrote parses | `blender-studio-edits.txt` |
| Real transform round trip (`Run-StudioRoundTrip.ps1 -Edit Transform`) | PASS on lamp `b61a4d97` (94 shared users): gizmo edit in Studio (+2.03 m X, +30.7 deg, x1.253) -> Send edits -> Apply Studio edits in the full review scene (2,633 other objects unmoved) -> plan = 1 placement, 0 assets, nothing exported -> Publish Selected with Studio running `b0ce5ad01e82 -> 6286590c3d20` (52 s), ack 1.3 s later; only that placement changed among 1,427, no asset added, all 1,330 asset records, materials, features, collections identical; Studio hot-reloaded it at exactly the staged transform (0 difference); rollback acked, original restored | `roundtrip-transform/` |
| Phase A regression with the new layout | 35/35 D3D11 and D3D12 | `phase-a-regression-*.json` |
| Non-editor runtime (World.cpp now resolves a preview transform) | 8 Castlefield routes identical to the V1.4 binary (status, assertions, simulation hash); native `streaming_tests` 536/536 rebuilt; Python suite unchanged (476 run, same 5 environment-only failures) | `routes-vs-v14.txt` |

Not verified: a person using the gizmos interactively (all input here was injected through Dear ImGui's input
queue, the same path as the SDL backend); high-DPI scaling; many simultaneous edits; Vulkan.

## Explorer essentials — resumed from 83a29ce (2026-12-09)

Evidence: `docs/evidence/v1.5/windows/explorer-essentials/`. Native build PASS (single worker, 40% job CPU cap;
peak job commit 949 MB). Both D3D11 and D3D12 rendered the building fixture, real Castlefield brick arch
(6,712 triangles, collision overlay) and Liverpool Road asphalt (180 triangles, one real DDS texture slot).
Screenshots inspected. DDS pixel regression: 8/8 each. Names exporter real Blender tests PASS, including an
injected post-publish write failure that leaves the successful revision intact. Real copied-scene refresh:
1,426 placements / 1,313 assets / 4 collections; source blend hash and active revision unchanged. Published
hierarchy shown correctly (4 collections, 1,422 loose placements). Real Studio + Explorer select/frame and
Blender selection packet PASS in one guarded job, with no revision change.

Limitations: CPU orthographic sampled model preview, flat light and base colour/texture only; no normal/ORM,
Window parallax or alpha material rendering. Painter sorting is approximate. All 1,330 copied-world assets
have one LOD: LOD 0 and out-of-range clamping tested, genuine multi-LOD switching not yet exercised. Human
interaction/high-DPI/Vulkan remain unverified. This gate does not repeat every earlier Claude milestone.

## Tonight package
WorldBuilder 1.5.0 built and validated by Blender 5.3; SHA256
809cb7b0b6b9f2d02e93b5474e9c15765526e6ebca0cdac625b04da20aebcd09.
Preview culling build retry PASS at 25% CPU cap; first build stopped at sampled total CPU 89.8%.
D3D11 A/B smoke 8/8; evidence preview-culling/results.json includes GPU samples and line submission counts.
No broad performance claim from two samples. Launcher argument plans passed for all three modes.
