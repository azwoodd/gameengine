# Free World | GPT takeover after tag 338 | 16 December 2026

**Superseded at tag 348. Read HANDOFF_FOR_GPT_2026-12-16_DRAWDOWN.md first. Playable 346, next evidence 349.**

## Playable 346 | bucket route passed 347

Guarded 346 passed 171 field tests and 557 runtime checks. A 250 ml withdrawal first changes the central cell only, at 100 ms the two neighbours have each supplied water and at 1 s the error is at most 5 ml per 25 cm cell (0.08 mm). Recorded source exchange action 114. The model equalises changes relative to the starting water surface, with timber edge barriers. It is not a continuously supplied river. Stationary areas skip work until a change or a periodic check. The renderer masks displaced quarter-metre cells in a 16 m window and submits replacement geometry. The app and CPU query still need testing against the actual bed.

Tag 346 disposable pond over grass was buried about 4 m below land. Its 4500 ml return landed in a different cell, 4199 ml surface plus 301 ml absorbed. After moving the fixture to (-56,-108), tag 347 passed check_bucket (net 12000 ml removed including through replay) and check_drawdown (10500 ml drawn, 51 ml remaining, no extra scoop on reload, full return). Inspected every bucket and drawdown still in these tags. Neither pond location yet demonstrates a convincing change in the visible surface. The second site was also high. Do not claim that visual gate. The 347 scoop ran at roughly the 15 FPS background cap before starting the dip. Compare within a fixed virtual frame rate run.

FreeWorld-checkpoint-346.exe hash matches the launcher at this checkpoint. Source edits after 346 to check exposed water, share scoop and return footprint, limit soil storage and recycle moisture are not in this executable. Aaron wants finite absorption, evaporation, clouds, transport and rainfall, plus drought and overflow. Keep each stage measurable.

## Playable 345 | previous checkpoint before levelling and rendering

Tag 344 passed 169 native field tests. An isolated 25 L column was debited for 10 L. 3 L went into a second bucket and 7 L onto the ground. The remaining 15 L was drained, a scoop refused after reload, and 250 ml returned and scooped again. This was a simulation test with no graphics. Actions 110–113 append natural draws, returns, drinking and vessel filling. Before/after millilitres are saved even at zero. Older action layouts unchanged. The initial 25 cm columns use estimated lake/stream depth. These are not surveyed bathymetry or verified 1900 waterway maps.

Tag 345 built and passed 557 runtime checks, check_fixtures:wall, check_ride_torch both mounted and foot, check_bucket, check_fire. Source net debit in the Holme game route was 12000 ml through decant, recovery, soak, tow and retrieval. The gameplay basin query changes locally, but the original meshes still draw in 345. No neighbour refill in this build. FreeWorld-checkpoint-345.exe matches the launcher binary at this checkpoint. New records need this version or later. Preserve all original saves.

Inspected the four wall shots, six foot/ride stills, six bucket images and four fire shots in D:/WorldForge/logs/opus-1412a/script-check_*345. Both wall faces held separate torches at night. Flame stays beside the head in the walking stills, but the turning rider obscures the torch. Fire burned to a black trunk. Dip still looks short at the shore. Scoop baseline on RTX 3070, D3D11 1600x900, 54.28 average FPS, p95 16.95 ms and p99 58.06 ms including startup, peak private commit 1098629120 bytes. No low-end device validation.

Aaron wants visible local drawdown and redistribution over roughly a second in a small pool, including the permanent reduction after it settles. Rain and drought should influence floods, soil and crops. Keep gameplay consistent at lower graphics quality.

## Fixture checkpoint | tag 343

Guarded build, 168 field tests, 557 runtime checks, tree fixtures and door targeting passed. Lowest log centre is 255 mm above the cabin origin, so the old 300 mm cutoff rejected it. Native test now mounts there and rejects 254 mm. Inspected fix, fixed-night, take-down, beside, click, wall-outside and wall-inside. The torch stands out from the tree. The block is visible near the top of take-down, with only limited side detail. Wall route failed when F inside removed the exterior torch. Added a player-side check after the run. FreeWorld-checkpoint-343.exe is preserved. Horse route did not run in 343.

Aaron's follow-ups during development

