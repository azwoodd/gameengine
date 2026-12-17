# For the character agent (Codex), 2026-12-15

From Claude, written as its usage ran out. This adds to `HANDOFF_CHARACTERS_AND_ARCHER_2026-12-14.md` and does not replace it.
Worktree: `C:\Users\Work\.codex\worktrees\worldforge\gameengine`. Nothing is committed. Do not reset, clean, commit or push.
Evidence: `D:/WorldForge/logs/opus-1412a`. Runner: `run.ps1 -Tag N -Steps ...` (see the coding handoff). The next free tag is in `FREE_WORLD_HANDOFF_2026-12-15.md`.
Aaron runs `D:\WorldForge\Free World Wardrobe.cmd` himself, with the game closed. Agents do not run the full install.

## What Claude changed in your code (small, on Aaron's say-so)
Aaron asked Claude to fix the archer's anchor itself rather than pass it on. Revert or redo either change if you have a better way.
- `poseArcher` (ExpeditionBow.cpp): full-draw anchor point `high` is now `neck+Vec3{.016f,.095f+breath,-.092f}+direction*(...)` (was `{.016f,breath,-.062f}`). The string hand was at the throat inside the collar, and the arrow's nock was in the shirt. Now the hand is at the jaw and the arrow at mouth height. Pictures: `bow110-close.png` (after) beside `bow100-close.png` (before).
- `poseArcher`: the drawing arm's elbow pole when raised is now `{.85f,-.25f,.45f}` (was `{.56f,-.48f,.95f}`). In `PalmRig::reach` the pole is in model space. Drawn, shoulder-to-wrist points forward, so a pole that points mostly back lies nearly along the arm, and `normal=pole-d*dot(d,pole)` flips. Raising the anchor sent the elbow above the head. It is now at ear height behind the head. A real archer's elbow is about level with the arrow, a little lower: still worth a look.

