# Free World: slow movement, frame drops, knees, held items, riding and animal speed (15 December 2026, evening)

Aaron's playtest reports are in `HANDOFF_GPT_CHARACTER_MOTION_2026-12-15.md` §0. Claude was handed all work, visuals
included, while Codex's usage recovers.

Status labels follow the vault's rule: **Confirmed** (measured or reproduced), **Inferred**, **Proposed**.

## 1. What Aaron's own session shows (Confirmed)

Source: his Alps world, session 17:13:54–17:23 (`D:/WorldForge/worlds/expedition-+46.5982000_+007.9075000/logs/trip-20261215-171354-488175.*`). It was read only; nothing in the world was written.

| Measure | Value |
|---|---|
| Real time / game time | 518.8 s / 454.8 s: **64 s of game time lost (12%)**, so everything ran slow |
| Mean frame rate | 31.6 fps; long stretches at 15 fps (66.7 ms frames); worst 30 s windows 5–11 fps |
| Frames over 83 ms | 429. The main loop runs at most 5 game ticks a frame and **drops** the rest (`main.cpp`: "drop time rather than spiral"), so each such frame loses game time. |
| Slow-frame log lines | 108; the expedition's own tick dominated 98 of them (130–290 ms in a single tick), field rules 0 ms, physics 0 ms |
| GPU | 6 ms median, 22 ms at p95: not the bottleneck |
| His energy | **0** at the end of the session: the survival rules count that as exhausted (`Survival.cpp:233`) |
| His pack | an admin refill. Granted stock weighs nothing until spent, and a pack holds at most 32 kg, so the pack did not block running. |

### Why walking and running felt so slow
1. **Exhaustion stopped the jog** (Confirmed in code). The movement-realism pass (tag 186) added: exhausted → no Shift jog,
   and walking at 85%. Aaron plays with energy at 0, so **Shift did nothing and he walked at 1.19 m/s**. Before that pass
   exhaustion did not affect movement.
2. **Slow frames slowed the game clock** (Confirmed): 12% on average over the session, much more in the worst windows.
3. **The new speeds** (walk 1.4, jog 3.1 m/s) are realistic, but felt slow in the game's scale.

## 2. Changes (implemented; tests and measurements in §4)

| Area | Change | Files |
|---|---|---|
| Exhaustion | A spent player can still jog and walks at full speed. Only the sprint needs energy, and refusing it shows "Too tired to sprint / Eat and rest". The pack-load slowdown is capped at its 32 kg value. | `engine/app/Expedition.cpp` |
| Gait speeds | Walk **2.0 m/s** (a brisk walk at the top of the natural range, under the 2.1 m/s walk-run change), Shift jog **3.6 m/s**, sprint 6.0 m/s unchanged. Codex's expedition animator maps cadence from ground speed: about 129 / 165 / 196 steps a minute, matching real cadence at those speeds. | `engine/gameplay/Character.hpp` |
| Frame-time evidence | The expedition tick is timed in 11 parts. Every slow-frame log line now names the three costliest (`field rules N; trees 210, wood 40, scan 12`), so a player's own log points at the cause. | `Expedition.{hpp,cpp}`, `main.cpp` |
| Hammer facing | The drawn body turned to the camera whenever a hammer was held (`drawField`: `yaw=facing`). It now turns only while a nailing job runs, easing in and out over 0.2 s; otherwise it turns with its own movement. | `Expedition.{hpp,cpp}`, `ExpeditionField.cpp` |
| Rider seat | The horse was drawn pitched up to ±25° and banked up to ±11° with the ground, about its feet. The rider was drawn upright 0.62 m above the same point, with the controller's current rather than interpolated yaw. On a side slope the saddle (about 1.3 m up) swung up to about 0.28 m sideways while the rider stayed put, and the side flipped as the horse turned. Now the rider sits on a seat point fitted to the top of the horse's back and skinned with it, so it follows gait, turn and slope. The rider uses the horse's interpolated yaw and half its tilt. | `ExpeditionField.cpp` |
| Animal chase speeds | Run and burst at the low end of their real ranges: wolves 8 / 12 m/s (were 9 / 15), foxes 6 / 10 (7 / 13), hares 10 / 15 (12 / 19), wild horse burst 12 (13). Deer and bears are unchanged, as are all behaviour rules. Wolves still outrun a sprinting player. | `engine/forge/gameplay/Species.cpp` |

