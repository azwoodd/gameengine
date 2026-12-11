# BobbinMill V1.5 — first development checkpoint

This is a **development preview**, not a release. Early source-only checkpoint notes below are historical;
the later Windows validation checkpoints supersede their NOT RUN status. Baseline V1.4:
`ed568123651e3d83bfdb658226f935ca486c5feb`. Research plan and anthology retained in research/.
No V1.4 branch, original world asset, or user Blender scene modified.

## Added
- Opt-in `BobbinMill --studio --world DIR`: native ImGui overlay over the real runtime scene. Existing free camera, render/collision debug and bounds picker reused. Default game path unchanged by design (regression tests pending).
- Placement, asset and material search; owner-cell summaries; stable ID remapping after revision swaps, inspector, click/crosshair pick, frame selection, Play transition.
- `bobbin_catalogue STORE [placements|assets|materials|cells] [query] [limit]`: metadata-only JSON CLI using bobbin_core, no GPU/physics initialization. This is a backend/inspection CLI, not the final separate GUI Asset Explorer. Reports payloads_verified=false: use bobbin_probe for full verification.
- Explicit selection handoff writes store/studio_selection.json atomically; matching WorldBuilder operator reads bounded data, checks world UUID and active revision and selects the unique existing loaded placement and mesh ID. No auto-import, mesh editing, or publishing. Requires v3 UUID identity and a loaded, visible object.
- New native catalogue test registered with CTest; eight isolated Python protocol cases added.

## Evidence
- PASS (isolated Python, 8/8): valid handoff, stale revision, wrong world, unknown fields, bad identity, bad digest, oversized packet, bad version. Tested module git blob 6cdcde7470067a4888ca46131287ec01f1a6df29 matches committed module.
- NOT RUN: native compilation, CTest, Blender addon install and interactive selection, existing regression suite, actual Windows D3D11/D3D12 GPU, real Castlefield round trip. Git clone unavailable in research container (DNS resolution failure), Blender executable unavailable, no Windows/real GPU. GitHub connector writes source but cannot build the native engine.
- Bounds picking is approximate; metadata rebuild/search synchronous on revision or query changes, not yet a scalable async city index. Studio overlay is not yet a docked offscreen viewport. Selection handoff explicit, not live bidirectional. Game simulation continues with neutral input in inspect mode; play safety and distant streaming need validation. Existing camera and input code are not rewritten.

## First Windows verification (new checkout, not existing working directory)
Use x64 VS Developer PowerShell:
```powershell
git clone --branch bobbinmill/v1.5 https://github.com/azwoodd/gameengine.git BobbinMill-V1.5
cd BobbinMill-V1.5
./scripts/build_runtime.ps1 -LowMemory
```
Use existing V1.4 dependency cache only if compatible. Do not change original Castlefield scene. Copy the complete world (blend, source, store, world.json, geo and provenance) to a sandbox before testing. Use the actual world folder as DIR. Example:
```powershell
$world = 'C:\path\to\Castlefield-V15-Test'
& .\build\windows-runtime\engine\bobbin_catalogue.exe "$world\store" assets "" 100
& .\build\windows-runtime\engine\BobbinMill.exe --studio --world $world --backend d3d11
```
Repeat D3D12. Tab toggles mouse capture; WASD and mouse navigate, uncaptured viewport click or catalogue selects, Frame selection moves inspection camera. Send selection to Blender writes the descriptor only. Install V1.5 WorldBuilder into an isolated Blender 5.3 profile using existing packaging workflow; open sandbox scene, WorldBuilder > Select Studio entity. Verify expected object and no geometry changes. Test stale selection refusal, selection remap, camera streaming, Play mode, original runtime route baselines. If any compile or runtime errors occur, fix only the new integration, not unrelated working systems.

## Remaining work in gate order
1. Build and verify above; proper viewport docking/offscreen render target, GUI-only asset explorer, previews/collision geometry, scalable index, chunk map and controls.
2. Isolated Blender edit sessions with green footprint/context guides, explicit shared asset choice, revision-bound publishing via existing delta pipeline, failure recovery and undo.
3. Full-world coarse terrain preview, road bridge/gradient classification, urban landscape layers; preserve all authored Castlefield content.
4. Window material prototype, optional Lua lifecycle, lighting, GPU and Rust benchmark experiments.
5. Local authenticated MCP command service with common human/agent operations and staged permissions; Claude scene work only after accepted integration.
See research/BobbinMill_V1.5_Final_Architecture_and_Build_Plan.md for full requirements and third-party source library.


