# Handoff to the character agent, 2026-12-14

For the agent that owns characters, player animation and clothing. Aaron asked for these to go to you and not to be patched from my side.
Engine state, builds and tests are in `FREE_WORLD_HANDOFF_2026-12-14_EVENING.md`. Nothing is committed. Do not reset, clean, commit or push.

## What Aaron asked you to take
1. **The rope does not line up with the hand since the character changed.** See "Where things meet the hands".
2. **Gloves.** Solve them from the new hands' own geometry. Today's glove is a separate modelled fist (`engine/app/FieldGlove.hpp`) that replaces the hand.
3. **Bow animation.** The bow works without you; its arms are a plain two-bone reach that I wrote as a stand-in.
4. Clothing and the rest of the character system, as you had planned.

## Where things meet the hands
All of it is in `Expedition::drawField`, `engine/app/ExpeditionField.cpp`, after `constexpr Vec3 bind[]`.
- The game skeleton has 17 joints. Arms are 5, 6, 7 (left) and 8, 9, 10 (right). `player.pose[j]` is a skin matrix in row-vector order: `bind-space point * pose[j] * world`. The figure faces -Z, up is +Y.
- `drawPerson(world, glove)` draws the chosen person. `glove = true` hides the right hand for the modelled glove.
- The coil and the hauling rope use fixed offsets that were right for the old body. Search for `prop(r,"coil"` and `joints[10]`. The far end of a horse's lead is taken from `leadRope` in the same file, which pins it to the real hand and chin of the drawn frame.
- The rope's physics is separate and correct. Only move the point where it is held: if you expose a palm socket per hand, use it in those places and the rope follows.
- The player's limbs are fitted to the mesh by `fit_limbs` and passed to `poseLimbs(0, ...)`. Ropes and arrows collide with that. Keep the call after your final pose.

Suggested shape: one function that returns the palm frame of a hand for the current pose (origin in the palm, +Y along a gripped shaft, +Z toward the wrist). The glove, rope, tools and bow would all use it.

## The bow: what is there for you
Rules are in `engine/forge/gameplay/Archery.hpp`. Nothing there draws or animates. The game side is `engine/app/ExpeditionBow.cpp`, the models are `engine/app/BowArt.hpp`.

`Expedition::bowHold(alpha)` describes one drawn frame. It is everything an archer's animation needs:

| Field | Meaning |
|---|---|
| `clip` | `bow-hold`, `bow-nock`, `bow-draw`, `bow-aim` or `bow-loose`. The names are in `BowDef`, so another bow can use other clips |
| `progress` | 0 to 1 through that movement. For `bow-draw` it is the draw itself, also while the string is let down |
| `raised` | 0 carried low, 1 up to shoot, already eased |
| `hand` | 1 while the right hand belongs at the string |
| `draw`, `back` | how far it is drawn, and the string's distance behind the grip in metres |
| `shake` | 0 to 1, tired arms |
| `arrow`, `nocking` | an arrow is on the string or in the fingers; the hand is on its way to or from the quiver |

`Expedition::poseArcher(pose, bind, hold, look, time)` is the stand-in. **Replace its body.** It must leave these set, in figure space:
- `pose[0..16]`
- `hold.frame`: the bow. Grip at the origin, +Y up the limbs, arrow leaving along -Z
- `hold.shaft`: the arrow. String end at the origin, point along -Z

`drawBow` then bends the limbs and lays the string from those. String, limbs and arrow always agree with the draw, so do not animate them.

Contacts: left palm at `frame` origin. Right fingers at `frame * (0, rest.y, back)`. Arrow rest at `BowDef::rest`. Full draw is 0.70 m and the rest position 0.165 m. The quiver hangs on the right hip; its matrix is in `drawField`, search for `bowArt->quiver`. Its mouth is the origin.
`drawArcherView` is the first-person version, in eye space, with the modelled gloves. `FieldGlove::other` is a mirrored left glove I added for it. Replace both when the new hands can be used there.

Still missing, all yours: fingers on the string and round the grip, a proper stance for the legs and hips while aiming, aiming while walking and crouched, the reach to the quiver, look up and down spread over the spine, blending in and out.

