# Bobbin Mill V1.3 — continuation checkpoint

**Read this first.** V1.3 session started 2026-11-30 in a Linux cloud container (4 cores, 15 GB RAM, no GPU, no
Windows). Brief: `docs/v1.3/BRIEF_SUMMARY.md`. Defects: `docs/v1.3/DEFECTS.md`. Research from the user's
TerrainFlow / AssetForge / LAG packages (ideas only, nothing copied): `docs/v1.3/RESEARCH_TERRAINFLOW_ASSETFORGE.md`.

- Branch: `claude/optimistic-knuth-vaxm98` (the V1.3 development branch; the session's designated branch name).
  It was fast-forwarded from `main` (`d8d8ab7`) to V1.2 (`claude/epic-franklin-4vhntb` @ `2af685b`, untouched).
  V1.1 `claude/v1-implementation` untouched. `main` untouched. Latest commit: `git log -1`.

## Done so far (with tests)
| Item | Result |
|---|---|
| E01 foot IK Windows failure | root cause found and fixed (DEFECTS.md) — Linux PASS |
| E02 traffic/pedestrian crash after entering a vehicle | reproduced (SIGSEGV), root cause found and fixed, crash handler added — Linux PASS |
| H01 persistent flooded HUD message | fixed, route assertions — Linux PASS |
| A01–A06 external asset material/UV/tangent pipeline | material graph analyser, packed/other-format image extraction, UV bake on export, tangent repair, channel selection in texc v2 — unit tests PASS, Blender 5.3 run pending |

## Test totals (Linux, last run)
runtime_tests 425/0 · Python 215 OK (6 skipped) · Castlefield routes 7/7 (49 assertions; sim/state hashes identical to
`docs/evidence/v1.2/routes/`) · traffic+pedestrian drive route (new) PASS in 3 configurations · V1.2 traffic route PASS.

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
1. Blender 5.3 end-to-end test of the asset pipeline (packed GLB, multi-UV, factors, tangents) + Prepare Imported Asset.
2. E03 swimming camera stutter: measure camera motion per frame (not average FPS).
3. Textured Blender previews for library materials; publish diagnostics (full errors, object mapping, persistent log).
4. Roads (Phase C), geographic workflow (Phase D), terrain materials (Phase E).

## Windows verification needed (user's PC)
See `docs/v1.3/WINDOWS_TEST_PLAN.md` (to be written). Minimum: rebuild engine + native tools (texc is now version 2,
so texture caches recompile once), run `runtime_tests` (expect 0 failures, foot IK prints 0.000e+00), Castlefield with
`--traffic 12 --pedestrians 16`: enter the hatchback and drive (no crash), flood a car and leave it (message clears).

## Uncommitted work / experiments
None after the latest commit.
