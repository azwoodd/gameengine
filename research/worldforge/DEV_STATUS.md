# Free World | DEV_STATUS

## Owner playtest | 374 remains playable | 17 December 2026

[Eight screenshots, coordinates and work plan](HANDOFF_FOR_GPT_2026-12-17_COAST.md) · [Next prompt](PROMPT_FOR_GPT_2026-12-17_WATER_TERRAIN.md). Submerged swimmer visible in 01. Open issues include idle strokes, cyan layer, bed exposure, aerial stripes, coastal seam, missing beaches, scoop size and invisible load. Test arbitrary real locations for appropriate geography and vegetation, coupled rainfall and drying, and continuous globe-to-ground rendering. Wildlife unchanged. Reserve final 10% for handoff. No new build from this feedback.


## Playable 374 | water and terrain | 17 December 2026

[Next agent prompt](PROMPT_FOR_GPT_2026-12-17_WATER_TERRAIN.md). Start from Aaron's playtest feedback. Normal launcher restored to FreeWorld.exe. FreeWorld-checkpoint-374.exe matches SHA256 55C65DB31E721DBDCF5A705E4267CD7FF017D50C8CFA7E551963222CD59DBCC3. 361, 371 and 373 retained. Do not open a newer save in 361. The terrain journal and refill v3 are new.

- 373 passed 175 field and 557 runtime checks. 374 rebuilt BobbinMill only, changing offshore wave distribution and lighting. Guarded 374 controls and five film routes passed. Left Ctrl dives, release floats, held Space speeds ascent. Measured feet depths 1.54, 6.13, 4.03, 1.41, 5.70, 1.57 m. Idle swimmer moved 0.601 m vertically and 0.317 m horizontally, correlation 0.851 across 50 samples. See D:/WorldForge/logs/opus-1412a/script-check_beach_water-film-offshore-shallows-swimmer-sun-eyes374. Compare offshore-4.jpg with 373. SeaState.hpp oceanSwell and Shaders.hpp CoastWave mix directional waves beyond 1.4 m. Some regularity remains far offshore. Keep 372 shallows-4 and bed-4 as owner-approved references. The bed shot is a separate camera. 374 swimmer-4 shows the actor at the surface and a light strip to the left. Owner image 01 later confirmed visibility at one submerged angle. Images 02–04 show crossing defects. Check the underwater camera, near clipping, opacity and draw order before calling that fixed.
- At the rack use G then F. Hold T and select the wooden shovel at the upper left (sector 0). Normal key 0 frees hands. Aim down nearby, LMB cuts, the next LMB deposits the carried 5 L with the same tool. Pickaxe on 4 for stone, existing boulders take priority. Test in a fresh landing. Starting terrain support only, no tunnels or permanent geologic survey. See the coastal handoff for details.
- 375 on 374 passed script:check_trench.py:-246.75:24:-242:2:stream. Actual T wheel selected the shovel. Moved 10 L and restored all four collision posts within 5 mm after a reload between digging and refilling. Zero net source debit. Previously dry cells in the local profile held 12,849 ml after opening, 13,014 ml on reopening and 7,545 ml just after refill. Check longer settling and inspect the 375 screenshots. Full drainage not proven. Next run script:check_trench.py:-229.75:24:-227:2:edge on a disposable Niagara landing. The 371 probe found the tile transition between x=-229.75 and -229.50 at z=24. This route remains unrun. Check tag 376 is still free first. No active guard jobs.



## Playable 361 | 17 December 2026 | next unused tag 362, verify first

Owner update after wrap-up. See [next-agent prompt](PROMPT_FOR_GPT_2026-12-17_COAST.md) and the final water visuals section of the coastal handoff. Prioritise ocean and inland surface lighting using Aaron's saved image before switching to terrain.

Read [the coastal handoff](HANDOFF_FOR_GPT_2026-12-17_COAST.md) first. Normal launcher restored to FreeWorld.exe. Backup hash matches. 174 field and 557 runtime checks passed. Inspected all three 361 film sheets. Layered surf and foam moved 7.25 m along the beach transect, accelerated tide span 74.75 m, idle swimmer moved 0.803 m vertically and 0.575 m horizontally. Check faster ascent next, then terrain with Aaron's forthcoming wooden shovel model. The older launcher pin notes below are historical.

