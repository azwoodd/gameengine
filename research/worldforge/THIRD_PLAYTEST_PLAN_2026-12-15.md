# Aaron's third playtest of build 223: plan (15 December 2026, night)

**16 December update. Read [HANDOFF_NIAGARA_2026-12-16.md](HANDOFF_NIAGARA_2026-12-16.md) first for the current build, tests and remaining work.**

Status: **Proposed.** No code was changed after this playtest; the playable build is still tag 221 (game 223). Next free
evidence tag: 224. Journal `Do` tags: next free 89.

The screenshots are in the session's images folder. Cabin models are filed, unopened, in
`D:/WorldForge/assets/incoming/log-cabin-2026-12-15/` with `originals.sha256`:
- two FBX in pieces, for study;
- one zip, the best of the three, but not for use as is.

Work in this order; each item needs its own test or film.

## 1. Torch (highest)

1. **LMB with a lit torch sets fire to things.**
   - It aims at what's straight ahead within reach (tree, wall, log, fire ring), or the ground below if nothing.
   - Animation: the arm tips the torch head down to that point and stops short at a tree or wall.
   - Needs spreading fire stage 1 (burnable trees, logs and members; journaled; budget 64). See
     `BUILD_TOOLS_TORCH_FIRE_PLAN` §5.
2. **Mounting.**
   - F while holding the torch and aiming at a tree, wall, log or beam fixes the holder (filed:
     `incoming/torchholder-2026-12-15/`; convert with `prop_import.py` + `prop_pack.py`) and the torch to the surface.
   - F again takes it down. New `Do` tags 89/90, append only.
   - **Aaron: mounted torches burn forever.**
   - Carried torches go out when put away, burn down after 20 min, and are relit at a fire (already built).
3. **First person has no torch light.**
   - Likely cause: `torchHead`/`torchDrawn` are set only where the third-person body draws the torch, so the light's
     `now-torchDrawn<=12` test fails in first person.
   - Set them from the first-person hand too.
4. **Smoke looks like flat see-through balls.**
   - Replace it with the Unity CC0 flipbooks (`incoming/fire-flipbooks-unity-cc0-2026-12-15/`): textured, animated,
     soft-blended particles, plus wind drift and a spreading plume.
   - This needs the textured-particle renderer change (atlas plus a frame per particle).
5. **Fire doesn't hurt.** Standing in a fire, or a burning thing, should hurt and warm.
6. **Riding:**
   - the torch vanishes on the horse: draw the held torch while riding;
   - the hands don't hold the reins properly.
7. A crafted torch now does get slot 7 (seen in the screenshot), so no fix is needed there.

## 2. Logs, lifting and the saw bench

1. **Lifting one end looks wrong.**
   - The end flies up and away from him; he doesn't hold it, face the log, or walk backwards.
   - Fix: hands on the end, body facing along the log, walking backwards when dragging, the end following the hands.
2. **Aaron's lifting rules:**
   - drag by one end up to about 100 kg (the game already allows 105);
   - **heave one end of any log or whole tree**, slower and more tiring the heavier it is, and **leave it resting on
     top of things**: the bench, or another log when building;
   - lever, rope and horse with rope for moving heavy logs.
3. **The carry preview sometimes sticks**, and Esc doesn't cancel it. Find and fix.
4. **Bench:**
   - Accept any round log resting on the bed (dragged, heaved or rolled), not only a dragged one.
   - Show what it yields before sawing: "3.6 m log: 6 cabin beams of 3 m, or 24 boards". In the bench hint, and in the
     radial menu later.
   - Its hint shows when not needed and is missing when needed: show it whenever you're at the bench or looking at a
     log on it.
   - Collision is weak: build the boxes from the model's real parts (bed rails, legs, frame posts, cross beams).

## 3. Clear wording for building

- "Bring a cut piece back to camp" becomes "Bring a log cut to 0.4–3.2 m here".
- "Cut timber to 0.4 - 3.2 m" also gives the aimed or carried log's length and the fix: "This log is 11.0 m. Saw it
  into lengths of 3.2 m or less first".
- "F Fit a whole cut with the saw" becomes "F Build this log into the cabin (uses it up)".

## 4. Tents

- A sleeping bag or straw bed inside. The tent is a travel bed: sleep in it.
- Inside, you're made to crouch. That also covers the missing collision on the tent's upper half.

## 5. Bow and character

- **Arrows fly right of the crosshair and sometimes fall short.**
  - Likely they're released from the hand with a sideways offset, not along the camera ray to the aim point.
  - Check the draw-strength mapping.
  - Film the flight and measure where it lands.
- **The arm goes through the body when holding the bow.** Fix the bow arm pose and its limits.

## 6. Snow

- **Snow mode looks blurry rather than snowy.**
  - Check the snow overlay and fog density, the falling-snow particle size and blending, and texture filtering on
    snow-covered ground.
- **Deeper snow in places:** depth should vary with wind and terrain (drifts in hollows and on lee slopes) so the player
  can wade through deep troughs. Aaron's two reference screenshots from other games show the depth wanted.

## 7. Animals

- **Bear cubs alone:** cubs only spawn with their mother and follow her; remove lone cubs.
- **Distant chases still look fast**, close ones fine.
  - Check far animals' update and interpolation (stepping, LOD animation rate) before touching speeds.

## 8. One radial menu

- Two radial menus and many keys today. Follow `RADIAL_MENU_DESIGN_2026-12-15.md`: one menu, sections, a context
  section, keys kept as shortcuts.

## 9. Log cabin: rebuild it in game (Aaron: as simple to build as possible, looking as good as possible)

**Study** the three Tripo models headless, under the guard:
- object list, part sizes, log diameter, number of courses, notch style;
- door, window and shutter sizes, roof pitch and shingle texture, porch;
- write a parts sheet like the bench's.

**Build it from real game logs, not one baked mesh.** Each wall log is an actual round log or beam from the saw bench,
so it fits the lumber system.

1. **Blueprint.** Place a "Log cabin" plan (camp kind appended after `Bench`). A ghost shows every slot:
   - sill logs on corner blocks;
   - 7 wall courses with saddle-notched, overlapping corners;
   - door and window openings;
   - gable logs, purlins, ridge, roof.
2. **Easy fill.** Carry or drag a log near the ghost and press F. It snaps into the next open slot that fits. Slot
   lengths are labelled.
3. **A saw bench preset, "Cabin kit".** It cuts a log into exactly the lengths the next slots need, so there is no
   guessing.
4. **Looks:**
   - drawn logs get notch ends and bark texture;
   - the roof uses shingle panels and the doors and shutters use Tripo pieces, converted from the zip's textures in a
     new versioned asset folder.
5. **Progress:**
   - the hint shows "Course 3 of 7: 4 logs of 3.0 m";
   - the cabin is weatherproof when the roof is complete;
   - the door opens.
6. **Tests:** fill from a scripted list of logs, wood balance, save and reload, stills from four sides.

Keep the existing timber cabin working until the new one is proven.
