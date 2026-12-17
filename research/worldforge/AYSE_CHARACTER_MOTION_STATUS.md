# Ayse character realism and motion: status

Started 2026-12-15 from Aaron's brief "Character Realism, Animation Library, Performance Capture and Gameplay Integration".
The brief is kept verbatim in this session's transcript; this file is the resumable status the brief asks for.
Worktree: `C:\Users\Work\.codex\worktrees\worldforge\gameengine` (branch `worldforge/main`, HEAD 620ad33, nothing committed).

## Who does what (Aaron, 2026-12-15, about 04:00)
"dont you do anything personally that is visual leave that to codex in the morning but you can build the underlying systems simulations, collections etc".
- **Claude:** collector, licences, storage guards, downloads, motion processing and QA, data formats, offline databases and tests. Nothing that changes what is seen on screen is switched on.
- **Codex:** skin, eyes, hair, faces, clothing, rig and weights, and the decision to put library motion on the player (it changes the look).
- Claude's sewn survival clothing was judged "terrible" and is parked (`survival.json.parked`). See `HANDOFF_FOR_CHARACTER_AGENT_2026-12-15.md`.

## M0 audit (measured 2026-12-15)

**Machine:** Ryzen 7 5800 (8 cores / 16 threads; the brief assumed a 5800X), 15.9 GB RAM, RTX 3070. C: is the 1 TB Samsung SSD (368.4 GB free); D: is a 2 TB Seagate HDD (166.8 GB free at the start, not the ~100 GB the brief assumed). The 30 GB cap and 70 GB floor apply as written.

**Implementation map**

| Area | Where | State |
|---|---|---|
| Ozz animation | `cmake/Dependencies.cmake:79-88` (runtime and offline builders; ozz tools, FBX and glTF importers off), linked in `engine/CMakeLists.txt:30` | Integrated |
| Player animator | `engine/anim/CharacterAnim.{hpp,cpp}`: `CharacterAnimator` | 17-joint procedural skeleton (`kJoints`) with procedural clips (idle, walk, run, jump, fall, land, swim, seated) built at start-up; state blending; gait phase |
| Foot IK | `CharacterAnimator::apply_foot_ik` | Two-bone leg IK on ray-cast ground; pelvis drop; feet tilt to the ground normal (at most 30°); smoothed |
| Authored characters | `CharacterAnimator::load_package`; `Game::load_character` (`engine/gameplay/Game.cpp:740`) | Loads `bobbin_humanoid_v1` (23 bones), clip JSON (t3 r4 s3 per joint per frame, at most 2400 frames), gait sync by `root_speed_mps`; hot reload |
| Standard and retarget | `blender_addon/services/humanoid.py` | Pure Python: standard skeleton, Mixamo/Rigify/CMU name maps, rest-relative `retarget_frames` (align_rest), `clip_record`, `skeleton_record`, `forward_kinematics` |
| Mocap clean-up | `blender_addon/services/motion_cleanup.py` | Pure Python: smoothing, contacts, foot lock (two-bone IK), grounding, loop trim |
| Free World player pose | `engine/app/ExpeditionField.cpp` about 1444-1480 | Takes `game.animator().model_matrices()` as **17 joints in semantic order** against `bind[]` (`ExpeditionArt.cpp:208`), then layers tool, bow and glove poses (`PalmRig.hpp`, `poseArcher` in `ExpeditionBow.cpp`) |
| People drawing | `engine/app/People.inl`, `Figure::draw` in `ExpeditionField.cpp` | Codex's 17-joint SKM1 characters, CPU skinning, wardrobe |
| Docs | `docs/v1.2/HUMANOID_STANDARD.md`, `docs/v1.2/MOTION_RESEARCH.md` | Standard, package format, motion-matching plan |
| Tests | `tests/test_humanoid.py`, `test_motion_cleanup.py`, `blender_character.py`, `test_character_hot_reload.py`, `runtime_tests` "character package" (Python FK equals ozz within 0.4 mm) | Existing |

