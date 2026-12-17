# Free World on Asye | 14 December 2026

Work from C:/Users/Work/.codex/worktrees/worldforge/gameengine on worldforge/main. Launch scripts/worldforge/play_survival.cmd. Keep the inherited local changes and untracked files. No commit or publication. The Windows target BobbinMill builds FreeWorld.exe with a compatibility copy for legacy checks. The original supplied PNGs live under scripts/worldforge/brand. The atlas uses both in atlas_art.py. Preserve legacy world IDs and paths.

## Play

- Move with WASD. Hold left Shift to sprint, left Ctrl to crouch or left Alt to go prone. Space jumps on land or in water. Move forward and jump against a low ledge. Water depth comes from the rendered expedition lake grid and terrain, including the physics mesh. Check other biomes and narrow shores before extending it to streams.
- Press F near a lodged stem with rope, axe or saw to work on it. Use slot 9 and left click to pull or slot 2 to saw. Cutting across a knot is blocked. Cutting clear of knots keeps the ties on the corresponding pieces. The axe can remove the supporting tree. Direct additional axe strokes into the wedged butt remain open.
- Take tools with F at the rack. G opens the rack, then R returns issued tools together. One of each belt tool and rope rides outside pack capacity. Open a chest with F. A/D switch sides, arrows or wheel select, E moves one, H half, R a stack. Transfers are checked against capacity. No drag and drop.
- Carry a piece and press B. R switches post and beam. Wheel turns 3 degrees per click or twists an upright. Shift and wheel tilt. C rolls. Page Up and Page Down adjust height by 5 cm. Arrows nudge. F cycles fastening choices and left click places. Unsupported pieces get 60 seconds of simulation time. Add support then aim with hammer or rope and press F. A balanced loose post can stay upright after the timer until pushed. Walking or a running animal can dislodge it. No wind or door impulses yet. Collapse releases loose stock, with no continuous tipping animation.
- Use empty hands near a wolf and F with raw meat for a companion. Limit two. New discovered camps use tents. Existing saved cabins are retained. Companions follow, with no training commands.
- Default expedition frame cap is 60, dropping to 30 paused or unfocused and 10 minimized. Explicit vsync options override it. A utilization percentage alone does not measure stutter. Check GPU frame times at the user's resolution.

## Source and assets