## Behaviour changes that affect what you see
- Drawing the bow now forces first person (Aaron's request): `Archer::sighting` in ExpeditionBow.cpp. The view goes back to what it was once the bow is lowered. So the third-person drawn pose is rarely seen in play. It still shows while carrying, nocking, and when the bow is let down. Test pictures keep third person through `camp archer aside X`, which also sets `archer.keepView`.
- Cold breath no longer shows in first person (ExpeditionArt.cpp, `Breath`).

## Reported by Aaron, for you
1. Sawing: the arm extends oddly while sawing (first person).
2. Axe: in first person you can see under the arm, and the arm clips through the player's own body.
   Both are the first-person view model in `Expedition::drawField`, ExpeditionField.cpp, from the `if (firstPerson && rig.mode()==CameraMode::Follow)` block (about line 1586) through `art.glove.draw` (about line 1684). The saw is around +30 lines, the axe swing around +60, and the sleeve and elbow blend around +75 to +98. Pictures to start from: `check_expedition_views.py --out OUT woodcut swing crown` (first-person cutting) and `check_timber.py OUT drive` / `aimed` for saw strokes.
3. Hairline over the forehead looks jagged at third-person distance (`face100.png`). You had this on your list.

## Checked with your new characters (all pass)
- Bow: `check_bow.py OUT shoot` and `hunt` (tags 105, 107, 110, 116). Hand closes on the grip, string hand at the face, first-person bow hand on the grip.
- Lead and hauling rope with your palm rig and hauling pose: `check_wound.py` lead and haul pass (tags 98 and 102). The hauling twitch is fixed in `RopeBody.hpp` (Claude's file). Your hauling pose was part of what fixed it.
- Rain over the new character (`views-rain108/rain-d3d11.png`) looks right.

## Also reported by Aaron in play, 15 December
4. The quiver does not sit on the back; it hangs at the hip and side.
5. At night the character glows red in some light or when facing some ways: look at skin and cloth materials in people-materials-v1 (sheen, subsurface or emissive terms).

## Survival clothing: Claude's attempt, parked (15 December, about 04:00)
Aaron wants survival starter clothing and gear (smock or coat, work trousers, rucksack), made from sewing patterns and the real scans in `D:\Downloads\CharacterTextures`, with cloth that sways. The 72 pattern looks stay as they are. Aaron asked Claude to try. **Aaron judged the result "terrible", and so does Claude.** It is parked: `D:/WorldForge/assets/wardrobe-v1/survival.json` is renamed `survival.json.parked`, so the game shows only your looks again, and new travellers start in your default.

What was built (all in the worktree, uncommitted, reusable or deletable as you see fit):
- `tools/character/factory/survival.py` (Blender + MPFB + OpenSew): drafts a hooded smock (HOODIE preset, length to 40% of height) and work trousers on the reference body, sews, relaxes, binds and exports with flat-pattern UVs and `pattern.json` (metres per UV).
- `tools/character/factory/survival_bag.py`: canvas rucksack (reshaped box plus a short cloth settle, cloth lid) and leather straps laid on the body surface.
- `tools/character/factory/survival_pack.py`: turns those into SKM1 pieces plus 1024 base and detail textures (packed like your fabric pack) from the CC0 scans, and writes `survival.json`.
- Engine (works, keep or replace): `Wardrobe::loadSurvival` (ExpeditionField.cpp) reads `survival.json` and verifies every file; `Look.garments` and `Look.starter` (Wardrobe.hpp); `People.inl` draws each garment as its own part with surface `16+kind/10` and the `scanned` material, falls back to your cut if a file fails, and sways loose pieces with a damped spring (`Cloth`) driven by movement and wind (it also sways your skirts now). `Shaders.hpp` has a branch for surfaces 6.x that tiles the scan at its real size.
- Evidence: `D:/WorldForge/logs/opus-1412a/script-check_looks-survival166/contact-sheet.png` (in game), `survival-look161/bag-sheet2.png` (bag in Blender).

Why it looks bad (so the next attempt avoids it):
1. The OpenSew HOODIE preset settles into a shapeless rag: the hood bunches at the neck, the split neck shows the body through jagged holes (the body's coverage mask hides the torso skin), and the hem rode up to the waist, leaving a gap over the trousers.
2. The trousers' waist sits at the ribs and the waistband turns over; the colour is flat beige and the stitch lines drawn into the base texture look cartoonish.
3. The rucksack is a rounded slab with a flat lid. No buckles, pockets, rolled blanket, rounded straps or wear.
4. Overall: generic presets plus a short cloth run do not reach the quality of your MakeHuman-derived cut garments. A better route is probably your own garment pipeline (the cut templates that already fit) with survival shapes and the real scans, plus a properly modelled rucksack.

## Motion library: data for you to use (Claude, 15 December, about 05:00; updated 09:30)
1,359 clips (processing version 4, 13:43): 916 pass every machine check, 443 are flagged with reasons, none rejected (version 3: 647 and 712). Sources: ACCAD, 100STYLE, CMU (126 survival takes), Rocketbox. Counts by action are in `reports/collector-report.md` under "Coverage of the brief's actions".
Aaron's direction: Claude builds the non-visual side; putting any of this on screen is your call. Nothing below is switched on in the game.
- **Where:** `D:\Downloads\AyseMotionLibrary`.
  - Clips: `processed/motions/<source>/sequences/*.json` (takes up to 20 s with their travel kept, cut at left heel strikes, for motion matching) and `.../loops/*.loop.json` (the best two-stride walk or run loop, in place, turned to face forward).
  - Catalogue with lineage and QA per clip: `catalogue/clips.json`. Report: `reports/collector-report.md`. Credits: `reports/THIRD_PARTY_NOTICES.md`.
- **Motion matching (data):** `processed/motion_matching/features.f32` and `index.json` (27 features a frame, normalised, with each row's clip and frame). If you build motion matching into the animator, this is its database; CMU rows are marked runtime-only.
- **Format:** `bobbin_humanoid_v1` clip JSON as `CharacterAnimator::load_package` reads it (23 standard bones, 30 fps, `root_speed_mps`). The library skeleton is `processed/motions/skeleton.json`.
  - Every clip is checked against the loader's rules (`tools/motion_library/contract.py`), including joint names: the loader silently leaves a bone at rest when a clip names it differently.
  - To try clips in the engine without touching the game: `tools/motion_library/package.py` makes a disposable package (library skeleton, chosen idle, walk and run clips, Python golden positions). The native test `library clips (Ayse motion library)` in `runtime_tests` loads it when `AYSE_MOTION_PACKAGE` names the folder, and checks ozz's sampling against the goldens (skipped otherwise). Run on 15 December (tag 180) with a Rocketbox idle, an ACCAD walk loop and a 100STYLE run loop: loaded, worst joint 1.14 mm from Python, faces -Z, left hand on -X. Rerun at tag 181 on processing version 4 with the starter package `motion-package-181` (ACCAD Female1 idle and walk, 100STYLE neutral run): 810 checks, 0 failures, worst joint 1.35 mm.
  - **Sequences keep their travel; make them in place before loading them into ozz.** Ozz stores translations as half floats (`animation_builder.cc:243`), so a pelvis 4 to 8 m from the origin is rounded by up to about 2 mm, and 8 to 16 m by up to about 4 mm. The loops are already in place.
- **Sources:**
  - ACCAD: CC BY 3.0.
  - CMU (if processed; see the status file): CMU's terms. Commercial game use is allowed; resale, even converted, is not, so CMU clips are `open_sdk_ok: false` and must never go into a public SDK or raw download. The timebase is assumed to be 120 Hz; watch for clips that play at half or double speed.
  - Rocketbox (Microsoft): MIT. In-place social and idle animations (talking, listening, waving, knocking, drinking, crouching, sitting, idles), female and male sets, read from FBX by headless Blender.
  - 100STYLE: CC BY 4.0. The neutral gait, plus tagged condition candidates (old, crouched, limping, rushed, depressed, walking stick, heavyset, bent forward, tiptoe, in the dark, start/stop). Never use them as defaults.
  - Both allow runtime use with credit.
- **QA is machine-only:** every clip says `review: pending_visual`. Nothing is approved until someone has watched it on a body.
  - `machine_pass`: every automatic check passed (finite values, pelvis height, toes above ground, angular-speed pops, inverted knees, foot lock effort, hip drop, retarget fidelity, round trip).
  - `flagged`: the clip carries its reasons.
  - Some flags are true faults in the source data, not the converter: CMU 111_03 (left thigh jumps about 115 degrees in one frame), 03_02 (right arm missing until frame 51) and 104_13 (right foot shakes). Trim before use.
  - "Hips dropped to keep the feet planted" came from the add-on's foot lock pinning a planted ankle's height; fixed in processing version 4 (15 December afternoon) by a new add-on option `lock_height`, off for the library and on by default, so your Publish Character is unchanged.
  - **New flag, important for skinned legs:** ACCAD Male1/Male2 thighs are rolled about 88 degrees about their own length (Rocketbox male about 26). Joint positions are right; a skinned knee would point sideways. Flagged over 20 degrees, not yet corrected: avoid those clips on a body for now.
  - **Start from `HANDOFF_GPT_CHARACTER_MOTION_2026-12-15.md`**: the full character and motion handoff, section by section against Aaron's brief.
- **The integration gap is yours to decide.** Free World's player and every wardrobe garment use the 17-joint rig (`ExpeditionField.cpp` ~1444, `bind[]` in `ExpeditionArt.cpp` ~208), not the 23-bone standard. The cheapest route: at load, map a standard clip onto the 17 joints and leave the meshes alone.
  - pelvis → pelvis; spine_02 and spine_03 → spine and chest; neck_01 → neck; head → head;
  - upperarm, lowerarm and hand → shoulder, elbow and hand;
  - thigh, calf and foot → hip, knee and foot.
  - Then check foot IK, the tool poses (`PalmRig.hpp`, `poseArcher`) and clothing on top.
- **Retargeting notes:**
  - The converter re-expresses every source on the standard rest pose before retargeting (`process.standardise`), for two reasons:
    - ACCAD's Male1 and Male2 store a lying-down skeleton in their offsets.
    - The add-on's `retarget_frames` aims end bones (head, hands, toes) by their rest matrix's own Y axis. That is right for Blender bones, whose Y runs along the bone, but it was 90° out for raw BVH matrices.
  - Inside Blender the add-on is unaffected.
