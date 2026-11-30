# V1.2 — what to run on the development PC (in order)

Everything below was verified only in the Linux container. Record each result as PASS / FAIL with the log
in `docs/evidence/v1.2/windows/` (the build script writes there).

## 1. Build (W01–W08)
```powershell
git fetch origin claude/epic-franklin-4vhntb
git checkout claude/epic-franklin-4vhntb
. .\scripts\windows\Enter-DevShell.ps1
.\scripts\windows\Test-BuildPrereqs.ps1
./scripts/build_runtime.ps1 -LowMemory
git status   # dependencies/lock.json must be unchanged
```
Expect: prerequisites READY (x64 shell, cl x64, ATL found), every build step exit 0, CTest 4/4 (runtime_tests
262 checks), Python suite OK.

## 2. Castlefield regression + V1.2 routes
```powershell
python -B scripts/fetch_materials.py
python -B geo_worker/assemble.py --world worlds/castlefield
python -B tools/assetc/revision.py worlds/castlefield/store none --source worlds/castlefield/source/manifest.json
python -B scripts/run_routes.py --engine build\windows-runtime\engine\BobbinMill.exe --out docs\evidence\v1.2\windows\routes
```
Expect 7/7 routes (including the new `castlefield_canal_exit`).

## 3. Interactive vehicle and swimming checks (D3D11 and D3D12)
`build\windows-runtime\engine\BobbinMill.exe --world worlds\castlefield --backend d3d11` (then d3d12):
the five checks in `docs/v1.2/GAMEPLAY_DEFECTS.md` "Interactive checks". Screenshots: car at speed (no doubled
wheels), driver inside the cabin, swimmer face-down heading forward.

## 4. WorldBuilder on Windows Blender
Install `dist\WorldBuilder_V1.2.zip` (Blender 4.5 LTS; also try your current Blender), set Engine location,
then follow `docs/v1.2/WORLDBUILDER_V1.2.md`: New World Project → Create Dev Test World → Publish All →
Launch Engine. Then the checks in `docs/v1.2/DEV_TEST_WORLD.md`. Then Vehicle Template → Set As Body/Wheels
with a model of your own → Publish while the engine runs (the car rebuilds in place).

## 5. Character
Author > Humanoid → Publish Character while the engine runs on that world: within a second the character
walks and runs with the starter clips, facing forward. Parent a mesh with Automatic Weights and publish
again: the skinned mesh replaces the bone segments. Try a Mixamo FBX (Map Names → Validate → Publish).

## 6. Backend comparison (still open, ADR-011)
`./scripts/backend_bakeoff.ps1 -Engine build\windows-runtime\engine\BobbinMill.exe` on the same camera path.
