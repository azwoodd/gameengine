# Free World | Claude → Codex handoff | 16 December 2026, evening

**Superseded by HANDOFF_FOR_CLAUDE_FIRE_WATER_2026-12-16.md. Build 314 passed. Next free tag 315.**

Claude's weekly usage is nearly used up. Codex takes over all Free World work. Read this file first, then
`DEV_STATUS.md` (current state, with evidence) and `BETA_WORK_BOARD_2026-12-16.md` (the alpha to beta board, by the
owner's spec).

## Rules (unchanged, all still binding)

- Worktree: `C:/Users/Work/.codex/worktrees/worldforge/gameengine`, branch `worldforge/main`. Everything is
  uncommitted on top of the inherited local changes. **Never reset, clean, commit or push.** Do not work in the
  Documents checkout.
- Every build, game run and heavy check goes through `scripts/guard.py` unchanged. One job at a time, one build
  worker, whole machine below 89% CPU and memory, wait while free memory is under 4 GiB. Never kill programs you did
  not start. The runner does all of this:

  ```powershell
  powershell -NoProfile -ExecutionPolicy Bypass -File D:/WorldForge/logs/opus-1412a/run.ps1 -Tag 315 -Steps "build,field,runtime,script:check_fixtures.py:wall"
  ```

  Steps: `build`, `field` (or `field:<test name>`), `runtime`, `script:<name>.py[:arg]`. Logs and stills go to
  `D:/WorldForge/logs/opus-1412a/` under the tag. The runner refuses a tag that exists: **the next free tag is 315.**
- Disposable worlds only. Every check copies the world and compares the owner's save digests before and after. Keep
  the original assets under `D:/WorldForge/assets/incoming/` untouched; convert into new folders.
- `engine/app/Expedition.hpp` and `engine/app/Expedition.cpp` are CRLF; the rest are LF. Keep each file's endings.
- Leave `AYSE_PLAYER_MOTION` unset. Trailer work stays paused. No paid assets, accounts or licence acceptance.
- Measure and reproduce before changing anything. Inspect the stills yourself. Do not report something done until
  a check shows it working in the game.

## Codex progress, 16 December, after tag 300

Aaron prioritised the difficult jobs and added small-log handling at the saw bench. Start with this section and DEV_STATUS. The Claude report below is the inherited baseline.

- Expedition.cpp/.hpp, ExpeditionTimber.cpp and ExpeditionField.cpp handle input, the carry cancel and the two-hand pose using live log endpoints. Field.cpp/.hpp implement the explicit heavy drag and bench placement. ExpeditionCamp.cpp handles the saw bench action. Tests in test_field_handling.cpp, test_field_camps.cpp, check_heave.py and check_bench.py.
- E on a carryable round still carries it. O lifts the nearer end. On heavier rounds E also lifts the end. Walk backwards, E releases. Clear branches and lashings first. R locks the placement preview, Esc returns to automatic placement while keeping the piece.
- 301 reproduced refusal of 291 kg. 302 passed 160 field and 557 runtime checks and heavy lift/reopen. 303/304 aimed at the wrong neighbour in third person. 305 confirmed E shouldered the 29 kg cut in first person. 306 passed native suites, O held the 29 kg cut, E carried it, Esc cancelled free placement. Its last script step failed because the next visit restored the small round on the shoulder. The revised route sets that down first. Inspected lift stills at 301, 302 and 306. The overhead angle cannot establish finger contact.
- Playable tag 307. 161 field tests and 557 runtime checks pass. check_heave.py passed including 0.585 m of backward movement while holding the 291 kg log. Inspected script-check_heave307/lift.png. check_bench.py passed its basic site and reload test. Carry a round 50–135 cm long and up to 44 cm wide to a finished empty saw bench. Stand alongside and press F to load. The bed uses the existing PutDown journal entry. Other structures still reject placement.
- Tag 308 `script:check_bench.py:load:--render` passed end to end on 307. Inspected `script-check_bench-load---render308/loaded.png` and `bench-view.png`. F loaded a 36 kg round, persisted on the bed, F milled it into two 600 × 100 × 100 mm beams plus four 600 × 150 × 25 mm pieces (mill.json). A separate manual LMB cut prompt is still visible below the bench controls. The ordinary E ground preview can report blocked near the bench while F is available. Manual dragging onto the bed with O and E release is not verified end to end. 307 compiler warning C4456 on local id in Field.cpp, no error.
- Tag 309 on 307 passed the old Niagara copy, fixtures (both), bed, tarp, winch and fire checks. Inspected the stills. Aaron reported separated flame specks. See script-check_fire309/tree-burning.png and ground.png. ExpeditionArt.cpp now distributes flames over the trunk up to a heat-dependent front, along wood and in a terrain-following patch. No change to spread, ember ignition, damage or saves. Removed the shadowing warning in Field.cpp. Guard paused 310 at link due to resource pressure.
- No change to the separate M2 approval requirement. Keep motion override unset.

## Claude baseline

- **Playable build: tag 297** (same launch path as before).
- **Regression on it (tags 297 to 300): all passing.** 160 forge field tests, 557 runtime checks. In-game checks:
  bed, tarp, old Niagara save, fixtures on a tree, fixtures on the cabin wall, winch (295), fire (295), lit torch on
  horseback.
- Backups of every engine file touched today, from before each change: `D:/WorldForge/logs/opus-1412a/beds-1612/before/`
  (suffixes `.pre-fertiliser`, `.pre-cloth`, `.pre-restock`, `.pre-wallmount`, `.pre-clearance`), plus
  `hoist-1612/before/` and `fire-1612/before/` from earlier today.

## Done today by Claude, with evidence

| What | Where in code | Check (tag) |
|---|---|---|
| Winch model in moving parts on the Niagara deck, plank-rung ladder; wound state kept in `places.json` | `ExpeditionArt.cpp`, `ExpeditionSurvival.cpp` | `check_winch` (295) |
| Pulley blocks and torches fixed with F to trees, beams, logs; a load tied off at a block | `Fixtures.cpp`, `ExpeditionTimber.cpp` | forge fixture tests; `check_fixtures` (300) |
| **Torches on a cabin's log wall, outside or in** (`HitchOn::Camp = 4`; the knot's `at` is the spot on the wall face). Blocks still need a beam or tree. Spots that would cross a window, its shutters or the doorway are refused (`by_opening`). A torch aimed at a wall takes F before the cot does | `FieldState.hpp/.cpp` (`fixture_host`), `Camp.cpp` (`wall_normal`, `by_opening`), `FieldLife.cpp` (`tether`), `Fixtures.cpp`, `ExpeditionTimber.cpp` (`mountAim` ray on tag `0x4341`), `ExpeditionCamp.cpp` (cot) | `field_torch_fixes_to_a_cabin_wall…`; `check_fixtures.py wall` (294, 298; stills inspected) |
| Spreading fire: Ignite, Douse, BurnOut changes; caps; rain; charred trees | `Blazes.cpp` | `test_field_fire.cpp`; `check_fire` (295) |
| Rain stops under roofs and tarps; roof slopes solid | `ExpeditionCamp.cpp`, rain cover | `check_niagara.py roof` (281) |
| Tent bedroll, cabin cot, F to sleep | `ExpeditionCamp.cpp`, `ExpeditionArt.cpp` | `check_bed` (300) |
| Creative/survival per world (Esc, C); second versioned admin catalogue (`Refill`, count 2) | `FieldState.cpp` (`restock_delta`), `Field.cpp` | forge admin test; `check_refill` (284) |
| Ash fertiliser (`Do::Fertilise = 97`) | `FieldState.cpp`, `Field.cpp`, `ExpeditionSurvival.cpp` | `test_field_grow.cpp`; `check_grow` (285) |
| Five dyed cloths (items 152 to 156); tent keeps its colour; tarp shelter (`CampKind::Tarp = 5`) | `Items.cpp`, `Camp.cpp`, `ExpeditionArt.cpp` (`tarpMesh`), `ExpeditionCamp.cpp` | `test_field_cloth.cpp`; `check_tarp` (300) |
| Torch view: flipbook flame, no screen-filling glow | `ExpeditionArt.cpp` | `check_torch_view` (286, stills inspected) |
| Lit torch held on horseback (Codex's earlier fix, now confirmed) | `ExpeditionField.cpp` (`carryTorch(sitting)`) | `check_ride_torch` (298, stills inspected) |

## Investigated, not changed (decide or carry on from here)

- **"Bear cubs on their own".** There are no cubs in the code. Around Niagara the only native bear is the black bear
  (`fauna-v1/blackbear`, 0.88 m at the back and 1.19 m long by `rig.json`). Next to the brown bear of earlier worlds it
  reads as a cub. Options: scale the black bear up to adult size, about ×1.15 (real adults are 0.9 to 1.0 m at the
  shoulder and 1.5 to 1.8 m long; check the stride with `hip_m`), and/or add real sow-and-cub groups as the owner's
  animal spec asks (`D:/Downloads/Free_World_Animal_Behaviour_Ecology_and_Persistence_Specification.md`). There is a
  `brown-bear-cub` source model in the original fauna library (sheet: `D:/WorldForge/logs/opus-1412a/fauna/sheet0.png`).
  Look at a black bear in game next to a deer before deciding.
- **Bow "always shoots off to the right".** Measured with `scripts/worldforge/check_bow_aim.py` (299): with full draw,
  standing still, shots land within the settled 0.28° cone of where the view was aimed (7 to 14 cm at 24 m), whether
  re-aimed once drawn or not. There is no steady pull right. The cone grows to 2.6° (`Archery.hpp`: `loose_deg`) while
  moving, before the draw settles, or on a short draw, which also flies slower. That probably explains "way off" and
  "not as far". Ask the owner how he shoots, or soften `loose_deg` and the settle time. The arm passing through the
  body with the bow in hand is a separate pose issue, not looked at today.

## Still to do, in order

1. **Creative item catalogue** (spec P0-08): choose items and set counts, beyond the fixed refill.
2. **Embers from a carried torch** that can set cloth, tents and dry ground alight (spec P1-03). Fire spread is in
   `Blazes.cpp`; the ember rate needs care so a walk through camp does not burn it down.
3. **Third-playtest leftovers:** heaving a log of any size by one end, and holding the raised end while walking
   backwards (decided: drag up to 105 kg by hand, heave anything bigger, levers, rope and horse for whole trees); the
   carry preview that gets stuck; the bow arm through the body; the snow look and deeper drifts; one radial menu
   (`RADIAL_MENU_DESIGN_2026-12-15.md`).
4. **Codex's own priorities:** player-built ladders, hinges and joinery (`HANDOFF_NIAGARA_2026-12-16.md`).
5. **Then M2, the Niagara visual pilot** (spec P1-04: bare hills past the 49 m undergrowth ring). The owner's spec says
   each wider stage starts on his separate go-ahead.

## Checks to rerun after any change

`build,field,runtime,script:check_niagara.py:old,script:check_fixtures.py,script:check_fixtures.py:wall,script:check_bed.py,script:check_tarp.py,script:check_winch.py,script:check_fire.py`
(two runs if the guard holds the build for memory; each in-game check takes under a minute).
