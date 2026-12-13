# WorldForge visual integration | 12 December 2026

The [13 December field trial and agent handoff](FIELD_TRIAL.md) supersedes the character, gear, map and travel notes below.

Started from fcaecbb in the existing worldforge/main checkout. The launcher checkpoint is 6d70083 and the first runtime integration is 73429e5. The final runtime checkpoint 1fd4020 implements the inventory rule that Aaron confirmed during integration.

## Playing and reviewing

Run [play_survival.cmd](../../scripts/worldforge/play_survival.cmd). [The expedition guide](EXPEDITION.md) lists the controls. The existing launcher guard covers startup and the game. First visits still require the same approved Copernicus acquisition checks. The view tests use disposable worlds under D:\WorldForge\tests, with no player saves as inputs.

- The atlas uses globe.py for pinned data, search, projection, inverse and coordinate entry. A NumPy batch projection renders Blue Marble at full resolution when stationary and half resolution while dragging. Only the launch button calls the existing preparation worker. The Holme Wood preview uses the pilot habitat field. Other previews require a local landing with the expected pin and checked habitat. Check coordinates for small places and coasts. The Natural Earth offsets in Claude's report remain.
- The active game links forge_systems. SDL key edges and polled levels go into one ItemWheel update per frame. Fixed ticks consume its output. Relative pointer movement, cancellation, release after recapture and opening the pack all use the same path. The camera and character stop taking new motion input while the wheel or pack owns it. The original E, C and B shortcuts remain.
- A new camp has no starter kit. Q displays commands and potential inventory identities. The bottom row and pack list only physical stock. Slot 1 uses the exact remaining cubic centimetres, displayed in litres or millilitres. Slot 2 uses unspent bundles. Displaying or selecting an item leaves the camp journal untouched. There is no separate hotbar save. Camp replay restores the underlying stock. No carry capacity, invented weight or street-address data appears in the UI.
- Survival advances on 60 Hz gameplay ticks. The clock drives Game::set_time_of_day and accepts the existing time overrides. Temperature uses the landing's hemisphere and approximate ellipsoid elevation. Weather, rates and day length are simulated. The compass uses camera yaw. The north-up minimap combines sampled heights, habitat, local standing sites at the close scale, shelters and the landing. The compass command changes map scale.
- The hooded traveller reuses the built-in 17-joint procedural ozz pose, foot IK and CPU skinning. Garment sections blend adjacent joints. Reach overlays on alternating arms leave the rest of the skeleton animated. This is a stylised interim asset. The head and fingers, garment folds, shoulder reach, loaded-pack clearance and material response still merit a close art review.
- Wind bends vegetation from its roots, with the same displacement in the shadow pass. Haze depends on relative height and weather. Terrain uses the existing gravel layer and a damp bank blend. The water shader uses a continuous interpolant from the clipped mask to vary transparency and wave strength near shore. The interpolant is a mask weight, never a depth measurement. Neither ground heights nor the water mask was changed. No new site generator or simulation rule changes tree identity.

## Evidence

Logs, reports, routes and PNGs are in `D:\WorldForge\logs\astra-1212`. All builds, simulations and captures ran serially under the repository guard. The first build completed. Build B stopped at the physical memory reserve during linking. Single-thread code generation and linking with `CL=/cgthreads1` and `LINK=/CGTHREADS:1` reduced peak guarded commit from 1,158,201,344 bytes in build A to 970,891,264 in build C. No limit was increased. The first runtime frame showed that the UI was converting colours twice. The icon and chart uploads now use sRGB. The next captures prompted more cloth detail, standing trees on the map, a single return from the fog function and the final inventory rule.

### Measurements

- The offline globe tests passed 25 of 25. The interactive atlas test found Springfield, Illinois and converted its projected point back to a click within 0.3549 px. Drag, invalid input, outside-globe rejection and exact landing folder checks passed. See `globe.log`, `atlas-final.log`, `atlas.png` and `places.png`.
- The existing `forge_tests` binary passed the wheel (12), survival (12) and map (6) filters. `map_probe` passed 589 checks. The worst bearing difference was 0.000026 degrees. These cover the simulation libraries. The following runs exercise the integrated application.
- Five geography checks and the complete camp exercise passed in `game-d.log`. Recapturing the mouse and holding it through Q with a tree in reach caused zero swings. Selecting empty slots caused zero selections and zero camp operations. All ten slots stayed empty through felling. Gathering twice at the same trunk recovered 728,663 cm³ once. Splitting left 28,663 cm³ plus 14 bundles. The 16-bundle recipe refused this. After a second tree and a shelter, the replay restored the same hut, tree hash, 4,504 cm³ of timber and 42 bundles. The loader rejected the deliberately truncated test history.
- Eight D3D11 routes passed on build D. See `views-d` for wheel, timber, bundles, shore, walk, pack, swing and Alps PNGs, route files and JSON reports. At 1600 x 900 the reported p95 ranged from 5.61 to 5.96 ms. Each run also recorded a frame over 100 ms. Reports gave zero holes, zero maximum penetration and seam gaps below 0.000010 m. These short runs do not establish geography accuracy.
- The D3D12 wheel run passed. It reported X4000 for the new wind function even though both paths returned values. Build E makes the zero offset explicit and uses a single return. The application logic and test fixtures are identical to D.
- The final encoding check passed four of five tests. `encoding-final.log` identifies twelve existing locale-dependent reads under the protected `geo_worker` directory. The diff against fcaecbb contains no changes there.

