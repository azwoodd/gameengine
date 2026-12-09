# BobbinMill V1.5 — first development checkpoint

This is an **unbuilt development preview**, not a release. Baseline V1.4: `ed568123651e3d83bfdb658226f935ca486c5feb`. Research plan and anthology retained in research/. No V1.4 branch, existing world asset, or user Blender scene modified.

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