Backups of every file before this pass: `D:/WorldForge/logs/opus-1412a/perf-and-feel/before/`.

## 3. Measured so far

**Tag 198** (guarded build, exit 0; then `check_busy_site.py` on a disposable copy of the Alps world; the original
saves were hashed before and after and are unchanged):

| Phase (real time, renderer on) | fps | Frame p95 | Game clock vs real | Ground speed |
|---|---|---|---|---|
| Standing at the saved spot (32, −263) | 58.4 | 16.9 ms | 0.976 | – |
| Walking | 60.1 | 16.9 ms | 1.000 | 1.91 m/s (2.0 set; uneven ground) |
| Jogging (Shift) | 60.1 | 16.9 ms | 1.000 | 3.31 m/s (3.6 set; still speeding up, uneven ground) |
| "Sprint" (Shift twice and hold) | 58.7 | 16.9 ms | 0.983 | 3.79 m/s: correctly refused, because his saved energy is 0 |
| Standing about 100 m away | 60.0 | 16.9 ms | 1.000 | – |

So the copy does **not** reproduce Aaron's slow ticks from that spot. In his session they came about every 1.4 s at about
300 ms each, in bursts lasting minutes. They began at once when he spawned at (52.56, −240.47) and recurred at other
spots ("marked walk" lines in `D:/WorldForge/logs/play/guard-390-282.log`).

**Leading hypothesis (Inferred, not yet confirmed):** `Expedition::adoptDown` (in the tick's tree loop, every 60 ticks,
for each downed tree within 40 m that the session has not taken over). For a downed stem still leaning more than 0.15
it runs `predictFall` (a fall simulation) every time. If `Field::adopt` then refuses, the attempt repeats for as long
as the player stays within 40 m. The refusals: already taken over, "not a usable stem", or "too much loose wood about"
(`max_logs`). His state lists 17 fallen trees.

**Tag 199** (done): the same measurement started from his spawn point (52.56, −240.47).
- Again steady at **60 fps**, with one 283 ms frame in "other" (streaming) and none in the expedition tick.
- **The slow ticks are still not reproduced.** Untried differences from his session:
  - his live input and camera;
  - riding (he ended mounted);
  - the copy being freshly loaded rather than played for minutes;
  - other work running on the machine at 17:13–17:23.
- Next: replay his route with `--camera-trace`, try riding, and read the slow-frame lines from his next own session, which now name the costly tick part.

`runtime_tests` at 199: 537 checks, **0 failures** (fewer checks than 853 because `AYSE_MOTION_PACKAGE` was unset).

