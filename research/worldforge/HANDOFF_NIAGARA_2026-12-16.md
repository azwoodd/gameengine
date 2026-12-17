# Free World | Claude continuation | 16 December 2026

> **Latest (Claude, evening of 16 December): read `DEV_STATUS.md`, then `BETA_WORK_BOARD_2026-12-16.md`.** The
> playable build is tag 294 and the next free tag is 296 (tag 295 is the full regression, all passing). Torches also
> fix to a cabin wall, outside or in (`HitchOn::Camp = 4`; `check_fixtures.py wall`). Added in this pass: spreading fire from a torch, beds (tent
> bedroll and cabin cot, F to sleep), the creative/survival switch (Esc then C), ash fertiliser, five dyed cloths, the
> **tarp shelter** (K, then R to the fifth plan), the ladder kept wound through a reload, and the second versioned
> admin catalogue. New checks: `check_fire`, `check_bed`, `check_grow`, `check_tarp`, `check_torch_view`.

## Before doing anything

The working source is `C:/Users/Work/.codex/worktrees/worldforge/gameengine`, branch `worldforge/main`, HEAD `620ad33`, with inherited local changes. Leave all of them in place. No reset, clean, commit or push. Do not work in the Documents checkout. The existing launch path uses `build/windows-runtime/engine/FreeWorld.exe`. The untouched pre-pass executable was copied to `D:/WorldForge/logs/cabin-study-1512/FreeWorld-223.exe` (SHA256 `53F903A71BFAEA5E0A938B842A2805E20F77DFE45820967D41536B14E0806479`). It predates single-site discoveries. Use it only with a compatible pre-pass world copy.