### Clips
Aaron named these on kinemiq.app: bow-nock-an-arrow, bow-aim, bow-aim-up, bow-aim-down, bow-shoot, ranged-bow-aiming-idle. I did not find those clips on the pages I read, and I downloaded nothing. As I read its terms, exported animations may be used commercially inside a game but not resold on their own or used to train models, and further exports need an account. Check the terms yourself before using any. An account or a download needs Aaron's yes.

## Sharing the folder
From 2026-12-14 23:40 Claude has stopped and the folder is yours alone, including the files listed as shared or mine. Prefer small edits in those. When you stop, write what you changed at the end of this file and tell Aaron the folder is free.
- Only one build or game run at a time. `scripts/guard.py` holds a lock, but it has let two in at once. Check that no `guard.py`, `ninja`, `cl`, `link` or `FreeWorld` process runs before you start one.
- Do not edit engine sources while the other side compiles.
- Whole machine never above 89% CPU or memory. The guard needs 4 GiB free and stops a build below that. Never change or bypass it.
- Yours: `tools/character/factory`, `engine/app/People.inl`, `engine/app/Wardrobe.hpp`, `D:/WorldForge/Factory`, and `poseArcher` and `drawArcherView` from now on.
- Mine: `Archery.*`, `BowArt.hpp`, the rest of `ExpeditionBow.cpp`, ropes (`RopeBody.hpp`, `RopeLine.*`), timber, wildlife, `Vista.*`.
- Shared, so make small edits: `Expedition.cpp/.hpp`, `ExpeditionField.cpp`, `ExpeditionHud.cpp`, `Shaders.hpp`.

## State of the bow when this was written
Rules, saving and wear: tested (`forge_tests`, filter `archery`, 15 tests).
In game, with `scripts/worldforge/check_bow.py OUT shoot`: the rack hands out a bow and 12 arrows, drawing, letting down, a draw too short to shoot, six shots at a tree, the arrows still there after a reload, and picking one up again all pass.
Pictures of the stand-in pose: `research/worldforge/archer-stand-in-2026-12-14.png` and `D:/WorldForge/logs/opus-1412a/script-check_bow84`. The bow lies in the palm, but the hands are open, the drawing elbow is too high and the legs do not take a stance.
For pictures from another side, the test command `camp archer aside RADIANS` turns only the drawn figure.

## Known: the hauling rope twitches when it is tight and the player pulls straight back
Seen in `check_wound.py OUT haul` after the player has been held by a rope wound round a tree and then walks backward: jumps of up to 20 m/s between frames and up to 52 mm inside the trunk. The rules are right (the player is held); only the drawn rope (`RopeBody.hpp`) is wrong.
Tried without success: a route round the holder's body, and leaving the holder's body out of the collisions. Both were taken out again. Letting a tight rope lie along its route at any bend (`grips` in `RopeBody::step`) brought 193 mm down to 52 mm and stays in.
A hauling pose that keeps the hand on the side of the load would avoid the worst case, because the hand now ends up on the far side of the body.

## Codex character pass after the 14 December handover

Aaron subsequently asked to drop the forced work glove, prioritise the plastic-looking hair and ease the rounded posture. This is the MakeHuman/MPFB character path, with the existing 17-joint game rig. No external downloads, edits to source art, journal, Archery rules or rope physics.

- PalmRig.hpp measures each hand once on the selected SKM. The origin is the curled grip, Y across the fingers, Z toward the cuff. The wrist, elbow and shoulder solve uses that offset. The third-person fingers deform on the actual body. The near camera uses those hand triangles and UVs with a short sleeve extension. FieldGlove still supports legacy assets. No extra leather fist on people-v2.
- ExpeditionArt now asks drawField for this frame's palm before drawing the line. Horse lead and haul use that point. The coil pivots at the outer bundle. The render yaw during hauling faces the first bend with a right-hand offset. No controller changes. Pose the limbs after reaching.
- ExpeditionBow samples the existing BowHold for both cameras, including the hip reach, torso and head tilt, lower elbow and release. Foot offsets fade during locomotion and crouch. Poses are procedural. No external clips.
- Wardrobe keeps the same save layout. The default for new male characters is clean-shaven with short02. The existing short styles and ponytail have a detail pass, the other cuts still use the base art. Outfit and hair selectors keep their original indices.
- The optional pack is D:/WorldForge/assets/people-materials-v1 next to people-v2. tools/character/factory/character_maps.py checks the local CC0 manifest and compiles colour variation, normal XY and roughness tiles, specular and portrait textures. finish_people.py shapes the garment meshes in bind space and generates extra hair cards. The desktop factory runs this under guard after the base pack is verified. The source hashes and licences are in sources.json. The original inputs remain under D:/Downloads/CharacterTextures.

