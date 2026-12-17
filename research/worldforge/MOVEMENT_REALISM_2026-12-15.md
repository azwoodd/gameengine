# Movement realism: player gaits, animal gaits and leg cadence (2026-12-15)

Status key: **Confirmed** = measured by a test or tool in this pass (evidence tag given). **Inferred** = a value
chosen from the cited figures or from reasoning, not measured. **Proposed** = for Codex or later work.

## 1. Aaron's question: are the speeds wrong, or the leg animation?

Aaron: animal legs "sometimes look like they're running super fast compared to reality"; if the base speeds are set too
high, lowering them fixes it, but if the speeds are realistic, the animation is at fault.

**Answer (Confirmed by audit, `D:/WorldForge/logs/opus-1412a/movement-realism/gait_audit_before.txt`): mostly the
animation, not the speeds.**

- Most game speeds were **below** real animals, not above.
- The leg cycle was the problem. The game advanced each animal's leg phase by a generic `steps_per_metre` formula that
  ignored the animal's leg length at speed. Compared with Alexander's dynamic-similarity rule for a real animal of the
  same hip height (game cadence ÷ real cadence):

  | Species | At a run | At a walk |
  |---|---|---|
  | Bears | 1.46–1.51× too fast | |
  | Porcupine | 1.73× too fast | |
  | Otter, badger, raccoon, skunk, hedgehog | 1.3–1.5× too fast | |
  | Wolves | 1.15–1.32× too fast | |
  | Boar | 1.36× too fast | |
  | Red deer, roe, foxes | | 0.34–0.6× (too slow: a shuffle) |

**Fix:**
1. The leg cycle now follows Alexander's rule from each species' real hip height.
2. Every species' walk, trot, run and sprint was then set to real values.

The legs now turn over at the rate a real animal of that size would at that speed; see §3.3 for the after-audit and an
independent cross-check.

## 2. Player

### 2.1 Speeds (`engine/gameplay/Character.hpp`, CharacterConfig)

| Gait | Before | After | Basis |
|---|---|---|---|
| Walk | 1.8 m/s | **1.4 m/s** | Comfortable adult walking ≈ 1.3–1.4 m/s (Bohannon & Andrews 2011, *Physiotherapy* 97:182). Confirmed in the game: 1.40 m/s. |
| Shift (was "run") | 5.4 m/s | **jog 3.1 m/s** | Above the ≈ 2.0 m/s walk–run transition (Hreljac, *Med Sci Sports Exerc*). The jog speed itself is Inferred: a steady, sustainable jog. |
| Sprint (new) | — | **6.0 m/s** | Active men average about 6.2 m/s over 30 m (4.86 s). Set a little below for a survivor in boots on rough ground (Inferred). |
| Mounted | 3.85 / 9.6 m/s | unchanged | The horse is the horse's business; see §3.4. |

**Controls** (`Input.cpp`):

- **Keyboard:** hold Shift to jog. Tap Shift, then press and hold it again within 0.35 s, to sprint.
- **Gamepad:** hold East to jog; click L3 to sprint until the stick is released.

Every existing `in.sprint=false` rule still stops both the jog and the sprint (bow draw, rope, lead, approach, shouldered
logs).

### 2.2 Momentum (`over_ground()` in `Character.cpp`)

Before: a constant 12 m/s² toward the target velocity, so 0 → 5.4 m/s in 0.45 s and a turn was a velocity blend.

After:
- Speeding up grows weaker near top speed (`accel=5.5`, falling off toward `accel_top=7`).
- Braking is hard (6 m/s²); easing down to a lower gait is gentle (3 m/s²).
- Reversing brakes first.
- Turning is limited by grip (7 m/s² sideways), plus a pivot at walking pace so the character can still turn on the
  spot.

Measured in `runtime_tests` "character gaits" (tag 189), all **Confirmed**:

| Measure | Result |
|---|---|
| Walk to 95% | 0.27 s; stops within 0.15 m |
| Jog to 95% | 0.70 s |
| Sprint to 95% of 6 m/s | 2.13 s |
| Hard stop from a sprint | 0.95 s over 2.66 m |
| Quarter-turn heading after 0.25 s | 90° walking (pivots); 18° flat out (a curve) |

### 2.3 Ground, load and tiredness

- **Grade:** Tobler's hiking function, W = 6·exp(−3.5·|S+0.05|) km/h, normalised to the level. The character reads
  the slope of the ground along its way from the physics ground normal, smoothed. Confirmed at a 10% grade:
  - uphill 0.99 m/s (0.70×);
  - downhill 1.40 m/s.

  It is fastest on a gentle descent (−5%: 1.1×). It is clamped to between 0.3× and 1.1×.
