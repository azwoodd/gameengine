# Handoff to Codex: buckets, rope tow, torch flame, charred logs, "water crash" (2026-12-16 night)

## Latest checkpoint | 338 | next tag 339

Read HANDOFF_FOR_GPT_2026-12-16_WATER.md first. 336 passed 167 field checks, 337 passed 168 including timber flow barriers. Playable 338 passed 557 runtime checks. check_bucket338 stopped at recover after all 3750 ml soaked in. Investigate the test's 360 second non-rendered start delay before changing physics. Torch, pulley and cabin fixture edits after build 338 remain unbuilt and untested. No jobs running.

## Finite poured water | playable build 335

Tags 332 and 333 caught a missing equality operator and slow basin settling. Tag 334 passed 166 field checks. Build 335 passed 557 runtime checks, check_bucket and check_fire. Inspected stills in D:/WorldForge/logs/opus-1412a/script-check_bucket335 and script-check_fire335. Fallback FreeWorld-verified-335.exe.
FieldState.hpp/.cpp and Field.cpp record new actions 103–106, with legacy records unchanged. WaterPatch.hpp runs a bounded 25 cm grid for player pours, not a full river solver. Blazes.cpp reads wet ground. ExpeditionSurvival.cpp targets another bucket near the pour point on RMB and shows weight. ExpeditionArt.cpp and Expedition.hpp draw the surface and Expedition.cpp reports millilitres. ExpeditionGround.cpp filters the coarse mask against basin depth. check_bucket.py verified 1.25 L into the other bucket and 3.75 L across 22 terrain cells, retained through reload and towing. Shore contact still looks short and grass obscures small amounts. Natural water supply remains unbounded. No cave layers, dam, evaporation, runoff from tipped rope loads or real river volumes yet.

## Buckets | verified executable 331

Tag 330 check_bucket passed. Inspected scoop, pour, look, tow and again in D:/WorldForge/logs/opus-1412a/script-check_bucket330. ExpeditionField, ExpeditionArt, Expedition.hpp and ExpeditionSurvival now animate a hand-anchored bucket during dip and pour. The shore still allowed filling over visually dry terrain.
Tag 331 built and passed 164 field and 557 runtime checks. RestSurface.hpp, Field.cpp and ExpeditionSurvival sample ground, loose wood, members, stumps and selected camp surfaces when crafting, placing and towing buckets. New test in test_field_fire.cpp checked placement on stacked boards, reload, removal, 22 mm fall and replay. Partial support coverage, other dropped items not converted. Previous builds preserved as FreeWorld-verified-329.exe and FreeWorld-verified-331.exe. Water transfers in progress.

## Controls update | playable tag 329, next tag 330

Guarded build 329 passed 163 field tests and 557 runtime checks. FreeWorld.exe in build/windows-runtime/engine is current. FreeWorld-verified-324.exe is the previous fallback. No save format changes.
- ExpeditionCamp.cpp identifies the moving cabin door collider. Click the door empty-handed. F beside a door with a torch or block is reserved for mounting. Proximity F remains for other door interactions.
- Expedition.cpp/.hpp, ExpeditionSurvival.cpp and ExpeditionHud.cpp give the rack G then F for collecting equipment. F alone still works when unclaimed. A nearby horse no longer shares a press with collection.
- D:/WorldForge/logs/opus-1412a/ tags 327 and 328 showed the old conflicts. scripts/worldforge/check_door_target.py and check_interact.py passed in tag 329 on disposable worlds. Inspected script-check_door_target329/{beside,click}.png and script-check_interact329/horse.png. Torch mount, door state and rack collection survived reload. No separate saw bench run or wider control remap this pass. Water and bucket support remain pending.

## Previous notes

Claude's pass after `HANDOFF_FOR_CLAUDE_FIRE_WATER_2026-12-16.md`. Nothing committed. Build **324** is the
playable build (FreeWorld.exe, built in tag 324). **Next free evidence tag: 327.** Backups of every file
changed are in `D:/WorldForge/logs/opus-1412a/beds-1612/before/` (`*.pre-buckets2`, `*.pre-tow`,
`*.pre-torchflame`, `*.pre-charlog`, `*.pre-memlog`, `play_survival.cmd.pre-guardnote`).