## Second checkpoint — isolated editing, native explorer and local MCP
Source-only development preview; no native or Blender acceptance claim.

- Native `BobbinMillExplorer` is a standalone SDL3/ImGui application using existing Diligent presentation. It loads revision metadata, not a game simulation. Search models/materials/placements; inspect referenced compiled payloads on demand using existing verified readers. MSH2/GEO1 preview samples at most about 3000 triangles for the selected LOD, COL1 mesh triangles or clearly labelled box/convex bounds, DDS dimensions/format/mip sizes. No full shaded preview or texture pixel viewer yet. UI uses a GPU for presentation; CLI remains GPU-free. Payload loading/search synchronous for now.
- Studio published-world map shows occupied owner cells, north up, camera marker, selected cell and click-to-navigate inspection camera. It is not a complete geographical terrain preview, residency map or chunk generation control. Occupancy sampled on large indexes. Selection re-resolves asset ID on revision replacement.
- WorldBuilder isolated edit sessions: explicit selection from Studio, new `studio_sessions/<uuid>/` containing descriptor and source library. Separate Blender launched with factory startup and fixed bootstrap, no automatic scripts from world data. One static editable mesh and a locked green local AABB guide. This guide is a bounds envelope, not surveyed plot geometry/foundation/context. Original source scene not changed by export; external textures stay referenced by absolute paths where Blender supports remapping. Second Blender process requires memory; close unnecessary apps and monitor resources.
- Edit in local space; keep `BM_EDITABLE` name and apply object transforms before saving `edit.blend`. Import via WorldBuilder **Import Studio edit as preview**, then review a Reference at the original transform. **Apply selected Studio preview to original** requires confirmation, matching world/revision, source placement/asset IDs, source geometry fingerprint and unchanged transforms. Single static non-feature mesh only; reject parents, modifiers, shape keys, door/interior assets and object-linked material overrides. Assign a unique asset ID even if the source currently has only one loaded user, preserving unloaded/shared instances. Retain old mesh with fake user; preserve placement identity/collections and old collision/LOD settings. This stages a source change only; explicit existing WorldBuilder Delta publish is still required. Preview cannot be published accidentally while Reference. Verify material nodes separately; existing fingerprint covers geometry/UVs/normals/slot names, not every material-node parameter. No automated rebase, context terrain, multi-object editing or automatic publish/rollback transaction yet.
- `tools/studio_mcp`: optional local STDIO server using official Python SDK v2. Read-only tools world_status, world_search, world_inspect_entity. Fixed world path and trusted catalogue executable supplied at launch; bounded queries, one subprocess at a time, no shell, no remote listener, no edit capability. SDK/Claude host handshake not run. See tools/studio_mcp/README.md.
- Original V1.4 systems and publishing pipeline remain unchanged; new V1.5 source is not yet a tested release.

### Evidence
16/16 new pure Python tests passed locally: 9 descriptor/session cases, 7 MCP backend cases (catalogue process mocked). Earlier 8/8 selection tests rerun successfully. Verified exact Git blob hashes: studio_sessions.py cf7b76890f08a66065017cb6aa5bddd2b74804ef; bridge.py 51228f456648a80ad4ff6d971ad573498956ce15; tests/test_studio_sessions_and_mcp.py bf5fd42219a93c629b6c2c89f8169c7f3f245f57; studio_sync.py 6cdcde7470067a4888ca46131287ec01f1a6df29. Total 24 isolated Python tests, not 24 native/Blender integration tests.

Native compile, GUI, Blender 5.3 launch/append/apply, actual published mesh/collider, MCP SDK and host integration remain NOT RUN. The uploaded Castlefield_Cleanup.blend was available but not opened or modified (Blender executable unavailable here); no local Windows DX11/DX12 access.

### Test on Windows, using a copied world only
After the first checkpoint build command completes, launch:
```powershell
& .\build\windows-runtime\engine\BobbinMillExplorer.exe "$world\store" d3d11
& .\build\windows-runtime\engine\BobbinMill.exe --studio --world $world --backend d3d11
```
Repeat DX12. Verify Explorer payloads/LOD/collision on a real asset; inspect Studio map and camera; send a real static building selection to WorldBuilder; open isolated session, make a small geometry edit, save, import preview, apply, explicitly publish a scoped Delta using existing UI. Review publisher plan for unrelated changes first, ensure runtime ack and verify unchanged neighboring placement and shared asset records; use prior revision rollback test. Do not publish ALL if unrelated edits/tombstones exist. Verify normal runtime regression and memory. Only after this gate advance into full-world terrain/road engineering, window shader, GPU/Lua improvements and MCP write transactions.


