# Bobbin Mill — implementation status

## V1.2 (2026-11-30, branch `claude/epic-franklin-4vhntb`) — read `docs/v1.2/CONTINUATION.md` first

V1.2 continues V1.1 (`c1b7674`, untouched on `claude/v1-implementation`) under the V1.2 brief
(`docs/v1.2/BRIEF_SUMMARY.md`): **Blender/WorldBuilder authors, Bobbin Mill runs.** All V1.2 evidence comes
from the Linux cloud container (no Windows, no GPU, no interactive Blender window): status words follow the
V1.1 vocabulary (PASS = container evidence; PARTIAL = Windows/visual part pending; NOT RUN; BLOCKED).

| Area | Status | Evidence |
|---|---|---|
| Windows build corrections W01–W08 | PARTIAL (fixed; Windows re-run pending) | `docs/v1.2/WINDOWS_CORRECTIONS.md` |
| Vehicle/swim defects V01–V06, C01 | PASS (container) / PARTIAL (visual) | `docs/v1.2/GAMEPLAY_DEFECTS.md`, runtime_tests, routes |
| Out-of-world recovery | PASS (container) | route `devworld_out_of_world` |
| WorldBuilder Blender-first authoring (new world, water, vehicles, dev test world) | PASS (Blender 4.5.17 background) | `docs/v1.2/WORLDBUILDER_V1.2.md`, `tests/blender_devworld.py` |
| Road tools (curve roads, markings, corner fillets, automatic junctions, terrain conforming) | PASS (Blender 4.5.17 background + runtime drive; lavapipe images) | `tests/blender_roads.py`, `tests/test_roads.py` |
| Import OSM (buildings + road curves, National Grid, ODbL provenance) | PASS (synthetic fixture; real OSM export not yet tried) | `tests/blender_osm.py`, `tests/test_osm.py` |
| Road junctions: kerb returns, corner pavements, give-way lines; Conform Terrain per-road widths, junctions, refine | PASS (Linux, software Vulkan render; real OSM export not yet tried) | `tests/test_roads.py`, `tests/blender_osm.py`, `docs/evidence/v1.2/osm-junction-kerb-returns-vulkan-lavapipe.jpg` |
| Real-World Block From OSM (one-step beginner flow) | PASS (synthetic fixture, Linux headless runtime) | `tests/blender_osm.py` |
| Ambient traffic (ADR-019) | PASS (Linux headless: Castlefield 12 cars 120 s, OSM block; no GPU/Windows run) | runtime_tests traffic, `docs/evidence/v1.2/traffic-castlefield.json`, `tests/blender_osm.py` |
| Ambient pedestrians (ADR-020) | PASS (Linux headless + software-Vulkan screenshot; no GPU/Windows run) | runtime_tests walk network, `tests/blender_osm.py` |
| Motorcycles (Jolt MotorcycleController; two-wheeled templates) | PASS (Linux: runtime_tests + Blender dev world ride; no Windows/GPU run) | runtime_tests motorcycle, `tests/blender_devworld.py --routes`, `docs/evidence/v1.2/motorbike-devworld-vulkan-lavapipe.jpg` |
| Night lighting (emissive materials ADR-021, street-lamp point lights, headlights) | PARTIAL (Vulkan/lavapipe screenshots only; D3D11/D3D12 shader compile NOT RUN; lights unshadowed) | `docs/evidence/v1.2/osm-block-night-headlights-vulkan-lavapipe.jpg` |
| Character retargeting across rest poses (T/A) + feet tilted to slopes | PASS (Linux) | test_humanoid, runtime_tests foot IK |
| Procedural OSM buildings, facade styles, lit windows; street furniture | PASS (Linux; synthetic OSM fixture) | test_buildings, test_roads, `tests/blender_osm.py` |
| Publish & Play (publish then launch; hot reload when running) | PASS (Linux headless runtime; Windows launch NOT RUN) | `tests/blender_publish_play.py` |
| Textured skinned characters | PASS (container, lavapipe image) | `tests/blender_character.py` |
| Multiple vehicles per world | PASS (container) | route `devworld_two_vehicles` |
| Dev test world | PASS (built, published, 5 runtime routes) | `docs/v1.2/DEV_TEST_WORLD.md` |
| Vehicle templates + custom models (ADR-015) | PASS (container) / PARTIAL (visual) | `tests/blender_vehicle.py` |
| Humanoid standard + clips + runtime package | PASS (container) | `docs/v1.2/HUMANOID_STANDARD.md`, `tests/blender_character.py` |
| Skinned character meshes (CPU skinning, ADR-018) + character hot reload | PASS (container, lavapipe image) / PARTIAL (D3D not seen) | `docs/v1.2/HUMANOID_STANDARD.md`, `docs/evidence/v1.2/skinned-character-devworld-vulkan-lavapipe.png` |
| Motion capture / motion matching | RESEARCH | `docs/v1.2/MOTION_RESEARCH.md` |
| Rendering quality work | NOT STARTED | needs GPU + reference assets |
| Engine_V1.2.zip | NOT BUILT | the reference build is MSVC on the development PC (`./scripts/build_runtime.ps1`); a MinGW/Vulkan cross-build would not exercise D3D11/D3D12 and could not be verified on Windows here |
| WorldBuilder_V1.2.zip | PASS (built + installed into isolated Blender 4.5.17 profiles by every Blender test) | `scripts/package_worldbuilder.py` |

