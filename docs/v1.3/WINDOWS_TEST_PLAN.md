# V1.3 — what to run on the development PC (in order)

Everything in V1.3 was verified only in the Linux container (clang, headless/Vulkan, Blender 5.3.0 Linux). Nothing
has run on Windows, D3D11 or D3D12. Record each step as PASS / FAILED / BLOCKED with logs in
`docs/evidence/v1.3/windows/`. Keep your V1.2 install (`D:\Projects\Aarons Brain\Projects\gameengine\BobbinMill-V1.2`)
untouched: check V1.3 out into a **new folder** and back up your worlds first (`MIGRATION.md`).

## 1. Build engine + native tools (x64 VS Developer PowerShell)
```powershell
git clone https://github.com/azwoodd/gameengine BobbinMill-V1.3
cd BobbinMill-V1.3
git checkout claude/optimistic-knuth-vaxm98
. .\scripts\windows\Enter-DevShell.ps1
.\scripts\windows\Test-BuildPrereqs.ps1
./scripts/build_runtime.ps1 -LowMemory
```
New in V1.3: `bobbin_texc` is version 2 (channel selection, normal strength); the engine links `dbghelp` (crash
minidumps). Expect every step exit 0, CTest pass.

## 2. Foot IK (defect E01)
```powershell
build\windows-runtime\engine\runtime_tests.exe .
```
Expect `0 failures` (V1.2: 420/421). The output must show `untouched right foot moved 0.000e+00 m` for both the
procedural and authored skeletons and `2 mm step on the idle leg moved the foot +0.00200 m`.

## 3. Routes (Castlefield regression, HUD H01, swim camera E03)
```powershell
python -B scripts/fetch_materials.py
python -B geo_worker/assemble.py --world worlds/castlefield
python -B tools/assetc/revision.py worlds/castlefield/store none --source worlds/castlefield/source/manifest.json
python -B scripts/run_routes.py --engine build\windows-runtime\engine\BobbinMill.exe --out docs\evidence\v1.3\windows\routes
```
Expect 8/8 routes (new: `castlefield_swim_camera`; `castlefield_canal_exit` now also checks that the flooded message
clears).