- **Pack** (`Expedition.cpp`): stick input is scaled by 1 − 0.0042 × (pack kg − 2).
  - 20 kg: 0.92×. 32 kg: 0.87×.
  - Over 20 kg there is no sprint; over 32 kg, no jog.

  Load lowers self-selected walking speed (PMC8997774, loads of 0/20/40% body mass). The coefficients are Inferred.
- **Exhaustion:** at 0 energy, 0.85× and no jog. Energy below 1/12 means no sprint.
- **Breath:** a sprint lasts about 18 s, then the runner drops to a jog and cannot sprint again until 40% of the breath
  is back. Breath refills in 40 s standing (3× slower while jogging). Confirmed: down to a jog after 18.1 s; 0.64 of the
  breath back after 25 s at rest.
- **Footstep spacing** (sounds and prints): clamp(0.42 + 0.23·v, 0.6, 2.0) m, which gives 0.74 m walking, 1.13 m
  jogging and 1.80 m sprinting. It was 0.83 m, or 1.63 m above 4 m/s (Inferred from typical step lengths).

### 2.4 Animation playback (for Codex)

The procedural animator is still calibrated to 1.8 and 5.4 m/s (`anim_walk_ref`, `anim_run_ref`, passed by
`Game.cpp`), with cycles of 0.94 s and 0.62 s. Playback scales with ground speed, so the feet do not slide, but cadence
follows:

| Gait | Procedural cadence | Real cadence |
|---|---|---|
| Walk | ≈ 100 steps/min | ≈ 110–115 |
| Jog | ≈ 145 steps/min, on a walk/run pose blend of 0.36 | ≈ 160 |
| Sprint | ≈ 215 steps/min | ≈ 190–200 |

The real figures are Inferred. These are visual tuning values and are left to Codex.

## 3. Animals

### 3.1 What changed (`engine/forge/gameplay/Species.hpp/.cpp`, `Wildlife.cpp`)

Each species now has:
- `walk` (wandering, grazing);
- `trot` (new: travelling more than 18 m to a goal);
- `run` (flight and chase);
- `sprint` (new: the first 3 s of a bolt, or while the danger is inside its near distance, with breath left, and not
  badly hurt);
- `accel` (m/s² from a stand; braking is 1.9× that);
- `grip` (sideways m/s²: it turns more widely the faster it goes);
- `hip_m` (real hip height: sets stride length and rate).

Hunters and bears chase at their run and close the last 14 m at their sprint. A wounded hunter still sprints in, so
wolves and bears remain dangerous. Before, chase speed was `run − 0.6 + 2·pace + 1.5 burst`.

What a person counts as running, for hearing and fear, is now 2.4 m/s (it was 3.5 m/s, and 3 m/s for the horse), so a
jog still startles game.

### 3.2 Old and new speeds (m/s)