Gate table (`docs/IMPLEMENTATION_GATES.md`) is unchanged: no gate was promoted by V1.2 container evidence.

Regression totals on the latest V1.2 commit (Linux): runtime_tests 270 checks / 0 failures; CTest 3/3;
Python 181 tests OK (19 skipped); Castlefield routes 7/7 (46 assertions); dev world routes 5/5;
Blender 4.5.17: worldbuilder 16/16, devworld 16/16, vehicle 7/7, character 9/9, roads 7/7, osm 5/5, publish_play 4/4.

---

# Bobbin Mill V1 — implementation status (V1.1 record, unchanged below)

Updated 2026-11-29 by the lead (Claude Code, cloud session). Branch `claude/v1-implementation` of
azwoodd/gameengine (starter v0.2 baseline commit `d8d8ab7`). This file is the continuation record:
a new session should read it first, then `docs/IMPLEMENTATION_GATES.md` and `docs/decisions/REGISTER.md`.

**Release state: development preview.** Everything below was built and tested in a Linux x64 cloud
container (4 cores, no GPU; software Vulkan via Mesa llvmpipe; Blender 5.3.0 and 4.5.17 LTS for Linux).
No Windows machine, no MSVC and no real GPU were available, and GitHub Actions refused to start jobs for
the account ("account is locked due to a billing issue"), so every Windows, D3D11/D3D12, GPU-performance
and clean-Windows-install check is **NOT RUN** and listed under "Next on the development PC".

## V1.1 checkpoint (2026-11-29)

Audit findings B01–B08 corrected; see `docs/V1.1_AUDIT_CORRECTIONS.md` for per-finding status
(B01/B02/B03/B05/B06/B08 PASS in container; B04/B07 PARTIAL; Poly Haven licence BLOCKED; Windows kit NOT RUN).
G4 is PARTIAL. Next session: run `release_kit/WINDOWS_VALIDATION.md` on the development PC, show
`collision_blocker()` reason in Game, run the rendered B04 test (`BOBBIN_RENDER_TESTS=1`).

## Gate summary

