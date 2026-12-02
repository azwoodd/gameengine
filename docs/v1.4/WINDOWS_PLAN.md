# V1.4: Windows build and validation plan

**What has and has not been run.** V1.4 was verified only in the Linux container: clang, Blender 5.3.0 for
Linux, and Vulkan through Mesa lavapipe (a CPU rasteriser). **Nothing has run on Windows, D3D11, D3D12 or a real
GPU.** The checks below are the ones that need your PC. Record each one as PASS, FAILED or BLOCKED, with its logs,
in `docs/evidence/v1.4/windows/`. `scripts\windows\Collect-Evidence.ps1` gathers the system information and logs.

**Protect your existing installs and worlds.**

- Leave your V1.2 and V1.3 installs untouched.
- Check V1.4 out into a **new folder**.
- Back up your worlds first: `worlds\TestWorld.blend`, `test_island`, `Manchester.blend` and `Manchester`.
- Open **copies** of your `.blend` files, never the originals (see `MIGRATION.md`).

## 1. Build the engine and native tools

Run these in an x64 VS Developer PowerShell:

```powershell
git clone https://github.com/azwoodd/gameengine BobbinMill-V1.4
cd BobbinMill-V1.4
git checkout claude/bobbin-v1.4
. .\scripts\windows\Enter-DevShell.ps1
.\scripts\windows\Test-BuildPrereqs.ps1
./scripts/build_runtime.ps1 -LowMemory
python -B -m unittest discover -s tests -v
build\windows-runtime\engine\runtime_tests.exe .
build\windows-runtime\engine\streaming_tests.exe .
```

**Expected results:**

- Every step exits with code 0.
- The Python suite reports OK; it had 436 tests on Linux, 4 of them skipped.
- `runtime_tests` reports 425 passed and 0 failed.
- `streaming_tests` reports 536 passed and 0 failed. This includes "V1.4 T.7 surface variation", the new
  `g_Var` constant buffer.
- Keep the build within the existing limits: 2 build workers, and `-LowMemory`.

## 2. WorldBuilder 1.4 in Blender

Build the add-on:

```powershell
python scripts\package_worldbuilder.py --blender "<path to blender.exe>"
```

Install `dist\WorldBuilder_V1.4.zip` as a new extension, and set **Engine location** to the V1.4 folder.

Then run the automated Blender suites with your Blender in an isolated profile. Each test refuses to run without
one:

```powershell
$env:BLENDER_USER_CONFIG="$env:TEMP\wb14\config"; $env:BLENDER_USER_SCRIPTS="$env:TEMP\wb14\scripts"; $env:BLENDER_USER_EXTENSIONS="$env:TEMP\wb14\ext"
foreach ($t in "smoke","worldbuilder","identity","roads","road_network","road_transition","railway","viaduct","canal_wall","infrastructure","proving_ground","dds_import","road_variation","import_normals","chunk_manager","project_area","material_browser","crossover","bridges","road_features","decals","building_replace") {
  & "<path to blender.exe>" --background --factory-startup --python-exit-code 1 --python "tests\blender_$t.py" -- --zip dist\WorldBuilder_V1.4.zip *> "docs\evidence\v1.4\windows\blender_$t.log"
  "$t exit $LASTEXITCODE"
}
```

**Expected results:**

- Every suite exits 0, and its log ends with `... test complete on Blender <version>`.
- `chunk_manager` also needs `--gis-python <your GIS python>`.
- Clear the three profile folders between runs.

**About Blender versions.** Blender 5.3 on Linux is the only version tested. If your Blender version is different,
record it; a pass there is new evidence, not a repeat.

## 3. Windows-specific behaviour

1. **Unicode (U01).**
   - Generate a project whose area has names with a curly apostrophe (`’`) and non-Latin characters.
   - The Geo / Chunks panel must list every chunk.
   - Run **Repair Text Encoding** on a copy of your old `Castlefield_Full`. It should report the cp1252 files it
     converted and keep `*.cp1252.bak`.
2. **Acquisition (G05).**
   - Run **Check Dependencies**, then **Acquire Data**, for a new project with no PowerShell steps.
   - Send the acquisition log if any step needs manual work.
3. **36 chunks (B01).**
   - On a copy of `Castlefield_Full`, select all chunks and run **Batch Generate**.
   - Pause, cancel and resume it once.
   - Unload half the chunks and publish (it must be a delta), then reload them.
   - Expected: 36 chunks generated in bounded batches, unloaded edits kept, and FULL refused while chunks are
     parked.

## 4. D3D11 and D3D12 rendering of the evidence worlds

Each Linux evidence image in `docs/evidence/v1.4/` was rendered from a world that a Blender test creates with
`--keep DIR`.

1. Recreate each world on Windows with the same test.
2. Render the same `--camera` view with `--backend d3d11` and with `--backend d3d12`.
3. Compare each render with the lavapipe image.

The commands and cameras are listed in each doc's Evidence section (`CANAL_WALLS.md`, `ROAD_TRANSITIONS.md`,
`RAILWAYS.md`, `VIADUCTS.md`, `BRIDGES.md`, `ROAD_FEATURES.md`, `RENDERING.md`, `PROVING_GROUND.md`,
`TEXTURE_IMPORT.md`). For example:

```powershell
build\windows-runtime\engine\BobbinMill.exe --world C:\tmp\canal_world --backend d3d11 --width 800 --height 450 --camera 4.5 3.2 -2 25 -14 --time 14 --virtual-fps 30 --screenshot docs\evidence\v1.4\windows\canal_wall_towpath_d3d11.png --screenshot-at 2 --duration 3
```

**What to check:**

- the same geometry;
- the same material scale: brick 0.9 m and road 4 m per repeat;
- the road surface variation is visible but subtle;
- no black or missing materials.

**New in the refresh (E01): check these on both D3D backends.**

- `--wetness 0` and `--wetness 1` on the road world: porous surfaces darken, sheen appears, puddles stay
  in place as the camera moves.
- `--shadow-blend 0` and `1` while walking through a cascade boundary: with blending on, the shadow edge should not
  pop.
- The canal water at a low grazing angle: lavapipe shows a faint straight line that is not a join between
  bodies. Report whether a real GPU shows it.
- The decal world (`blender_decals.py --keep`): the stain sits on the surface with no flicker.
- DXT5nm and BC5 normals (`blender_dds_import.py --keep`): the lighting matches the RGB normal version.

If D3D12 fails, send the log. The renderer's DirectX shaders compile on Windows only.

## 5. Performance on a real GPU

Follow `docs/v1.4/PERFORMANCE.md` § "Controlled measurement on your PC":

- vsync off;
- 1920 × 1080;
- D3D11, then D3D12;
- the instancing scene (the railway world) and the 1 km scaling views.

Read **GPU ms** and **CPU ms**, not FPS, and send the `--report` JSON files.

Also measure the road surface variation cost (T04): run the same road view with surface variation on (a varied
library material) and off, then compare the two reports with `scripts\compare_benchmarks.py`.

## 6. Visual approval (yours, not automated)

Create the **Proving Ground** and publish it. In each built bay, compare the generated railway, turnout, viaduct,
canal and road transitions with real Castlefield photographs.

The automated checks cover only dimensions, connections and material scale. Artistic approval is yours, and
nothing in V1.4 is marked production-ready on your behalf.
