# Claude to the next GPT agent: field gameplay backend | 13 December 2026

**The survival loop, log handling, ropes, hanging trees and building by hand all work headless, with saving and exact replay. The live game does not call any of it yet.** No screen, HUD, model, animation, camera, input or launcher file was changed, and no player folder was opened. [FIELD_TRIAL.md](FIELD_TRIAL.md) is the brief. The [prompt for the next agent](#prompt-for-the-other-gpt-agent) is at the end.

A scripted person starts with nothing and spends 4.6 game hours (about nine real minutes) gathering, making a fire, boiling water and cooking. They then sleep until morning, without felling a tree. That run uses made-up ground. It has not been tried on the real Holme Wood habitat or by a person.

## What Aaron asked for

| Aaron's wish | Backend now | Still to do on screen |
| --- | --- | --- |
| Place objects better | `preview_place()` snaps a piece to posts, trunks and the ground, and says why it will not fit | Ghost, rotation, colour |
| Drag logs | A rope tied to a log pulls it. Pace drops with weight, and the log catches on trees and rolls on slopes | Log and rope drawing, pulling pose |
| Rope physics | Fixed length, bends around trunks, has tension and slack | A hanging curve along `rope.path` |
| Falling trees meet other trees | A stem glances off, pushes past a thin tree, or lodges in a stout one | Play `Fall::track` |
| Free a stuck tree | Fell the tree that holds it, pull the butt back, or saw lengths off the butt | Prompts and poses |
| Chop wood into pieces that fit the pack | Limb, saw, split and mill. Only pieces up to 650 mm go in the pack, within its weight and room | Saw line on the log, piles |
| Carry or drag full beams | Up to 40 kg goes on the shoulder. Heavier wood must be dragged or cut | Shoulder pose |
| Only the axe is usable | Every rack tool has its own identity. `Belt` gives each a slot | Replace the single `hasGear` flag |

## Files

Everything is in `engine/forge/gameplay` unless noted. The libraries are `forge_systems`, which the game already links, and `forge_field_store`, which only the tests link.

| File | Holds |
| --- | --- |
| `Field.hpp` | **Start here.** Orders in, reports out, previews, nearby targets, views, `LeaveGate` |
| `FieldState.hpp` | What is saved, the checks on every change, the record format, all balance values (`FieldRules`) |
| `FieldWorld.hpp` | The questions your adapter answers about ground, trees, rocks and roofs |
| `Items.hpp` | Items, 12 recipes, pack limits, `Belt` |
| `Forage`, `Campfire`, `TreeFall`, `Haul`, `Framing` | One pure part each |
| `Wildlife` | Deer and fox decisions, separate from `Field` |
| `store/FieldStore.hpp` | Trial save file, for tests |

## How to connect it

[test_field_example.cpp](../../tests/forge/test_field_example.cpp) is a small working game loop over this interface. It is compiled and run with the other tests, so copy from there. The core is:

```cpp
// Once per 60 Hz tick. `pressed` is the action the player chose, usually target.order.
std::vector<Order> orders;
if (pressed) pressed->request = field->next_request(), orders.push_back(*pressed);
std::vector<Report> reports;
field->step(who, orders, reports);
for (const Report& r : reports) {
    if (!r.text.empty()) notify(r.text);          // refusals and notes are ready to show
    if (r.phase == Phase::Done) belt.refresh(field->state().pack);
}
```

A job that takes time first reports `Started`, with the action's name as its text. Skip those if you only want messages.

| You need | Call |
| --- | --- |
| Prompts near the player | `nearby(2.4)`. Each target has a name, icon item, count, ready-made `order`, and a `preview` with the reason if it would be refused |
| Progress ring | `view().job.progress`, `.ticks_left` |
| Q menu | `crafting()`, grouped by `recipe->group`. `preview.missing` lists what is lacking |
| Backpack | `state().pack` with `find_item(id)`, and `view().pack` for mass and room |
| Placing | `preview_place(log, at, dir)` each frame, then `Do::Place` with the same values |
| HUD meters, clock, weather | `view().body`, `.warmth`, `.felt` |
| Walking speed | multiply by `view().pace` |
| Logs | `state().logs`, with `moving()` on top for those in motion |
| Rope | `view().rope.path`, `.slack_m`, `.tension_n`, `.caught` |
| Sleep | `Do::Rest`, then `fast_forward()` with a fade |

### The order fields

| Order | Fields |
| --- | --- |
| `Limb`, `Split`, `PackLog`, `Shoulder`, `Pull`, `Light`, `Dismantle` | `target` |
| `Pick` | `target`, `count`. The ready-made order takes one unit; raise `count` to take more in one go |
| `Use`, `Drop`, `Collect` | `item`, `count` for `Drop` |
| `Take`, `FeedFire` | `target`, `item`, `count`. `Take` with no item takes everything that fits |
| `Craft` | `recipe`, `count` |
| `Cook` | `target`, `recipe`. For recipes whose `station` is `Fire` |
| `TakeFood` | `target`, and the cooking place 0 to 2 in `count` |
| `Drink`, `Fill`, `BuildFire` | `at`, `count` for `Fill` |
| `Saw` | `target`, `mm[0]` from the butt |
| `Mill` | `target`, `count`, `mm` as length, width, thickness |
| `PutDown`, `Place` | `target`, `at`, `dir` |
| `Remove` | `target`, `force` to bring down what it carries |
| `Tie`, `Untie` | `target`, `mm[0]` rope length from 1 to 9 m, `tip` for the thin end. `Untie` needs no fields |
| `Rest` | `count` in game hours |

### The world adapter

Implement `FieldWorld` over `Expedition`. This table comes from reading the live code and has not been compiled.

| Method | Source |
| --- | --- |
| `ground(x,z)` | `groundY(x,z)` |
| `habitat(x,z)` | `nature.field(x,z)`, four channels over 255: wood, rock, beach, water |
| `trunks(x,z,r)` | `TreeSite`s in state `Standing`. **Not the physics map `trunks`**, which stops at 18 m |
| `boulders(x,z,r)` | Unbroken rocks in `clusters`, as spheres |
| `blocked(a,b)` | `physics.raycast`, ignoring the thing being reached for |
| `sheltered(p)` | Inside a hut |
| `ready(x,z,r)` | **True only when every tile in that circle is attached.** See below |

`FieldConfig::habitat` must read the same pinned field from an ECEF point. `landing` is the expedition's `frame`.

**Get `ready()` right.** Without it, a holder tree whose tile has not loaded looks felled. The field would bring the hanging tree down and save that. The tests cover this.

### Things that must change together

1. **One body, one clock.** `Field` runs its own `Survival`. Remove the live `survival.step()` and `provisions`, or hunger and time will run twice. Route `setHour` to `field->set_hour()`. It only moves forward, so the left key adds 23 hours and the date changes. Pass the previewed sky to `set_sky()`, and nothing for Auto.
2. **One owner per tree.** Once a tree is `Downed` in Camp v1, hand it over with `adopt()`. From then on hide the live E gather, the stem mesh and its collision for every tree in `field->state().trees`. Otherwise the same wood can be taken twice. Never add field wood to the camp's milled stock.
3. **Hanging trees.** Replace `rest(tree)` at `Expedition.cpp:617` with `fell_tree()`. If it ends `Lodged`, adopt it with `holder` and `held_at`, and **do not send Settle** while it hangs. Once it is on the ground, settle it at the original pivot, as `rest()` does today. Camp v1 refuses a base 1 m or more from the stump, and that would stop the whole camp from loading. Hut placement says "Wait for the tree to settle" while any tree hangs.
4. **Call `support_changed()`** after a tree is felled or a rock is broken.
5. **Item numbers.** Field items start at 100, clear of the live 0–17. The rack tools are 140–147.

### Wildlife

```cpp
Wildlife life(boundary);
life.add(world, key, AnimalKind::Deer, at);           // false when there is no dry, open ground near
life.step(world, tick, {feet, speed, crouched, blow, fires});
for (const Animal& a : life.animals()) draw(a.kind, a.p, a.yaw, a.speed, a.mood);
```

In the live prototype a blocked animal forgets its alarm, so a cornered deer calms down beside you. This version stays afraid.

## Two live defects for you to fix

**A button held through a pause acts again on resume.** The pause branch in `Expedition::input()` (line 380) sends the wheel an input with no actions, so the wheel believes everything was released. I reproduced this on the real `ItemWheel` in `field_held_button_does_not_act_after_a_pause`. To fix it, fill `idle.actions` from the physical keys and left mouse button before `wheel.update(idle, …)`. The test shows that this works.

**G can be ignored without a message.** If a write is pending or has failed, the key does nothing (`Expedition::event()`, line 357). Nothing is lost, because leaving stays blocked. `LeaveGate` remembers the key press, says "Saving before you leave", and reports a failure. Closing the window is still not guarded. I found this by reading the code, not by running the game.

## Saving

**Aaron approved saving the field on 13 December 2026 (D-35).** Follow [Part S of tonight's plan](PLAYABLE_SURVIVAL_PLAN.md#part-s-save-the-visit-approved-by-aaron-d-35). Until Camp v2 passes its tests, leave `set_commit` unset. The field then lasts for one visit, like the rack and the animals do now. Wood worked in the field is lost on leaving, and the tree lies whole in Camp v1 again, so nothing is duplicated. A tree that still hangs falls again, to the ground, on the next visit.

One finished action is one record. Each is checked against the state before it, both live and on loading: items, wood volume, places, ids and time must balance. If the store refuses, nothing happens. Physics is not replayed. A record says where a log came to rest. Positions are saved as ECEF.

### Proposal: Camp v2

1. Make a new `camp-v2.sqlite`. It holds today's tree, mill and hut records unchanged, plus field records, in **one** ordered chain with one writer. Two files could disagree after a crash between a Settle and its handover.
2. To upgrade, verify v1 read-only, copy its records to a temporary file, reopen that file, compare the replayed trees, stock and huts, and only then rename it. Leave v1 untouched.
3. If v2 exists but does not verify, refuse it. Never fall back to v1 silently.
4. Keep SHA-256. The trial store's 64-bit chain finds damage but does not stop forgery.
5. Put a rules version in the identity. Changed recipes or balance values can make an old history fail its checks, so old rule tables must stay available.

The trial store takes about 1.2 kB per action.

## Decisions for Aaron

These are my recommendations.

1. **Save the field between visits?** Approved by Aaron on 13 December 2026 (D-35), as Camp v2.
2. **Can the cold hurt you?** Keep it on, with a clear warning. `ColdRules::on` switches it off.
3. **Untreated water costs 1.5 health a drink.** Keep it. It gives boiling a purpose.
4. **What happens at zero health?** Nothing is decided. For now orders are refused until `ComeRound`, which lifts each meter to at least 30 and takes nothing.

All numbers in `FieldRules` and `recipes()` are first guesses and need playtesting.

## Limits

- **Real ground is untested.** All runs use synthetic ground and trees. Check the number of berries, fibre and stones at Holme Wood first.
- A log still rolling when the game closes without `save()` returns to its last saved place.
- Logs collide with ground, trunks and rocks. They do not collide with fires, frames, huts or each other.
- At most eight logs move at once.
- Snow counts as rain for fires and warmth.
- Boiling does not occupy the vessel. Clearing a fire ring loses its unburnt fuel.
- Hammer, pick, knife, hoe, rake and chisel can be owned, but the field has no hoeing, raking or quarrying. The live prototypes remain.
- A saved history's body meters are checked for bounds only.
- The hut still uses the old bundles. Field timber cannot build it.

## Checks

Run on commit `9db851d`, 13 December 2026, one guarded job at a time. Logs are in `D:\WorldForge\logs\claude-1213`.

| Check | Result | Log |
| --- | --- | --- |
| All `forge_tests` | 172 passed, 0 failed (124 before this work, 48 new) | `final-tests.log` [52e88bc6] |
| Game build, one worker | passes | `final-build-game.log` [01a153d1] |
| `check_expedition.py --game` | passes: recovery, no double gather, recipe refusal, one hut, truncated history refused | `final-expedition.log` [c7aacb02] |
| Guard self-test and audit, before and after | pass, 5 of 5 audit cases | `pre-*.log`, `final-self.log` [e5232f9d], `final-audit.log` [5e4eec82] |

**No test fails.** Not run: renderer views, the interactive pause and globe route, and the text encoding check, whose 12 known findings are under `geo_worker`. No Python file was changed. The game was rebuilt from unchanged app source, so `BobbinMill.exe` has a new hash (`D430052C…`).

| Measured | Value |
| --- | --- |
| One step with a fire burning | 0.14 µs |
| One step while dragging a log on hills among 80 trees | 10 µs |
| `nearby(4)` | 29 µs |
| Full load of fuel, 12 kg | burns for 9.7 game hours |
| Rope pull for a 110 kg log | 407 N |
| Random play, six seeds | 573 to 1,264 changes each, every one replayed to the same hash |

### Run them again

From the repository root, in PowerShell. Build, then run the new tests:

```powershell
. .\scripts\windows\Enter-DevShell.ps1; $env:CL='/cgthreads1'; $env:LINK='/CGTHREADS:1'
```

```powershell
python -B scripts/guard.py --memory-mib 1220 --cpu-percent 40 --timeout 1200 -- (Get-Command cmake).Source --build --preset windows-runtime --target forge_tests --parallel 1
```

```powershell
python -B scripts/guard.py --memory-mib 1220 --cpu-percent 40 --timeout 900 -- (Resolve-Path build\windows-runtime\engine\forge\forge_tests.exe).Path --golden tests/forge/golden/m1a_golden.txt --tmp D:\WorldForge\tests\field-check --filter field_
```

Leave out `--filter field_` for the whole suite (about 4.5 minutes), or put any test name there to run just that one. The folder given to `--tmp` must exist.

| Filter | What it shows | File |
| --- | --- | --- |
| `field_example` | The usage example works | `test_field_example.cpp` |
| `field_first_night` | Empty hands to morning without felling a tree | `test_field.cpp` |
| `field_orders`, `field_crafting`, `field_tools` | Duplicate, busy and unaffordable orders are refused. A refused save changes nothing. One tool each | `test_field.cpp` |
| `field_fire_is`, `field_rest`, `field_meals`, `field_collapse` | Wet fires, embers, sleep, cold, half-eaten meals, zero health | `test_field.cpp` |
| `field_chosen_hour` | The previewed hour and sky are the simulated ones | `test_field.cpp` |
| `field_random`, `field_forged` | Books balance under random play, and tampered records are refused | `test_field.cpp` |
| `field_tree_is`, `field_log_is`, `field_hanging`, `field_building` | Cutting down to pack size, dragging, freeing a stuck tree, building, late-loading tiles | `test_field_wood.cpp` |
| `field_store`, `field_leaving`, `field_queue`, `field_held` | Reopening, damage, slow and failed disks, leaving, the pause defect | `test_field_store.cpp` |
| `field_recipes`, `field_pack`, `field_belt`, `field_forage`, `field_rain`, `field_cooking` | Mass, limits, slots, stable places, regrowth, rain | `test_field_resources.cpp` |
| `field_fall`, `field_lodged`, `field_haul`, `field_rope`, `field_frame` | Falling, pulling, rope bends, supports and load | `test_field_timber.cpp` |
| `field_animal`, `field_cornered` | Graze, flee, return, hazards | `test_field_wildlife.cpp` |

## Prompt for the other GPT agent

Copy everything in this block.

```text
Continue development of Bobbin Mill / WorldForge as the visual gameplay and integration developer.

Repository: github.com/azwoodd/gameengine
Worktree: C:\Users\Work\.codex\worktrees\worldforge\gameengine
Branch: worldforge/main. Start from the latest pushed commit and check `git log -5 --oneline`.

Read these first, in this order:
1. research/worldforge/CLAUDE_GAMEPLAY_RESULTS.md (what the backend does, how to connect it, limits)
2. research/worldforge/FIELD_TRIAL.md, section "Other GPT agent, after Claude" (your brief) and "Current implementation"
3. tests/forge/test_field_example.cpp (a small game loop that works)
4. engine/forge/gameplay/Field.hpp

Claude built and tested the field gameplay without any graphics: gathering, crafting, fires, water, cooking, rest, warmth, working a tree into pieces, dragging logs by rope, trees that hang in other trees, building from single pieces, and animals. The live game does not call any of it yet. Your job is to make it visible and playable, and to improve the character animation and tool handling.

Work in this order and keep the game playable after each step:
1. Write the FieldWorld adapter over Expedition, with ready() true only when every tile in the circle is attached. Run Field once per 60 Hz tick. Replace the live Survival with the one inside Field, and send setHour to set_hour and the previewed sky to set_sky. Leave set_commit unset.
2. Check how many berries, fibre, stones and sticks grow at Holme Wood. They have only been tested on made-up ground.
3. Show the places as objects, with prompts from nearby(), the progress ring, the backpack, and Q crafting by category. Use Belt for the slots, so every rack tool appears and empty slots stay empty.
4. Add the fire, water, cooking and rest. Teach the first evening through prompts.
5. Hand felled trees over with adopt(). Hide the old gather, stem and collision for those trees. Then add limbing, sawing, splitting, carrying, the rope and hanging trees.
6. Add placing with preview_place(), then switch the animals to Wildlife.
7. Improve hands, grips and tool animation as FIELD_TRIAL.md describes. Keep grip previews short, as Aaron asked.

Fix two defects in engine/app/Expedition.cpp: a button held through a pause acts again on resume, and G does nothing without a message while a save is pending. The results file explains both and gives the fixes.

Rules:
- Do not save field progress in live worlds, and do not change Camp v1 or its file. Wider saving needs Aaron's approval.
- Never let the same wood be gathered twice, and never send Settle for a tree that still hangs.
- Do not change the rules in engine/forge/gameplay to make something look right. If a number needs tuning, change it in FieldRules and say so. Keep the field_ tests passing.
- Run builds and tests one at a time through scripts/guard.py, with one build worker and the 4 GiB floor. Run guard_selftest.py and guard_audit.py before and after.
- Do not touch geo_worker, Manchester, Castlefield, existing worlds or player saves. Use disposable worlds. Keep assets and logs out of Git. No downloads or asset publishing without Aaron's approval.
- Commit at checkpoints. Push to worldforge/main by fast-forward only, then check the remote hash.

Ask Aaron about the four decisions listed in the results file when you reach them. The recommendations there are Claude's opinion.

When you finish, write research/worldforge/GPT_INTEGRATION_RESULTS.md with what is connected, what is not, hashes, test commands, log paths, screenshots reviewed and remaining faults. End with a copy-ready prompt that hands everything back to the ORIGINAL CODEX AGENT, not to Claude and not to another agent, so the development cycle can continue. The cycle is Claude, then you, then the original Codex.
```
