# Bobbin Mill V1.2 — continuation checkpoint

**Read this first.** Written during the V1.2 session (2026-11-30) in a Linux cloud container (4 cores, no GPU,
no Windows, no PowerShell, Blender 4.5.17 LTS downloaded for background tests). The user's brief is
summarised in `docs/v1.2/BRIEF_SUMMARY.md`; their end goal: a RAGE-like open-world runtime with a
beginner-friendly Blender pipeline for stunning real-world-scale maps.

- Branch: `claude/epic-franklin-4vhntb` (V1.2). Based on V1.1 `c1b7674` (`claude/v1-implementation`,
  untouched). `main` untouched. Latest commit: `git log -1`.
- Status table: top of `docs/IMPLEMENTATION_STATUS.md`. Decisions: `docs/decisions/REGISTER.md` (ADR-015..018).

## What V1.2 delivered (all with tests; evidence in `docs/evidence/v1.2/`)

| # | Item | Doc | Tests |
|---|---|---|---|
| 1 | Windows build corrections W01–W08 (D3D include order, ATL check, x64 dev shell, stderr-safe build script with `-LowMemory`, DirectXMath/Headers platform rule, long paths, lock not rewritten) | `WINDOWS_CORRECTIONS.md` | W07 in container; rest need the PC |
| 2 | Gameplay defects V01–V06, C01 (wheels/driver interpolation, rollover geometry + recovery, roof, water, trapped exits, backwards swimming) | `GAMEPLAY_DEFECTS.md` | runtime_tests reproducers, routes incl. `castlefield_canal_exit` |
| 3 | Out-of-world recovery (kill plane) | — | `devworld_out_of_world` |
| 4 | WorldBuilder Blender-first authoring: New World, Water Body/Exit, Vehicle Spawn, Create Dev Test World | `WORLDBUILDER_V1.2.md`, `DEV_TEST_WORLD.md` | `blender_devworld.py` (5 runtime routes), `test_worldbuilder_authoring.py` |
| 5 | Vehicle templates with your own body/wheel models (fitted definition, visual assets, hot rebuild) | ADR-015 | `blender_vehicle.py` |
| 6 | Multiple vehicles per world (all features spawn; nearest is entered) | — | `devworld_two_vehicles`; route hashes bit-identical before/after |
| 7 | Humanoid standard skeleton, Mixamo/Rigify mapping, clip export (in place + gait speed), runtime character packages with hot reload | `HUMANOID_STANDARD.md` | `test_humanoid.py`, runtime_tests golden FK, `blender_character.py`, `test_character_hot_reload.py` |
| 8 | Skinned character meshes (SKM1, CPU skinning) with image textures (base/normal/ORM via bobbin_texc) | ADR-018 | runtime_tests, `blender_character.py` (Blender deform == ours, 6e-6 m) |
| 9 | Road tools: Road From Curve (crown, kerbs, pavements, markings; edits preserved), Conform Terrain | `WORLDBUILDER_V1.2.md` | `test_roads.py`, `blender_roads.py` (runtime drive) |
| 10 | Motion capture / motion matching research and plan (licences checked) | `MOTION_RESEARCH.md` | — |
| 13 | Shared animation library: retargeting between differently proportioned standard rigs (Animation source) | `HUMANOID_STANDARD.md` | test_humanoid Retarget, blender_character |
| 12 | Foot IK (two-bone legs onto ray-cast ground, pelvis lowering, smoothing, feet tilted to the ground normal up to 30 deg; procedural and authored skeletons) | `HUMANOID_STANDARD.md` | runtime_tests foot IK |
| 14 | Publish & Play (publish, then start the engine; hot reload if it is already running; nothing starts on problems) | `WORLDBUILDER_V1.2.md` §4 | `blender_publish_play.py` (real runtime, headless) |
| 15 | Junctions: kerb returns, corner pavements, give-way lines; angle-aware junction radius; Conform Terrain uses each road's width, junction surfaces, a slab-depth margin and refines coarse terrain (fixes ground showing through roads) | `WORLDBUILDER_V1.2.md` | `test_roads.py` JunctionLayout/ConformWide…, `blender_osm.py` (ray-cast: no poke-through) |
| 16 | Real-World Block From OSM (one step: origin from the data, terrain, import, roads + junctions, conform, spawn; GB only) | `WORLDBUILDER_V1.2.md` | `blender_osm.py` (Publish & Play + runtime walk from the generated spawn) |
| 17 | Procedural OSM buildings: storeys, recessed windows, door, gabled/hipped/pyramidal/flat roofs from tags (`services/buildings.py`); the OSM block also parks a car by the kerb (the engine's default car sits at a fixed offset that can block the pavement — kept for Castlefield route compatibility) | `WORLDBUILDER_V1.2.md` | `test_buildings.py`, `blender_osm.py` |
| 18 | Ambient traffic (ADR-019): lane graph from road features, AI cars as vehicle slots (pure pursuit, speed control, keep distance, mutual-wait tie-break, despawn out of sight); `--traffic N`; WorldBuilder publishes road curves as road features and passes its Traffic preference | ADR-019, `WORLDBUILDER_V1.2.md` | runtime_tests traffic, `tests/routes_traffic/castlefield_traffic.json` (run with `--traffic 12 --virtual-fps 60`, not by run_routes.py), `blender_osm.py` |
| 19 | Street furniture from Road From Curve: lamp posts + street trees on 4 shared meshes (new constant library material `foliage`), clear of junctions/buildings, stable IDs, hand-moved pieces kept | `WORLDBUILDER_V1.2.md` | `test_roads.py` StreetFurniture, `blender_roads.py` |
| 20 | Ambient pedestrians (ADR-020): walk lines behind the kerbs + footways, kinematic walkers with their own animator and clothing palettes, wait for player/cars; cars yield; `--pedestrians N` + WorldBuilder preference | ADR-020 | runtime_tests walk network, `blender_osm.py` |
| 21 | Retargeting across different rest poses (T-pose animation on an A-pose rig and the reverse): per-bone rest-direction alignment | `HUMANOID_STANDARD.md` | test_humanoid `test_t_pose_animation_on_a_pose_rig`, blender_character |
| 22 | Motorcycles: `"controller": "motorcycle"` (Jolt MotorcycleController: caster, lean, upright at rest, no reverse), `data/vehicles/motorbike.json` + `bicycle.json` (lean spring/damping data-driven), placeholder bike body, two-wheeled WorldBuilder templates | `WORLDBUILDER_V1.2.md` | runtime_tests motorcycle, test_worldbuilder_authoring motorcycle template, `blender_devworld.py --routes` (ride/lean/stop/dismount) |
| 23 | Night lighting: optional material `emissive` (ADR-021, schema additive), night factor in the renderer, `lamp_glow` lanterns + `window_lit` windows, street-lamp point lights + car headlight spots (32 nearest, unshadowed), emissive head/tail lamps on placeholder cars/bikes; traffic junction connector curves, lost-car re-acquire, walkers yield only to moving vehicles | ADR-021, ADR-019 | test_buildings LitWindows, runtime_tests traffic (connectors), blender_osm |
| 11 | Import OSM (buildings + road curves in the National Grid frame, ODbL provenance), Roads From Curves (rounded corners), automatic junctions | `WORLDBUILDER_V1.2.md` | `test_osm.py`, `blender_osm.py` (runtime walk) |

Rendered evidence (software Vulkan, not D3D): `skinned-character-devworld-vulkan-lavapipe.png`,
`road-from-curve-conformed-terrain-vulkan-lavapipe.png`.

## Test totals (Linux, last full run)
runtime_tests 421/0 · Python 200+ OK (19 skipped) · Castlefield routes 7/7 (46 checks; simulation hashes identical to
`docs/evidence/v1.2/routes/`) · Castlefield traffic route (`tests/routes_traffic/castlefield_traffic.json`, run by
hand with `--traffic 12 --virtual-fps 60 --duration 121`) · Blender 4.5.17: worldbuilder, devworld (--routes), vehicle
(--routes), character (--runtime), roads (--runtime), osm (--runtime), publish_play — all exit 0.

## Not done / known limitations (priority order for the next agent)
1. **Windows**: nothing in V1.2 has run on Windows/D3D. Follow `WINDOWS_TEST_PLAN.md` first.
2. Engine_V1.2.zip not built (reference build is MSVC on the PC; see status table). WorldBuilder_V1.2.zip is
   built by `scripts/package_worldbuilder.py` (`dist/`, git-ignored).
3. Roads: pedestrian crossings, dropped kerbs, roundabouts, retaining walls, bridges/tunnels from curves,
   multiple splines per curve. Junction patch is a fan from the centre: very uneven arm heights give a
   faceted surface (fine for normal gradients).
4. Characters: GPU skinning
   for crowds, reference human (MPFB2/MakeHuman CC0 assets — licence to verify per asset).
5. Motion capture prototype (needs the user's recordings; FreeMoCap is AGPL → separate tool only).
6. Vehicles: riding/pedalling poses for bikes, doors parts, traffic lights at junctions. Traffic: lights/priority at junctions (only
   keep-distance + mutual-wait tie-break now), lane changes, multi-lane roads, varied car models/colours,
   pedestrians.
7. Rendering quality (needs a GPU + reference assets): shadowed local lights, tail-light glow on authored car bodies,
   exposure/tone mapping review, AO, reflections. D3D11/D3D12 shader compile of the V1.2 emissive + point
   light code NOT RUN (Vulkan/lavapipe only).
8. Poly Haven licence page verification still BLOCKED (proxy).
9. `recover()` does not search for free space; buoyancy is a single box.

## Commands to resume (Linux container)
```bash
python3 -B scripts/fetch_deps.py                                   # verify pins (lock unchanged)
python3 -m venv /tmp/venv && /tmp/venv/bin/pip install cmake==3.31.10 numpy shapely rasterio pyproj
sudo apt-get install -y libxcursor-dev libxi-dev libxrandr-dev libxss-dev libxtst-dev libxinerama-dev libxfixes-dev libvulkan-dev
cmake --preset linux-runtime && cmake --build build/linux --parallel 2   # policy: at most 2 workers
build/linux/engine/runtime_tests .
python3 -B -m unittest discover -s tests
```
`scripts/guard.py` is Windows-only; on Linux keep builds at 2 workers.

Castlefield store (not in git): `python3 -B scripts/fetch_materials.py`; native tools
(`cmake -S tools/native -B build/tools -G Ninja && cmake --build build/tools --parallel 2`);
`python3 -B geo_worker/assemble.py --world worlds/castlefield`;
`python3 -B tools/assetc/revision.py worlds/castlefield/store none --source worlds/castlefield/source/manifest.json`;
`python3 -B scripts/run_routes.py --engine build/linux/engine/BobbinMill --out docs/evidence/v1.2/routes`
(always pass `--out`; the default overwrites the V1 evidence).

Software-rendered screenshots of a world with traffic take minutes (lavapipe: ~100 frames of the OSM block in
~4.5 min); keep `--duration` short.

Blender tests: download Blender 4.5.17 LTS (sha256 from download.blender.org), build the ZIP with
`python3 scripts/package_worldbuilder.py --blender <blender>`, then for each of `tests/blender_{worldbuilder,
devworld,vehicle,character,roads,osm,publish_play}.py` run in an isolated profile (see each docstring), e.g.
`BLENDER_USER_CONFIG=/tmp/i/c BLENDER_USER_SCRIPTS=/tmp/i/s BLENDER_USER_EXTENSIONS=/tmp/i/e blender --background
--factory-startup --python-exit-code 1 --python tests/blender_roads.py -- --zip dist/WorldBuilder_V1.2.zip --runtime`.
The `--castlefield` part of `blender_worldbuilder.py` needs the EA LiDAR cache (`data/cache/ea`): NOT RUN.

Traffic: `build/linux/engine/BobbinMill --world W --headless --virtual-fps 60 --duration 121 --traffic 12 --script
tests/routes_traffic/castlefield_traffic.json --report out` (the report's `final.traffic.detail` lists every AI car:
lane, position, speed, vmax, gap and blocker, stuck timers - start there when traffic misbehaves).

Screenshots: `VK_ICD_FILENAMES=/opt/lavapipe/lvp_icd.json xvfb-run -s "-screen 0 1280x720x24"
build/linux/engine/BobbinMill --world W --backend vulkan --virtual-fps 10 --duration 1.5 --camera X Y Z YAW PITCH
--screenshot out.png` (runtime axes; yaw 0 = north/-Z, positive counter-clockwise).

## Uncommitted work / experiments
None.
