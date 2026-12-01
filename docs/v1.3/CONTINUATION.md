# Bobbin Mill V1.3 — continuation checkpoint

**Read this first.** V1.3 session started 2026-11-30 in a Linux cloud container (4 cores, 15 GB RAM, no GPU, no
Windows). Brief: `docs/v1.3/BRIEF_SUMMARY.md`. Defects: `docs/v1.3/DEFECTS.md`. Research from the user's
TerrainFlow / AssetForge / LAG packages (ideas only, nothing copied): `docs/v1.3/RESEARCH_TERRAINFLOW_ASSETFORGE.md`.

- Branch: `claude/optimistic-knuth-vaxm98` (the V1.3 development branch; the session's designated branch name).
  It was fast-forwarded from `main` (`d8d8ab7`) to V1.2 (`claude/epic-franklin-4vhntb` @ `2af685b`, untouched).
  V1.1 `claude/v1-implementation` untouched. `main` untouched. Latest commit: `git log -1`.

## Done so far (with tests) — see DEFECTS.md for root causes
| Item | Result |
|---|---|
| E01 foot IK Windows failure | root cause (straight-leg reach clamp, 9.998e-5 vs 1e-4) fixed — Linux PASS |
| E02 traffic/pedestrian crash after entering a vehicle | reproduced (SIGSEGV), slot cursor past end, fixed; crash handler (minidump/backtrace) — Linux PASS |
| E03 swimming camera | measured (`--camera-trace`, `scripts/camera_smoothness.py`); camera sank 1.26 m under water when looking up → slides along the surface — Linux PASS, Windows feel to re-check |
| H01 persistent flooded HUD message | typed notices owned by state — Linux PASS |
| A01–A07 external assets | glTF material graph (factors, channels, UV maps, transforms, normal strength), packed/other image extraction, UV bake on export, tangent repair, Prepare Imported Asset + hierarchy collision — Blender 5.3 PASS |
| §10.1 textured library previews | Principled BSDF with the engine's maps; "Show Library Textures" upgrades V1.2 materials — Blender 5.3 PASS |
| P01 publish diagnostics | preflight before textures, error subjects → objects, full errors, Select Affected / Copy Report / Log, publish-log.jsonl — Blender 5.3 PASS |
| M02 layered terrain (ADR-024) | Paint Terrain Layers (grass/soil/gravel/rock from slope, height, roadside; splat per tile, identical shared edges), renderer splat blend with world-space layer UVs; tile seam found and fixed (texc resampling) — Blender 5.3 + lavapipe PASS, D3D NOT RUN |
| M03 material browser (§10.2) + terrain manual overrides | thumbnails, search, categories, user texture libraries, PBR import, variations, replace, merge duplicates, Check Textures — Blender 5.3 PASS |
| G03 §9 geographic blockout | LiDAR heights for imported OSM (identical to chunk generation on 64 real buildings), plinth / level platform + retaining walls, entrance step, ground floor height, bridges/tunnels/railways classified — Blender 5.3 PASS |
| F01 motion capture path | BVH (Blender importer) -> Map Bone Names (CMU) -> animation source -> Motion Clean-up (smooth, foot lock with IK + hip drop, ground, loop) -> Publish Character — Blender 5.3 PASS |
| F02 automatic rigging | Fit Rig to Mesh (landmarks from the silhouette, standard armature, automatic weights + nearest-bone fill) — Blender 5.3 PASS |
| Q01 anti-aliasing | 4x MSAA scene passes (`--msaa`, settings) — lavapipe PASS, D3D NOT RUN |
| P02/P03 performance telemetry | --no-vsync honoured, GPU timing excludes CPU build time, pass timers, state counters, vsync on the HUD, compare_benchmarks.py; 89 vs 176 FPS explained as vsync quantisation pending a Windows measurement — `docs/v1.3/PERFORMANCE.md` |
| R07 presets, M01 UV tools, G01–G04 geographic project | see DEFECTS.md |
| R01–R06 roads + terrain | network planning (joints, capped radii, close junctions, spans), transactional rebuild, Repair/Restore Alignment, profile fit, conform over tiles validated against road triangles — Blender 5.3 PASS |

## Test totals (Linux, last run)
runtime_tests 425/0 · streaming_tests 521/0 · Python 309 (21 skipped; test_osm_heights needs the GIS Python) OK · Castlefield routes 8/8 (V1.2 sim/state hashes identical) ·
traffic+pedestrian drive route PASS (3 configurations) · Blender 5.3.0: worldbuilder, devworld --routes, vehicle --routes,
character --runtime, roads --runtime, osm --runtime, publish_play, assets, road_network, geo (real data), terrain_layers, material_browser, osm_sites (GIS Python), mocap, rig_fit — all exit 0. Castlefield on Vulkan lavapipe
(`xvfb-run`, `VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/lvp_icd.json`, packages `mesa-vulkan-drivers xvfb`) renders.

## Environment set-up used (Linux container)
```bash
git fetch origin claude/epic-franklin-4vhntb             # V1.2 baseline
python3 -B scripts/fetch_deps.py
sudo apt-get update && sudo apt-get install -y libxcursor-dev libxi-dev libxrandr-dev libxss-dev libxtst-dev libxinerama-dev libxfixes-dev libvulkan-dev gdb
python3 -m venv /tmp/venv && /tmp/venv/bin/pip install cmake==3.31.10 numpy shapely rasterio pyproj   # ozz needs CMake >= 3.30
PATH=/tmp/venv/bin:$PATH cmake --preset linux-runtime && cmake --build build/linux --parallel 2
PATH=/tmp/venv/bin:$PATH cmake -S tools/native -B build/tools -G Ninja -DCMAKE_BUILD_TYPE=Release && cmake --build build/tools --parallel 2
python3 -B scripts/fetch_materials.py
/tmp/venv/bin/python -B geo_worker/assemble.py --world worlds/castlefield
/tmp/venv/bin/python -B tools/assetc/revision.py worlds/castlefield/store none --source worlds/castlefield/source/manifest.json --tools-dir build/tools
build/linux/engine/runtime_tests .
/tmp/venv/bin/python -B -m unittest discover -s tests
python3 -B scripts/run_routes.py --engine build/linux/engine/BobbinMill --out /tmp/routes     # always pass --out
build/linux/engine/BobbinMill --world worlds/castlefield --headless --virtual-fps 60 --duration 101 --traffic 12 --pedestrians 16 --script tests/routes_traffic/castlefield_traffic_drive.json --report /tmp/td.json
```
Blender 5.3.0 (the user's version): `https://download.blender.org/release/Blender5.3/blender-5.3.0-linux-x64.tar.xz`,
sha256 `dacb8264197a3f7fda6001285a5a506fc97ee943881261c2c3bd63c882f22e05` (verified), unpacked at `/opt/blender`.

## Next (priority order)
Done: presets (R07, dimensions provisional), UV tools (M01), layered terrain (M02), material browser (M03),
geographic project (G01-G04).
1. Phase F remainder (motorcycles/bicycles exist since V1.2): reference human (MPFB2/MakeHuman CC0
   assets - verify licences), motion database / motion matching (docs/v1.2/MOTION_RESEARCH.md). Rendering: contact
   shadows/AO, exposure review on real GPU captures.
2. Packages: `release/V1.3/Engine_V1.3.zip` = source archive of the branch head (`git archive`; the user builds with
   MSVC - no Windows binaries are produced here), `release/V1.3/WorldBuilder_V1.3.zip` = `dist/` add-on, SHA256SUMS.
   Rebuild them after every commit that should ship (`release/` is not committed).

## Windows verification needed (user's PC)
See `docs/v1.3/WINDOWS_TEST_PLAN.md` (to be written). Minimum: rebuild engine + native tools (texc is now version 2,
so texture caches recompile once), run `runtime_tests` (expect 0 failures, foot IK prints 0.000e+00), Castlefield with
`--traffic 12 --pedestrians 16`: enter the hatchback and drive (no crash), flood a car and leave it (message clears).

## Uncommitted work / experiments
None after the latest commit.
