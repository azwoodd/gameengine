# Easier building, torches and spreading fire: plan (15 December 2026)

Source: Aaron's second playtest of build 198 (15 December evening). Status labels follow AGENTS.md: Confirmed, Inferred,
Proposed, Superseded, Unknown.

## 1. What already exists (Confirmed by reading the code)

- **Cabin plan.** `CampKind::Cabin` (`FieldState.hpp`): a plan is placed and timber is fitted into it (`Do::Supply`,
  "Fit timber"); `ExpeditionCamp.cpp` draws it.
- **Processed timber delivery.** `Field::supply_timber` lays a ready-cut batch (`testing_timber()`) beside the player
  through `lay_boards`. It is the admin refill; players have no equivalent.
- **Cutting by hand.** `CutMode::Boards` / `Beam` (`ExpeditionTimber.cpp`), `Do::Saw` / `Mill`, with stroke counts per
  cut (`strokes_for`).
- **Planted posts.** `Framing.cpp` plants an upright piece in the ground (`Holds::Planted`, socket depth). Under the
  expedition's freight rule a piece had to be shouldered first, so a log too heavy to carry could never be stood up.
  Changed in this pass; see §2.
- **Fire.** Camp fires with fuel, heat and embers. Flame, spark and smoke particles (`ExpeditionArt.cpp`). Point lights
  for lit fires (`Expedition.cpp`, `kMaxPointLights`). Wildlife already keeps `fire_m` away from fires listed in
  `Disturbance.fires`.
- **Not present:** torches, fire spreading to trees, logs or built members, and burning.

## 2. Done in this pass (built; tests pending at time of writing)

- **Raise a log as a post.** A ground log too heavy to shoulder, but whose light end can be lifted (the existing
  `Grip::Drag` from `Handwork.cpp`), can be walked up and planted upright in build mode.
  - Laid flat it is refused ("Stand it upright in the ground as a post").
  - A log that needs a rope at both ends (`Grip::Rope`) is refused ("too heavy to raise by hand").
  - A planted post is a framing member: solid, lashable, and it stays up until removed with an axe or chisel.
  - Test: `field_a_heavy_log_is_raised_upright_as_a_post`.
- **Hung (lodged) trees are solid.** Hung stems now get collision like ground logs. A tree that lodges in another
  becomes a hung stem by itself once it stops (within 40 m of the player), instead of waiting for a key press at its
  butt.

## 3. Saw bench (Proposed; model being made by GPT image to Tripo)

Image prompt: `ART_PROMPTS_TORCH_SAWBENCH_2026-12-15.md`. Design:
- **Building it.** Crafted at a camp from timber the player already has: two short logs and four boards, with
  cord or nails. It is a placed camp object like the chest, not a hand tool.
- **Use.** Drag or roll a limbed log onto the cradle (within 1.5 m of the bench, any grip) and choose a cut list:
  - "Cabin logs": standard wall lengths for the cabin plan;
  - "Beams": squared;
  - "Boards".
- The bench cuts the log into that list in one job, with a short sawing animation and a fraction of the hand-cutting
  strokes.
- **Physics and timber stay real.** The output is ordinary logs, beams and boards laid beside the bench (the same
  `lay_boards` path as the delivery). Volume is conserved: kerf and offcuts become sawdust or firewood, and
  `wood_balances()` must hold. Nothing becomes an abstract resource.
- **Ready-made frame.** The cabin plan lists the pieces it still needs. The bench offers "Cut for the plan", which cuts
  exactly the next needed pieces, so the loop becomes: fell, limb, drag to the bench, cut for the plan, carry the
  pieces, fit. Hand building stays available for creative work.
- **Acceptance.** One cabin from felling to complete in under about 20 minutes of play for one person (today: Unknown;
  measure first). No change to existing hand cutting, the members' structural checks or saves.

## 4. Hand torch (Proposed; model being made, unlit, by GPT image to Tripo)

- **Item:** a torch crafted from a stick, bark and resin or cloth. When the model arrives, put the original under
  `D:/WorldForge/assets/incoming/` and convert a copy.
- **Lighting it:** hold it at a lit fire and use it. It burns for about 30 game minutes, then goes out.
- **The fire is the engine's, not the model's:**
  - flame, spark and smoke particles at the resin head;
  - a flickering point light (shares the existing point-light budget);
  - rain shortens the burn, and heavy rain or wading puts it out.