## Dive checkpoint 357 | evidence 358

174 field tests, 557 runtime checks and six Irish Sea views passed. Hold Left Ctrl to submerge in deep expedition water, release for buoyant ascent. Marine estimate from signed ocean distance on newly generated landings. Existing packs lack the extra data. 358 passed the fast Niagara refill and the full Holme bucket regression. Guard interrupted 357 during linking and recovered on retry. Launcher temporarily selects verified checkpoint 357 during development.

## Rounded pours 355 | evidence 356 | 17 December

355 passed the rendered Niagara grass sequence at impact, one second, mid-pour, empty and reload. Rounded film replaces the square edges. The falling ribbon still used timber material here. 356 drained 7750 ml from a visible Holme shelf, refused further extraction through reload and took it all back. 356 Irish Sea beach at pin 54.493, -3.598 showed a shallow static surface with no actual dive. See drawdown handoff.

## Water checkpoint 353 | evidence 354 | 17 December

353 passed 173 field and 557 runtime checks. Separate water vertex processing and thin-film opacity restored the missing river and land pour. 354 passed the Niagara river route, remote views, reload, return and 12 L grass pour. Inspected screenshots show a continuous channel and visible but square puddle edges. Refinement in progress. Scope for this session is water only, including a real beach, shore waves, independent tide, ocean bed, diving and atmospheric water cycle. See the drawdown handoff.

## Niagara reproduction on 346 | evidence 350–352

Fresh disposable Niagara, ground -249 24, near the playtest tree, daylight in May. Inspected the 1.25 L and 12 L holes and the broken return even at zero net debit. The separate grass pour at -242 24 was invisible with 11734 ml surface and 266 ml absorbed. See HANDOFF_FOR_GPT_2026-12-16_DRAWDOWN.md for the shader diagnosis. No fix verified at this checkpoint.

## Aaron's 346 playtest | unresolved water rendering failures