| Species | Old walk / run | New walk / trot / run / sprint | Accel | Grip | Hip m |
|---|---|---|---|---|---|
| Red deer | 0.8 / 7.5 | 1.2 / 2.8 / 10 / 14 | 6 | 7 | 0.86 |
| Red fox | 0.6 / 5.5 | 0.9 / 2.4 / 7 / 13 | 7 | 9 | 0.30 |
| Black wolf | 1.25 / 6.2 | 1.4 / 2.4 / 9 / 15 | 6 | 8 | 0.61 |
| Wild horse | 1.65 / 9.0 | 1.6 / 3.8 / 8 / 13 | 2.2 | 5 | 1.13 |
| Brown bear | 1.15 / 6.5 | 1.3 / 2.5 / 8 / 14 | 5 | 5 | 0.86 |
| Roe deer | 0.75 / 8.2 | 1.0 / 2.6 / 10 / 16 | 8 | 9 | 0.55 |
| Chital | 0.8 / 8.4 | 1.1 / 2.8 / 11 / 18 | 7 | 8 | 0.70 |
| Sika deer | 0.8 / 7.8 | 1.1 / 2.8 / 10 / 14 | 7 | 8 | 0.74 |
| White-tailed deer | 0.8 / 8.8 | 1.2 / 3.0 / 11 / 16 | 7 | 8 | 0.76 |
| Mule deer | 0.8 / 8.2 | 1.2 / 3.0 / 10 / 15 | 6 | 7 | 0.80 |
| Moose | 1.0 / 7.2 | 1.4 / 3.6 / 9 / 15 | 4 | 4 | 1.48 |
| Wild boar | 0.9 / 6.6 | 1.0 / 2.2 / 7 / 12 | 6 | 6 | 0.64 |
| Grey wolf | 1.3 / 6.4 | 1.4 / 2.4 / 9 / 15 | 6 | 8 | 0.61 |
| Arctic wolf | 1.3 / 6.4 | 1.4 / 2.5 / 9 / 16 | 6 | 8 | 0.64 |
| Wolf (Eurasian) | 1.25 / 6.3 | 1.4 / 2.4 / 9 / 15 | 6 | 8 | 0.59 |
| Red wolf | 1.25 / 6.4 | 1.3 / 2.3 / 8 / 13 | 6 | 8 | 0.53 |
| Grey fox | 0.6 / 5.8 | 0.8 / 2.2 / 6.5 / 11.5 | 7 | 9 | 0.29 |
| Kit fox | 0.6 / 6.2 | 0.7 / 2.0 / 6.5 / 11 | 7 | 9 | 0.23 |
| Bat-eared fox | 0.6 / 6.0 | 0.7 / 2.0 / 6.5 / 11 | 7 | 9 | 0.27 |
| Maned wolf | 0.9 / 7.0 | 1.1 / 2.5 / 7.5 / 12 | 6 | 7 | 0.66 |
| Bobcat | 0.6 / 7.2 | 0.9 / 1.8 / 7 / 13 | 8 | 9 | 0.39 |
| Black bear | 1.1 / 6.8 | 1.2 / 2.3 / 8 / 14 | 5 | 5 | 0.69 |
| Grizzly bear | 1.2 / 7.0 | 1.3 / 2.5 / 8 / 15 | 5 | 5 | 0.87 |
| Badger | 0.5 / 4.0 | 0.6 / 1.5 / 4 / 7 | 4 | 5 | 0.23 |
| Honey badger | 0.6 / 4.6 | 0.7 / 1.6 / 4.5 / 8 | 4 | 5 | 0.22 |
| Raccoon | 0.5 / 4.4 | 0.6 / 1.3 / 4.5 / 6.7 | 4 | 5 | 0.23 |
| Striped skunk | 0.4 / 3.0 | 0.4 / 1.0 / 3 / 4.4 | 3 | 4 | 0.15 |
| Otter | 0.6 / 4.2 | 0.6 / 1.4 / 4.5 / 8 | 5 | 6 | 0.19 |
| Hedgehog | 0.2 / 1.0 | 0.25 / 0.5 / 1.2 / 2 | 2 | 3 | 0.11 |
| Porcupine | 0.3 / 1.3 | 0.3 / 0.6 / 0.8 / 1.4 | 1.5 | 2 | 0.26 |
| Brown hare | 0.8 / 9.5 | 0.8 / 2.5 / 12 / 19 | 10 | 12 | 0.30 |
| Mountain hare | 0.8 / 9.0 | 0.8 / 2.5 / 11 / 17 | 10 | 12 | 0.29 |
| Snowshoe hare | 0.8 / 9.0 | 0.7 / 2.0 / 10 / 13 | 9 | 11 | 0.27 |
| Cottontail | 0.7 / 7.8 | 0.6 / 2.0 / 8 / 11 | 9 | 11 | 0.21 |

Sources:
- **Wolves:** travel about 8.7 km/h (2.4 m/s), about 10 km/h heading home, and chase at 56–64 km/h (Mech, USGS).
- **Horse gaits:** walk 1.4–1.8, trot 2.5–5.4, canter 4.4–7.5, gallop 9–17 m/s; walk to trot near 2 m/s.
- **Other top speeds:** commonly cited figures (deer about 13–17 m/s; brown and black bears about 14–15 m/s; red fox
  about 13 m/s; brown hare up to about 19 m/s). Each one was not individually sourced in this pass: treat them as
  Inferred and refine them if better figures turn up.
- **Hip heights:** about 0.78 × the back heights the fauna rigs use (`D:/WorldForge/assets/fauna-v1/rig.json`; real
  back heights for the first five).

### 3.3 Leg cadence after (Confirmed)

`steps_per_metre(s, v) = 2π / (2.3·h·(v²/(g·h))^0.3)`, where h is the hip height: one full leg cycle per stride. See
Alexander 1976 (*Nature* 261:129) and Alexander & Jayes 1983.

**After-audit** (`movement-realism/gait_audit_after.txt`), strides per second:

| Animal and gait | Strides/s | Stride length |
|---|---|---|
| Moose walking | 0.75 | |
| Roe walking | 1.31 | |
| Brown bear at a run | 2.20 | |
| Wolf at a run | 2.94 | |
| Red fox at a run | 4.36 | |
| Brown hare flat out | 6.51 | |
| At a sprint, generally | | 5–10 hip heights |
| Porcupine (never gallops) | | 2.1 hip heights |