## Tested results
- Tag 324: build OK; **163 field tests pass** (two new, below); **runtime 557 checks, 0 failures**.
- Tag 326: `check_bucket.py` PASS (make medium and large, fill medium to 12 L, pour, set down, rope
  tow, reload, lift again); `check_fire.py` PASS (torch lights a tree, burns through reload, stands charred,
  ground catches). Stills inspected: `script-check_bucket326/{again,tow,look}.png`, `carry-zoom.png`,
  `script-check_fire326/light.png`.

## What changed
1. **"Crash near water": not reproduced as a game fault.** Aaron's two stopped sessions
   (`D:/WorldForge/logs/play/guard-25226-22614.log`, `guard-28387-6847.log`) end with the guard's
   `blocked: Timeout or physical memory pressure`; the 15:07 one stopped within a second of landing.
   The guard stops when the *whole machine* drops under 4 GiB available. A copy of his world launched the
   way the play launcher does (`--atlas-loading`, 1600x900, resuming at his last walk at -188.8, 73.6) and
   walked into the stream at x ≈ -236 held a steady ~1.0 GiB commit (tags 315-319,
   `scripts/worldforge/check_water_spot.py`). The machine had ~5 GiB free with nothing else heavy running.
   Added: the game logs `memory: game N MiB, machine free M MiB, at x z` every 30 s (`engine/app/main.cpp`),
   and `play_survival.cmd` explains a guard stop in plain words. **Next: read the `memory:` lines of
   Aaron's next session that stops.** If the game's own number climbs near water, that is the bug; if
   machine-free falls while the game stays ~1 GiB, it is other programs.
2. **Torch flame** (`ExpeditionArt.cpp` torchFlame): the flipbook base stays on the head; motion bends it
   at most 4 cm (it used to drift by 5% of velocity per frame, so it left the torch when walking). It is
   about 38 cm tall now (was ~24 cm).
3. **Burnt trees stay burnt when felled.** Logs and fallen crowns of a tree in `state().charred` draw with
   charred bark (`charSlots`, `NatureSite::burnt`). Sawn boards show clean wood.
4. **Aaron's medium and large buckets** (`scripts/worldforge/bucket2_pack.py`, originals hashed in
   `D:/WorldForge/assets/incoming/buckets-medium-large-2026-12-16/`, converted to
   `D:/WorldForge/assets/buckets-v2/`; bucket-v1 kept as fallback). Medium: 27 cm across, 44 cm to the top
   of the handle, **12 L**, recipe 29 (every older bucket is now a medium one). Large: 34 cm, 59 cm,
   **20 L**, recipe 30 (10 bark, 5 cord, 2 sticks), item `LargeBucket = 158`. Size is
   `FieldState::large_buckets`, set by the craft record (no save format change; older hashes stand).
   The large model's own texture is a pale weathered grey.
5. **A carried bucket hangs from the right hand by its handle**, arm down at the side, swinging with the
   walk (`ExpeditionField.cpp` `carrying` branch sets `bucketGrip`; art draws it after the person). Dip and
   pour still use the older in-front poses.
6. **Rope on the bucket handle (drag, tip, spill).** Holding the rope near a standing bucket:
   `E Tie the rope to its handle`. It trails up to 2.4 m behind. Yanks faster than about 1.7 m/s, and slopes
   over 0.4, build a tip risk (fuller and larger tips sooner); over, it lies on its side, mouth towards
   you, and spills about 3 L/s. `E` unties. New saved order **`Do::DragBucket = 102`** (where it ended,
   `count` = portions spilled); recorded on untie and every 10 s. Lying tipped is remembered only until
   the game closes or it is lifted. Code: `towStep`/`towCommit` in `ExpeditionSurvival.cpp`, drawing in
   `ExpeditionArt.cpp`. Test: `field_bucket_dragged_on_a_rope_moves_and_spills_and_replays`.

## Next, in Aaron's order
1. **Bucket on the hoist** (Aaron: tie the rope to the handle, run it through the hoist, pull, the water
   goes up). The hoist (`Fixtures.cpp` `belay`/`take_line`, `loose_` rope physics) only carries Logs. Plan:
   either give buckets a slung state (holder fixture and height) with new orders, or make the bucket a rope
   load in the loose-body solver. Aaron wants to work on the hoist with you.
2. Watch the next guard stop with the `memory:` lines (point 1 above).
3. A tipped bucket should stay on its side through a save (needs a saved flag or order).
4. The Codex list in `HANDOFF_FOR_CLAUDE_FIRE_WATER_2026-12-16.md` and `BETA_WORK_BOARD_2026-12-16.md`.

## Aaron's direction for the next work (16 December night, his words summarised)