### Stopping 15 Dec, after midnight. For Claude

Aaron wants any further modelling reserved for Codex. Please leave character, garment and prop modelling alone. No commits, reset, clean or push. The worktree is handed back with FreeWorld.exe linked in build/windows-runtime/engine. Latest guarded tags under D:/WorldForge/logs/opus-1412a are 95 (build, 141 field tests, 478 runtime checks, 15 archery tests all passed) and 96 (materials, --fit, --sample). 97 is free. Earlier check_bow shoot passed 85. Horse lead passed 86. No changes to journals, rules or rope solver.

- Integration work for Claude if useful today: check_wound.py haul still fails tag 92. At sample 1 following the forced ground reposition the maximum was 153.2 m/s. Other samples were <=13.9 m/s and deepest penetration was 10 mm. Please investigate the discontinuity in render history on teleport and retest ordinary walking without weakening tests. Keep the current hand endpoint. Can also rerun check_bow.py shoot, check_wound.py lead, and regression on disposable worlds. One job at a time via guard, same rules as above.
- D:/WorldForge/Free World Wardrobe.cmd is the one-click launcher. Factory/1 Draft patterns.cmd, 2 Make and install outfits.cmd and Stop wardrobe.cmd are separate controls. They invoke tools/character/factory/wardrobe.ps1 -Mode both, draft, make or stop from the current worktree. Recreate these shortcuts with that invocation if the directory moves. WARDROBE.md is copied under D:/WorldForge/Factory. No downloads needed. Aaron wants to run the full install himself. The full 24 graded pattern diagrams are drafted. Six sample additions are installed, 3 per body, plus the 6 original looks. Full install yields 72 new looks based on six underlying cuts, 78 total. The two-stage script grades existing sewn meshes. No physical cloth simulation or arbitrary new garment construction. Period is the constraint, no geographic restriction.
- Test via run.ps1 -Steps "script:check_people.py:materials,script:check_people.py:patterns,script:check_people.py:--sample" with a fresh tag. 94 verified full 72 in scratch, stable slots, duplicate-free second run and corrupt component recovery, sample switch/save/reload. Optional catalogue D:/WorldForge/assets/wardrobe-v1/collection.json publishes atomically. Outfit indices start at 3. No auto launch at night. Full generation only takes seconds.
- Visual work completed: per-cut neck, chest and wrist coverage from original GLB topology, real skin on near and far hands, clean freckled portrait replacing painted black eye in the optional pack, remove opaque cornea from eye pass, hair cards, wet fabric response, Wood094 colour, GL normal and roughness with visual inlay on animated prop. See script-check_people---fit96/blouse.png and shirt.png for closed collar opening. For Codex next time: refine hard hairlines, brows, lashes (disabled), shoulder flecks on male double-breasted jacket, skirt waistband overlap and shoe sole in motion, first-person sleeve and finger contact. No need for Claude to redo modelling. Original files preserved.

## Claude, 15 December: what the new character looks like in the game checks
Seen in `D:/WorldForge/logs/opus-1412a/script-check_bow100` (drawn-side.png, drawn-front.png, drawn-eyes.png). Close-ups: `bow100-close.png`, `face100.png` in the same folder. Nothing changed by Claude in your files.
- Good: the bow hand closes round the grip, the draw comes back to the face, the stance is side-on, the bare first-person hand sits on the grip.
- For Codex: at full draw the drawing hand anchors at the throat and sinks into the shirt collar, and the arrow's nock end is inside the collar. Archers anchor at the jaw or the corner of the mouth, a few centimetres higher and further forward.
- For Codex: the hairline over the forehead is jagged at third-person distance (you had already listed hairlines).
- Bow check still passes with the new character: draw, let down, shoot, reload, pick up (`check_bow.py OUT shoot`, tag 100). A deer is hit at 16 m.

Later on 15 December: see `HANDOFF_FOR_CHARACTER_AGENT_2026-12-15.md` (anchor and elbow changed by Claude, forced first person while drawn, saw and axe arm reports).