All builds, game runs and heavy checks use `scripts/guard.py` unchanged. One job at a time, one build worker, below 89% CPU and memory, wait below 4 GiB free. Do not close Aaron's programs. Use disposable worlds and fresh tags in `D:/WorldForge/logs/opus-1412a`. The runner handles Visual Studio and the guard. For example, with $tag set to a fresh number, run from the worktree

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File D:/WorldForge/logs/opus-1412a/run.ps1 -Tag $tag -Steps "build,field,runtime,script:check_niagara.py,script:check_niagara.py:old"
```

## What Aaron wants next

Read `NIAGARA_ALPHA_2026-12-15.md` for the alpha checklist and the rules for building by hand. The immediate objective is to make what the player sees in the starter cabin reproducible from trees, offcuts, rope, pegs, nails and simple tools. Keep the fast K camp plan available. Players should also be able to alter the room dimensions, build a completely different structure and discover techniques without following a kit. Trailer and broader settlement variation are deferred. Continue engine and gameplay work first. Keep Codex's visual modelling. Do not bring pieces or textures from the Tripo examples into the game.

## Changes in this pass

- `engine/app/LogCabin.hpp` generates a staged shell and separate braced door, window trim, shutters, half-lapped corner seats, roof deck and individual tapered shingles. `ExpeditionArt.cpp` caches the meshes and uses the existing game bark, board and cut-end scans. `tests/native/runtime_tests.cpp` checks finite geometry and transverse face penetrations at each build stage with both footprints and three door angles. This test does not prove arbitrary coplanar contacts, moving ropes, the player and terrain are clear.
- `engine/forge/gameplay/LandingCabin.hpp`, `FieldLife.cpp`, `Camp.cpp`, `engine/app/ExpeditionField.cpp`, `ExpeditionCamp.cpp`, `WorldForgeNature.cpp` handle one completed cabin near the existing Niagara pin (43.094823, -79.036943). It uses dedicated ID 0x8e414703 and a single-site Do::Discover. No garden, free loot or player slot. Discovery waits for loaded ground, rejects conflicts and looks near the spawn. Existing farms are unchanged. A previously saved world should gain the building on visiting the pin if there is a clearing. The house is kept where discovered when the player returns. The two-site and three-site discovery format still replays. No new journal opcode. A newly saved one-site discovery needs the updated executable.
- The wider Niagara site alone has a covered porch and rear work platform. Local +Z is the door. The rear is -Z. The old 3 m quick camp plan uses the same shell without those additions so it fits existing saves. The lower right HUD map already draws camps.
- `Expedition.hpp/.cpp`, `ExpeditionCamp.cpp`, `ExpeditionField.cpp` and `ExpeditionArt.cpp` implement a local demonstration ladder. F by the hanging control loop winds or unwinds twin ropes and short wooden rungs. F by the ladder climbs up or down. There are simulated rope rails, an interpolated character transfer and alternating limb poses. This is a fixed example with a guided climb. A separate placeable ladder recipe, swept player clearance for arbitrary user builds, fall interruption and individual rungs as timber records are still needed. It resets to lowered on a new visit.
- `ExpeditionTimber.cpp`, `Field.hpp/.cpp` and the app controller add a separate hoist mode to the existing rope. Tie to a timber load first, aim at an overhead, near-horizontal built member or the rear platform's crossbeam and press F. Hold LMB to reel in, release to hold, hold C to pay out, E releases. A provisional 30,000 kg total limit applies to the lashed group. The field solver uses the actual combined mass, spring and lashings. No changes to normal unaided pull strength. This is a transient rig, not an inventory item. Saving releases the rope and settles the timber using the existing Do::Moved path. Native test `field_hoist_lifts_lashed_logs_pays_out_and_reloads` in `tests/forge/test_field_lashing.cpp` uses two real lashed stems. It does not prove the full weight limit, every attachment class or a complete UI playthrough.
- Also touched `ExpeditionHud.cpp` and the camp and field files above. Added clearer length and consumption hints, mill yield from preview, Esc to unpin manual placement, a tent bedroll and doorway crouch, improved tent side collision and visible torches in first person and mounted poses. Existing Z rest rules apply. No spreading fire or new sleep shortcut. These smaller changes need their own input and visual checks. Native camp tests in `tests/forge/test_field_camps.cpp` exercise the beam count and Niagara discovery.
- `scripts/worldforge/check_niagara.py` uses disposable copies and checks original save hashes. Modes include fresh (default), old, quick (headless F sequence) and torch. Recheck available tags before launching.

## Remaining gameplay work, in order

1. Start from the latest test notes below. Reproduce rope attachment and release by actual inputs. A hoist is general equipment, not a ladder-only trick. Make a recoverable pulley block and mounting action for supported members. Track the attachment along the moving beam, validate loads on supports, guard against lifting through a structure, and cover other physical loads. Preserve the normal limits on hands and ordinary rope. A saving belay needs a journalled anchor and suspended state. Never silently duplicate a load when disconnecting or reloading. Check the provisional 30,000 kg combined cap at both boundaries.
2. Make the demo reproducible in free building. A pair of side ropes takes cut rungs made from planks or narrow treetops. Validate both attachments, spacing, clearance and reach. Implement matched seats, sockets, hinges, braced door panels, free floor/roof support and weather protection as described in the alpha note. One nail swinging under gravity is not yet a hinge item. Keep the old volume-based camp path for replay. Never charge a new recipe against an old change.
3. Finish logs, heavy heaving, hand contact, resting on supports and on the saw bed, physical feed and cut choice. Read `THIRD_PLAYTEST_PLAN_2026-12-15.md` for the remaining playtest reports. It is historical context, especially the superseded art instructions. Remaining topics include torch interactions and mounts, unified radial, survival and tent checks, cub grouping, snow, character feedback and distant wildlife. Leave any new modelling and extensive visual work for Codex. Test previous lead, pet and stream failures. Protect the saves and keep trailer work paused.


## Test record

All tag paths below are under `D:/WorldForge/logs/opus-1412a`. No original save or incoming asset was edited.

- Tags 224 and 225 were compile iterations. Tag 226 compiled, field 148 and runtime 537 passed. The first Niagara check asked for ready too early. Tag 227 replayed a copy successfully after allowing the terrain to load.
- 228 caught top log ends penetrating the roof. Trimmed them. 229 passed all 557 runtime checks plus the rendered porch, rear, door and persistent discovery checks before the work deck. Do not use those earlier coordinates to find the current cabin.
- 230 is the current native field suite, 149 passed, 0 failed. Includes a paired lashed load raised, held, lowered and released, then replayed. No suspended-save test or end-to-end player beam targeting test yet.
- 231 compiled after a guard stop and automatic retry. The new geometry test caught the rear axle blocks crossing the crossbeam. Corrected the bearing height and moved the drum clear of the decking. 232 quick and old passed before the clearance adjustment. On the fresh test the feet reached 143.283 m on a site at 141.033 m. The copy of the existing save found a clearing 10 m west and 8.25 m south of the landing. The fresh test found one 3.5 m east and 9.5 m south. Site selection depends on free space.



## Latest checkpoint for Claude

**Build 233 linked FreeWorld.exe successfully. Runtime 557/557 passed, including the corrected rear deck geometry. Field 149/149 passed at 230. Next free evidence tag 234.** No new journal opcodes. Confirm the next free opcode from FieldState.hpp before extending it.

At handoff the guarded tag 233 rendered and old-copy checks were queued/running. Let the existing run.ps1 finish before starting a build or game. Read only the last few lines of `script-check_niagara233.log` and `script-check_niagara-old233.log`. If the first check fails the runner will skip the second one. Verify the screenshots in `script-check_niagara233/` (porch, rear, climb, inside) when present. The earlier 229 pictures predate the deck. The latest visuals, exact foot and hand contacts, first-person torch, mounted torch, tent, pin cancellation and manual hoist inputs have not had final visual review. Do not treat the stress limit as a measured load. No new work by Codex will run after the queued checks.

Use this file before the old handoffs. The game can be launched via the usual launcher once the guard is free. Worktree is left uncommitted.