## 4. Traffic + pedestrians crash (defect E02)
```powershell
build\windows-runtime\engine\BobbinMill.exe --world worlds\castlefield --headless --virtual-fps 60 --duration 101 --traffic 12 --pedestrians 16 --script tests\routes_traffic\castlefield_traffic_drive.json --report docs\evidence\v1.3\windows\traffic_drive
```
Expect exit 0 and 11 PASS lines (V1.2 crashed right after `player entered vehicle 'hatchback'`). Then
interactively (D3D11, then D3D12): `BobbinMill.exe --world worlds\castlefield --traffic 12 --pedestrians 16`, enter the
hatchback, drive among the AI cars for a few minutes, leave and re-enter. If anything crashes, the log now ends with a
`crash:` line and `BobbinMill-crash-<time>.dmp` appears next to the log (or in `crashdumps\` beside the exe): send both.

## 5. HUD (H01) and swimming camera (E03)
Drive into the canal until `Engine flooded`, press E, swim to the bank, walk into a building: the message must be
gone the moment you leave the car. While swimming, look around and up with the mouse: the camera must stay above
the water. To measure smoothness on your PC (frame pacing and mouse input are what Linux could not test):
```powershell
build\windows-runtime\engine\BobbinMill.exe --world worlds\castlefield --camera-trace swim.csv
python -B scripts\camera_smoothness.py swim.csv --by-state
```
Swim and look around for ~30 s, then walk and look around the same way. Compare the `swim` and `walk` lines:
frame interval p95/p99, view step std, jerk. Send the output if swimming still feels worse.

## 6. WorldBuilder V1.3 on Blender 5.3 (your version)
Build `dist\WorldBuilder_V1.3.zip` (`python scripts\package_worldbuilder.py --blender "<path to blender.exe>"`), remove
WorldBuilder 1.2 in Blender, install 1.3 from disk, set Engine location to the V1.3 folder. **Open a copy of your
.blend files**, not the originals (MIGRATION.md). Then, following `WORLDBUILDER_V1.3.md`:
1. *Show Library Textures* — brick/asphalt/etc. now show their real textures in Material Preview.
2. *Fit Real-World UVs* on a brick wall — bricks at real size and upright, same in the engine after Publish.
3. Re-import the Sketchfab building (glTF from Sketchfab). Select its root → *Inspect* → *Prepare* → *Validate
   Materials* → *Publish & Play*. Expect: no packed-image / metallic-node / UV-attribute / tangent errors and no manual
   scripts. Compare its look with Blender (a known cause of the lighter brick — roughness scaled by 0.4 — is fixed;
   other differences, e.g. lighting/exposure, are still to be investigated: tell us what still differs).
4. Make a publish fail on purpose (e.g. delete a texture file): the panel shows the full error, *Select Affected*
   selects the object, *Copy Report* copies a report, *Log* opens `source\worldbuilder\` (publish-log.jsonl).

## 7. Roads on the Manchester world (copy of `worlds\Manchester.blend`)
1. Select all road curves → *Roads From Curves*. Expect no junctions at way splits along Deansgate, no missing road
   sections, refused roads listed with a hint (e.g. OSM ids 1001870153 / 1001870152 if still too tight).
2. Select a refused curve → *Repair Alignment* (Max offset 2 m, Max gradient 10 %) → it reports how far it moved; then
   *Rebuild All*. *Restore* puts the surveyed points back.
3. Select the terrain tiles → *Conform Terrain (selected tiles)*. Expect "no terrain above any road surface" for every
   tile (it checks the actual triangles); report any remaining points it lists.
4. Try *Street type* presets (Residential + Left kerb Double yellow, Dual carriageway) and *Marking Range*. The marking
   dimensions are provisional (`data\road_markings_uk.json`): compare them with the Traffic Signs Manual Chapter 5.

## 8. Performance (89 vs 176 FPS; defects P02, P03)
1. Confirm your display refresh rate, then run Castlefield with default settings.
   * The HUD now reads `FPS (vsync)  CPU ms  GPU ms`. With vsync on, the FPS should sit at the refresh rate.
2. Run the controlled comparison in `docs/v1.3/PERFORMANCE.md`:
   * same camera (`--camera X Y Z YAW PITCH`), `--no-vsync`, `--msaa 1`, 1920x1080, D3D11 then D3D12;
   * once with the Sketchfab building and once without.
3. Compare the two reports and send the output and the reports:
   ```powershell
   python -B scripts\compare_benchmarks.py bench\without.json bench\with.json
   ```
4. Check the GPU-timing fix: in F1 diagnostics, "GPU frame" should now be close to the sum of the three passes and
   **below** the frame interval when the frame is CPU-bound or vsync-paced. Before the fix it tracked the frame time
   on D3D11.

## 9. Anti-aliasing (Q01)
`--msaa 1` and `--msaa 4` on the same camera: edges of kerbs, roofs and window frames must be smooth at 4.
* D3D11 and D3D12 have not been tested. If either fails to start or draws black, run with `--msaa 1` and send the log.

## 10. Layered terrain, material browser, geographic blockout (M02, M03, G03) in Blender 5.3
1. *Paint Terrain Layers* on two neighbouring test-world tiles, then Publish & Play.
   * Expect grass / soil on banks / gravel along roads / rock on steep ground, and no seam between tiles.
   * The terrain shader has run on Vulkan only: check D3D11 and D3D12.
2. *Material Browser*:
   * add a folder of your own PBR textures in Preferences, *Rescan*, assign one to selected faces;
   * *Duplicate as Variation*, *Check Textures*, Publish.
3. On a **copy** of `worlds\Manchester.blend`, *Import OSM* with *Heights: OSM + LiDAR* and *Level platform +
   retaining walls* on the selected terrain, then *Conform Terrain*.
   * Expect buildings standing on level platforms with retaining walls on slopes, LiDAR heights on untagged
     buildings (`height_source`), and bridges and railways in their own collections.

## 11. Characters: automatic rigging and motion capture (F01, F02) in Blender 5.3
1. Import a humanoid model (facing -Y, metres, T- or A-pose, legs apart), select it, then *Fit Rig to Mesh*.
   * Check the joints and Weight Paint, then *Publish Character* and walk with it in the engine.
   * The tool has only been tried on a synthetic block figure: tell us where the joints land on your model.
2. *File › Import › Motion Capture (.bvh)* (a CMU-style BVH, or FreeMoCap output exported as BVH), then
   *Map Bone Names*.
   * Set the imported rig as your character's *Animation source* and name its action `walk`.
   * Click the clean-up button next to the action (*Motion Clean-up*), then *Publish Character*.
   * The report lists foot plants and sliding before/after. In the engine, the feet should no longer skate.