**Integration boundary (for Codex):** Free World's player and every wardrobe garment use the 17-joint rig. A 23-bone authored package would break the 17-index pose code in `ExpeditionField.cpp` and the SKM1 clothing. The cheapest way to use library motion is to map the standard clip onto the 17 joints at load time, and leave the meshes alone:
- pelvis → pelvis
- spine_02 and spine_03 → spine and chest
- neck_01 → neck; head → head
- upperarm, lowerarm and hand → shoulder, elbow and hand
- thigh, calf and foot → hip, knee and foot

It is not built; whether and when to do it is a visual decision.

## M1 collector: built, tested, run on three sources
Code: `tools/motion_library/` (`collect.py` CLI, `ledger.py`, `fetch.py`, `archive.py`, `bvh.py`, `asfamc.py`, `npzmotion.py`, `blender_dump.py`, `convert.py`, `process.py`, `features.py`, `contract.py`, `package.py`, `report.py`, `sources.json`).

Tests: `tests/test_motion_library.py`, 29 tests, all PASS on 2026-12-15 about 12:30 (with the add-on's `test_motion_cleanup` and `test_humanoid`: 48). Run with `python -B -m unittest tests.test_motion_library`. They cover:
- **Storage ledger:** cap, floor, another process's reservation, dead-process clean-up, junction not followed.
- **Archives:** unsafe zip members, zip bomb, selective extraction under budget, macOS junk never extracted.
- **Downloads:** resume only on a matching ETag, HTML posing as a zip, checksum and size mismatch, unbounded stream capped.
- **Licences:** unknown or non-commercial licences never fetched.
- **Catalogue:** two commands writing side by side keep each other's records.
- **BVH reading:** units, facing either way, mirroring rejected, a posed (lying-down) rest equal to an upright one.
- **Retargeting:** end bones and twist transfer; the add-on's side check works far from the origin.
- **Whole pipeline:** round trip under 1 mm; the upright and posed rigs give the same clip.
- **ASF/AMC (CMU):** forward kinematics equal to an independent Acclaim reference (scipy Euler) with non-zero bone axes; CMU names map to the standard; a CMU-style walk goes through the whole pipeline at the right speed with its timebase recorded.
- **Validation:** a turned, far-off source passes the add-on's structure check; an upside-down take is rejected.
- **Motion matching:** a straight 1.2 m/s walk gives 1.2 m forward one second ahead, facing forward; search finds an exact match.
- **FBX via Blender:** a take written as Blender would dump it (metres, bone tails, 3ds Max Biped names, a Nub end marker) gives the same frames as its BVH to 1e-6.
- **Tagging:** whole words only ("retreat" is not eat, "transition" is not sit, boxing is not a box), with endings and compound spellings (SideStep, Pickup, Sidekick).
- **Knee roll:** a bent knee with a true hinge passes; the same pose with one thigh rolled 80 degrees about its length (no joint moves) is flagged, and the other leg does not hide it.
- **Foot lock keeping height** (add-on test): on a nearly straight-legged walk whose heel rises, the old pin drops the hips over 1.5 cm; keeping the captured height at least halves it, still pins the slide, and leaves every planted ankle at its captured height.
- **Cadence check:** a walk at its own rate passes; the same take read at half its rate is caught; stepping on the spot is not judged.
- **Engine loader rules (`contract.py`):** a library clip meets every rule of `CharacterAnimator::load_package`; a wrong skeleton name, frame rate, row length, non-unit quaternion, NaN or unknown joint name (which the loader would skip silently) is caught.

The add-on's own `test_humanoid` and `test_motion_cleanup` pass (19 tests). On 15 December afternoon `motion_cleanup.py` gained the `lock_height` option (default unchanged, checked bit-identical on three fixtures) and its test file one test; the fixture gained two optional parameters whose defaults leave the old tests as they were.

Library: `D:\Downloads\AyseMotionLibrary` (layout as the brief). Launcher: `D:\Downloads\AyseMotionLibrary\Ayse Motion Collector.cmd` (menu; nothing runs until a choice is made).
Commands:

```
python -B tools/motion_library/collect.py init|status|scan|verify|report
python -B tools/motion_library/collect.py plan --profile essential
python -B tools/motion_library/collect.py download --profile essential
python -B tools/motion_library/collect.py extract --source ID
python -B tools/motion_library/collect.py convert --source ID      (FBX sources: guarded headless Blender)
python -B tools/motion_library/collect.py process --source ID
python -B tools/motion_library/collect.py features
```
`features` builds the motion-matching feature database from the machine-pass locomotion and idle sequences (`tools/motion_library/features.py`; 27 numbers a frame in the character's own frame: feet, foot and pelvis velocity, and where it will be and face 1/3, 2/3 and 1 s ahead; normalised float32 plus `index.json`; a nearest-neighbour `search`). Data only: the game does not read it, and it is not a neural model.

Licence decisions are in `sources.json`. Checked live on 2026-12-15:

| Source | What | Size | Licence | Use |
|---|---|---|---|---|
| ACCAD | 3 BVH zips | 15.7 MB | CC BY 3.0 | runtime and SDK, with credit |
| 100STYLE | original BVH zip only, MD5 published | 1.47 GB | CC BY 4.0 | runtime and SDK, with credit; the 14.75 GB labelled archive is catalogue-only |
| CMU | `allasfamc.zip` | 1.08 GB | CMU terms | commercial products yes; resale, even converted, no; so no public SDK or raw downloads |
| Rocketbox | in-place FBX, curated subset | 199 MB | MIT | runtime and SDK |
| Quaternius | Universal Animation Library | — | CC0 | **manual**: itch.io pay-what-you-want page |

Rejected or quarantined:
- **LaFAN1:** CC BY-NC-ND.
- **Everything GTA/FiveM-derived already in `D:\Downloads`:** no right to use it.
- **Rokoko and Mixamo:** need an account or terms acceptance.

## Processing results
See `D:\Downloads\AyseMotionLibrary\reports\collector-report.md`, regenerated with `collect.py report`. Machine QA only; every clip is `review: pending_visual`.

**Current: processing version 5 for ACCAD, CMU and Rocketbox (15:30–16:00); 100STYLE is still version 4, which is unaffected.**
- What version 5 adds: one knee hinge per performer, foot contacts by ankle or ball, footstep events, root tracks for sequences, and one-stride loops.
- Clips: 1,447, of which 1,111 pass every machine check (916 in version 4). Knee-roll flags 251 → 3. No clip went from pass to flagged, and no leg's roll grew.
- Comparison: `D:/WorldForge/logs/opus-1412a/movement-realism/compare-v5.txt`. Version 4 is saved in `motion-v4-before-kneehinge/`.
- Detail: `MOVEMENT_REALISM_2026-12-15.md` §4.
- Package 190 loads through the engine's own loader (tag 190, worst joint 1.30 mm), but is not recommended.
- **Every ACCAD Male1/Male2 clip has the neck and head rolled about 82°.** It was found by the adapter's on/off frames at tag 191, and is present in version 4 too. That is 183 machine-pass clips; usable is 928.
- Correction is the next pipeline task: MOVEMENT_REALISM §4.3.

Previous: processing version 4, rebuilt 2026-12-15 12:27 to 13:43 (foot lock keeps the captured height; knee-roll check). Every clip was compared with version 3: `D:/WorldForge/logs/opus-1412a/motion-v3-before-heightlock/compare-v4.txt`; version 3's catalogue, report and logs are saved beside it.

| Source | Files | Clips | machine_pass | flagged | Rejected files |
|---|---|---|---|---|---|
| 100STYLE | 112 | 768 (682 sequences, 86 loops) | 672 | 96 | 0 |
| ACCAD | 299 | 352 (308, 44) | 90 | 262 | 0 |
| CMU (survival set) | 126 | 151 (145, 6) | 93 | 58 | 0 |
| Rocketbox | 64 | 88 (88, 0) | 61 | 27 | 0 |
| **All** | **601** | **1,359** | **916** | **443** | **0** |

Hip-drop flags 557 → 8; new knee-roll flags 251 (ACCAD Male1 82, Male2 160, Rocketbox female 7, male 2); toe-below-ground 120 → 71. All 1,359 clips meet the engine loader's rules. Motion matching: 328,110 frames from 681 sequences. Storage 4.49 GB of 30 GB; D: 162.3 GB free. Engine load test of a version 4 package: tag 181, 810 checks, 0 failures, worst joint 1.35 mm.

Superseded: version 3, 2026-12-15 08:00 to 09:25 (processing version 3; Rocketbox the same code plus the FBX reader, which changes no other source's mapping: 43 skeleton groups re-mapped identically):

| Source | Files | Clips | machine_pass | flagged | Rejected files |
|---|---|---|---|---|---|
| ACCAD | 299 | 352 (308 sequences, 44 loops) | 217 | 135 | 0 |
| 100STYLE | 112 | 768 (682, 86) | 326 | 442 | 0 |
| CMU (survival set) | 126 | 151 (145, 6) | 36 | 115 | 0 |
| Rocketbox | 64 | 88 (88, 0) | 68 | 20 | 0 |
| **All** | **601** | **1,359** | **647** | **712** | **0** |

- **Engine loader:** all 1,359 clips meet every rule of `CharacterAnimator::load_package` (`contract.py`, in the report). A package of real library clips (Rocketbox idle, ACCAD walk loop, 100STYLE run loop) loads through the engine's own loader in `runtime_tests` (tag 180, guarded): ozz sampling matches Python's forward kinematics to 1.14 mm at worst (the head, at the end of the longest chain, in the run loop). The whole runtime suite: 810 checks, 0 failures; tag 150 had 518, and the new test adds exactly the 292 more. Evidence: `D:/WorldForge/logs/opus-1412a/runtime180.log`, `build-runtime_tests180.log`, package `motion-package-179/`. **Rerun on processing version 4 at tag 181** (13:47) with the starter package for GPT, `motion-package-181/` (ACCAD Female1 "stand" idle, ACCAD Female1 forward walk loop, 100STYLE neutral forward run loop): 810 checks, 0 failures, worst joint 1.35 mm (walk, right foot). Evidence: `runtime181.log`, `build-runtime_tests181.log`.
- **Motion matching:** 179,663 frames from 420 machine-pass locomotion and idle sequences.
- **Travel and ozz:** sequences reach at most 8.75 m from their start (median 3.55 m; 15 beyond 8 m), so loaded as they are, ozz's half-float translations would round them by up to about 4 mm. The loops are in place.
- **Coverage gaps:** axe chopping (2 CMU clips) and throwing (2) exist but are all flagged; no other brief action is empty. Jumping has 11 clips, 2 passing.
- **Storage:** 4.47 GB of the 30 GB cap; D: 162 GB free (floor 70 GB).

### Faults found and fixed while running it on real data (2026-12-15)
| Fault | Found by | Fix |
|---|---|---|
| ACCAD Male1/Male2 (218 of 295 files) rejected as "mirrored" | the first full run | Their offsets store a lying-down skeleton that each frame stands up. Units now come from bone-chain lengths, facing from the animated hip and shoulder lines, and handedness from a rotation-invariant vote over the take (`bvh.frame_transform`). |
| Heads 90 degrees out; hands and toes wrong on every clip | a fixture that keeps its head still | The add-on's retargeter aims end bones by their rest matrix's Y axis, which is world-up for BVH. `process.standardise` re-expresses each source on the standard rest (swing per bone; pelvis by its hip line; chest by its shoulder line), so the retargeter needs no rest alignment. `PROCESSING_VERSION` is now `ayse-motion-process-2`; all version-1 outputs were deleted and reprocessed. |
| A missing source spine joint (2-joint spines) twisted the standard spine_02 | the posed-rest fixture | Missing trunk joints are filled in, evenly spaced (`bvh._fill_trunk`). |
| ACCAD extraction records vanished | `process` found 0 files | The download had loaded the catalogue before the extraction, then saved its stale copy. All catalogue and clip writes are now locked read-merge-write. |
| 100STYLE takes rejected as "left/right swapped" | the first 100STYLE run | The add-on's side check compares absolute X; the checked pose is now centred. |
| `__MACOSX/._*.bvh` would have been extracted as motion | reading the 100STYLE zip | Junk members are skipped and counted. |
| "Slide after clean-up" was always 0 (the foot lock pins it) | review of the metrics | QA also reports slide before clean-up and hip drop, and flags a foot lock that pulled over 10 cm or hips dropped over 3 cm. |
| 13 ACCAD takes rejected by the add-on's side or "pelvis above knees" check (boxing, kicks, carrying a box, crouch-to-lie) | the full ACCAD run | One frame cannot stand for a take: hands cross the midline, a crouch-to-lie never stands. Sides are decided by the whole-take vote; the add-on check now reads the standardised rest (structure only); a new vote rejects a take whose head is below the pelvis in over 80% of frames (upside down). |
| A file that converts after an earlier failure stayed in the rejections report | reading `run()` | Converted files are removed from it. |
| 127 of 768 100STYLE clips flagged "stride rate unusual (wrong timebase?)" | the full 100STYLE run | False alarms: every one moved at 0.02 to 0.37 m/s (starts, stops and turns on the spot inside takes named for a gait); the file rate was right. Cadence is now judged only on segments moving at walking (0.5 m/s) or running (1.2 m/s) speed; a wrong timebase scales speed and cadence together, so it is still caught. |
| CMU subject 144 (2 reach takes) not in CMU's archive | checking the curated list against the zip | Left out; 126 takes in 39 subjects. |
| Tags matched words inside words: "retreat" was tagged eat, "chopping" hop, a typo "WalkTrun" run; the report counted transitions as sitting and boxing as carrying | reading the coverage table | Whole-word matching with endings (-s, -ing, -ed, doubled consonants) and a few compound spellings (SideStep, Pickup, Sidekick, StartStop); "boxing" is not "box". No category changed, so no clip needed reprocessing; 7 records retagged; the catalogue now matches the tagger exactly. The report uses the same matcher. |
| 395 clips flagged only for "hips dropped to keep the feet planted" | counting flags by kind | Measured per frame on real clips (reproducing the stored numbers exactly): the add-on's foot lock pinned each planted ankle at the lowest height of the whole plant, so a rising heel or a wobble on a nearly straight leg could only be reached by dropping the hips. Heel roll-off, the first idea, explained a minority and made two clips worse. New add-on option `lock_height` (default unchanged and bit-identical; Blender's Publish Character is unaffected); the library uses it off, pinning only the slide. Test `test_height_can_follow_the_capture`. Processing version 4. |
| Thighs rolled a quarter turn in ACCAD Male1/Male2 clips that passed every check | tracing the backwards-knee flag (ACCAD male runs flagged 8 to 33%) | The pelvis-forward knee test misfires on lifted legs; the knee's bend plane in the thigh's own frame showed the real fault (see Known limits). New QA metric `knee_roll_deg` per leg and a flag over 20 degrees; test `KneeRollTests`. Not corrected yet. |
| The guard stopped the first native build 9 times (available memory under 4 GiB while compiling) | the build log | As designed: retried once the rebuild's processes had finished (5.2 GB free); built and passed. |

Known limits:
- A sequence's `mean_speed_mps` is net displacement over the take, so it reads low for takes that go back and forth. Loops' speeds are real (for example, 100STYLE backward run 1.15 m/s, backward walk 0.53 m/s).
- Twist for a posed rest is inferred as a swing from the parent bone; it cannot be known exactly from offsets alone.
- **Hips dropped to keep the feet planted** was the most common flag in version 3 (395 clips had no other). Fixed in version 4 (see the faults table): the foot lock now keeps the captured height and pins only the slide. What remains: 8 clips over 3 cm (557 in version 3); median 0.9 cm, p95 1.7 cm.
- **Knee roll (found 15 December afternoon, flagged, not corrected):** ACCAD Male1 and Male2 thighs are rolled about 88 degrees about their own length (Rocketbox male about 26), because those rest poses have the knees facing along the hip line and the rest-to-rest mapping carries it over. Joint positions are right, so no position check saw it; a skinned leg would twist. Over 20 degrees is now flagged. The correction (estimate each performer's knee hinge axis from the motion, then twist the thigh's rest mapping) is the next non-visual step.
- **CMU subjects 79 and 80:** straight standing legs bow backwards 14 to 19 degrees (43 at worst, chopping take 79_01), measured in the thigh's own frame; it is in the data, so the backwards-knee flag on them stays.
- **CMU's own data has glitches**, which QA flags as pops; checked against the raw AMC numbers, they are in the files, not the reader: 111_03's left thigh jumps from (-224, 57, -119) to (-313, -56, 59) degrees in one frame, 03_02's right arm reads all zeros (a lost marker) until frame 51, and 104_13's right foot shakes through the stumble. Those takes need trimming by a person before use.
- **Uneven-ground takes** (CMU subject 03, 36) are flagged "toe below the ground" because their ground is not flat; expected.

## Next, in order (non-visual unless marked)
1. Done: a consistent rebuild of all four sources, then `features` and `report` (numbers under Processing results).
2. Rocketbox (FBX): downloaded (64 files, 190 MB, MIT, each checked against its git blob hash) and converted. `collect.py convert --source rocketbox-motions` (`convert.py`) runs Blender 5.3 headless under `scripts/guard.py` (30% CPU, 2 GiB, 15 min), 16 files a batch, one batch at a time. `blender_dump.py` reads each armature's world motion directly (no Euler angles, no BVH exporter) into an `.npz`, turned from Blender's Z up to Y up; `npzmotion.py` loads it into the same arrays the BVH and ASF/AMC readers give, so the tested path does the rest. 64 of 64 read in 4 minutes (peak 334 MB a batch). 3ds Max Biped names ("Bip01 L Thigh") now map: a whole-word L or R is a side. The Biped's legs hang from "Spine", which becomes the pelvis; its "Neck" carries the clavicles, so it becomes the chest, and the standard neck is filled between. "Nub" leaves are 3ds Max end markers and get no end joint. Rocketbox has its own tag words (talk, listen, wave, knock, drink, crouch with enter and exit, sit, female or male set). Processed: 64 takes, 88 clips, 68 machine_pass, 20 flagged (19 for the foot lock pulling a shuffling foot over 10 cm), 0 rejected; retarget limb error at most 1.3 degrees on average, 14.8 at worst. A test proves an `.npz` written the way Blender writes it, with Biped names, gives the same frames as the BVH of the same take.
3. CMU: done in code. The brief prefers the cgspeed BVH conversion, but it is hosted only on MediaFire pages, which an automatic tool would have to scrape, so CMU's own all-in-one ASF/AMC archive (`allasfamc.zip`, 1.08 GB, the one file its FAQ offers) is used. `tools/motion_library/asfamc.py` reads ASF/AMC (Acclaim maths checked against an independent reference in the tests). 126 takes in 39 subjects were chosen from the published motions list for survival actions: chopping wood, sawing, hammering and pulling nails, digging, raking, sweeping, ladders, swimming, throwing, drinking and eating, carrying and lifting, pushing and dragging, crouch-walking, crawling, sitting and getting up from the ground, falls, jumps, reaching, washing, fishing, a bow, uneven ground, slopes, stairs, stepping over and balancing. They are listed with their descriptions in `sources.json` (`trials`). AMC files carry no frame rate: 120 Hz is assumed (CMU's stated rate; some subjects may be 60 Hz) and recorded on every clip; a stride-rate check flags locomotion whose cadence is implausible. CMU-derived clips are `open_sdk_ok: false`: never in a public SDK or raw download.
4. Motion-matching feature database: built and tested in code (`collect.py features`); rebuilt after each processing run. A runtime search and blending in the engine would drive what is seen, so it is left for the integration decision (Codex and Aaron).
5. **Codex, visual:** the 17-joint mapping or an authored package for the player; visual review of clips; skin, eyes, hair and face work from the brief, section 6.
