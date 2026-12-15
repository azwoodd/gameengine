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
