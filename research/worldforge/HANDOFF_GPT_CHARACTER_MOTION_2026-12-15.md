# Free World · Ayse Engine — character and motion: handoff to GPT

**16 December update. Read [HANDOFF_NIAGARA_2026-12-16.md](HANDOFF_NIAGARA_2026-12-16.md) first for the current build, tests and remaining work.**

**From:** Claude (Opus), 15 December 2026. **To:** GPT / Codex, continuing the brief "Character Realism, Animation Library, Performance Capture and Gameplay Integration" (the implementation handoff of 15 December 2026).
**Purpose:** say exactly what exists, what was tested, what is still open, and what to do next, section by section against that brief. Labels: **Implemented** (built), **Tested** (with the test named), **Experimental**, **Proposed** (not built), **Not started**.

Nothing here has been seen on a body in the game. Every clip is `review: pending_visual`.

---

## 0. Read first

### Newest: Aaron's third playtest (night of 15 December). Read `THIRD_PLAYTEST_PLAN_2026-12-15.md` first: torch, lifting, bench, wording, tents, bow, snow, animals, one radial menu, and the log cabin rebuilt from his Tripo models. No code was changed after it; the playable build is still 221 (game 223).

### Latest: saw bench, built and tested (15 December, late evening; read the "Saw bench: built and tested" section of `BUILD_TOOLS_TORCH_FIRE_PLAN_2026-12-15.md`)

- **Playable build: tag 221 (game rebuilt at 223).** Field 147/147, runtime 537 checks with 0 failures, and the in-game bench check and the hunt with save and reload pass.
- Aaron's saw bench is a fourth camp plan (`CampKind::Bench`).
  - It is fed like a sash mill: a log lies in line with the bed, one end on the in-feed. F saws it through; R picks cabin beams or boards.
  - The pieces come out past the saw frame. No hand saw is needed, in a quarter of the strokes.
  - Assets: `D:/WorldForge/assets/bench-v1/`.