These replace "Next" item 1 above with the fuller goal. Build each as a general system that queries what
the world holds, not per item, so later content works by itself.

### A. A hoist that works anywhere and on anything
- **Mounting:** a player can fix the hoist to anything solid enough to hold it: a building's beam or wall,
  a tree, a stout post. Strength comes from what it is fixed to (today's `kHoistLimitKg` and the per-host
  limit in `Fixtures.cpp` are the start). Today's winch is a set piece on the Niagara cabin
  (`LogCabin.hpp`, `ExpeditionArt.cpp` winch drawing, the `woodWinch` meshes): make it a craftable,
  placeable fixture using the same split model (frame, drum with crank and gear, pinion, pawl in
  `D:/WorldForge/assets/` winch pack).
- **Winding:** the drum turns and the rope winds onto it, visibly, as it is cranked; the pawl holds it.
  Lowering pays the rope back out.
- **Tie anything rope-able:** rope ties to a log, a water bucket (by its handle), or any item the rules
  mark as tieable. The other end ties to the hoist, and cranking lifts the load. Today the hoist only
  carries Logs through the `loose_` rope physics (`Fixtures.cpp` `belay`/`take_line`, `Where::Slung`).
  Generalise the load: a slung state for buckets (and other items) with a saved record, or make them rope
  loads in the loose-body solver. The bucket tow from this pass (`Do::DragBucket`, `towStep`) is the
  first bucket-on-rope step.

### B. Player-built ladders that are climbable
- If it could be made and climbed in reality, it should be possible in game. A rope ladder from logs,
  split log parts, planks, or other pieces the player chooses, lashed to two ropes; also rigid ladders.
- It can be pulled up and let down by a hoist, like the Niagara cabin's ladder today (whose rungs are
  flat planks; see `stepLadder` and the `Ladder` pitch constant).
- **Climbability must be general:** decide from what was built whether it can be climbed: rung spacing
  a person can step (about 0.25 to 0.4 m), rungs strong and fixed enough for a person's weight, rails or
  ropes held at the top, rough line from bottom to top. Do not hard-code one ladder.

### C. Fall damage
- Not in the game yet. Falling (off a ladder, a roof, a cliff, a dropped hoist line) should hurt by
  impact speed, with no harm for short drops, injury for medium ones and death for very high ones.
  Landing in deep water softens it. Save and reload must keep the result. Test it.

### D. Rope burns
- With the fire system (`Blazes.cpp`, `BurnOn`), rope catches when fire touches it, the burn travels along
  the rope, and when burned through the rope is gone and lets go: lashings in a build, a rope ladder, a
  hoist line, a tow, a tether. What it held falls or comes apart. Saved through reload. Test it.

## Game state for Aaron while Claude is out of usage
Build **324** is the playable FreeWorld.exe; play with `scripts/worldforge/play_survival.cmd` as before.

### E. Buckets must really move water (Aaron's playtest, 16 December night)
**What Aaron sees now:**
- Hold LMB (scoop) or RMB (pour) and the bucket stops hanging from the hand. It jumps to a floating spot
  in front of the feet, tips, or seems to vanish. Cause: the carry-from-the-palm drawing added this pass
  is used only while simply carrying; during a dip (`bucketDip`) and a pour (`bucketPour`) the art still
  uses Codex's older pose relative to the feet and the camera's yaw (`ExpeditionArt.cpp`, the bucket loop,
  `Vec3{0,.015f,-.85f}` and `Vec3{.36f,1.f,-.38f}`). Fix: keep the bucket in the hand through both. Pose
  the arms (both hands for a full one) to lower and dip it, and to tip it from the rim with the other hand
  under the base, all from the same `bucketGrip` socket.
- Pouring shows a stream, but nothing lands: the ground does not get wet and no water collects or flows.
  Scooping takes from an unlimited river. Neither is the real fluid Aaron wants.

**What it should do:** the bucket physically takes a volume of water from a source and puts that same
volume somewhere. Enough pours should be able to make a pool. This is exactly the governing water spec in
`D:/Downloads/Free_World_Ayse_Engine_Final_Alpha_to_Beta_Master_Specification.md`:
- **§I5.4 Liquid containers, bucket/well, pouring and transfer** is the contract: one LiquidContainer
  state; finite sources; poured water deposited on the ground as real volume (a wet patch, then a puddle);
  repeated pours accumulate, run downhill into hollows, soak in or evaporate; poured into water it joins
  that water; transfers are journalled with no duplication.