**Independent cross-check:** each species' trot rate against Heglund & Taylor's (1988) mass fit, 3.35·M^−0.13 Hz
(quoted from a secondary summary; the paper was not readable here). Every species falls within 0.72–1.25× of the fit,
and medium animals within 0.84–0.90×. Two independent models agree.

Test: `field_species_gaits_and_leg_rate_match_their_size` (forge_tests) checks every species:
- its gaits are in order (walk < trot < run < sprint);
- its stride lengths against hip height;
- that going from walk to sprint quickens its legs by less than half as much as its speed rises;
- the rates for bear, hare, moose and roe.

### 3.4 Left for Codex (visual): **Proposed**

1. **Swing amplitude.**
   - Problem: `ExpeditionField.cpp` (about line 1373) sets leg swing from absolute speed (`walk=min(1,v*2.1)`,
     `run=clamp((v-1)*.5)`). A hedgehog at 0.25 m/s swings half as far as a deer at 1.2 m/s, and a sprinting animal's
     swing is the same at 9 m/s and 16 m/s.
   - Fix: base amplitude on relative speed (Froude number, v²/(g·h), with h = `hip_m`).
   - Foot slide: for no slide, a foot's stance travel must equal v × stance time, which is stride × duty factor
     (about 0.6 at a walk and about 0.3 at a gallop).
2. **Horse clips.** The horse plays its own clips (`art.steeds`), with gait thresholds {0.15, 2.3, 5, 7.5} m/s and
   pace {1, 1.12, 1.74, 2.33, 3.17}, playback clamped to 0.55–3.4. Its new sprint (13 m/s) needs a gallop pace checked
   at that speed.
3. **Player procedural cadence:** see §2.4.

### 3.5 Behaviour kept (Confirmed by tests, tag 189)

All 144 field tests pass, including hunting, flight, scavenging and the boar charge. Two tests needed attention:

- **`field_wounded_prey_slows_and_a_spent_hunter_gives_up`** first failed: a knife-wounded whitetail (52 of 100 health)
  bolted at its new sprint. The rule was fixed, not the test: a badly hurt animal (over 30% hurt) has lost its burst.
- **`field_flight_spreads_through_a_herd_as_a_ripple`** used a person moving at 3 m/s as "not running". That was a walk
  under the old speeds and is a jog now, which is heard further off (by design). The test's person now walks at 1.4 m/s,
  which gives the same 7 m fear radius as before.

## 4. Motion library, processing version 5 (`tools/motion_library`)

### 4.1 Changes

Each change is Confirmed by `python -m unittest tests.test_motion_library`: 38 tests, all pass.

- **Knee roll corrected** (`rootmotion.hinge_local`, `consensus`; `process.standardise(..., hinges)`).
  - A first pass measures each take's knee hinge from its bent frames (over 20°, with the frames agreeing).
  - Each performer gets one hinge, settled over all their takes: the largest group agreeing within 25°, if it is a
    majority. With no majority, nothing is turned.
  - The thigh's rest mapping is then turned about its length so the standard's hinge lands on it. Joint positions do
    not move.
  - Tests: a synthetic rest rolled 80° (reproduced, then corrected to under 3°), and a flipped glitch take outvoted.
  - The first version averaged hinges in processing order. One glitchy CMU take then turned subject 79's healthy right
    knee about 90°; it was found by the per-clip comparison below and fixed before release (`LES-2026-0009`).
- **Foot contacts and footstep events** (`rootmotion.planted`, `events`).
  - A foot is down where its ankle *or* its ball is low and still. The clean-up's own test watches the ankle only,
    and a running ankle rolls forward over the planted ball, so runs above about 3.8 m/s had no contacts.
  - Each clip, and its catalogue record, now carries `events`: `[{frame, time_s, event: strike|lift, foot}]`.
  - The Blender add-on's own behaviour is unchanged.
- **Root motion for sequences.**
  - The pose keeps its travel exactly as before, because the runtime plays it through the pelvis and package 181's
    idle is a sequence.
  - Each sequence also carries `root_track`: per frame `[x, z, yaw]` in the runtime frame, the ground point under the
    pelvis and the facing, smoothed over the gait's sway with odd-reflected ends so steady travel is exact to the last
    frame.
  - A consumer that moves the character by the track plays the pose relative to it (`rootmotion.relative_to`), so the
    root is applied once.
- **One-stride loops** for short locomotion takes: two or three strides, or only two heel strikes. They keep the same
  end-mismatch limit. Long takes still loop two strides, exactly as before.