Aaron also reports a flat ocean floor and little visual change below the surface. The [underwater handoff](HANDOFF_FOR_GPT_2026-12-16_DRAWDOWN.md#underwater-terrain-and-swimming--aarons-playtest-feedback) covers real seabed geometry, camera waterline transitions, underwater lighting and visibility, swimming effects and six preserved references. Implementation and visual verification remain open.

Read the first priority section of [the drawdown handoff](HANDOFF_FOR_GPT_2026-12-16_DRAWDOWN.md) before the older pond plan. Scooping exposes a huge blocky riverbed patch, pouring back leaves holes, walking away makes the water reappear, and pouring elsewhere leaves no visible water at the destination. Three river screenshots are preserved there. Reproduce on a disposable copy and verify both the visible result and the volume ledger. No new build or test tag was used for this report.

## Stopped for Aaron's playtest | playable 346 | next evidence 349

Read HANDOFF_FOR_GPT_2026-12-16_DRAWDOWN.md first. 348 passed fixed-camera water timings on 346 and all 173 field tests on newer source including soil saturation, local evaporation and condensation, dam diversion and drying a channel. Those new field changes and the exposed-water contact fix are not linked into FreeWorld.exe. The normal launcher still uses 346. No jobs running.

## Playable 346 | tag 347

171 field and 557 runtime checks passed. Natural source withdrawal now spreads over multiple ticks and remembers the reduced volume through reload. 347 passed the Holme bucket and isolated 10.5 L withdrawal/return routes. The screenshots did not establish a visible waterline change. See HANDOFF_FOR_GPT_2026-12-16_WATER.md for the terrain mismatch and next checks.

## Playable 345 | natural water withdrawal and torch targeting

344 passed 169 field tests including a finite 25 L source. Build 345 passed 557 runtime checks, both wall faces, torch movement mounted and on foot, bucket and fire routes. Source debit stayed at 12 L after reload. The static water mesh in this version does not show drawdown. Verified results, limitations, next goals and retained executable are in HANDOFF_FOR_GPT_2026-12-16_WATER.md.

## Bucket recovery | tag 342 on playable 338

The complete bucket route passed with a short rendered recovery and separate long soak. A 12 L fill became 1.25 L in the other bucket, 7.75 L carried after recovery and 3 L absorbed. Inspected all six stills. See HANDOFF_FOR_GPT_2026-12-16_WATER.md for timing, limitations and the downstream drought goal.

## Latest checkpoint | 338 | next tag 339

Read HANDOFF_FOR_GPT_2026-12-16_WATER.md first. 336 passed 167 field checks, 337 passed 168 including timber flow barriers. Playable 338 passed 557 runtime checks. check_bucket338 stopped at recover after all 3750 ml soaked in. Investigate the test's 360 second non-rendered start delay before changing physics. Torch, pulley and cabin fixture edits after build 338 remain unbuilt and untested. No jobs running.

## Finite poured water | playable build 335

Tags 332 and 333 caught a missing equality operator and slow basin settling. Tag 334 passed 166 field checks. Build 335 passed 557 runtime checks, check_bucket and check_fire. Inspected stills in D:/WorldForge/logs/opus-1412a/script-check_bucket335 and script-check_fire335. Fallback FreeWorld-verified-335.exe.
FieldState.hpp/.cpp and Field.cpp record new actions 103–106, with legacy records unchanged. WaterPatch.hpp runs a bounded 25 cm grid for player pours, not a full river solver. Blazes.cpp reads wet ground. ExpeditionSurvival.cpp targets another bucket near the pour point on RMB and shows weight. ExpeditionArt.cpp and Expedition.hpp draw the surface and Expedition.cpp reports millilitres. ExpeditionGround.cpp filters the coarse mask against basin depth. check_bucket.py verified 1.25 L into the other bucket and 3.75 L across 22 terrain cells, retained through reload and towing. Shore contact still looks short and grass obscures small amounts. Natural water supply remains unbounded. No cave layers, dam, evaporation, runoff from tipped rope loads or real river volumes yet.

## Buckets | verified executable 331

Tag 330 check_bucket passed. Inspected scoop, pour, look, tow and again in D:/WorldForge/logs/opus-1412a/script-check_bucket330. ExpeditionField, ExpeditionArt, Expedition.hpp and ExpeditionSurvival now animate a hand-anchored bucket during dip and pour. The shore still allowed filling over visually dry terrain.
Tag 331 built and passed 164 field and 557 runtime checks. RestSurface.hpp, Field.cpp and ExpeditionSurvival sample ground, loose wood, members, stumps and selected camp surfaces when crafting, placing and towing buckets. New test in test_field_fire.cpp checked placement on stacked boards, reload, removal, 22 mm fall and replay. Partial support coverage, other dropped items not converted. Previous builds preserved as FreeWorld-verified-329.exe and FreeWorld-verified-331.exe. Water transfers in progress.

## Controls update | playable tag 329, next tag 330

Guarded build 329 passed 163 field tests and 557 runtime checks. FreeWorld.exe in build/windows-runtime/engine is current. FreeWorld-verified-324.exe is the previous fallback. No save format changes.
- ExpeditionCamp.cpp identifies the moving cabin door collider. Click the door empty-handed. F beside a door with a torch or block is reserved for mounting. Proximity F remains for other door interactions.
- Expedition.cpp/.hpp, ExpeditionSurvival.cpp and ExpeditionHud.cpp give the rack G then F for collecting equipment. F alone still works when unclaimed. A nearby horse no longer shares a press with collection.
- D:/WorldForge/logs/opus-1412a/ tags 327 and 328 showed the old conflicts. scripts/worldforge/check_door_target.py and check_interact.py passed in tag 329 on disposable worlds. Inspected script-check_door_target329/{beside,click}.png and script-check_interact329/horse.png. Torch mount, door state and rack collection survived reload. No separate saw bench run or wider control remap this pass. Water and bucket support remain pending.

## Previous notes

Kept as the alpha-to-beta specification's §O3 asks. Updated 2026-12-16 (evening), by Claude, at the handoff to
Codex: read `HANDOFF_FOR_CODEX_2026-12-16_EVENING.md` first. The beta ticket board is in
`BETA_WORK_BOARD_2026-12-16.md`. Session detail and controls are in `HANDOFF_NIAGARA_2026-12-16.md`.

## Current

**2026-12-16 night (Claude, build 324, next tag 327):** medium (12 L) and large (20 L) buckets from Aaron's
models, carried by the handle in the right hand; rope tied to a bucket handle drags it and it can tip and
spill (`Do::DragBucket` 102); torch flame anchored and larger; felled burnt trees stay charred; the "crash
near water" is the guard's whole-machine 4 GB floor as far as reproduced, and the game now logs its memory
every 30 s. Tests: 163 field, 557 runtime, check_bucket and check_fire PASS (tags 324-326). Handoff:
`HANDOFF_FOR_CODEX_2026-12-16_NIGHT.md`.

**Playable build 314. Next free evidence tag 315.** Guarded build, 162 field tests and 557 runtime checks all passed. In-game script-check_bucket314 passed two buckets, 4 L fill, partial tip, set down, reload and retrieve with 2.75 L. Inspected look.png. The model is visible but grass clips through it and the water surface is hard to see. Native test field_bucket_fill_pour_flood_and_replay passed including aimed douse and simulated flooding. Actual in-game fire dousing, hand contact, rainfall levels, ground wetting and terrain flow still need work. No further job running.

See HANDOFF_FOR_CLAUDE_FIRE_WATER_2026-12-16.md first.

## Prior checks

- **Playable build:** guarded tag 307. 161 field tests and 557 runtime checks pass. Disposable Holme Wood runs `script-check_heave307` and `script-check_bench307` passed. The 291 kg log stayed in hand for 0.585 m backwards. The 29 kg cut supported both O (one end) and E (carry). R then Esc released the placement lock without dropping the log. Inspected lift.png. The bench test covered building, the empty bed prompt and reload. Native tests cover placing a carried round on the bench, saving, reloading and previewing the cut.
- **Short log loading:** tag 308 `script-check_bench-load---render308` on build 307. E carried a 36 kg, 600 mm round, F seated it on the finished bench. Reopened, pressed F and obtained two 100 mm square beams and four 150 × 25 mm pieces. Inspected loaded.png and bench-view.png. Manual drag onto the bench remains unverified.
- **Regression on 307:** tag 309 passed old Niagara, tree and wall fixtures, bed, tarp, winch and fire. Stills reviewed. The fire check passes its gameplay assertions but tree-burning.png shows detached flame clusters and ground.png shows isolated points. Baseline for the visual change.
- **Inherited regression:** the guarded build at tag 297 (`build/windows-runtime/.../FreeWorld.exe`, same launch path as
  before). Tags 297 to 300 ran the regression on it: 160 forge tests, 557 runtime checks, and the bed, tarp, old save,
  fixtures on a tree and on the cabin wall, and a lit torch on horseback all pass (winch and fire at 295).
- **Worktree:** `C:/Users/Work/.codex/worktrees/worldforge/gameengine`. The work is uncommitted, on top of the
  inherited local changes. Nothing has been reset, cleaned, committed or pushed.
- **Evidence:** `D:/WorldForge/logs/opus-1412a/`, one folder or log per tag. Tags 310–314 are covered in the new handoff.

## Done, with evidence (16 December)

| Area | What the player gets | Evidence (tag) |
|---|---|---|
| Winch and hoist | Aaron's winch on the Niagara work deck: drum, gears, crank and pawl move. The ladder has plank rungs, and the wound state is now kept through a reload. Pulley blocks fix to trees, beams and logs; loads tie off and stay up through a reload | 238; 283 `check_winch` |
| Torch | Crafted torches go to a free slot. Lit at a fire, the flame is a flipbook with a matching light. F fixes a torch or block to a tree, beam or log, and fixed torches never burn out. LMB sets alight what is ahead, or the ground | 285 `check_fixtures`; 286 `check_torch_view` (first and third person, day and night, no screen-filling glow) |
| Fire | Spreading fire: torch to tree, tree to touching crowns, ground and camps. It burns out, leaves charred trunks, rain douses it, standing in it burns, and it all replays. A single lit tree takes 1–40 trees, not the whole wood | forge tests (5); 285 `check_fire` |
| Shelter | Rain stops under roofs and tarps, and the roof slopes are solid | 247, 281 `check_niagara:roof`; 285 `check_tarp` |
| Posture | Crouching feet on the ground; arms while prone | 250 `check_posture` (stills inspected) |
| Beds | A tent bedroll and a plank cot in finished cabins. F sleeps in either | 284 `check_bed` (stills inspected) |
| Creative | Pause menu, C: survival or creative, kept per world. Creative keeps meters full and refills automatically. The refill now includes a versioned second catalogue (torch, block, fertiliser, dyed cloth), and old journals replay unchanged | 284 `check_bed`, `check_refill` (53 items); forge `field_admin_supply…` |
| Growing | Ash fertiliser (charcoal and fibre). On a sapling it adds three of the birch's ten days of growth; on a picked plant it regrows it now | forge `field_ash_fertiliser…`; 285 `check_grow` |
| Cloth | Five dyes made in a vessel. A tent keeps its cloth's colour. A **tarp shelter** (K, R to the fifth plan) is pitched from any cloth with rope, 4 pegs and 2 poles; its guy lines tie to a tree if one stands there. It keeps rain off, F rests under it, and packing it up returns everything | forge `field_dyed_cloth…`; 285 `check_tarp` |
| Cabin wall torches | Hold a torch, aim at a cabin's log wall (outside or in) and press F: "Fix the torch to this wall". It sits in the iron holder and burns without fuel. By the bed, a torch aimed at a wall goes up instead of you sleeping. A block still needs a beam or a tree | forge `field_torch_fixes_to_a_cabin_wall…`; 294 `check_fixtures:wall` (stills: outside, inside, both at night after a reload) |
| Wall torch clearance | Spots where a torch would cross a window, its shutters or the doorway are refused: "No room there: it would cross a window or the door" | forge test; 298 `check_fixtures:wall` |
| Torch on horseback | A lit torch stays in hand while riding (Codex's fix, confirmed) | 298 `check_ride_torch` (stills) |
| Regression | 160 forge tests, 557 runtime checks; old Niagara save; original saves unchanged | 297, 300 |

## In progress or missing (next first)

1. **P0-08, the rest:** a creative item catalogue (choose items and set counts) beyond the fixed refill.
3. **Third-playtest leftovers:** heaving a log of any size by one end (decided, not built); holding a raised log end and
   walking backwards; the carry preview that gets stuck; the bow arm passing through the body; snow that looks blurry
   and drifts deeper in places; one radial menu (designed in `RADIAL_MENU_DESIGN_2026-12-15.md`, not built).
   **Investigated, not changed:** "bear cubs alone" is the black bear (the Niagara native, 0.88 m at the back, 1.19 m
   long), and the bow has no steady pull right at full draw, only a wide cone when moving or drawn short (299
   `check_bow_aim`). Both are written up in the Codex handoff.
4. **Codex priorities still open:** player-built ladders, hinges and joinery.
5. **Then M2**, the Niagara visual pilot: undergrowth continuity, so hills are not bare at 100/300/600 m (P1-04).

## Protected (do not touch without cause)

Codex's cabin and visual modelling (`LogCabin.hpp`, the Niagara landing cabin), the frozen tag 87 refill list,
original assets under `D:/WorldForge/assets/incoming/`, and Aaron's saves. Every check runs on a disposable copy and
compares the save hashes before and after.

## Migration and licence notes

- **Saves:** the camp kind is a byte, append-only (Tarp = 5). `CampStructure::cloth` and `Field` refill count 2 are
  replayed from the journal, not stored. The state hash adds a tent's cloth only when it is dyed, so older hashes
  stand. `places.json` gains `ladder_raised` and `creative`, and both default off.
- **Fire flipbooks:** Unity Labs CC0. **Bench, winch, torch and holder models:** Aaron's.
