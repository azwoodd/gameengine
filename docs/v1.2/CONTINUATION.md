# Bobbin Mill V1.2 — continuation checkpoint

**Read this first.** Updated continuously during the V1.2 session (2026-11-30, cloud Linux container,
4 cores, no GPU, no Windows, no PowerShell). Authoritative brief: the V1.2 development brief from the user
(saved in summary in `docs/v1.2/BRIEF_SUMMARY.md`).

- Branch: `claude/epic-franklin-4vhntb` (V1.2 development branch; based on V1.1 `c1b7674` of
  `claude/v1-implementation`, which is untouched). `main` is untouched.
- Latest commit: see `git log -1` (this file is updated in the same commit as each milestone).

## Completed
1. Branch established from V1.1 `c1b7674`; dependency pins re-fetched and verified (all 11 OK).
2. Windows corrections W01–W08 (`docs/v1.2/WINDOWS_CORRECTIONS.md`): Renderer D3D include order, ATL check,
   x64 dev-shell helper + detection, build script stderr handling + `-LowMemory`, DirectXMath/Headers
   platform consistency, long paths, lock.json no longer rewritten by verification.

3. Gameplay defects V01–V06, C01 fixed with reproducer tests (`docs/v1.2/GAMEPLAY_DEFECTS.md`):
   runtime_tests 127/0, routes 7/7 (46 assertions, new `castlefield_canal_exit`), Python 149 OK.

4. Phase B WorldBuilder (`docs/v1.2/WORLDBUILDER_V1.2.md`): existing V1 suite re-verified on Blender 4.5.17
   (16/16 incl. real runtime ack); new Author panel — New World Project, Water Body / Water Exit, Vehicle
   Spawn, Create Dev Test World (`docs/v1.2/DEV_TEST_WORLD.md`); water/vehicle features full + delta
   published; validation before publish; `tests/blender_devworld.py` 15/15 incl. 3 runtime routes on the
   Blender-authored world (ramp drive, pond swim, building + stairs). Parked cars now hold the handbrake.
   Unit tests `tests/test_worldbuilder_authoring.py` (8). WorldBuilder version 1.2.0 → `dist/WorldBuilder_V1.2.zip`.

5. Out-of-world recovery (kill plane) with route `devworld_out_of_world`.
6. Phase C vehicle templates (ADR-015): Vehicle Template / Set As Body / Set As Wheels, fitted definition,
   visual assets, compiler reference check, runtime visuals + in-place rebuild on republish;
   `tests/blender_vehicle.py` 7/7 incl. runtime (5/5 visual parts loaded, driven, hot rebuild).
   ADR-016 (Blender-first features), ADR-017 (vehicle stability defaults).

7. Phase D humanoid standard (`docs/v1.2/HUMANOID_STANDARD.md`): 23-bone bobbin_humanoid_v1, validation,
   Mixamo/Rigify name mapping, exact Blender->runtime frame (P conj), clip packing (in place, root speed),
   runtime packages with gait sync; Humanoid / Map Names / Validate / Publish Character operators;
   tests: test_humanoid (8), runtime_tests golden FK, blender_character (7 incl. runtime walk/run).

8. Skinned character meshes (ADR-018): SKM1 export from Publish Character, CPU skinning + dynamic vertex
   buffer, Blender deformation == ours (6e-6 m), lavapipe screenshot. Armature-deformed meshes are no longer
   world placements. Motion research written (`docs/v1.2/MOTION_RESEARCH.md`).

9. Character hot reload; multiple vehicles per world (VehicleSlot; simulation hashes of every existing route
   bit-identical before/after the refactor); dev world has a second parked car (`devworld_two_vehicles`).

10. Road tools: Road From Curve (crowned carriageway, kerbs, pavements; gradient/radius checks; hand edits
    preserved on regeneration) and Conform Terrain To Roads (cut/fill + embankments);
    tests/test_roads.py (4), tests/blender_roads.py 7/7 incl. a runtime drive on the road.

## Current task
Review pass + next increments.

## Remaining (priority order)
1. Road junctions/markings/retaining walls; character textures; retargeting for differently proportioned
   rigs; foot IK.
2. Motion capture prototype (FreeMoCap output -> standard rig) once the user has recordings.
4. Motorcycle/bicycle controller; vehicle doors/lights template parts.

## Windows verification still required
Everything in `docs/v1.2/WINDOWS_CORRECTIONS.md` "Windows re-validation needed".

## Commands to resume (Linux container)
```bash
python3 -B scripts/fetch_deps.py                 # verify pins (no lock rewrite)
python3 -m venv /tmp/venv && /tmp/venv/bin/pip install cmake==3.31.10   # runtime build needs CMake >= 3.30
sudo apt-get install -y libxcursor-dev libxi-dev libxrandr-dev libxss-dev libxtst-dev libxinerama-dev libxfixes-dev libvulkan-dev
cmake --preset linux-runtime && cmake --build build/linux --parallel 2   # policy: at most 2 workers
build/linux/engine/runtime_tests .
python3 -B -m unittest discover -s tests
```
`scripts/guard.py` is Windows-only (Job Objects); on Linux keep builds at 2 workers.
Castlefield store for routes (not in git): `python3 -B scripts/fetch_materials.py`, build tools
(`cmake -S tools/native -B build/tools -G Ninja && cmake --build build/tools --parallel 2`),
`python3 -B geo_worker/assemble.py --world worlds/castlefield`,
`python3 -B tools/assetc/revision.py worlds/castlefield/store none --source worlds/castlefield/source/manifest.json`,
then `python3 -B scripts/run_routes.py --engine build/linux/engine/BobbinMill --out docs/evidence/v1.2/routes`
(always pass `--out`; the default overwrites V1 evidence).

## Uncommitted work / experiments
None at the time of writing. Blender 4.5.17 for tests: download from download.blender.org (sha256 checked),
run tests with isolated BLENDER_USER_* folders (see the test docstrings). The Castlefield geo-generation part
of tests/blender_worldbuilder.py (`--castlefield`) needs the EA LiDAR cache (`data/cache/ea`, not in git): NOT RUN.