- **§I5.3 Editable terrain and constructions affect local water** and **§I5.1** set the method: a sparse,
  local shallow-water grid (height plus depth plus flux, wet and dry fronts) on the current ground, the
  one authoritative water query that the bucket, rivers, fire dousing and drinking all read.
- **§I10** gives the order to build it and the tests it must pass.
Today's water is the static stream mask from `Expedition::drainage` (`ExpeditionGround.cpp`), with
`habitat().water` as the only query. Bucket fill and pour are in `Field.cpp` (`DipBucket`/`PourBucket`)
and `ExpeditionSurvival.cpp` (`bucketKeys`). Rivers that seem to stop with gaps (Aaron, earlier) belong
to the same piece of work.

### F. Digging, terrain editing and caves (the next big step after water)
Aaron wants a shovel to dig soil and the pickaxe to dig further into rock, so water can be redirected
through ditches and ponds, and eventually tunnels and caves, "like Minecraft but not blocks".
- **Beta spec §F "Real terrain, mines, quarries and sculptable solids"**: digging changes the real
  terrain shape, collision and level of detail; removed material becomes mass you can carry and use. For
  overhangs and caves, use bounded local signed-distance fields or voxels (it names Manifold, Apache-2.0)
  rather than turning the whole world into voxels. Its mine test: dig down and sideways, open a cave
  entrance and a tunnel across a tile edge, shore it up, add a ladder, haul the stone out, hoist it, save
  and reload.
- **§I5.3** says every dig or fill must update the local water cells, so a dug channel draws a stream and
  a dug hole can become a pond. Build the water grid first, or both together.
- `systems/S02-runtime-terrain.md` holds the current terrain plan: per-tile height edits in centimetres,
  saved as `field_edits`. Note its warning that `SetHeights` clamps to the original range, which breaks
  digging and raising. It lists voxels, caves and terrain holes as out of scope until tunnels are worked
  on, so caves need the bounded local voxel or signed-distance approach above.

### G. A bucket set down on planks or logs sinks into them (Aaron, 16 December night)
Setting a bucket down on a wooden plank, and probably on any log, beam, floor, stump or other built
surface, leaves it clipped into the wood. Cause: both `SetBucket` and the new `DragBucket` in
`Field.cpp` place it with `on_ground(world_, x, z)`, which is the terrain height only. They ignore
anything lying or built on top. The craft spot and the app's aim point (`bucketKeys`, `towStep` in
`ExpeditionSurvival.cpp`) do the same.
Fix it generally, not for buckets alone: one support query used by everything set down. Cast down from
just above the aim point against terrain, loose timber (`state().logs`), built members, cabin and camp
colliders, chests, the bench and any future surface. Rest on the highest surface under the item's
footprint, and refuse or slide it off when the footprint is not level or not fully supported (a bucket
half off a plank tips). Save the true height in the record. Moving or removing what it stands on must
drop it again (the same idea as `check_fixtures` for fixtures). Use the same query for dropped piles,
set-down torches, and for a dragged bucket climbing onto boards. Add an engine test: set a bucket on a
plank lying on the ground, check it rests on top, take the plank away, check it falls, then save and reload.

### H. Aaron's last points for this round (16 December night, with screenshots)
1. **Doors, hinges and window bolts are not real parts yet.** Checked in code: a cabin stage costs only
   cut timber volume (`CampStructure::need_wood`, `Camp.cpp`) plus 8 nails (`bill()`). The plank door, its
   iron strap hinges, the shutters and their bolts are drawn as part of the cabin by themselves. None is an
   item, a recipe or a saw-bench cut. Nails come from the starter rack or recipe 15 (1 iron and 1
   firewood with a hammer, 32 nails). Make every visible part obtainable and fitted for real:
   - door and shutter leaves from boards cut on the saw bench (or split and hewn by hand), battened and nailed;
   - hinges and bolts forged from iron (a recipe beside the nails), with primitive versions where the
     period allows: wooden pin hinges, leather or rawhide straps, a wooden bar or latch;
   - fitted at the opening as a build step. A missing door leaves an open doorway that wind, animals,
     rain and smoke pass through.
   Use the same "every component is real" rule for the winch, ladders and later furniture.
   **Aaron's intent, made explicit (16 December night):** the camp plans stay as the easy way to put up
   a simple structure, but every component a structure shows must also exist as a real item. The
   player can make it with effort and in-game materials (logs, boards, iron, cord), by crafting or on the
   saw bench, then carry, move and fit it by hand. That covers the door leaf, shutters, hinges, bolts
   and latches, window frames and glazing bars, roof boards and shingles, the winch parts, ladder rungs,
   and anything added later. A structure built by hand from those parts must work the same as the
   blueprint one (a door that swings on hinges you fitted, shutters that close and bolt). The blueprint
   build should use up the same real parts, or their materials, so there is no free component. Build it
   as one general parts system (a part type, its recipe or saw-bench cut, its fitting points), not one
   piece of code per part.