## Third checkpoint — Phase A gate passed on Windows (Claude Code, 2026-12-09)

Native build, Studio D3D11/D3D12, Explorer, MCP SDK smoke, route regression and a real-asset
Studio → WorldBuilder → Blender → Publish Selected (Delta) → runtime hot reload → rollback round trip all ran on
the copied Castlefield world. Results, numbers, defects fixed and what is still unverified:
`docs/v1.5/VALIDATION_2026-12-09.md` (section "Phase A integration gate"). Re-run the gate:
```powershell
.\scripts\windows\Run-StudioScript.ps1 -World $world -Script tests\studio\phase_a_castlefield.json -OutDir build\runtime-evidence\phaseA-d3d11
.\scripts\windows\Run-StudioRoundTrip.ps1 -World $world -Stage Candidates          # in-sync placements
.\scripts\windows\Run-StudioRoundTrip.ps1 -World $world -Placement <uuid>          # full round trip
```
`$world` must be a copy containing an empty `BOBBINMILL_TEST_COPY` file. Studio command scripts are documented in
the validation section; WorldBuilder has a new **Publish Selected (Delta)** button for one-object edits.

Open item before a *building* round trip: the review `.blend` holds unpublished LAG-review material changes on
every published building; publish or revert them first (authoring decision), otherwise any building edit also
publishes them.

### Next: Phase B — Studio editing workspace (requested 2026-12-09)

Requested by the user, CodeWalker-style (behaviour only; no CodeWalker source is used — its licence was not
cleared):
- an explicit **selection mode** toggle; **right-click selects** in the viewport, so left/right drag stays free
  for camera movement; simple viewport navigation (WASD/QE, mouse look while held, wheel speed, focus selection);
- a **toolbar**: Select / Move / Rotate / Scale, world/local space, snapping;
- **gizmos** for move/rotate/scale on the selected placement (candidate: ImGuizmo, MIT — pin revision and record
  licence in `third_party` per the dependency rules before use);
- general GUI improvement: docked panels around the viewport instead of floating windows that cover it
  (the Inspector currently overlaps the view centre), consistent toolbar/status bar.

Design constraint for gizmo edits: the WorldBuilder `.blend` remains the source of truth, so a Studio transform
edit must not publish on its own (the next WorldBuilder publish would revert it, and a second publisher is
forbidden). Proposed flow: Studio stages transform edits (preview in the viewport, revision-bound, stable
placement IDs) → explicit "Send edits to WorldBuilder" packet like `studio_selection.json` → WorldBuilder applies
them to the matching objects with checks → **Publish Selected (Delta)** → runtime ack. Record this decision when
implemented.


## Fourth checkpoint — Phase B editing workspace (2026-12-09)

Done and verified (see VALIDATION "Phase B" and `docs/v1.5/STUDIO.md`): CodeWalker-style viewport (selection
mode + right-click select, drag-look, WASD/QE, wheel), toolbar, move/rotate/scale gizmos, docked Outliner /
Inspector / status bar, staged transform edits with undo/redo, and the Studio -> WorldBuilder transform path
(`store/studio_edits.json` -> Apply Studio edits -> Publish Selected (Delta)), proven end to end with hot reload
and rollback on the copied world. Re-run:
```powershell
.\scripts\windows\Run-StudioScript.ps1 -World $world -Script tests\studio\phase_b_editing.json -OutDir build\runtime-evidence\phaseB-d3d11
.\scripts\windows\Run-BlenderTest.ps1 -Test tests\blender_studio_edits.py "$env:TEMP\bm-edits-$(Get-Random)"
.\scripts\windows\Run-StudioRoundTrip.ps1 -World $world -Placement <uuid> -Edit Transform
```
Next candidates in Phase B: multi-selection and box select; duplicate/delete as staged WorldBuilder operations
(need tombstone handling in Apply); snapping to the ground (raycast); per-axis gizmo planes; a viewport-only
render target so the 3D view is not drawn under the panels; persisted panel widths/speed in settings.
Then Phases C-I as in the brief (Explorer previews, session improvements, geographic guides, roads/terrain,
engine/Lua, window material, MCP transactions, visual gates).