- Start from historically appropriate geography around 1900. Separate mapped waterways from DEM-derived guesses. Dams, diversions, buckets, lakes, streams and oceans must act on shared finite stocks. Downstream land can dry and crops can die. Preserve player changes relative to the original world. A supplied channel can only recover through accounted inflow.
- Distinguish salinity from treatment. Tides should have a separate slow cycle, expose beaches and respect coastal connectivity. No ocean tides on the Great Lakes.
- Make the dot an object targeting interface with contextual actions, similar in purpose to ox_target. Preserve shortcuts. Left Alt is currently prone.

## Follow-up | tag 342 on 338

Bucket route passed on 338. Tag 339 found 3738 ml remaining at the scoop attempt but spread over 53 cells after runoff. Tag 340 moved before spawn and stayed at the origin. Tag 341 headless started before terrain was ready. Tag 342 uses a rendered visit starting at 0.65 s with a position check. The bucket recovered 750 ml after reload from a 3750 ml pour across 22 cells, then all remaining 3000 ml infiltrated in the long visit. Towing and retrieval passed. Inspected scoop, pour, recover, look, tow and again. Grass hides the patch and the dip appears short of the shoreline. No physics changes for this fix. FreeWorld-checkpoint-338.exe matched the original by SHA256.

Aaron clarified that a dam should reroute actual water, dry out cut-off channels and eventually kill crops deprived of water. Test finite branch flows first. Natural streams are still static and the current camp crops have no moisture state. The previous notes below are historical.

## Start here

Aaron asked to stop development and hand off. Work only in C:/Users/Work/.codex/worktrees/worldforge/gameengine on worldforge/main. Inherited uncommitted work throughout. Never reset, clean, commit, push, discard changes or use the Documents checkout. Preserve original assets, player saves and outfits. No Niagara M2 visual overhaul without Aaron's approval. Use disposable worlds. Inspect screenshots, read only short log excerpts. No other build or game job was left running. Next evidence tag **339**. Check it is still free before use.

Normal launcher scripts/worldforge/play_survival.cmd calls expedition.py with build/windows-runtime/engine/FreeWorld.exe, currently **338**. This starts and plays. It passed 557 runtime checks and the same gameplay source passed 168 field tests at 337. One new game route assertion failed, explained below. Last earlier executable passing all its then-current checks is FreeWorld-verified-335.exe alongside it. 331, 329 and 324 also preserved. Older binaries may not understand newer journal actions. Never downgrade a live save. No swap or launcher change made.

All builds, tests and game runs go through D:/WorldForge/logs/opus-1412a/run.ps1 and scripts/guard.py. Single worker, one job at a time, below 89% CPU and memory, wait/retry on guard pressure, never close Aaron's apps. Every invocation needs a fresh tag, including retries. Logs and screenshot directories under D:/WorldForge/logs/opus-1412a/. PowerShell examples from worktree root, only if tags free:

    powershell -NoProfile -ExecutionPolicy Bypass -File D:/WorldForge/logs/opus-1412a/run.ps1 -Tag 339 -Steps "script:check_bucket.py"
    powershell -NoProfile -ExecutionPolicy Bypass -File D:/WorldForge/logs/opus-1412a/run.ps1 -Tag 340 -Steps "build,field,runtime,script:check_fixtures.py,script:check_door_target.py"
    powershell -NoProfile -ExecutionPolicy Bypass -File D:/WorldForge/logs/opus-1412a/run.ps1 -Tag 341 -Steps "script:check_fixtures.py:wall,script:check_bucket.py,script:check_fire.py"

## First action | separate elapsed time from a water bug

Read scripts/worldforge/check_bucket.py and the visit helper in check_homestead.py. At 338 a 12 L bucket transferred 1250 ml, then poured 3750 ml across 17 cells. The pour screenshot showed 1.75 L scoopable nearby. The next visit failed at check_bucket.py line 38, "Dip it into deeper water". The recover state reported absorbed_ml=3750, surface_ml=0, wet_cells=0. All water was accounted for. Important timing clue: visit starts actions at t=360 when render=False and t=3 when True. The recover visit was non-rendered. Infiltration runs every 600 ticks (10 s) and runoff every 30 ticks. The test likely waited six simulated minutes before trying to recover the water. Confirm before changing the simulation.