- **Wildlife:** a lit torch is added to `Disturbance.fires` at the player's hand, so wolves, bears and deer keep their
  existing `fire_m` distance. This is a real defensive use, and wolves stay dangerous when the torch is out.
- **Save:** whether a carried torch is lit is not saved; it is unlit after a reload.
- **Mounting (Aaron, 15 December):** a torch can be fixed to any wall, tree, post, member or log the player faces.
  - A mounted torch keeps burning where it is, with its own light and flame, until it burns out, and it keeps animals
    away like a fire.
  - Mounted torches are camp state, saved in the journal with where they are fixed, which way they face, and when
    they will burn out.
  - A torch mounted on a member or log goes with it if that piece burns, falls or is taken.
- **Torching (Aaron, 15 December):** using a lit torch sets fire to whatever is in front of the player within reach,
  or the ground cover below if nothing is in front. This needs the fire spread of §5.
- **Stages:**
  1. Carry and light it, with light and flame, and wildlife respect.
  2. Mount it.
  3. Torch things, together with fire spread stage 1.

## 5. Spreading fire (Proposed; staged)

Stage 1, small and testable:
- **Burnable things.** Standing trees, fallen logs and stems, built members, the cabin and tent plans, and the
  ground cover near a fire.
- **State.** Each burnable has a burn state:
  - heat, from 0 upward; it ignites at a threshold;
  - fuel, which is its volume;
  - burning, then charred, then gone.
- **Spread.** Each second, a burning thing passes heat to burnables within a radius. The amount grows with its size,
  falls with distance, rises with wind toward the receiver, and falls with rain and wet ground.
  - Thin, dry material catches first: twigs and branches before trunks, a crown before a bole.
- **Effects.**
  - A burnt member is removed, and joints it carried are rechecked by the existing structure solver, so roofs can fall.
  - A burnt tree becomes a charred standing snag, which can still be felled for charcoal later.
  - Animals flee the heat (spec §5.4: "flee from heat/smoke gradient").
  - The player takes burn damage in flames.
- **Saving.** Burning outcomes are journal changes: a member or log burnt, a tree charred. The live fire front is not
  saved; it is re-lit from embers on load, or simply goes out.
- **Budget.** At most N burning things simulated (start with 64). The rest burn by a slower, coarser rule.
  - Particles come from a shared pool.
  - Wildfire beyond about 150 m from the player is not simulated in this stage.
- **Starting fires.**
  - A lit torch held against a dry log, a member or a low branch for about 3 s.
  - A camp fire left untended beside built timber, at a low chance in dry wind.
- **Tests.**
  - It does not spread through rain or bare ground.
  - It spreads across a dry log pile in a bounded time.
  - A burnt member drops what it carried.
  - Saves reload to the same burnt set.
  - Frame time at a burning camp stays within the existing frame budget.

## 6. Order of work

1. Verify the current pass (hares, run, hung trees, posts) in tests and in game.
2. Torch item, lighting, light and flame, and wildlife respect. Use the existing stick model until the Tripo torch
   arrives.
3. Fire spread stage 1: logs and members first, then trees.
4. Saw bench, once the model is in. Its logic can be built and tested against the cabin plan before then.

## Progress, evening of 15 December

**Torch, stage 1: done and seen on screen.**
- Item 137, recipe 18. Lit by using it within 1.9 m of a lit fire.
- It goes out when stowed or in heavy rain, and burns down after 20 minutes.
- The engine makes the flame, sparks, smoke and light; the light shares the flame's flicker, and the fire trails behind
  movement.
- Animals treat the carrier as a fire.
- Evidence: `D:/WorldForge/logs/opus-1412a/script-check_pose_views207/torch-*.png`.
- Mounting (stage 2) and torching things (stage 3) are next.

**Saw bench: textured parts done** (`D:/WorldForge/logs/opus-1412a/bench214/`).
- `bench_import.py`, run guarded in Blender in 13 s:
  - decimates the textured mesh to 40,000 triangles;
  - gives each triangle to the nearest of Aaron's 43 parts (median gap 5 mm, worst 4.9 cm; no part left empty);
  - keeps the textured UVs and the 8192² base colour.
- Checked:
  - `textured-parts.png`: every part renders with its own UVs (wood frame, steel blade, iron plate, threaded screw,
    handles);
  - `parts-sheet.png`: the numbered parts.