Build E passed the D3D11 pack, timber and bundles routes again in `views-e` and the D3D12 wheel route in `views-e12`. Review those images for the final inventory behaviour. The wind and landscape fog warnings are clear. D3D12 still emits X4000 in ShadowCascade, ShadowFactor, Shade, WindowShade and CloudSky. Both backends log immutable sampler warnings for g_Normal, g_ORM and g_Shadow.

| Local evidence | SHA-256 prefix |
| --- | --- |
| BobbinMill.exe, build E | 63BCF3DEC8F0 |
| build-e.log | BDB846D7FFE6 |
| atlas.png | 8E99956C7258 |
| game-d.log | CA533529CDCD |
| views-d.log | 2EB031E226AD |
| views-e12.log | 44F8B5CE3D50 |

The guard self-test and all five audit tests passed before and after work. Results are in the pre-self, pre-audit, post-self and post-audit logs in the same directory. The next review should start with the three inventory states above and a physical Q selection at Holme Wood. Use a fresh pin for a fresh camp. Existing camps show their saved resources immediately.

## Verification commands

Use a Visual Studio 18 x64 developer shell in this worktree. Set $py to the absolute installed Python 3.14 path, $cm to the CMake executable and $logs to a fresh directory on D:. Keep PROJ_NETWORK off and GDAL, OMP and OpenBLAS at one thread. Run scripts/guard_selftest.py and scripts/guard_audit.py independently before and after work.

```powershell
$env:CL='/cgthreads1'
$env:LINK='/CGTHREADS:1'
& $py -B scripts/guard.py --memory-mib 1220 --cpu-percent 16 --timeout 720 -- $cm --build --preset windows-runtime --target BobbinMill --parallel 1
& $py -B scripts/guard.py --memory-mib 630 --cpu-percent 24 --timeout 80 -- $py -I -B scripts/worldforge/check_globe.py
& $py -B scripts/guard.py --memory-mib 830 --cpu-percent 24 --timeout 80 -- $py -I -B scripts/worldforge/check_atlas.py $logs
& $py -B scripts/guard.py --memory-mib 920 --cpu-percent 24 --timeout 320 -- $py -I -B scripts/worldforge/check_expedition.py --game
& $py -B scripts/guard.py --memory-mib 1360 --cpu-percent 35 --timeout 350 -- $py -I -B scripts/worldforge/check_expedition_views.py --out "$logs/views" wheel timber bundles shore walk pack swing alps
& $py -B scripts/guard.py --memory-mib 1360 --cpu-percent 35 --timeout 350 -- $py -I -B scripts/worldforge/check_expedition_views.py --out "$logs/dx12" --backend d3d12 wheel
```

## Remaining work and owner gates

1. The Meshy file was excluded. There were no new downloads or dependencies. For a realistic replacement, the [MakeHuman catalogue](https://static.makehumancommunity.org/assets/assetpacks/) has CC0 sections for the body, natural skins and clothing. Review each selected file's licence and hash before use. [MPFB's export guide](https://static.makehumancommunity.org/mpfb/docs/exporting/index.html) describes GameEngine materials. With approval, create a dressed editable source, export a game proxy and test the authored 23-bone route, including IK, hand contacts and collision clearance. The built-in fallback rig has a different joint layout.
2. Food, bandages and water have no pickup sources yet. Their sectors remain unavailable. Needs and time reset each trip. Decide on replenishment, consequences at zero health and a separately approved persistence design before extending Camp v1. The existing 16-bundle shelter price is unchanged. Carpentry remains headless.
3. The nature palette is still predominantly temperate. The existing sun model uses a fixed reference latitude. It needs a per-landing solar model for global accuracy. No new biome datasets, real climate, rainfall particles, reflection capture or bathymetry. Keep separate landing folders. No M2 gate is closed. The stream result is still 25.5% against 90%.
4. Owner visual and gameplay acceptance remains open. Captures are short smoke tests on the RTX 3070. They do not establish minimum-spec or sustained frame-time targets. Check physical keyboard and mouse feel on the owner's desktop. The scripted routes exercise the input adapter, without synthetic desktop key injection.