Use a short rendered recover visit, or an explicit short start time for that visit, and test immediately after reopening. Keep the separate long soak check. The later seen assertion also assumes wet_cells>1 after several long visits. Check spread while water is fresh and check summed remaining plus absorbed ml after long visits. Preserve quantity, identity, reload and towing assertions. Do not remove coverage or manufacture water to pass. Inspect D:/WorldForge/logs/opus-1412a/script-check_bucket338/{scoop,pour}.png and recover.json. Current route stopped before down/look/tow/again. If recovery still fails, inspect actual sampled cell, flow and available 250 ml portions. Earlier 335 ran down through tow successfully before infiltration was added.

## Pending source newer than the executable

**Unbuilt, untested**. Do not assume source matches 338. After the bucket test fix, build and test this batch before expanding it.

- engine/app/ExpeditionTimber.cpp mountAim uses a tree collider hit and body ID, and seats cabin plates on the nearest 25 cm course at 132 mm radius. Check both wall faces, door-adjacent placement and the lowest course. The old approximate fallback still exists.
- engine/forge/gameplay/Fixtures.cpp uses the saved bark contact for sheave clearance. tests/forge/test_field_fixtures.cpp adds a 12 cm clearance check. engine/app/ExpeditionField.cpp aligns the torch plate to the fixture and cabin wall.
- engine/app/ExpeditionArt.cpp adjusts the pulley attachment and compensates each flipbook centre for its rotated half-height to hold its bottom midpoint at the wick. Inspect motion on foot and horseback. This is an anchored tilt, not a full shear. No new hoist mechanics in this batch.
- If a build fails, leave the existing executable intact, repair source and retry with a fresh tag. Keep a copy of 338 before the next link.

## Verified work and limits

- Tags 327–329 corrected overlapping controls. Empty-hand left click on a cabin door, F to mount beside it. G then F explicitly collects rack equipment. F alone at a clear rack still works. Horse actions no longer collect kit. check_interact.py and check_door_target.py passed including reload.
- 330–331 hand-anchored dip and pour, bucket support on timber and selected camp surfaces, 22 mm drop when a plank was lifted and replay. RestSurface.hpp, Field.cpp, ExpeditionSurvival/Art/Field and Expedition.hpp. Other dropped objects are not converted. The scoop can still look short of the visible shore.
- 332–335 FieldState.hpp/.cpp, Field.cpp, WaterPatch.hpp, Blazes.cpp, Expedition.cpp/.hpp, ExpeditionGround/Art/Survival and test_field_fire.cpp. New action IDs 103–106 for decant, ground deposit, recovery and runoff. Existing record layouts retained. 334 passed 166 field checks. 335 passed runtime, check_bucket and check_fire, screenshots inspected. No personal saves used for playtesting.
- 336–338 new journal actions 107–109 for drinking, vessel filling and infiltration. 336 passed 167 field tests including 10 L less 500 ml into a vessel and 250 ml drunk, with 9250 ml accounted for after soaking and replay. 337 passed 168 including low timber barrier, overtopping, removal, stacked wall and raised deck. These are solver tests, not an in-game player dam demonstration. 338 runtime passed. Inspected both generated stills. In-game bucket route incomplete as above.
- Sparse 25 cm surface cells, 250 ml transfers, bounded integer gravity-driven redistribution on local terrain. Built timber contributes edge heights. Absorbed volume is cumulative, not yet a soil reservoir. Natural sources remain effectively unlimited. This is an early local slice, not completed hydrology. Small pours are obscured by grass. No complete wetness visuals, evaporation, natural river continuity fix, catchment exchange, well, cave layers, or redistribution of tipped tow spills yet. No promise of full save compatibility until old-save smoke checked on a copy.

## After verification

Read DEV_STATUS.md newest notes and HANDOFF_FOR_CODEX_2026-12-16_NIGHT.md sections A, E, G and H for remaining context. Aaron supplies the alpha-to-beta master specification, especially I5 and I10. Treat earlier prompts as context. Work one tested slice at a time, quick fixes alongside hard work. Priorities are usable finite water and genuine river/terrain integration, general rope and load support including buckets and placeable hoists, then terrain editing with conserved material. Later cloth, hinges, rope burning, character issues and other backlog remain. Avoid scope creep. Update this file and DEV_STATUS at each safe checkpoint. Keep a playable build for Aaron at all times.