- Moving parts, from the sheet:
  - **23**, the H-frame (sash) that carries the blade, **1** and **10**, up and down;
  - **22** and **25/29**, the crank handles at each side;
  - **3** and **6**, the clamp blocks on the rails;
  - **2**, the end stop.
- Everything else is the fixed frame (bed, rails, uprights, braces, legs).

Next for the bench:
1. Pack the parts in a new versioned folder, `D:/WorldForge/assets/bench-v1/`: one mesh per moving group, plus the frame
   and the texture.
2. Place it as a camp object (append a `CampKind`).
3. Drag a log onto its bed, choose a cut list, and the sash runs while the log is cut through `lay_boards`, with wood
   volume conserved.

## Saw bench: built and tested (late evening, 15 December)

Asset (Confirmed):
- `scripts/worldforge/bench_pack.py` writes `D:/WorldForge/assets/bench-v1/`.
- Two meshes:
  - `bench`: the fixed frame, 36,473 triangles, 2048² texture;
  - `bench-sash`: parts 23 and 10, 3,527 triangles, 1024² texture.
- Scale: 2.6 m long, 1.9 m tall, origin at the middle of the footprint on the ground. The bed runs along local Z, with
  the saw frame at -Z.
- The guard stopped a full-size decode of the 8192² JPEG for memory. The texture is now decoded at a quarter size
  (`bench-2048.png` in the work folder).
- The originals are untouched.

Gameplay (Confirmed by tests):
- `CampKind::Bench` is appended after `Chest`. Camp kind is saved as a byte, and older saves never hold the new value.
- Built like the chest: mark it with 1 stick, fit 50 L of cut timber (pieces of 0.4–3.2 m), nail it with 8 nails and
  a hammer.
- **Fed like a sash mill (Aaron's direction, 15 December).** A log is sawn only when it lies in line with the bed
  (within 25°) with one end resting on the in-feed half (local +Z). This is `feeding_bench()` in `Camp.cpp`.
- Stand within 3.2 m and press F. The bench keeps sawing stroke after stroke while you stay by it; R chooses cabin
  beams or boards.
- **Cabin beams:** as many 100 × 100 mm beams, up to 3 m long, as the log yields. They're found with
  `plan_cuts` (`count ≤ 0` means "as many as fit").
- No hand saw is needed, and a cut takes a quarter of the hand strokes.
- The pieces come out stacked past the saw frame, in line with the bench (`bench_outfeed()` plus `lay_boards`).
- The cut is an ordinary `Do::Mill` change. The order carries the bench id; the change never does. So the journal and
  saves need nothing new.
- Drawing:
  - the sash rides down and back on each stroke;
  - the fed log slides through the frame as the cut goes on;
  - the bench has collision boxes for its bed and saw-frame posts.
- R in the cut-mode list now steps on from the mode shown, even when the remembered one isn't offered. Before, the
  first press looked ignored.

Evidence:
- Tag 216: `field_camps_saw_bench_cuts_a_log_into_beams` passed.
- Tag 219: the bench was built in game with normal keys, and 5 beams of 3.00 m (24 kg) were sawn beside it (the earlier
  rule), then reloaded.
  - Stills `script-check_bench---render219/bench-view.png` and `bench-sawing.png`.
  - The hunt with save and reload passed.
- Tag 221: rebuild; field 147/147; runtime 537 checks, 0 failures.
  - The test now feeds the log: 6 strokes by hand against 1 at the bench.
  - The beams land past the saw frame.
  - A log lying beside the bench is refused.

Open (needs Aaron's decision):
- In the game, one end can be held up to 105 kg (less when tired). The 62 kg default is the engine tests' only.
- So a 3 m log of 360 mm (291 kg, about 145 kg at an end) can't yet be put on the bench by hand.
- Aaron wants big logs and whole trees lifted by one end, then set on the bench or pushed upright.

Decided by Aaron (15 December, late evening), to build next:
- **Dragging by one end:** allowed up to **100 kg** at that end. Already so: the game sets `config.rules.hand.lift_kg=105` in `Expedition.cpp` (less when tired). The 62 kg default applies only to the engine tests.
- **Heaving one end onto the bench, or pushing a log upright:** allowed at **any size**, so play is never blocked. The
  heavier the log, the slower and more tiring it should be.
- **Realistic tools for moving heavy logs and whole trees:** a lever (cant hook or handspike), rope, and a horse with
  rope.