| Gate | Status | What passed (evidence) | Open |
|---|---|---|---|
| G0 Toolchain / backend | PARTIAL | Exact pins with verified commits and recursive submodules (`dependencies/pins.json`, `dependencies/lock.json`, schema-valid); Linux clang 18 build of Diligent/SDL3/Jolt/ozz/meshoptimizer/ImGui (`docs/evidence/v1/linux-*.txt`); MinGW-w64 cross build of the Windows x64 runtime and tools (`mingw-build.txt`); guard cleanup hardening + fake-kernel regression tests; Blender 5.3.0 and 4.5.17 verified (Linux). | MSVC build (`scripts/build_runtime.ps1`), live guard self-tests on Windows, upstream Diligent samples, **D3D11 vs D3D12 bake-off** (`scripts/backend_bakeoff.ps1`), backend ADR-011, Windows driver/adapter record. |
| G1 Golden asset pipeline | PARTIAL (all pipeline checks pass; not promoted while G0 is open) | Final-audit defect fixed: semantic validation for every payload type before activation (`tests/test_semantic_payload.py`); MSH2/COL1/DDS contract (ADR-010) with Python + C++ validators; real Blender GLB export → compile → runtime (WorldBuilder Blender test); meshoptimizer LODs; DirectXTex BC7/BC5 on 12 real CC0 materials (PSNR 37–49 dB, normal error ≤ 2.3°); Jolt shapes from the golden fixture (bounds/support check); coordinates agree Python/C++. | Shading checked visually only on llvmpipe (Vulkan); D3D sampling unverified. |
| G2 Runtime foundation | PARTIAL | Forward PBR renderer, cascaded shadows, instancing, frustum culling, LOD with hysteresis, texture mip residency with retire-overlap accounting, water, debug lines, ImGui diagnostics; 1 km² synthetic city (4,628 placements, ~5.0 M LOD0 triangles); streaming loops: three identical 60 s rapid loops settle at identical memory (51 MiB WS, 36 MiB geometry), 733 evictions, 0 failures (`g2-synthetic-rapid-headless.*`); collision readiness holds the player (AC-06, runtime_tests); one body per cross-cell placement. | GPU frame times, VRAM budget/usage and frame pacing on real hardware; 10/30-minute rendered soaks. |
| G3 WorldBuilder | PARTIAL | Extension 1.0.0 installs from ZIP into isolated profiles in Blender 5.3.0 and 4.5.17 (Linux); publish full/collection, transform-only delta stores 0 new objects, unchanged scene publishes nothing, compiler failure (exit 6), stale parent (exit 4), cancel (exit 5) leave the active revision, rollback, deletion, chunk generation/refusal/loading, interiors export, runtime acknowledgement (`blender-*.txt`). | Windows Blender install and interactive UI review. |
| G4 Real Castlefield | PARTIAL (subsystem checks pass; promotion blocked by G0–G3) | EA LIDAR Composite 2022 DTM/DSM (OGL v3) + Overture 2026-11-18 (ODbL, OSM-derived); provenance gate rejects missing licence/datum (AC-23); tile (0,0) + east neighbour; identical seams and reversed-order generation (AC-19); offline byte-identical rerun; roads, bridges, buildings, canal water with carved beds and exits; H0 = 22.0 m ODN (`docs/CASTLEFIELD_DATA.md`, `geo-*.txt`). | Alignment uses Helmert + fitted shift (OSTN15 grid host blocked); building heights/roofs estimated; Beetham Tower over-extruded; tunnels have no mesh. |
| G5 Interiors | PARTIAL | Fictional two-room warehouse in Castlefield (entrance, interior door, two windows, furniture, collision); route test walks in without a loading screen, opens the door, enters room B, door state survives save/load (`routes/castlefield_interior.*`); portal unit tests: closed door hides only its edge, windows see-but-not-walk, cycle, conservative fallback (`runtime_tests`). | Camera captures of portal decisions on real hardware; explicit unload/reload of the interior while far away. |
| G6 Playable prototype | PARTIAL | Headless routes on real Castlefield: walk/run/jump/land, canal swim + climb-out, enter/drive/exit with unchanged player ID, exits over water refused (AC-09), save with injected short write / disk failure and incompatible-version rejection (AC-12/13); landing tick identical at 30/60/144 FPS (AC-05); identical physics hash with camera collision on/off (AC-03); vehicle mass/torque data-driven, invalid definitions rejected (AC-07/08); ozz-animated original humanoid. | Real keyboard/mouse/gamepad play-testing incl. gamepad disconnect (AC-15); camera wall tests with captures (AC-01/02). |
| G7 Release | PARTIAL | `Engine_V1.0.zip` (Windows x64 MinGW/Vulkan preview binaries, compiled worlds, tools, source, docs, evidence, notices, SHA-256 manifest) and `WorldBuilder_V1.0.zip`. | Clean Windows install test (AC-25), minimum-spec profile (AC-24), MSVC D3D release build. |

## Next on the development PC (in order)

1. `git fetch origin claude/v1-implementation` and check out the branch in `D:\Projects\Aarons Brain\Projects\gameengine\BobbinMill`.
2. In an x64 Developer PowerShell: `./scripts/build_runtime.ps1` (guard self-tests, pinned deps, MSVC build, CTest, tools).
3. `build\windows-runtime\engine\BobbinMill.exe --world worlds\castlefield --backend d3d11` and `--backend d3d12`; then `python -B scripts/run_routes.py --engine build\windows-runtime\engine\BobbinMill.exe`.
4. `./scripts/backend_bakeoff.ps1 -Engine build\windows-runtime\engine\BobbinMill.exe`; record ADR-011 from `benchmarks/results/bakeoff/summary.json`.
5. Install `WorldBuilder_V1.0.zip` in Windows Blender; publish a transform-only change while the engine runs.
6. Clean-profile install test of `Engine_V1.0.zip` (extract to a path with spaces, run `Launch_Game.cmd`).

## Test inventory (all run in the cloud container on the final commit)

- Python: `python3 -B -m unittest discover -s tests` (contract, data audit, interior, revision v1/v2/v3, semantic payloads, guard cleanup, assetc v2, textures, native tools, geo worker, Castlefield cache, synthetic world, warehouse, WorldBuilder services).
- Native: `build/linux/engine/runtime_tests .` (SHA-256, golden fixture + Jolt shape, triangulation, vehicle definitions, character physics at 30/60/144 FPS, vehicle dynamics, saves, animation, portals).
- Routes: `python -B scripts/run_routes.py` (6 Castlefield routes, 38 checks).
- Store validation: `build/linux/engine/bobbin_probe worlds/castlefield/store` and `worlds/synthetic/store`.
- Blender: `tests/blender_smoke.py`, `tests/blender_worldbuilder.py` on 5.3.0 and 4.5.17.

## Dependency lock

DiligentCore v2.5.6, SDL release-3.4.20, JoltPhysics v5.6.0, meshoptimizer v1.3, imgui v1.93.1,
nlohmann/json v3.12.0, ozz-animation 0.17.0, DirectXTex may2026 (+ DirectX-Headers v1.721.2 and
DirectXMath may2026 for non-MSVC builds), stb @6b5799b. Exact commits, submodule commits, tree digests
and build options: `dependencies/lock.json`. CMake ≥ 3.30 is required for the runtime build (ozz).