## Fifth checkpoint — Explorer DDS pixels (2026-12-09)

Continues Claude's pushed `66bb214` without replaying completed A/B implementation. Explorer now shows real
DDS pixels with mip, RGBA/RGB/alpha, pan/zoom/fit; wireframe orbit/pan/zoom improved. Guide: `EXPLORER.md`.
Build and 5/5 native CTests passed. Actual pixel checks: 8/8 on each of D3D11 and D3D12; real Castlefield BC7
asphalt mip 3 displayed on both. Studio Phase B regression: 54/54 on each backend. Evidence in
`docs/evidence/v1.5/windows/explorer-textures/`. A new D3D12 shader input-register order defect was caught by
GPU execution and fixed; no changes to the existing world shaders or publisher.

The Windows guard now samples whole-system CPU and stops its child tree at >=89%, alongside the existing
job CPU/memory caps, 4 GiB free-memory floor and mutex. One build stopped at 89.1%; a 40% job-cap retry passed.
Sampling cannot prevent instantaneous unrelated-process spikes. Guard audit 5/5 and counter maths 4/4 passed.
Do not disable this guard to complete a build. Keep heavy work sequential.

## Sixth checkpoint — Explorer essentials and Claude handoff verified (2026-12-09)

Resumed from clean pushed `83a29ce`, not the older checkpoint. Claude's intervening completed milestones are
geographic preview v2 (`2a2e822`), Window material (`928633e`), building workflow (`3f4e88f`), road/ground-layer
hardening (`612da8b`) and opt-in engine MCP writes (`f42d88b`). Their guides and committed evidence remain
under `docs/v1.5/` and `docs/evidence/v1.5/windows/`; they were not all re-run in this Explorer gate.

The previously untested shaded Explorer now ran on D3D11 and D3D12, including real textured Castlefield
geometry, collision, readable labels, published hierarchy, and Studio/Blender handoff. DDS regressions pass
8/8 per backend. Added the missing WorldBuilder names exporter and explicit refresh operator. Fixed newly
found Explorer defects: provenance from the wrong revision, acceptance of future/stale Studio heartbeat,
active-revision mismatch on Locate, dependency navigation continuing with changed selection, and a base
texture without a bounded mip. Guide and honest limits: `EXPLORER.md`; evidence: `explorer-essentials/`.

Next: measured engine improvement and bounded Lua foundation; guarded launchers, package and user guide;
consolidated vault/project records. Keep the 89% guard, one heavy job, original/V1.4 preservation, and the
356 unpublished LAG material changes intact. The Studio MCP job expires after one hour and holds the heavy-job
mutex. The road audit's two Duke Street clearance findings are gameplay-default findings, not engineering certification.

## Tonight usable checkpoint (2026-12-09)
User prioritised a usable testing kit within remaining usage. Added Start-BobbinMill.ps1 (Studio/Game/Explorer,
preflight + guard, 40% job cap, one-hour session, MCP opt-in), TONIGHT.md and locally packaged WorldBuilder 1.5.0.
Blender 5.3 extension build/validate passed (98 files). Three launcher argument plans verified.
Preview lines now conservatively cull entire off-screen tiles using all endpoints, independently of terrain
bounds. Native build and D3D11 eight-step A/B smoke passed; status records GPU timings and line counts.
This short smoke is not a statistically robust GPU benchmark. D3D12 culling regression remains pending.
Lua acquisition was researched but not integrated; no new linked dependency. Further GUI polish, combined
launcher and vault records deferred. Local kit: outputs/BobbinMill-Tonight in the chat workspace. Launchers
use this worktree and the existing test copy, not a portable redistributed world. Original/V1.4 untouched.

## Seventh checkpoint — multipart buildings, 2026-12-10 (Claude Code takeover)

Took over GPT's uncommitted local work without rewriting it. Pushed to `bobbinmill/v1.5`:

- `feaa500` Studio multi-selection with grouped transforms and group handoff (GPT's work, verified and committed).
- `a782084` Multipart buildings open in one isolated, straightened Blender session and return together
  (`BUILDING_WORKFLOW.md`, "A building made of several parts"). Single-object sessions unchanged.
- `2f0f078` Untouched textured materials no longer return as "(edited)" duplicates (found on the real 1830
  Warehouse geometry).
- Window material verified end to end from a multipart session on D3D11 and D3D12 (`WINDOW_MATERIAL.md`).
- The user rejected how that looked ("a bunch of randomness") and set the intent: one rounded parallax interior per
  window, with a fisheye art template for pictures to be generated later with GPT. Now the default: one picture per
  window on a half-sphere, UVs fitted automatically (`WINDOW_MATERIAL.md`).
- The user supplied six rooms as round, fisheye and square art. Rendered side by side on D3D11 and D3D12
  (`docs/evidence/v1.5/windows/window-art-choice/`), they chose square. Pictures are now ordinary squares only; the
  fisheye setting, template and converter are gone; the six supplied rooms are the built-ins.
- Striped shadows on walls almost edge-on to the sun (existing shadow rendering): for the rendering pass.

Open: Studio usability items, grouped import/apply over MCP, updated extension ZIP and launch kit (the kit still
holds the 2026-12-09 build), Lua foundation, rendering and road work. Two small Studio robustness faults found in
review: a group drag that fails part-way leaves earlier previews staged without an undo step; if a new revision
removes the primary of a selection, the other members stay selected with no primary.

## 2026-12-10 evening checkpoint (Claude Code): windows, Studio, MCP, package, scripts, roads

All on `bobbinmill/v1.5`, committed and pushed. Read `LATER.md` for what is deliberately left.

- Windows: stand a plane in the opening and assign; own surface type `window`; drawn upright from either side; glass
  panes in front. Pictures are chosen and added inside Studio (`WINDOW_MATERIAL.md`).
- Studio: box select, group list and size, deselect, drop to ground, remembered layout (`STUDIO.md`).
- MCP: multi-select, grouped transform, name search, session import/apply, window pictures (`tools/studio_mcp`).
- Package and kit: `dist/WorldBuilder_V1.5.zip` (installed and exercised in a throwaway Blender profile); launchers for
  Studio, Studio and Explorer together, and Studio for Claude.
- Scripts: sandboxed Lua foundation (`SCRIPTING.md`).
- Roads: preset-built roads are audited against their own class.
- Rendering: the pending D3D12 preview-line check is done: `geographic_preview_castlefield.json` 21/21 on both back ends
  and the three viewport captures are pixel-identical. No performance claim is made.

Verification at this checkpoint: ctest 5/5; Python 529 tests with only the pre-existing/missing-asset failures listed
in `LATER.md`; Studio scripts on D3D11 and D3D12 (usability, group and phase-B editing, window pictures, window
picker); live MCP chain (Studio, WorldBuilder, publish one object, roll back, acknowledge).

## 2026-12-10 late checkpoint
Done and pushed: staged delete and duplicate, group pivot choice (see STUDIO.md). Next: the road work in LATER.md.

## 2026-12-10 — Greater Manchester terrain acquisition
User requested a separate complete playable county terrain world. Boundary-Line union of all ten boroughs verified; aligned BNG bounds [351500,381000,406250,421250], 35,259 logical chunks. All 30 required OS Terrain 50 tiles acquired and verified, nine reused. Resume verified; three source integrity tests pass. See GREATER_MANCHESTER_TERRAIN.md for measured acquisition evidence and remaining gates. No Castlefield source/store changes; current immutable starting revision b0ce5ad01e820d75e823f99f979cb383716b3f66280efd9068101d8ad066a076. Continue small playable expansion before regional/full generation. All resource safeguards remain enabled.

## 2026-12-10 - Greater Manchester Gate A (2 km) validated
Recovered GPT's local terrain work (committed unchanged as d0932a8). On the 4-region world: offline verification passed
(1,427 placements preserved, region seams 0 m, authored boundary error 7e-6 m); DX11 and DX12 each passed the driving
route 8/8; walking across all four authored edges and driving out north passed. A scripted straight drive from x=478,
z=-340 stalls (cause not determined; the user says to treat it as a non-issue) and was removed from the route.
Evidence: docs/evidence/v1.5/greater_manchester/gate_a.json.
World: work/Greater-Manchester-V15-Playable (separate copy). Next: terrain flag + view distance, then county generation.

## 2026-12-10 - Greater Manchester Gate B (12 km) validated
Engine: assets flagged base_terrain draw to 12 km (--terrain-radius), thinner far haze only in such worlds, F1 Travel
list from <world>/places.json (Game::travel holds until collision streams), parked cars no longer fall when their
ground streams out. Generator: 144 regions with detail levels. ctest 5/5; regional route DX11 21/21 (3.6 km drive, no
collision waits). Evidence: docs/evidence/v1.5/greater_manchester/gate_b.json. Next: full county (Gate C), launchers.
Resume generation: geo_worker/playable.py --publish --regenerate without --extent (resumes by region hash).

## 2026-12-10 - Greater Manchester full county published (Gate C, part verified)
All 2,296 regions published (revision a728b3d8...). verify_playable --complete passed; D3D11 load plus travel to both far
ends and home 7/7. The user is playing it now. Launchers "Start Greater Manchester Game/Studio.cmd" are in the kit.
Added playable.py --refine for later area development (unit-tested only).
Still to run when the machine is free: tests/routes/greater_manchester_county.json on D3D11 and D3D12, Studio on the
county, earlier routes again, view distance beyond 12 km. Evidence: docs/evidence/v1.5/greater_manchester/gate_c.json.

## 2026-12-10 - Refine step hardened after automated review
An interrupted refine could have deleted published ground on the next run, and long authored edges could be missed.
Fixed with failing-first tests; the active revision is now verified before use. Refine run on the unchanged county
rebuilt nothing. Still not tried on real newly authored ground.

## 2026-12-10 — county infrastructure scope and acquisition
User now requests waterways/roads/paths/rail across Greater Manchester, building blockouts across city centre (county buildings optional later). County roads and waterways explicitly first. Read MANCHESTER_INFRASTRUCTURE.md and the external BobbinMill_LAG_Blender_Field_Guide.md. Started from clean 2666b08; Claude already finished full terrain. urban_sources.py caches complete water sources (32 files; 14,945 candidates), reuses 15,967 central building footprints, and resumes county transport acquisition in data/cache/urban/features.sqlite. Use the guard and --cancel build/urban-acquire.cancel. Six new tests passed. channels.py only implements/tested conforming bank/bed geometry, NOT yet geographic level planning or publishing. Original/full-county world remains unchanged. Next: finish transport cache, resolve source types/overlaps and water levels, integrate adaptive channels and road-first surfaces in a separate urban checkpoint, then central blockouts and actual DX11/DX12 gameplay tests. Do not call this infrastructure complete.

## 2026-12-11 - County roads, water, rail and central blockouts (Claude Code)
- Done and in `work\Greater-Manchester-V15-Urban` (revision 60caee5a7ce7): water cut into all 2,296 squares'
  ground where mapped, roads/paths/rail painted on it, bridge decks over water, 15,882 central building blocks.
  Terrain-only county and Castlefield unchanged. As-built, limits, evidence and rebuild commands:
  `docs/v1.5/MANCHESTER_INFRASTRUCTURE.md`.
- Engine: asset fields `covers` and `water_surface` (compiler, schemas, World, water draw of all submeshes).
- Next, asked for by the owner: cuttings, embankments, raised junctions and tunnels, central area first, using
  the Environment Agency 1 m DTM already downloaded to `data/cache/ea-county` (76 tiles, not used yet). Also
  revisit road appearance (owner expects it to move towards their LAG roads). County-wide buildings are not done: their footprints are not
  downloaded (the question was asked and not answered).
- Still unverified: Studio on the urban world, a long drive across the county, authoring on top of this world,
  view beyond the 12 km terrain radius.

## 2026-12-11 - Grading trial built for central Manchester (Claude Code)
- `work\Greater-Manchester-V15-Graded`: see the trial section of `MANCHESTER_INFRASTRUCTURE.md`.
- Next: the owner's verdict, then the county (adaptive mesh size and publish time need checking at that scale),
  tunnel entrances or interiors (ask which), road appearance.
- Publishing 20 heavy squares in one batch tripped the 4 GiB free-memory guard; use `--batch-mib 60`.

## 2026-12-11 - Overnight pass: kerbs, markings, frontage, sky (Claude Code)
- `work\Greater-Manchester-V15-Continuity` (launcher "Start Greater Manchester Latest.cmd"); see the overnight
  section of `MANCHESTER_INFRASTRUCTURE.md`.
- Run long jobs in guarded pieces: the guard caps a job at 3600 s by design; `infrastructure.py` resumes from its
  manifest (saved every 25 squares) and publishes what is due. Publish county-scale work with `--batch-mib 200`.
- While a guarded job runs, run nothing else heavy beside it: a probe next to a publish crossed the CPU ceiling.
- Next: the owner's look at the whole county; then grading beyond the central squares, tunnels, street detail.