2. **Sitting on logs.** The character should sit on a log lying on the ground, or on a stump, a bench or
   a step, along it or across it, when the seat height suits (about 0.3 to 0.6 m). Choose from what is
   there, not per object. A sitting pose and getting up, both ways round; nothing passes through the log.
3. **Fixed torches sink into trees and cabin logs.** Aaron's screenshots show a torch on a tree trunk
   half inside the bark, and on the cabin some sit right but others sit inside a log. Causes to check:
   for trees `fixture_point`/`tether` use the tree's collision radius, not the drawn trunk at that
   height (trunks taper and bulge); for cabin walls (`wall_normal`, `fixture_host` Camp case in
   `FieldState.cpp`/`Camp.cpp`, `mountAim` in `ExpeditionTimber.cpp`) the wall is a flat plane at
   ±1.5 m, but the wall is stacked round logs, so the holder must sit on the rounded face of the log it
   was aimed at (use the aim ray's hit point and normal, not the plane). The holder's back plate should
   touch the surface, and the torch should stand clear of it.
4. **The torch flame's base must stay fixed to the burning head.** Only the top should lean and trail as
   you walk. Today both flipbook layers are centred above the head and shifted by `lean`
   (`ExpeditionArt.cpp`, `torchFlame`), so the whole quad slides and the bottom wanders. Pin each quad's
   bottom edge to the head centre (pivot at the base) and bend or tilt only the top: shear the top
   vertices, or use a few stacked segments that each lag more than the one below.
5. **Smoke passes through wood and walls.** Smoke particles ignore every surface, so smoke from a fire
   or torch indoors goes straight through the roof and log walls. Smoke should meet the cabin and camp
   colliders, roofs, trees and logs: collect under a roof or ceiling, spread along it, and leave through
   openings (door, windows, gaps, a smoke hole or chimney). This is a step towards §I fire and
   ventilation in the beta spec. Keep it cheap: test against the few colliders near each emitter.
6. **Pulley blocks sink into trees too, and need free placement.** "F Fix it to a beam or tree" puts the
   block inside the trunk (same cause as point 3: placement from the tree's collision radius and a fixed
   point, not the real surface). Aaron wants to fix a block anywhere it could really be fixed (tree, beam,
   log, cabin wall, ridge, post) and have it sit properly on the outside. Use build mode for it, like the
   other placement ghosts: a preview of the block and its lashing or hanger that follows the aim ray's hit
   point and surface normal, turns with the mouse wheel, nudges with the arrow keys, shows green or red for
   valid or invalid (strength of the host, clearance for the rope to run, reach), and is confirmed with
   LMB. Save the exact local position and orientation on the host (`Fixture.on.at` and an orientation),
   so it stays put through reload and comes down if the host goes (`check_fixtures`). Use the same
   placement for torch holders (point 3) and for the hoist in section A.

### I. Animals chasing each other still run at "hyper speed" (Aaron, 16 December night)
**Seen:** white wolves, deer and rabbits (hares) go far too fast when one animal chases another.
Chasing the player, or being chased by the player, now looks right. General movement is acceptable,
though sometimes choppy. A hare hunted by a fox also tends to get away; Aaron wants it to keep its own
real speed, and if that is too slow, it is caught, dies, drops to the ground like an animal the player
kills, and the hunter eats it.

**Where to look** (`engine/forge/gameplay/Wildlife.cpp`, the pursue branch around `a.quarry=hunt.prey`
and the gait block below it):
- The 15 December fix paced chases and flights only when a **person** is involved: `lope` and `burst`
  are 0.8×run and run for `hunt.player`, but **run and sprint for prey**; prey flight counts as `pressed`
  (flat out) whenever the threat is a predator or moving faster than 3.2 m/s; and `bolting` uses
  `r.sprint`. So every animal-against-animal chase runs at both species' top sprint the whole time.
- `springs` jumps a fox's speed straight to at least 5.2 m/s (`a.speed=std::max(a.speed,5.2)`), which
  skips acceleration: a visible jolt.
- Measure first: log both animals' speeds, gaps and breath (`wind`) through fox–hare, wolf–deer and
  wolf–hare chases in a disposable world. Compare with real values (the species table and Aaron's
  animal research below).

**What it should be:** each animal keeps its own real gaits. A predator stalks, then sprints only in
a short final burst while it has breath; prey bolts, then settles to a sustainable run. Sprinting drains
`wind`, so breath decides the end. The outcome follows from real speed, stamina, cover and terrain: a
healthy hare usually outruns a fox in the open, a tired or young or hurt one is caught. A kill goes
through `record_kill`, so the carcass lies on the ground exactly like a player's kill. The hunter then
feeds at the carcass for a while (a feeding mood, guarding it, leaving remains). The fuller
behaviour (packs, scavengers, territory, hunger cycles) is in
`D:/Downloads/Free_World_Animal_Behaviour_Ecology_and_Persistence_Specification.md` and the beta spec. Fix
the speeds first so those make sense. Also smooth the choppy movement (look at the turn-rate clamp
and the `speed*=.2` cut on sharp turns).
**Done check:** a scripted, disposable-world chase: speeds stay within each species' real walk, trot,
run and sprint range, with a sprint limited by breath; sometimes the hare escapes and sometimes it is
caught; a caught hare becomes a carcass the fox eats, and the carcass survives save and reload.

### J. A knee still sometimes bends backwards walking up a slope (Aaron, 16 December night)
Aaron's screenshot shows him walking up a steep roof pitch with his rear knee bent the wrong way.
It is mostly fine elsewhere. History: on 15 December a foot-placement (foot IK) cause was suspected,
a prepared patch was saved as
`D:/WorldForge/logs/opus-1412a/perf-and-feel/knee_fix_for_CharacterAnim_apply_foot_ik.json`, and a
running-knee test was added to `tests/native/runtime_tests.cpp`. That test passed on flat and gently
sloping ground (2,400 frames, no reversal), so the patch was **not** applied. Steep slopes and roof
pitches (and stairs or ladders) were never covered.
Steps: reproduce on a steep slope and on the cabin roof pitch, walking up and down and across, from
the side; extend the runtime test with those slopes (knee bend must stay forward; check the knee pole
vector when the foot is raised far above the hip line); then apply or rework the prepared patch. Keep
flat-ground running unchanged.

### K. Hold to keep working the ground (Aaron, 16 December night)
Making paths, clearing weeds, tilling and treading (`Do::Weed`, `Do::Till`, `Do::Tread`, `Do::Flush`;
the rake path is `rakePath`, and the replies are handled in `Expedition.cpp` around
`r.what==Do::Till || r.what==Do::Weed`) each need a separate click per patch. Let the player hold the
button and walk: while it is held, each patch the tool passes over in front of the feet is worked in
turn, at the tool's real working pace, so a path is laid by walking it. Releasing stops. Keep each
patch a separate saved order, so replay and the existing tests stay valid. Do not issue a patch twice,
and do not work faster than the tool would by hand. Use the same hold-and-walk for any similar
repeated work (raking, sowing, spreading fertiliser).

### L. Cloth as a real, drapeable sheet (Aaron, 16 December night)
Today cloth (plain and the five dyed colours) is an item that a tent or tarp blueprint uses up
(`Camp.cpp`, the tent stage bill and `c.item` cloth colour; the tarp plan). Aaron wants cloth to be a
real physical sheet: lay it out, drape it over things, pick it up by a corner or edge and move it, tie
rope at any point along its edges and tie the other end to trees, beams, posts or logs, and peg the
edges to the ground. Then players can make their own tents, awnings, windbreaks, rain covers and
anything else, as well as using the tent and tarp plans.
- Simulate it as a cloth patch (a grid of points with stretch and bend limits) that settles under
  gravity and wind, collides with the ground, logs, trees and built pieces, and goes still when
  settled. Keep the active simulation cheap and save the settled shape plus its fixings (corner or edge
  point, what it is tied or pegged to, rope length).
- It should shed rain and give shelter where it really covers (the rain and shelter code from this
  week should read the actual sheet), catch fire with the fire system (handoff D), and come down when
  a fixing is cut, burned or its host removed.
- Build it on the general rope-and-load system (stage 1 item 2) and the set-down support query
  (handoff G).
