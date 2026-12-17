# Bobbin Mill | 13 December 2026 evening

## Prompt for the next agent

Continue the original Bobbin Mill survival game in C:/Users/Work/.codex/worktrees/worldforge/gameengine on worldforge/main. Read this and CAMP_BETA_2026-12-13.md. Gameplay takes priority over further atlas polish. The user asked for a quick handoff at 11% usage left. The previous NEXT_AGENT_CAMP_HANDOFF.md is historical. HEAD 620ad33 with extensive uncommitted and **untracked** work from several agents. Do not reset, clean, overwrite, commit or push. The Documents checkout is empty. Leave existing build.log and player saves alone. Use disposable test worlds. Keep guard.py unchanged. Run one guarded job at a time.

Launch scripts/worldforge/play_survival.cmd. Rebuilt build/windows-runtime/engine/BobbinMill.exe. Evidence for this pass lives in **D:/WorldForge/logs/posts-1213-1797194541432**. The original selector brief is C:/Users/Work/.codex/attachments/71ab5ec7-002f-4a10-8864-6299e03443a9/Pasted text.txt and the reference is C:/Users/Work/AppData/Local/Temp/codex-clipboard-37fa04f0-51f4-47ee-9b15-698b9bfa9bb3.png.

## Gameplay delivered

- Carry a log, B, R to upright as needed, aim at clear ground, LMB when Plant post in ground appears. No second support or fastening needed for the first upright. Unsupported spans still need support. Framing.cpp/.hpp removed the hidden 4.5 m rejection and use the same length-dependent embedment for preview and analysis. ExpeditionTimber.cpp places the foot ahead of the avatar. ExpeditionArt.cpp hides the duplicate shoulder mesh and brightens the ghost. Field.cpp blocks placing through the player. postFinal/upright.png, planted and reload prove a real 5396 mm quarter was placed where shown and survived reload. buildEnd and beamEnd also passed. Native test covers whole, half, quarter and sawn lengths 200–12000 mm.
- Wildlife.cpp/.hpp, new FieldLife.cpp, FieldState, ExpeditionField, Items and related files. Preserve journal numbering including 64–70. Deer pairs, solitary foxes and wolf packs in bounded cells, 14 active cap, initially temperate Europe only. Test at Holme Wood. N tracking, game tools, E with knife in pack to dress once, Q at a lit ring to roast raw meat, E take, U eat. Stable depletion, carcasses, harvest and loot across reload. Animal moods and partial injuries reset on restream. Collapse is not death. Existing hind/fox plus scripts/worldforge/wolf_pack.py converted owner's static black-wolf.glb to D:/WorldForge/assets/wildlife-v1. Keep binary packs out of Git. Check pack if wildlife is missing.
- Seeded dry clearings beyond landing with cabins, paths, crops, loot and persistent chests. wild3/return.png and wild3.log show a deer hunted, meat collected, two-cabin farm found and one cord taken, durable on return. nativeLife2.log covers cooking, eating, dangers and protection. door.log passed prior handoff door collision check.
- all.log exposed a delayed fuel top-up replay failure. Fixed FieldState.cpp to account for bounded burn since previous record and added a dedicated test. all2.log **240 passed, 0 failed**. No save format migration. Real DX11 and DX12 landing and Alps smoke tests passed before the final opt-in loading change.

## Atlas

scripts/worldforge/expedition.py, atlas_art.py, new survey_map.py, expedition_ground.py, check_atlas.py and engine/app/main.cpp. Real Tk controls, procedural period graphics, north-up projection, zoom/drag/slider, coordinate and place search, suggested and saved pins, remembered view in D:/WorldForge/caches/atlas-view.json. First run opens Holme Wood. Preview uses terrain samples. High resolution only where verified local Copernicus tiles exist. Else overview or unsurveyed grid. Downloads still occur only on launch. Mineral potential not available. Water is not proof of potability. Climate and wildlife are approximations. Saved camps use existing folders. Back/Esc leaves submenus. Pause then G returns to the map.

selector-before/ is the baseline. atlas1.log passed offline UI tests including actual terrain preparation on temporary worlds, simulated error recovery and status 42. globe.log 25 passed, expedition.log 5 passed. Refined labels and replaced missing arrow glyphs. Final atlasapp.log build adds --atlas-loading to keep the atlas on screen until the first rendered frame with player and nearby collision ready. The child writes three flushed milestones to the trip log. Launcher polls them and releases Tk before waiting for the game's exit. Direct launches without flag unchanged.

## Final state and next steps

**atlas2.log passed the final live transition** through real DX11 collision-ready arrival in the Alps. Check atlas2/atlas.png, regional.png, continental.png, globe.png, places.png, saved.png, loading.png, native.png and arrival.png. Peak combined job commit 913,420,288 bytes. The test includes prepared worlds, re-entry, input, bounds and recovery. No separate VRAM measurement or long soak. The status 42 loop is simulated in the UI test. Final delayed-window path used DX11 only.

Next, playtest the survival balance at Holme Wood, particularly wolves approaching camps and animal persistence when roaming. The user's screenshot was from a desert pin outside current wildlife coverage. Test night placement there on a disposable equivalent if needed. Further atlas work could improve rapid pan/zoom responsiveness, incomplete offline coverage and more place labels. Keep the real launch transition and avoid synthetic claims about resources. All source changes remain local.

## Verification commands

Use a fresh output name under D:/WorldForge/logs. Real desktop atlas check opens a temporary native game for four seconds. Full build via Visual Studio 18 x64 developer environment (x86 installation), windows-runtime preset, one worker, LINK /CGTHREADS:1. Keep memory floor and system limits. End with guard self-test and audit.

```powershell
$py='C:/Users/Work/AppData/Local/Python/pythoncore-3.14-64/python.exe'
$out='D:/WorldForge/logs/atlas-'+(Get-Date -Format yyyyMMddHHmmss)
New-Item -ItemType Directory -Path $out | Out-Null
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:GDAL_CACHEMAX='64'
$env:PROJ_NETWORK='OFF'
& $py -B scripts/guard.py --timeout 300 --memory-mib 3072 --cpu-percent 40 -- $py -I -B scripts/worldforge/check_atlas.py $out
& $py -B scripts/guard_selftest.py
& $py -B scripts/guard_audit.py
```

Other guarded checks use --timeout 900 --memory-mib 4096 --cpu-percent 45 then -- $py -B scripts/worldforge/check_timber.py $fresh post or check_wildlife.py $fresh. Keep each output folder separate.