- engine/app/Expedition*.cpp covers controls, art, UI, audio triggers, camp geometry and wildlife. engine/forge/gameplay/{Field,FieldState,FieldLife,Framing,Wildlife,Items}.cpp covers simulation and persistence. New journal actions Position, Secure and Befriend require the updated executable. Keep backup copies before testing older builds on a new save.
- engine/app/WorldForgeNature.cpp, WorldForgeRuntime.cpp, engine/gameplay/{Water,Character,Input,Game}.cpp, engine/render/Shaders.hpp and engine/app/main.cpp cover depths, movement, moon occlusion and pacing. Water research compared [Wicked Engine's FFT ocean](https://github.com/turanszkij/WickedEngine/blob/master/WickedEngine/wiOcean.cpp) and [Crest](https://github.com/wave-harmonic/crest). Keep the native surface for inland water. Next add depth colour, shore foam, local ripples and reflection checks. Neither external renderer is integrated.
- [Audio files and clip names](FREE_WORLD_AUDIO.md). engine/app/FieldAudio.cpp uses existing stb_vorbis and SDL3. The twelve CC0 footsteps are installed outside Git under D:/WorldForge/assets/sfx-v1. Axe and saw use separately shaped noise until recordings are supplied. Listen to balance on speakers.
- [Grab3D potatoes](https://grab3d.com/models/food/potato/) CC0. scripts/worldforge/food_pack.py imports the original GLB into D:/WorldForge/assets/food-v1 using NumPy and Pillow. SHA-256 pinned input, original mesh and baked base colour, 512 px mip chain. No normal map import. New crops reuse understory leaves. Other food models need further work.

## Verification

Evidence lives at D:/WorldForge/logs/free-world-1797205217536. Use a fresh output directory on repeat runs. Run sequentially with the existing guard. Set up the x64 Visual Studio 18 developer shell for the build.

```powershell
$py="$env:LOCALAPPDATA/Python/pythoncore-3.14-64/python.exe"
$out="D:/WorldForge/logs/free-world-1797205217536"
$env:LINK="/CGTHREADS:1"
$cmake="C:/Program Files (x86)/Microsoft Visual Studio/18/BuildTools/Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin/cmake.exe"
& $py -B scripts/guard.py --timeout 90 --cpu-percent 30 --memory-mib 800 -- $py -B scripts/worldforge/food_pack.py "$out/potato.glb" D:/WorldForge/assets/food-v1
& $py -B scripts/guard.py --timeout 900 --cpu-percent 32 --memory-mib 1450 -- $cmake --build --preset windows-runtime --parallel 1 --target BobbinMill forge_tests camp_probe
& $py -B scripts/guard.py --timeout 900 --cpu-percent 35 --memory-mib 1220 -- "$PWD/build/windows-runtime/engine/forge/forge_tests.exe" --tmp "$out/native1-temp" --golden "$PWD/tests/forge/golden/m1a_golden.txt"
& $py -B scripts/guard.py --timeout 900 --cpu-percent 35 --memory-mib 1220 -- "$PWD/build/windows-runtime/engine/forge/forge_tests.exe" --tmp "$out/field-temp" --golden "$PWD/tests/forge/golden/m1a_golden.txt" --filter field_
& $py -B scripts/guard.py --timeout 900 --cpu-percent 45 --memory-mib 4096 -- $py -B scripts/worldforge/check_tree_contact.py "$out/trees"
& $py -B scripts/guard.py --timeout 900 --cpu-percent 45 --memory-mib 4096 -- $py -B scripts/worldforge/check_atlas.py "$out/atlas2"
& $py -B scripts/guard.py --timeout 900 --cpu-percent 45 --memory-mib 4096 -- $py -B scripts/worldforge/check_free_world.py "$out/game3"
& $py -B scripts/guard.py --timeout 900 --cpu-percent 45 --memory-mib 4096 -- $py -B scripts/worldforge/check_wildlife.py "$out/wild4"
& $py -B scripts/guard.py --timeout 900 --cpu-percent 45 --memory-mib 4096 -- $py -B scripts/worldforge/check_timber.py "$out/post" post
& $py -B scripts/guard.py --timeout 900 --cpu-percent 45 --memory-mib 4096 -- $py -B scripts/worldforge/check_homestead.py "$out/home" --render
& $py -B scripts/guard_selftest.py
& $py -B scripts/guard_audit.py
git diff --check
```

The Windows build passed (build5.log). The original 240 tests passed before the final presentation changes. All 105 field tests passed after adding four tests for a cut between two knots, timer across reload, post stability and companion rollback. The atlas and tree-contact checks passed. See atlas2/loading.png, atlas2/arrival.png, game3/swim.png and game3/prone.png. Do not use game1 camera data because the trace shared a filename with render statistics. The game2 route started in the shallows, so game3 includes a sprint on dry ground first.

The game3 route passed. It exercised sprint, wade, swim, water jump and re-entry, both low postures and the bulk tool return. On this RTX 3070 at 1280 by 720 in D3D11, 764 nonzero GPU samples after the first three seconds gave 1.63 ms median, 6.50 ms p95 and a 17.00 ms median frame interval. This is a short lakeside test. It does not reproduce sustained GPU utilization in a dense full-resolution forest.

The post route passed through making a quarter, preview, placement and reload. See post/upright.png. The homestead route passed construction, open and closed door collision, chest transfers, mining and reload. See home/clearing.png. The original wild run found a deer 2.51 m away after the hit, outside the 2.1 m gathering range. A wolf bite was recorded. The updated wild2 test moves to the actual saved carcass on a second visit, verifies the same ID yields meat, checks the generated tent, retrieves a chest item and verifies stock after reload. It passed. The chest screenshot prompted separate icons for roots, meat and nails.

Priorities for another session include a direct falling-stem injury route, hands-on transitions at different shores and ledges, moon occlusion at dusk, timed wildlife and camp approach footage to check remaining pop-in, combat response and sound balance. The procedural swim pose still needs better arm and wrist alignment at the waterline. Check unloaded or faraway supports on long saves. Trailer capture is deferred until gameplay is settled.

The final HUD rebuild used the same build command ending in --target BobbinMill alone and passed (build6.log). The wild3 repeat exposed another timing issue. During the 360 simulated second wait before returning to a body, it was already scavenged. The final check gathers promptly and only revisits an untaken body when necessary. The wild4 run passed and wild4/return.png shows distinct item icons, both inventories, tents and potato meshes. Wildlife timing can vary with terrain readiness. The guard self-test and all five audit cases passed. git diff --check returned zero with an inherited CRLF warning. The worktree remains uncommitted.