Earlier plan for 199, kept for reference: the same measurement from his spawn point (52.56, −240.47), plus `runtime_tests`.
The new section timers name the costly tick part in `script-check_busy_site199/busy.log` ("slow frame ... field rules N;
<part> ms ..."). If it is `trees`, cache the refusal per tree (or the predicted fall) instead of retrying every second.

## 4. Status at hand-over (usage limit; Claude resumes this work)

- **Playable build: tag 198** (`build198.log`, exit 0). It contains every change in §2. It loaded Aaron's world copy,
  rendered at 60 fps, and walked and jogged as set.
- **Not yet run on 198:** the field, surv and archery suites, and the in-game hunt with reload. Next step: one run with
  `build,field,field:surv,field:archery,runtime,script:check_wildlife.py,script:check_pose_views.py`.
- **Backwards knees: not reproduced; not fixed.** At tag 199 the new test passed: 0 of 2,400 leg-frames had a knee behind its line, before or after IK. So the IK flip below is **not confirmed**, and the prepared patch should not be applied until a capture shows the fault. Next: side-view films at jog and sprint over timber and slopes, frame by frame, and a test with sudden (step-edge) ground offsets.
- Original note: New test `running knees bend forward` in `tests/native/runtime_tests.cpp` runs
  jog and sprint strides over uneven, sloping ground and checks every frame that each knee stays ahead of its
  hip-ankle line. It is built into 198 and expected to **fail** until the fix is applied (tag 199 shows the count).
  - Cause (Inferred from code): `apply_foot_ik` takes the knee's bend side from the animated knee's offset off the new
    hip-target line. Near full extension (running stance) a ground correction can leave it a few millimetres behind,
    which folds the knee backwards for a frame or two.
  - Fix ready, not applied:
    `D:/WorldForge/logs/opus-1412a/perf-and-feel/knee_fix_for_CharacterAnim_apply_foot_ik.json`. Apply it with
    `crlf_edit.py engine/anim/CharacterAnim.cpp <that json>` (in the same folder). It keeps the animated splay but
    never less than 1 cm forward.
- **Bow arm at rest: not fixed.** Code read only (`poseArcher`, `archerGesture`): at rest the free hand should hang at
  the right hip. New script `scripts/worldforge/check_pose_views.py` films the bow at rest from Aaron's angle, the
  front and the right, plus the hammer while walking sideways and riding turns. Not run yet.
- **Hammer facing, rider seat, animal speeds, exhaustion, gait speeds:** built into 198; not yet seen on screen or
  tested by the suites.
- **Next free evidence tag: 200.**

## 5. Second playtest pass (15 December evening, Aaron on build 198)

Aaron's report:
- the walk is right, but the run is weak ("like he shit himself");
- hares hop around like crazy, and animals chase or run crazily;
- a hung tree is a ghost, and "9 + LMB" says it will not move;
- there is no way to stand a log upright;
- building a house is a chore;
- he wants torches, spreading fire, a saw bench and a ready-made frame.

Plans and prompts:
- `BUILD_TOOLS_TORCH_FIRE_PLAN_2026-12-15.md`;
- `ART_PROMPTS_TORCH_SAWBENCH_2026-12-15.md`.

Aaron's research spec (`D:/Downloads/Free_World_Animal_Behaviour_Ecology_and_Persistence_Specification.md`) was read
in part: §0, §3.1, §5.3, §5.3a and §14.

| Change | Evidence |
|---|---|
| **Run:** jog 3.6 → 4.0 m/s. The run pose blend was still keyed to the old 1.4/3.1 m/s, so at the jog the body was about one-third walk pose. Now it is fully the run pose from 3.4 m/s; the walk is unchanged. `field_run` has more hip swing (39 → 44°), knee lift (92 → 104°), arm drive and lean. | Code: `CharacterAnim.cpp` `update`, `field_run`. Film: `script-check_player_motion-sprint206`. |
| **Hares:** measured 8–9 flights in 2 minutes ahead of a walker, each about 25 m, ending 15–24 m from the person. Flushed by a *person*, a hare now runs until about 70 m clear, with longer straight legs. Flushed by a predator it still makes its short dash (a fox still catches some). Flushing distance (6–9 m) is unchanged: hares sit tight, which is right. The galloping hop bounce is lowered. | `field_animal_flight_and_chase_measured` (tag 202): 4–5 flights, ending 42–54 m away. Deer unchanged. |
| **Wolves (corrected):** the first measurement (tags 201-211) was void. The person stood inside the 26 m safe zone around the landing, and the camp world is open water past x 34 m, so no wolf could be added there; the test now checks that each animal is added. On dry land (tag 212), all 6 wolves came at a person standing 18 m off within 7-92 s, and kept at them for 85-99 % of 10 minutes. A wolf 9 m behind a walker reached them in 2.4 s, at a peak of 11.4 m/s. Aaron saw wolves held up by a river "fly at" him. | `field-field_animal_flight212.log` |
| **Foxes:** the earlier speed cut (run 7 → 6, sprint 13 → 10) made a fox slower than a cottontail, so it never caught one (`field_fox_takes_hare_but_never_a_person` failed). Restored to their original values. | Tag 204 failed; tag 206 is the rerun. |
| **Hung trees:** now solid (`syncWood` includes `Where::Hung`). A lodged tree settles into a hung stem by itself within 40 m once it stops, so it is roped and solid like any stem. Pulling a whole hung tree by hand is still refused, by design: cut it or fell the holder. | Code: `Expedition.cpp`. In-game check: pending. |
| **Raise a log as a post:** under the freight rule, a ground log too heavy to shoulder but liftable by one end (`Grip::Drag`) can be planted upright from build mode. Laid flat, or too heavy at both ends, it is refused. | `field_a_heavy_log_is_raised_upright_as_a_post` passes (tag 202). |
| **Torch:** item 137 and recipe 18 (1 stick, 2 bark, 2 cord). It is lit by using it within 1.9 m of a lit fire. The rain (65 % and above) or putting it away puts it out; after 20 minutes it burns down and one torch is spent. The engine makes the fire: 26 flame tongues that trail against the carrier's motion, sparks, smoke, and a point light sharing the flame's flicker. Wildlife treat the carrier as a fire. Aaron's Tripo model was converted to `D:/WorldForge/assets/props-v1/torch.*` (6,000 triangles, 0.60 m, grip-origin like the hand tools). Its original is kept in `D:/WorldForge/assets/incoming/`. The admin refill preset (journal tag 87) is frozen and does not include torches. | Stills: `script-check_pose_views206/torch-*`. Mounting and setting light to things are not done yet. |
| **Saw bench:** Aaron's parts model (43 parts, no UVs) and textured model (one mesh) are kept in `incoming/sawbench-parts-2026-12-15/`. They are aligned within about 5 mm. `bench_import.py` labels each textured triangle by its nearest part, so the parts keep their UVs. | Conversion and gameplay are not done yet. |

**Torch, first look (tag 206):** no flame or light. The flame was drawn before the hand, gated on a tick stamp from
the previous frame; at 20 fps a frame is 3 ticks. It is now drawn right after the character, and the light
accepts a head drawn within 12 ticks. At tag 207 the flame, sparks, smoke and light show at noon and at dusk, and
trail behind him walking and running (`script-check_pose_views207/torch-sheet.png`, `torch-zoom.png`). In daylight the flame
reads more as a soft glow than separate flame tongues: later refinement.

**Fixed-camera stills (tag 206):** the hammer-side and torch-walk stills were empty, because movement follows the play
camera. At tag 207 the hammer still uses the follow camera: the body faces where it walks, confirmed. The torch-walk and run
stills use a side camera he walks across. The run shows a long stride, a high knee and a back kick
(`run-hammer-sheet.png`).

**Flight and chase pacing (Aaron's second note, 15 December):** hares "hopping too far too quick", "not as high", and
running or chasing animals far too fast, with wolves at a river that "flew at me".

| Measured, tag 212 (dry land) | Before |
|---|---|
| Hare fleeing a walker | 8.3 m/s mean, 8.8 peak, 1.77 m bounds at 4.7 a second |
| Deer | 7.5 m/s mean, 3.42 m strides |
| Fox | 5.4 m/s |
| Wolf after a walker from 9 m | 2.0 s chase, peak 11.4 m/s, reached in 2.4 s |

Drawing was ruled out first: animals are blended between sim steps (`ExpeditionField.cpp` `lerp3(a.previous,a.p,...)`).

Change (general, `Wildlife.cpp`):
- **Fleeing:** flat out only while the danger is within twice the animal's alarm distance, moving over 3.2 m/s, a predator,
  or once it is hurt. Otherwise a lope, `trot+0.4*(run-trot)` (hare 5.5 m/s, deer 5.7 m/s, before the pace and breath factors).
- **Chasing a person:** hunters lope at 0.8 of their run and close at the run. The sprint is kept for prey that flees.
  A wolf is still faster than a sprinting person (about 6.3 against 6.0 m/s), and the run is still faster than the jog.
- **Hop:** a slow hop lifts 0.30 of body height (was 0.40), and flat out 0.12 (was 0.16).

The measurement test now enforces: hare and deer mean flight under 6.5 m/s, hare bound under 1.5 m, and a wolf reaching a
walker with a peak under 9 m/s.

**Tag 213:** all pass: field 146/146, runtime 537, and the in-game hunt, farm, save and reload persisted.

| | Tag 212 | Tag 213 |
|---|---|---|
| Hare fleeing a walker | 8.3 m/s, 1.77 m bounds at 4.7 a second | 4.9 m/s, 1.29 m bounds at 3.8 a second |
| Deer | 7.5 m/s | 5.2 m/s |
| Fox fleeing a person | 5.4 m/s | 3.8 m/s |
| Wolf after a walker | peak 11.4 m/s, reached in 2.4 s | peak 7.9 m/s, reached in 2.7 s |

Peaks are unchanged while the danger is close (8.8 m/s), and a fox still catches hares.

**Not changed: how readily wolves come at people.** Aaron's spec (§5.3a) says wolves avoid people by default and hunger
alone never makes them hostile; the game has them hunt a lone person outside camp within a minute or two. That is a
behaviour change for the next pass, and it must leave wolves and bears genuinely dangerous.

**Next free evidence tag: 214.**