- **Decided by Aaron, build next:** dragging by one end up to 100 kg (already 105 kg in the game, `Expedition.cpp`; 62 kg is only the engine tests' default); heaving an end onto the bench, or pushing a log upright, at any size (slower and more tiring when heavier); realistic tools (lever, rope, horse with rope) for moving heavy logs and whole trees.
- Then: the torch holder (`D:/WorldForge/assets/incoming/torchholder-2026-12-15/`), mounting, setting fire to things, and spreading fire.
- Aaron wants one radial menu for every tool and action. Design: `RADIAL_MENU_DESIGN_2026-12-15.md` (proposed, staged; no code yet).
- **Next free tag: 224.** Journal `Do` tags are unchanged (next free 89).

### Earlier: Aaron's second playtest of 198, handled the same evening (read `PERF_AND_FEEL_2026-12-15.md` §5)

- **Playable build: tag 213.** Field 146/146, runtime 537, in-game hunt, save and reload PASS. The motion library stays off.
- **Speeds:**
  - Player: walk 2.0, run 4.0 (full run pose from 3.4 m/s), sprint 6.0.
  - Fleeing animals lope unless the danger is close or fast.
  - Hunters chase a person at a lope and close at a run (wolf peak 7.9, was 11.4 m/s). Hares hop lower.
  - Foxes restored.
- **Correction:**
  - Wolves *do* hunt a lone person outside camp, within 7–92 s at 18 m.
  - The earlier "they never came" was a test placed in the landing's safe zone and in the camp world's water.
  - Making wolves avoid people by default (spec §5.3a) is still open.
- **Built and seen:**
  - The torch (item 137): an engine flame and light that trail with movement.
  - Hung trees are solid.
  - A dragged log can be planted as a post.
  - The hammer no longer forces the facing.
- **Saw bench:** Aaron's 43 parts carry the textured model's UVs (`D:/WorldForge/logs/opus-1412a/bench214/`); packing
  and gameplay are next.
- **Plan:** `BUILD_TOOLS_TORCH_FIRE_PLAN_2026-12-15.md`.
- **Next free tag: 215.**

### Claude's earlier pass on these reports (15 December evening, paused at the usage limit): read `PERF_AND_FEEL_2026-12-15.md`

- **Playable build: tag 198.**
- **Running engaged nowhere for Aaron:** his energy is 0, and the tag-186 rule "exhausted means no jog, walk at 85%" applied. Fixed: only the sprint needs energy.
- **New speeds:** walk 2.0, jog 3.6, sprint 6.0 m/s.
- **Game-clock loss:** his session lost 12% of game time to frames over 83 ms. The expedition tick spiked to about 300 ms, periodically and only in some places; the leading suspect is `adoptDown` retries. Slow-frame log lines now name the tick part.
- **Built:** the hammer turns the body only while nailing; the rider sits on a skinned seat point on the horse; chase animals' run and burst speeds are lowered.
- **Not done yet:**
  - backwards knees: not reproduced, because the new running-knee test passes on the current code;
  - the bow arm;
  - running the test suites on 198 and filming the changes.
- The busy-camp slowdown did not reproduce on a copy, at 60 fps from both his saved spot and his spawn point (tags 198–199).
- **Next free tag: 200.**

### Latest owner playtest, 15 December 2026 — Claude takes full production

Aaron is handing **all work including visuals** to Claude for now. This supersedes the ownership split and earlier next-step order below. Codex stopped after updating this note. No new fixes, builds or tests. The following are player reports, not independently reproduced. Last playable build 196, 853 runtime checks passed. Captures 196–197 did not exercise all of these conditions. Next free evidence tag **198**. Keep the library off by default. Preserve earlier changes and the working executable.

1. **Check whether running actually engages before tuning speeds.** Aaron says walk and run both feel extremely slow, possibly no run at all. His desired walk feels like what he currently experiences as run, with a slightly faster run above that. This is a feel target, not a confirmed numeric speed. Test ordinary live keyboard input, not just scripted flags. Trace Shift, double-tap and hold Shift, L3, gait selection, actual displacement, stamina, slope, pack, tool, rope and job restrictions including the view.run gate in Expedition.cpp. Compare fresh flat-ground play with a copy of the affected save. Distinguish missed input, animation, low frame rate and true speed. Prior 1.4/3.1/6.0 m/s settings are reference only.
2. **Frame drops near construction.** General choppiness gets much worse near accumulated wood and built structures. Prioritise profiling a disposable copy of the player's busy site versus clear ground, same camera/settings and route. Check frame-time spikes, simulation ticks, CPU/GPU, loose timber, structure updates and draws. Document measured before/after frame times and fix the demonstrated bottleneck. Never write to the original save.
3. **Intermittent backwards knees.** Every few running steps one or both legs appear to bend the wrong way, too quick for a still. Capture multiple cycles from the side at jog and sprint, including turns, transitions, slopes and uneven timber. Inspect frame by frame and compare the knee bend direction before/after IK. Start with the default procedural field_run and apply_foot_ik in CharacterAnim.cpp. Compare opt-in 181 separately. Do not assume the library is responsible.
4. **Third-person arm visibility and hammer facing.** At rest holding the bow, one arm appears missing or buried against the torso from the elevated front/side camera. Aaron's screenshot is at `D:/WorldForge/logs/opus-1412a/aaron-player-pose-35ea5510.png`. Check the whole arm silhouette, sleeves and hands across equip, idle, movement and camera orbit, including the recent back-mounted quiver pose. Holding a hammer also seems to force a facing direction. Check the held-item facing override in Expedition.cpp, separate camera control from actor yaw, and preserve deliberate alignment while actually working.
5. **Mounted rider drift.** Seat is still offset and can appear to switch sides when turning. Verify rider and horse use the same interpolated transform and a stable saddle-local anchor. Check both turn directions, transitions, slopes and all gaits from front, rear and side. Record relative seat error over time.
6. **Animal travel feels too fast.** Chase involving wolf, fox and possibly rabbit/hare, plus horse movement. Leg cadence may look plausible while ground travel appears excessive. Measure actual speed and stride separately and compare to the player after input and frame times are addressed. Check ridden and wild horses. Preserve working wildlife behaviour.

Update sections 1 and 7 with evidence, remaining issues and the next free tag. Keep the existing guard, single-worker builds and disposable-world rules. No reset, clean, commit or push. The historical notes below describe prior passes.

**New on the afternoon of 15 December (Claude: movement realism; read `MOVEMENT_REALISM_2026-12-15.md` first).**

*Player gaits.*
- Walk is now **1.4 m/s** (was 1.8).
- Shift is now a **3.1 m/s jog** (was a 5.4 m/s run).
- A new **6.0 m/s sprint**: double-tap and hold Shift, or click L3. It lasts about 18 s on one breath.
- Acceleration, braking, turning, slope, pack weight and exhaustion are all modelled.
- The procedural animator keeps its 1.8 / 5.4 m/s calibration (`anim_walk_ref`, `anim_run_ref`) and scales playback
  with ground speed.

*Animals.*
- Every species has a real walk, trot, run and sprint, and leg cycles set by its hip height. Before, legs turned over
  up to 1.5× too fast (bears) or about 0.5× (walking deer).
- Left for you: leg swing amplitude and the horse clip paces (MOVEMENT_REALISM §3.4).

*Motion library, version 5.*
- Knee roll fixed. **But ACCAD Male1 and Male2 also have the neck and head rolled about 82°** (found at tag 191; in version 4 too): use **no** motion from them yet. Usable machine-pass clips: 928.
- Footstep events, root tracks for sequences, one-stride loops.
- **No jog or sprint clip exists in the data** (§4.3 there).

*Package 190.*
- `D:/WorldForge/logs/opus-1412a/motion-package-190` (Male1 idle and walk) loads, but the character looks back over his shoulder (tag 191). **Not recommended.**
- **Package 181 stays the recommended package.**

*Your adapter and the game.*
- Your opt-in adapter is untouched and still off by default.
- Tags 186–191 used; the **next free tag is 192**.

**Who does what.** Aaron, 15 December about 04:00: *"dont you do anything personally that is visual leave that to codex in the morning but you can build the underlying systems simulations, collections etc"*.
- **Claude did the non-visual side:**
  - the collector, licences, storage guard and downloads;
  - motion conversion, retargeting, clean-up and QA;
  - the clip format check, the motion-matching database and the tests.
- **GPT/Codex owns everything on screen:**
  - skin, eyes, hair, face, clothing, rig and weights;
  - tool and hand poses;
  - the decision to put library motion on the player, and how.
- No library motion is switched on in the game. The player still uses the engine's procedural animator.

**Where.**
- Worktree: `C:\Users\Work\.codex\worktrees\worldforge\gameengine`, branch `worldforge/main`, HEAD 620ad33. **Nothing is committed.** Do not reset, clean, commit or push. Do not work in the Documents checkout.
- Motion library (data, not in the repo): `D:\Downloads\AyseMotionLibrary`.
- Evidence: `D:/WorldForge/logs/opus-1412a`.
  - Runner: `run.ps1 -Tag N -Steps '...'`. It refuses to overwrite an existing tag.
  - The next free tag is **192** (see `FREE_WORLD_HANDOFF_2026-12-15.md`). Journal `Do` tags: the next free one is 89; never reuse one, because old saves must replay.

**Machine rules (Aaron's, still in force).**
- Every build and game run goes through `scripts/guard.py`, one heavy job at a time, single-worker compilation. Never disable or change the guard.
- Keep the whole machine under 89% CPU and memory; aim for 80–85%.
- The guard will not start a job, and stops one, when less than 4 GiB of physical memory is free. With Aaron's apps open about 5 GB is free, so a build may wait. Retry once memory frees up. Never close Aaron's programs.
- Use disposable test worlds and fresh evidence folders. Keep saves and original assets intact.

**Other notes to read.**
- `MOVEMENT_REALISM_2026-12-15.md`: the new gait speeds (player and every animal) with sources, the leg-cadence audit, library version 5 and the clips for the new speeds.
- `AYSE_CHARACTER_MOTION_STATUS.md`: full detail, every fault found and fixed, and commands.
- `HANDOFF_FOR_CHARACTER_AGENT_2026-12-15.md`: Aaron's in-play reports for you, and the parked survival clothing. The reports are the saw arm, the first-person axe, the hairline, the quiver at the hip and the red glow at night.
- `HANDOFF_CHARACTERS_AND_ARCHER_2026-12-14.md`: your own last notes on the character pass.
- `FREE_WORLD_HANDOFF_2026-12-15.md`: game state.

---

## 1. Milestones at a glance

| Milestone (brief §12) | State | Owner of what is left |
|---|---|---|
| **M0** audit and baseline | **Done for the non-visual parts.** Implementation map, machine and storage measured (status file "M0 audit"). Not done: before-screenshots and timings of the characters themselves. | GPT/Codex (visual baseline) |
| **M1** collector, run, licences | **Implemented, tested, run** on 4 sources (§3 below). Not done: Quaternius (manual download), any human, face or hair assets (`raw/humans`, `raw/face` are empty; Codex already works from local MPFB and `D:\Downloads\CharacterTextures`). | Aaron (Quaternius); GPT (only if a human-asset gap is found) |
| **M2** processing and improved humans | **Motion: implemented and tested** to the engine loader (§4, §6). No clip is visually approved. **Humans 2.0: not started by Claude**; Codex did a character pass on 14–15 December. | GPT/Codex |
| **M3** responsive locomotion and actions | **Expedition calibration active. Library opt-in.** `engine/anim/CharacterAnim.{hpp,cpp}` and `engine/app/main.cpp` select a 112/160/196 step-per-minute walk/jog/sprint at 1.4/3.1/6 m/s. Keep `AYSE_PLAYER_MOTION` unset for procedural, or point it at `D:/WorldForge/logs/opus-1412a/motion-package-181` for idle and walk. Procedural jog/sprint in both modes. No gameplay tuning. | GPT/Codex |
| **M4** capture and cinematics | **Not started.** No footage exists. | later |
| **M5** quality, performance, handoff | **Visual pass 196 playable, reviewed through 197. Next free tag 198** supersedes section 0. No commit. Library stays off by default. | GPT/Codex |

---

## 2. The engine as it is (what the motion must fit)

- **Animator:** `engine/anim/CharacterAnim.{hpp,cpp}`, `CharacterAnimator`. Ozz is integrated (`cmake/Dependencies.cmake`).
  - It runs a 17-joint procedural skeleton, with clips built at start-up for `MoveState` Idle, Walk, Run, Jump, Fall, Land, Wade, Swim, ClimbOut and Seated (`engine/gameplay/Character.hpp`).
  - It handles state blending and gait phase.
  - Foot IK (`apply_foot_ik`): two-bone legs on ray-cast ground, a pelvis drop, and feet tilted up to 30° to the ground normal.
- **Authored packages:** `CharacterAnimator::load_package(dir)` loads a `bobbin_humanoid_v1` package (23 bones) with clip JSON.
  - Each frame holds 10 numbers per joint (t3 r4 s3), at most 2,400 frames, fps in (0, 240].
  - idle, walk and run are required; gait is synced by `root_speed_mps`; hot reload works.
  - **A clip joint with an unknown name is skipped silently, leaving that bone at rest.**
- **Free World's player and every garment use the 17-joint rig, not the 23-bone standard.**
  - `ExpeditionField.cpp` (about line 1444) reads `game.animator().model_matrices()` as 17 joints in a fixed semantic order, against `bind[]` (`ExpeditionArt.cpp` about 208).
  - It then layers the tool, bow and glove poses (`PalmRig.hpp`, `poseArcher` in `ExpeditionBow.cpp`).
  - People: Codex's SKM1 characters, CPU skinning, wardrobe (`People.inl`).
  - So loading a 23-bone package directly would break the 17-index pose code and the SKM1 clothing. See §5 for the proposed route.

---

## 3. Collector and sources (brief §2–§4)

**Implemented, tested and run.**
- Code: `tools/motion_library/` (`collect.py` CLI). Launcher: `D:\Downloads\AyseMotionLibrary\Ayse Motion Collector.cmd` (a menu; nothing runs until a choice is made).
- Commands: `init`, `status`, `scan`, `plan --profile`, `download --profile`, `verify`, `extract --source`, `convert --source` (FBX through guarded headless Blender), `process --source`, `features`, `report`, `clean`.
- **Storage:** a process-safe ledger with a 30 GB cap and a 70 GB floor on D:, reservations for in-flight work, archive member checks (zip bombs, unsafe paths, junctions), `.part` downloads resumed only on a matching ETag, and HTML-as-zip rejected. Tested in `tests/test_motion_library.py`.
- **Use so far:** 4.49 GB of the 30 GB cap (peak 4.51 GB); D: 162.3 GB free (floor 70 GB).

| Source | What was taken | Licence | Runtime | Public SDK |
|---|---|---|---|---|
| ACCAD Open Motion | 3 BVH zips, 15.7 MB, 299 takes | CC BY 3.0 | yes, credit | yes |
| 100STYLE (Zenodo 8127870) | original BVH zip only, 1.47 GB (MD5 checked), 112 takes; the 14.75 GB processed archive is catalogue-only | CC BY 4.0 | yes, credit | yes |
| CMU Graphics Lab | the official `allasfamc.zip`, 1.08 GB, sha256 recorded; **126 hand-picked survival takes** in 39 subjects (chopping, sawing, hammering, digging, ladders, swimming, carrying, getting up, stairs, and more) | CMU terms: commercial products yes; resale, even converted, no | yes | **no** (`open_sdk_ok: false`) |
| Microsoft Rocketbox | 64 in-place FBX (social, idle, sit, drink, knock, crouch), 199 MB, each checked against its git blob hash | MIT | yes | yes |
| Quaternius UAL 1 and 2 | **not taken**: the itch.io page is pay-what-you-want; the agent may not accept terms or pay | CC0 | — | — |

Rejected or quarantined:
- LaFAN1, the Ubisoft data bundled with Daniel Holden's Motion-Matching code (CC BY-NC-ND);
- everything GTA/FiveM-derived in `D:\Downloads`;
- Rokoko and Mixamo (need an account or terms acceptance).

The cgspeed BVH conversion of CMU is hosted only on MediaFire pages that would have to be scraped, so CMU's own ASF/AMC archive is used, through a new reader tested against an independent Acclaim reference. This is recorded as `DEC-2026-0014`, proposed; Aaron may prefer the BVH as a manual drop-in.

Credits: `D:\Downloads\AyseMotionLibrary\reports\THIRD_PARTY_NOTICES.md`.

---

## 4. Processing pipeline (brief §5)

**Implemented and tested** (`tools/motion_library/process.py`, processing version 4).

The pipeline, in order:
1. **Read:** BVH, CMU ASF/AMC, or FBX (headless Blender writes an `.npz`).
2. **Frame:** Blender's frame, metres, facing −Y. Up, facing and handedness are decided by a vote over the whole take, not from one frame.
3. **Standardise:** re-express the source on the standard rest pose.
4. **Retarget:** rest-relative retarget to `bobbin_humanoid_v1` (the Blender add-on's `retarget_frames`).
5. **Segment:**
   - sequences of up to 20 s with their travel kept, cut at left heel strikes, for motion matching;
   - for locomotion, the best two-stride loop, made in place and turned to face forward.
6. **Clean up** (the add-on's `motion_cleanup`): smoothing, foot contacts, foot lock, grounding.
7. **QA:** finite values, pelvis height, toes above ground, angular-speed pops, backwards knees, **knee roll** (new), foot-lock effort, hip drop, cadence against the timebase, retarget fidelity, and a round trip under 1 mm.
8. **Write:** clip JSON, plus the catalogue record with full lineage: source, archive member, sha256, licence, mapping, units, timebase, decimation, processing version and QA.

**Changed today, 15 December afternoon** (decisions `DEC-2026-0015`; lessons `LES-2026-0004` and `0005`):
- **Foot lock keeps the captured height.**
  - Before, the lock pinned each planted ankle at the lowest height it reached during the whole plant. Whenever the heel rose or the capture wobbled on a nearly straight leg, the only way to reach that height was to drop the hips. 395 clips were flagged for that alone.
  - It now pins only the horizontal position, which removes sliding the same way.
  - This is a new add-on option, `lock_height`. The add-on's default is unchanged and bit-identical, so Blender's Publish Character behaves as before.
- **Knee-roll check.** A knee is a hinge, so the shin should bend in the thigh's own forward plane. ACCAD's Male1 and Male2 clips passed every earlier check with their thighs rolled about 89° about their own length. Rocketbox is affected less (female set 24°, male −16°, medians over the clips that bend enough to measure).
  - Their rest poses have the knees facing along the hip line, and the rest-to-rest mapping carries that onto the standard thigh.
  - Joint positions stay right, so position checks cannot see it. On a skinned leg the thigh would twist and the kneecap would point sideways.
  - Clips over 20° are now flagged. **The roll is not corrected yet** (§8, item 1).

**Results** (full rebuild, processing version 4; version 3 in brackets):

| Source | Takes | Clips (sequences, loops) | machine_pass | flagged | Rejected |
|---|---|---|---|---|---|
| 100STYLE | 112 | 768 (682, 86) | **672** (326) | 96 (442) | 0 |
| ACCAD | 299 | 352 (308, 44) | **90** (217) | 262 (135) | 0 |
| CMU survival set | 126 | 151 (145, 6) | **93** (36) | 58 (115) | 0 |
| Rocketbox | 64 | 88 (88, 0) | **61** (68) | 27 (20) | 0 |
| **All** | **601** | **1,359 (1,223, 136)** | **916** (647) | 443 (712) | 0 |

Every clip was compared with version 3 (`D:/WorldForge/logs/opus-1412a/motion-v3-before-heightlock/compare-v4.txt`):
- The same 1,359 clips in both versions.
- 421 clips moved from flagged to pass; 152 moved from pass to flagged, of which 149 are the new knee-roll flag (real rolled thighs that used to pass wrongly), 9 toe-below-ground and 1 cadence.
- Clips flagged for hip drop: 557 → 8. Hip drop median 2.7 → 0.9 cm, p95 6.4 → 1.7 cm.
- Toe-below-ground flags: 120 → 71.
- Planted-foot slide after the lock is unchanged (2 clips over 3 cm in both), so the horizontal pin still holds.
- Peak angular speed median 596 → 510 deg/s (probably the hips no longer dipping at the ends of plants; inferred, not traced).
- Knee roll by performer (median of each clip's worse leg):

  | Performer | Roll | Clips over 20° |
  |---|---|---|
  | 100STYLE | 5° | 0 of 715 |
  | ACCAD Female1 | 0.9° | 0 of 92 |
  | CMU | 1° | 0 of 130 |
  | **ACCAD Male1** | **−89°** | all 82 |
  | **ACCAD Male2** | **−89°** | all 160 |
  | Rocketbox female | 24° | 7 of 11 measured |
  | Rocketbox male | −16° | 2 of 9 measured |

  Clips whose knees never bend 30° cannot be measured, so standing clips from these performers are not flagged, but carry the same roll.

**Engine loader:** every clip is checked against `load_package`'s rules by `tools/motion_library/contract.py`, including joint names. Result: **all 1,359 clips meet every rule** (skeleton, frame rate, frame count, row shape, finite unit quaternions, every joint name known).

**Motion matching (data only):** `processed/motion_matching/features.f32` plus `index.json`.
- 27 features a frame in the character's frame (faces −Z, Y up): foot positions, foot and pelvis velocity, and the trajectory position and facing 1/3, 2/3 and 1 s ahead.
- Normalised, with each row's clip and frame; brute-force `search` in `features.py`.
- 328,110 rows from 681 sequences (version 3: 179,663 from 420).
- Built only from machine-pass locomotion and idle sequences. CMU rows are runtime-only. No neural model.

---

## 5. The integration boundary — the main decision for you

The library's clips are 23-bone `bobbin_humanoid_v1`; the game's player and clothing are 17 joints.

**Proposed** (not built; it changes what is seen, so it is yours): a load-time adapter that samples a standard clip and writes the 17 joints, leaving meshes, clothing and the procedural fallback alone. The name map:

| Standard bone (23) | Game joint (17, `kJoints` in `CharacterAnim.cpp:37`, order `enum J`) |
|---|---|
| pelvis | pelvis |
| spine_02, spine_03 (spine_01 folded into spine) | spine, chest |
| neck_01, head | neck, head |
| upperarm_l, lowerarm_l, hand_l (clavicle folded into chest) | l_shoulder, l_elbow, l_hand |
| upperarm_r, lowerarm_r, hand_r | r_shoulder, r_elbow, r_hand |
| thigh_l, calf_l, foot_l (ball dropped) | l_hip, l_knee, l_foot |
| thigh_r, calf_r, foot_r | r_hip, r_knee, r_foot |

Carry each bone's rotation relative to the standard rest onto the game joint's own rest, and rebuild positions from the game's offsets. Do not copy model matrices, because the proportions differ. Foot IK already switches names when a package is loaded (`CharacterAnim.cpp:605` and `:648`); keep that in step.

Put it behind a flag with the procedural animator as fallback. Then check foot IK, `PalmRig` grips, `poseArcher` and the clothing on top.

**Root motion and ozz precision.**
- The loops are in place, and each carries `root_speed_mps`, which the animator already uses for gait sync.
- The sequences keep their travel: up to 8.75 m from their start (median 3.55 m; 15 sequences beyond 8 m, none beyond 16 m). Ozz stores translations as half floats (`animation_builder.cc:243`): 4–8 m from the origin rounds by up to about 2 mm, 8–16 m by up to about 4 mm.
- So make a sequence in place, with root travel as a separate track, before building it into ozz. Never apply root travel twice.

**Trying clips in the engine without touching the game.**
- `tools/motion_library/package.py` (functions only, no CLI) makes a disposable package. It contains the library skeleton, an idle, a walk and a run clip, and `golden_fk.json` from Python forward kinematics:

```
python -B -c "import sys; sys.path.insert(0,'tools/motion_library'); import package; package.make('D:/Downloads/AyseMotionLibrary', 'D:/WorldForge/logs/opus-1412a/motion-package-NNN')"
```
- `make(lib, out, picks)` takes `picks={'idle': clip_id, 'walk': clip_id, 'run': clip_id}`. Without it, the first machine-pass idle sequence, forward walk loop and forward run loop are chosen, by id.
- The native test "library clips (Ayse motion library)" in `tests/native/runtime_tests.cpp` loads the package through `load_package` when `AYSE_MOTION_PACKAGE` is set, and is skipped otherwise:

```
$env:AYSE_MOTION_PACKAGE = 'D:/WorldForge/logs/opus-1412a/motion-package-NNN'; & powershell.exe -NoProfile -ExecutionPolicy Bypass -File 'D:/WorldForge/logs/opus-1412a/run.ps1' -Tag NNN -Steps 'build:runtime_tests,runtime'
```
- **Tested** at tag 181 (processing version 4) with the starter package `D:/WorldForge/logs/opus-1412a/motion-package-181`: ACCAD Female1 idle ("stand", a 3 s sequence), ACCAD Female1 forward walk loop (1.12 m/s) and 100STYLE neutral forward run loop (1.47 m/s; flagged only for its loop ends differing 0.17 against a 0.15 limit). Ozz sampling matched Python within **1.35 mm** (walk, right foot); the test also checks the character faces −Z and the left hand is on −X. The whole runtime suite: 810 checks, 0 failures (tag 150 had 518; the new test adds exactly 292). Evidence: `runtime181.log`, `build-runtime_tests181.log`. Tag 180 ran the same test on a version 3 package (1.14 mm).

**Choosing clips.** Read `D:\Downloads\AyseMotionLibrary\catalogue\clips.json`, keyed by clip id. Filter on:
- `qa_status` (`machine_pass` or `flagged`; `qa.flags` gives the reasons);
- `kind` (`loop` or `sequence`), `category` (`locomotion`, `idle`, `action`) and `tags`;
- `open_sdk_ok` and `mean_speed_mps`.

The style-condition tags from 100STYLE (old, limping, crouched, rushed, depressed, walking stick, and so on) are candidates for optional states. **Never use them as defaults.**

---

## 6. What the data cannot do yet (be honest with it)

- **Knee roll:** ACCAD Male1 and Male2 (about 89°) are flagged and not corrected; so are the Rocketbox clips that bend a knee over 20° off (female set 24°, male −16°). Standing clips from these performers cannot be measured, so they are not flagged, but they carry the same roll. Do not use any of their leg motion on a skinned body until §8 item 1 is done. ACCAD Female1 (0.9°), 100STYLE (5°) and CMU (1°) are fine.
- **CMU subjects 79 and 80:** straight standing legs bow backwards 14–19° (up to 43° in chopping take 79_01). This is in the data, so they stay flagged.
- **CMU glitch takes, in the files themselves:** 111_03 (left thigh jumps about 115° in one frame), 03_02 (right arm zero until frame 51) and 104_13 (right foot shakes). Trim before use.
- **Uneven-ground takes** (CMU subjects 03 and 36) read as "toe below the ground"; expected.
- **No fingers:** the standard hand is one bone. Grips must come from `PalmRig` or authored hand poses.
- **No events:** `contact_tracks` are named, but `events` is empty. No footstep, impact, grab or release markers have been annotated yet.
- **Timebase:** CMU's AMC files carry no rate. 120 Hz is assumed and recorded per clip, and the cadence check supports it (a CMU walk at 0.65 m/s steps at 1.05 Hz).
- **Coverage** (whole words over id, tags and description; the report's "Coverage of the brief's actions"): 

  | Action | Clips | Machine pass |
  |---|---|---|
  | walk (neutral) | 551 | 383 |
  | run / jog | 325 | 233 |
  | idle / stand | 112 | 73 |
  | turn | 77 | 18 |
  | start / stop | 201 | 167 |
  | backward | 263 | 217 |
  | sidestep / strafe | 184 | 147 |
  | crouch | 85 | 54 |
  | pick up / lift / carry | 50 | 29 |
  | jump / land | 11 | 6 |
  | sit / lie / rest | 26 | 14 |
  | **axe chop** | 2 | **0** |
  | saw | 1 | 1 |
  | hammer | 3 | 3 |
  | dig / shovel / hoe | 2 | 1 |
  | swim | 3 | 2 |
  | climb / vault | 10 | 10 |
  | **throw** | 2 | **0** |
  | eat / drink | 16 | 13 |
  | gesture / talk | 38 | 26 |

  Axe chopping and throwing exist only as flagged CMU takes. Saw, dig and swim are one to three takes each. Tool actions will need authored clips or Aaron's own capture with safe props.

---

## 7. Acceptance tests (brief §13)

| Test group | Result | Evidence or reason |
|---|---|---|
| Baseline integrity | **PASS** | Guarded `build-BobbinMill-runtime_tests196.log` and `runtime196.log`. Rebuilt FreeWorld.exe, 853 runtime checks with package 181, zero failures. New tests in `tests/native/runtime_tests.cpp` cover cadence and procedural fallback at jog and sprint. No edits to saves, motion data, animal behaviour or assets. |
| Storage | **PASS** (unit) and **PASS** (real runs) | Ledger tests (cap, floor, competing reservation, dead process, junction). Real downloads and extractions stayed inside the cap; current use 4.49 GB of 30 GB, D: 162.3 GB free. |
| Source integrity | **PASS** | 4 sources downloaded and verified by checksum or git blob hash; licences recorded; restricted sources rejected. |
| Pipeline | **PASS** for 181 | Adapted raw keys before ozz compression. Rest alignment, folded parent rotations, game offsets, centred in-place pelvis, mirrored idle and blended loop boundaries. Game rig and IK names retained. Tested invalid path, bone order, limb lengths, phase at walk and run speed, a 5 cm IK step and the procedural states. Endpoint position gap at most 0.01 mm in this test. |
| Visual benchmark | **Compared** | Inspected tag 191, rejected package 190. RAM guard interrupted 192 and 193. Usable frames through second 11 in `script-check_player_motion193/gaits.png` confirmed the hunched jog in 181. Tag 194 built and passed 853 runtime checks. Tag 195 completed the revised comparisons, 0 m paired position difference. See `script-check_player_motion-sprint195/pairs.html` and `gaits.png` under `D:/WorldForge/logs/opus-1412a`. |
| Rig and clothing | **Partial** | `engine/app/People.inl` slopes the shoulder in loaded body and garment vertices with matching normal/tangent adjustments. `engine/app/ExpeditionField.cpp` lowers and relaxes the resting arms. Compare standing-off.png at 193 and 195. Default outfit intact. Other outfits, body variants and extreme poses untested. |
| Facial | **NOT RUN** | No face rig work in this initiative yet. |
| Movement | **Hybrid opt-in** | `scripts/worldforge/check_player_motion.py` includes a sprint route and a clear front camera. Tag 195 measured 1.54/3.41/5.61 m/s at the sampled walk/jog/dash frames on uneven ground. No controller changes. Package 181 walk uses two strides and fades out by 2.4 m/s. Cue placement for other packages untested. No final clearance for all clips or foot slide. |
| Tool interactions | **Partial** | `engine/app/PalmRig.hpp` rests fingers partly flexed. `ExpeditionField.cpp` guides the first-person sleeve toward the elbow and carries the quiver on the chest transform, with the animated reach following in `engine/app/ExpeditionBow.cpp`. Back view confirmed at 196. `scripts/worldforge/check_character_views.py` at 197 shows held axe, saw, actual cut and return. Sleeve stays continuous in these frames. Untested at extreme pitches, sustained chopping, mounted or alternate outfits. First-person aim deliberately hides the body. |
| Water and traversal | **Unit only** | Jump, fall, land, wade, swim, climb-out and seated matched procedural on direct transition. Untested in-world. |
| Save/load and UI | **Not tested separately** | Disposable cloned camp only. No serialization, outfit or original asset changes. |
| Motion matching | **PARTIAL** | Offline database and search pass unit tests; approved data only (no LaFAN1). **Runtime not built.** |
| Capture | **Player and wildlife visuals** | `ExpeditionField.cpp` uses relative speed and stance travel for quadrupeds. Baked horse gallop measured ~2.98/2.99 m/s on low front/hind hoof samples at 30 fps. Using 3.0 m/s gives 4.33x at 13 m/s. `script-check_fauna195` passed all 13 Holme kinds with row0..2.png. Grass obstructs some feet. Full-speed mounted gallop, exact contact sliding and other regions untested. |
| Cinematic | **NOT RUN** | Not started. |
| Performance | **NOT RUN** | No on-screen change to measure. |
| Licensing and packaging | **PASS** (partial) | `THIRD_PARTY_NOTICES.md` generated; CMU marked runtime-only; nothing is packed into the shipped game yet. |

Next free tag **198**. Use `D:/WorldForge/logs/opus-1412a/run.ps1` with a fresh tag. For package tests set `AYSE_MOTION_PACKAGE=D:/WorldForge/logs/opus-1412a/motion-package-181` and use steps `build:BobbinMill:runtime_tests,runtime,script:check_player_motion.py:sprint`. Do not enable 190. The comparison controls the player switch only in the second child.

**15 December, final visual review.** Tag 196 rebuilt with the softer expedition run and resting hands. Matched positions again (0.0 m). The neutral fast clip is still unsuitable and stays out of live expedition jogging and sprinting. See `script-check_player_motion-sprint196/pairs.html`, `default.png`, and the before/after review `script-check_player_motion-sprint196/review.html`. Tag 197 passed at noon and 23:00 from the same front angle. `engine/render/Shaders.hpp` ties the skin wrap, hair sheen and eye glint to available light and filters opacity on hair cards. No obvious self-lit red halo in `script-check_character_views197/night.png`, but the figure is extremely dark and other directions are untested. Forehead still shows a jagged fringe and dark card specks at noon. Upper sleeves remain rounded, arms fairly straight, and the side seam pinches near the waist. The next quality gain needs hair card placement and actual sleeve/armhole geometry and weights, plus testing male and female builds in motion. No realism sign-off. Full-speed horse and per-foot contact checks remain open. Claude to source straight jog and sprint clips, correct ACCAD male head roll, and expose stride count and phase markers.
- **Done:** contact and step markers (`events`), separate root travel for sequences (`root_track`), and knee-roll correction. ACCAD Male1 and Male2 are still not usable: their neck and head are rolled too (MOVEMENT_REALISM §4.2).
- **Not possible from the data on disk:** a neutral straight run at gameplay speed. The library's only real runs are 1–2 s fragments.
- The gameplay speeds themselves changed (walk 1.4, jog 3.1, sprint 6.0 m/s).

Unit tests on 15 December: `python -B -m unittest tests.test_motion_library tests.test_motion_cleanup tests.test_humanoid`: **48 tests, all PASS** (29 + 7 + 12). After the movement-realism pass: `tests.test_motion_library` **38 tests, all PASS**.

---

## 8. Next steps, in order

**Non-visual (Claude can do these next session, or GPT if it prefers):**
1. **DONE (version 5, see MOVEMENT_REALISM §4): Correct the knee roll.**
   - Estimate each performer's knee hinge axis from the motion: the axis of the thigh-to-calf rotation in frames bent over 20°, across all of that performer's takes, keyed by skeleton signature.
   - In `standardise`, twist the thigh's rest mapping so that this axis lands on the standard's lateral axis; calf and foot inherit it.
   - Test with a synthetic BVH whose rest legs are turned 80°.
   - Expected effect: the ACCAD male clips (252 of ACCAD's 352: Male1 87, Male2 165) become usable, and Rocketbox's legs are corrected. Outcome: the legs are corrected, but the ACCAD male clips are still unusable because their neck and head are rolled too (found at tag 191).
2. **Trim the CMU glitch takes** to their clean spans (still open). **DONE:** foot-contact events (strike and lift), by ankle or ball of the foot.
3. **DONE: Root extraction for sequences.** `root_track` is stored beside the unchanged pose. Playing a sequence in place by the track is a visual integration choice, so it is yours.
3a. **Real jog and sprint clips:** either extract CMU's running trials (already in the downloaded archive; needs their published descriptions), or capture a straight jog and run in a space long enough for four strides.
4. If wanted: a **CPU motion-matching search** as an isolated, tested C++ library, with brute force first and a benchmark. Wiring it into the animator stays a visual decision.

**Visual (GPT/Codex):**
5. Decide and build the 17-joint adapter (§5) behind a flag. Load a neutral idle, walk and run. Compare with the procedural animator in the same scene; check foot IK, grips, the bow pose and clothing. Keep the fallback.
6. Watch and approve a core set: 30–60 locomotion clips and 20–40 actions, not a quota. Write the result into the catalogue's `review` field.
7. Aaron's open reports: first-person saw arm, first-person axe under the arm and clipping, jagged hairline, the quiver at the hip, red glow at night (`HANDOFF_FOR_CHARACTER_AGENT_2026-12-15.md`).
8. Human 2.0 (brief §6) and tool actions (§8), then capture (§9) and cinematics (§10).

**Aaron, only if he wants them:**
- The Quaternius packs (CC0): on each itch.io page choose Download Now, then "No thanks, just take me to the downloads", and download the free Standard zip. Put the zips, unopened, in `D:\Downloads\AyseMotionLibrary\raw\motion\quaternius-ual\`, then run the collector's `verify` and `process` (the step is in `reports/collector-report.md`).
- Confirm or reverse `DEC-2026-0014` (CMU from the official ASF/AMC archive).

---

## 9. Ready-to-send prompt for GPT

`PROMPT_FOR_GPT_CHARACTER_MOTION_2026-12-15.md`, beside this file: what to read (and what not to), the first increment, how to test it once, how to save usage, Aaron's rules, and what to write back before usage runs out.