### 4.2 Results

Reprocessed ACCAD, CMU and Rocketbox. 100STYLE is unchanged: its knee roll was 5° and it has no fast gaits. Every clip
was compared with version 4 (`D:/WorldForge/logs/opus-1412a/movement-realism/compare-v5.txt`). Version 4's catalogue
and outputs are saved in `D:/WorldForge/logs/opus-1412a/motion-v4-before-kneehinge/`.

| Measure | Version 4 | Version 5 |
|---|---|---|
| Clips | 1,359 | 1,447 (88 new one-stride loops; none lost) |
| Machine pass | 916 | 1,111 (160 flagged → pass; 0 pass → flagged), **but 183 of them are ACCAD Male1/Male2 clips with the head turned (below): usable 928** |
| Knee-roll flags | 251 | **3** (Rocketbox female) |
| ACCAD Male1 / Male2 median knee roll | −88.8° / −89.0° | −1.2° / −0.6° (one turn per leg, 88.8–92.3°) |
| Legs whose roll grew by more than 10° | — | **0** |
| Clips with footstep events (3 sources) | 0 | 547 of 679 (2,990 strikes) |
| Sequences with a root track (3 sources) | 0 | 541 of 541 |

**Found at tag 191, after the package was built (Confirmed):** every ACCAD Male1 and Male2 clip has its neck and head rolled about the body's vertical. The head faces about 82° away from the hips (median −84° Male1, −81° Male2; other performers −3° to +7°). It is identical in version 4 and version 5, so it is the same rest-roll fault as the thighs: those BVH files store a lying-down skeleton that each frame stands up. Machine QA has no check for it, so 183 of the 1,111 machine-pass clips (Male1 40, Male2 143) look wrong on a body. In the adapter comparison the package-190 character looks back over his shoulder while standing and moving (`script-check_player_motion191/*-on.png` against Codex's own `script-check_player_motion184`). Scan: `movement-realism/twist_scan.py`.

Not changed: "knees bend backwards" (109 clips, mostly ACCAD male runs and the new loops) and "foot lock pulled a
planted foot" (97). These are faults in the captures themselves, not in the retargeting.

### 4.3 Clips for the new gait speeds

Ranked by `movement-realism/pick_gait_clips.py`: machine-pass, forward, neutral (no styles, sidesteps, turns, limps,
loads), nearest to the game's speed.

| Gait (game) | Best available | Playback |
|---|---|---|
| Walk 1.4 m/s | **ACCAD Female1 "B03 Walk1" loop, 1.12 m/s** (in 181). The closer ACCAD Male1/Male2 walks (1.25–1.52 m/s) have the head turned, so they cannot be used yet. | 1.25× |
| Jog 3.1 m/s | **None in the library.** 100STYLE's "runs" are slow jogs captured in a small space (1.3–1.6 m/s). ACCAD's real runs (Female1 C03 Run 4.77 m/s; Male2 C3 Run 3.81 m/s) are 1.2–1.9 s takes, with one stance of each foot, too short for a clean stride. The male runs are also flagged "knees bend backwards". | 181's run (1.47 m/s) plays 2.1× |
| Sprint 6.0 m/s | **None.** | 181's run plays 4.1× |

**Package 190 is not recommended; package 181 stays the recommended package.** Package 190 (`D:/WorldForge/logs/opus-1412a/motion-package-190`) was built before the head-turn fault was found:
- idle: ACCAD Male1 "A1 Stand" (6.2 s sequence, with root track and events);
- walk: ACCAD Male1 "B3 Walk" loop;
- run: 100STYLE neutral forward run loop, kept from 181 for want of a better one.

All three meet every loader rule (`contract.check_clip`) and load through the engine (tag 190: worst joint 1.30 mm). The head is turned 84°, so it is kept only as evidence.

**Next pipeline task (Claude, non-visual, Proposed):**
- Correct the neck and head roll as the knee roll was corrected: settle, per performer, the twist that brings the standing head's facing onto the pelvis's.
- Then add a QA flag for a head or chest turned more than 30° against the hips over a whole clip.
- Then reprocess ACCAD, and only then build a Male1/Male2 package.

**For real jog and sprint clips (Proposed):**
- CMU's running trials are inside the archive already downloaded (`allasfamc.zip`), but only the 126 survival trials
  were extracted. Adding running trials needs their published descriptions, from the same motions list used for the
  others (`sources.json` `trials_source`).
- Alternatively, capture a straight jog and run in a space long enough for four strides.

Real jog and sprint clips cannot be made from the data on disk.
