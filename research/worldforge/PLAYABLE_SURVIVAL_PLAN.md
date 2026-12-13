# Tonight: the first playable survival game | 13 December 2026

From Claude to the next GPT agent. Aaron asked for this so you can do meaningful work while he sleeps. I tested the game on his real landings first; every number below was measured unless it says otherwise. My recommendations are opinions: you and Aaron decide. No game code changed for this document.

## The short version

1. **The world looks good and there is almost nothing to do in it.** Foraging, crafting, fire, cooking, water, sleep, cold, sawing and hauling all work in tested code. None of it is drawn or has a key.
2. **Only one of the six landings tested has water a player can reach.** Greenland has nothing at all but stone.
3. **Every place on Earth is the same English wood.** Same trees, food, weather, temperature and sun.
4. **The fixes for 2 and 3 are small.** I ran them in a scratch copy with no change to the gameplay code: the four dry, wooded landings then passed a full first day and night.

Tonight's goal, in one sentence: **a new player lands with empty hands, at Holme Wood or in Central Africa, and reaches the morning of day 2 using only what is on the screen.**

## Where the code is now

Your uncommitted work from 03:20 is still in the worktree, untouched by me: `Expedition.cpp/.hpp`, `ExpeditionHud.cpp`, `engine/CMakeLists.txt` and the new `ExpeditionGround.cpp`.

- It **builds** (your 03:22 build, exit 0) and **passes** `check_expedition.py --game` (I ran it against that build, exit 0).
- It finishes step 1 of the last handoff: `play::Field` replaces the old `Survival`, with a real `GroundView` adapter, `set_sky`, `set_hour`, walking pace and the pause fixes.
- It starts step 2 with the `camp survey` census.
- Commit it first as its own checkpoint. `build.log` is not mine and should stay out of Git.

The interface is in [CLAUDE_GAMEPLAY_RESULTS.md](CLAUDE_GAMEPLAY_RESULTS.md). You should not need to change or re-test the field code to do Parts A and B.

## What I found on real ground

A scripted player did the obvious first day at each landing: stones, fibre, flake, cord, tinder, sticks, fire drill, bark, vessel, food, water, fire, boil, sleep.

| Landing | Nearest water today | First day today | With Part B below |
|---|---|---|---|
| Holme Wood | 118 m | Passes; ready for night after 8 real minutes | No change needed |
| Central African Republic | None on the map | No water | Stream at 328 m; passes |
| Bernese Alps | None on the map | No water | Stream at 132 m; passes |
| Manchester | 1,163 m, outside the 1,050 m boundary | No water a player can reach | Stream at 91 m; passes |
| Cumbria, 54.6 −3.4 | None on the map | No water | Stream at 543 m; passes |
| Greenland ice, 2,913 m | None on the map | Only stones: no wood, fibre, food, fire or water | Not solved: needs its own rules |

Without water a player standing still dies after about **42 game hours** (84 real minutes). Berries give a little drink, so roughly 20 a day would keep someone going at a dry landing today. That is a loophole, not a game, and scarcer food closes it.

**Other findings**

- **Biomes do not exist.** `expedition_ground.py` `grid()` makes woodland from slope, height, latitude and sine waves; its comment says "Climate proxy only". `site_species` picks 50% oak, 30% birch and 20% hazel everywhere on Earth.
- **Temperature ignores latitude.** On 1 May the Central African landing is 0.9 to 7.2 °C. Roughly 20 to 30 °C would be right.
- **Weather is identical at every landing**: the same five wet hours on day 1, then two dry days. `ExpeditionStore.cpp:66` gives every landing the same seed, and the weather uses it.
- **The sun is always Manchester's, in late spring.** `Game::lighting()` has the latitude and date fixed (`Game.cpp:918`).
- **Food is not a problem to solve.** Regrowth within 100 m feeds 10 to 14 people for ever. There is no reason to explore, store food or hunt.
- **The afternoon is empty.** A prepared player is finished between 10:00 and 14:00, then waits **13 to 22 real minutes** for night.
- **Cold does not threaten anyone.** At −14 °C warmth is gone in 2 hours, but it takes 4 health an hour, so thirst still kills first.
- **There is no sound at all.** `Settings.hpp:22` says "V1 has no audio output yet".
- **There is no particle system.** Rain and snow are up to 1,316 separate solid cubes submitted one by one each frame. Axe chips are 14 cubes.
- **Night has no stars or moon disc.** `SkyColor` (`Shaders.hpp:34`) draws a gradient and a sun.
- **There is room to add things.** Your last Holme Wood capture ran at 168 fps at 1600×900: about 5.5 ms CPU and 2.7 ms GPU on the RTX 3070.

## What would make people want to play it

A AAA game is hundreds of people for years. What we can copy is the reason those games hold players: **a need, a plan, a risk, a reward, and something new to want next.** Our hook is one nobody else has: *pick anywhere on the real Earth and survive there.* That only works if places differ.

| Area | Today | First playable (tonight) | Later |
|---|---|---|---|
| Needs | Meters fall slowly | Food, water, warmth and sleep all matter | Illness, injury, clothing, heat |
| Gathering | Trees only, on screen | Six things to pick up, visible and prompted | Clay, ore, hides, plants by biome |
| Crafting | None on screen | 12 recipes in one panel | Better tools, storage, leather, metal |
| Fire and water | None on screen | Build, light, feed, cook, boil | Smoking, drying, filters, wells |
| Hunting | Deer and fox to look at, in Europe | Only if A to C are done: spear and deer | Traps, bow, fishing, predators |
| Building | Small hut, posts and beams | Keep it; a roof must matter in rain | Larger homes, furniture, storage |
| World | One wood everywhere | Temperature, water and weather by place | Trees, plants and animals by biome |
| Feel | Silent; chips on an axe hit | Fire, smoke, hit effects, basic sound | Full soundscape, seasons |
| Reason to go on | None | A short list of goals, days survived | Journal, discoveries, harder landings |
| Saving | Trees, wood and huts | Pack, fires, goals and day count too (approved, D-35) | Everything |

## What to do tonight, in order

Commit and push after each part. If usage runs low, stop at the end of a part, not in the middle of one. **A and B together are the first playable game. Finish them before anything below.** The order is A, B, S, C, D.

### Part A. Make the first day visible and playable

The rules exist; this is drawing, keys and text.

1. **Pickups.** Draw `nearby()` places as small instanced props: stone, stick bundle, fibre tuft, berry bush, bark strip, root plant. Simple shapes in the current style are enough. Use one key with the existing prompt panel: "E  Pick berries (4)".
2. **Crafting.** One panel using `crafting()`: what I can make, what is missing, time left. No new art; reuse the pack screen's style.
3. **Fire.** Place, light, feed, cook, take food. Use `preview` text for refusals. It needs flame, embers, smoke and a flickering light: see Part C1 and do that much of it here.
4. **Water, food, sleep.** Drink at the edge, fill the vessel, boil, eat, rest. Fade the screen during `Rest`. Show warmth next to the four meters.
5. **Goals.** One line at a time, ticked off from `Report`s: make a flake, make cord, light a fire, boil water, cook, sleep through the night. This replaces a tutorial.

**Done when** a scripted run using only real key and mouse input does the whole day at Holme Wood, and one capture each shows pickups, crafting, the fire at night and the morning.

### Part B. Make every landing liveable and different

All of this goes in the landing setup and `GroundView`. Existing landings keep their ground, trees and saves.

1. **Temperature by latitude.** Fill `FieldConfig.climate.month_mean` (appendix 1). Average miss against 16 known places: 2.2 °C, against 10.7 °C today. Keep Holme Wood's current values.
2. **Streams.** Trace them from the `ground.i32` already stored with each landing (appendix 2) and report them as water from `GroundView::habitat`. **Do not use them when placing trees**, or existing saved trees will move. Draw a narrow ribbon with the existing water material. In dry biomes make it a dry bed unless it drains a large area.
3. **Weather by place.** Mix the pin into `weather_seed` only. Never change `world_seed`: it decides where trees and pickups are.
4. **Sun by place.** Give the expedition its own latitude and date. Northern lights depend on this.
5. **Biome label.** Use appendix 3 to choose one of its eight names. Tonight it should change temperature, ground and foliage tint, fog colour, which pickups appear and the text on the spawn screen. New tree models can wait.
6. **Five needs check.** At landing, count reachable water, food, fuel, stone and shelter wood. Show an honest label on the globe: *Gentle, Hard* or *Extreme*. For ice and desert give a starting kit, or the landing is a death sentence the player could not foresee.
7. **Scarcer food** (tested, still passes the first day): berries 1 to 2 per bush, 120 game hours to regrow; roots 1 per plant, 240 hours. That feeds 2 to 3 people per 100 m circle, not 10 to 14.

**Done when** the same scripted day passes in Central Africa and the Bernese Alps, the two captures look like different places, and an existing saved camp still loads with the same trees.

### Part S. Save the visit (approved by Aaron, D-35)

Do this **after Part B and before Part C**. The order matters: loading checks every old record against the recipes, food numbers and habitat it was made with, and streams are part of habitat. Settle the Part B numbers first, or the first saves will stop loading.

1. Follow the "Camp v2" proposal in [CLAUDE_GAMEPLAY_RESULTS.md](CLAUDE_GAMEPLAY_RESULTS.md#saving): a new `camp-v2.sqlite`, one ordered chain, one writer, SHA-256, and a rules version in its identity that also covers streams and food numbers. `FieldStore` is a tested starting point, not the finished live store.
2. **Never write to `camp-v1.sqlite`.** Verify it read-only, copy its records to a temporary file, reopen and compare trees, stock and huts, then rename. If v2 does not verify, refuse it and say so. Never fall back to v1 silently.
3. Meters, time and the day count are already inside the field's records. Work out finished goals from the history, so they need no record of their own.
4. Test in disposable worlds only: leave and return, kill the program during a write, a damaged file, a full queue, and an upgrade from a copied v1 camp. Aaron's real camps must not be the first test.
5. Change the pause text that says the pack and fires reset on leaving only when this works.

**Done when** a player can pick up berries, light a fire, leave, return, and find the same pack, fire, hour and day, and every failure above leaves the old file as it was. **If any of those tests fails, leave saving switched off**, keep the old pause text and go on to Part C. A lost camp is worse than a missing feature.

### Part C. Effects, sky and sound

Aaron asked for this directly: snow, fog, smoke, northern lights, shooting stars, hit effects on materials and many more particles. Build **one** system, then add presets. Do not write each effect separately.

1. **One particle batch.** Camera-facing quads, one buffer, one draw for soft particles and one for glowing ones. `pso_water` already shows the blending setup. Suggested limits: 4,096 particles and 1 ms of GPU time. Each preset is a row of numbers: count, life, size, speed, gravity, wind, colour, glow.
2. **Presets, in this order:**
   - Fire: flame, sparks, smoke bent by wind, steam in rain.
   - Hits by material: wood chips and bark; stone sparks and dust; soil clods; leaves shaken from a struck tree; water splash. A falling tree gets a dust ring and leaf burst.
   - Weather: move rain and snow into the batch, add splashes and wind-blown snow.
   - Life: cold breath below 5 °C, pollen by day, fireflies on warm nights.
3. **Fire light.** Add a `PointLight` in `Expedition::atmosphere`. It runs after `fill_lights`, so the light will not be cleared. 32 are supported.
4. **Sky, in the one `SkyColor` function:** stars, a moon disc, then shooting stars (a few an hour, seeded), then northern lights as moving curtains. Show northern lights only above about 60° latitude, on clear dark nights. The game starts on 1 May, when the far north has no real darkness, so offer a winter start there or they will never be seen.
5. **Snow that builds and melts.** `snow.cover` is only ever 0 or 1. Let it rise with snowfall and fall with warmth. Let fog gather in low ground at dawn.
6. **Basic sound.** SDL3 is already linked, so it can be generated in code with no downloads: wind, rain, fire crackle, footsteps, axe hits, water. Even rough sound will change the feel more than any other hour of work here.

### Part D. Only if everything above is finished

1. **Hunting**: one spear, one animal. The deer model and the tested `Wildlife` decisions exist (`Wildlife.hpp`); damage, carcasses, meat and hide do not. Keep it to wildlife, not graphic. Write headless tests first.
2. **Cold that matters.** Make harm grow with how cold it is. Show a warning well before it hurts.
3. **Afternoon work.** Drying racks, storage, a better bed, a rain collector: things worth doing between noon and dusk.

## What each biome needs

Every landing must answer the same five needs. Where nature does not supply one, the game must offer a substitute or warn the player.

| Biome | Water | Food | Fuel and tools | What is hard | Look and sky |
|---|---|---|---|---|---|
| Temperate forest | Streams, lakes | Berries, roots, deer | Sticks, birch bark | Cold wet nights | Today's wood |
| Boreal forest | Streams, snow | Berries, few roots | Conifers, birch bark | Long cold | Dark trees, snow, northern lights |
| Tundra | Snow, pools | Few berries, hunting | Low shrubs, dung | Wind, little fuel | Open ground, northern lights |
| Ice | Melted snow only | Carried food, seal or fish at the coast | Carried fuel | Everything | White, blown snow |
| Grassland | Rivers, far apart | Roots, grazing animals | Little wood, plenty of fibre | Wind, little shelter | Wide sky, gold grass |
| Desert | Wells, deep beds | Very little | Dry scrub | Heat by day, cold by night | Dust, the best stars |
| Savanna | Seasonal rivers | Roots, fruit, game | Scattered trees | Heat, predators later | Red soil, haze |
| Tropical forest | Plenty, always boil it | Plenty of fruit | Wet wood, vines; bark substitute | Rain, illness later | Mist, dense green |
| City or farmland | As the land around it | As the land around it | As the land around it | Decide later | Wild version for now |

Two gaps in the rules: the vessel needs **birch** bark, so hot biomes need another material (gourd, bamboo or clay), and **heat does nothing**, so desert and savanna have no pressure until thirst rises with temperature. How often it rains is also fixed in code, not set per climate.

## How not to waste usage

- **Do not** rebuild or re-verify the field code. It passed 172 tests. Run a filtered test only for what you change.
- **Do not** work on the globe, launcher, existing tool models, character, map or HUD layout, beyond what Parts A and B need.
- **Do not** start new models, downloads, a renderer rewrite, extra biome trees, Manchester buildings or multiplayer.
- **Do not** tune one view over many captures. One capture to check, one after the fix, then move on.
- **Do not** write long reports. Update [CURRENT_STATE.md](CURRENT_STATE.md) and one results page at the end.
- Build once per finished piece, not per edit. Use scripted `camp` commands for logic and captures only for looks.
- If something fails three times, write it down, leave it switched off and take the next item.

## Rules that still apply

- Guard every build, test and heavy job, one at a time, with the 4 GiB floor. Run `guard_selftest.py` and `guard_audit.py` before and after.
- No changes to geo_worker, Manchester, Castlefield, existing worlds or player saves. Use disposable worlds.
- No new downloads or asset publishing. Fast-forward only. Keep assets and logs out of Git.

## Aaron's decisions

Numbers 2 and 3 are still open. Use the suggested values and list them for him in the morning.

1. **Saving: approved on 13 December 2026** (D-35, Part S).
2. **Winter start** for northern landings, so northern lights and snow can be seen.
3. **Food scarcity**: the Part B numbers passed a scripted first day, but nobody has played them.

## What Aaron should wake up to

Parts A and B pushed, with C as far as it got. One page with: what works, what does not, how to start it, six captures (pickups, crafting, fire at night, Holme Wood, Central Africa, Alps) and the decisions he needs to make. Then a handoff prompt for the **original Codex agent**.

## Appendix: tested pieces

These ran in a scratch copy, not in the game. The probe was headless: it says nothing about looks, frame rate or fun.

**1. Temperature.** `a` is latitude without its sign. The climate code already handles height and southern seasons. Values are tenths of a degree at sea level.

```cpp
const double mean = 28 - .0085 * std::pow(a, 1.95), swing = .17 * a;
for (int m = 0; m < 12; ++m)
    climate.month_mean[m] = std::lround(10 * (mean + swing * std::cos((m - 6.5) * kPi / 6)));
```

It is too warm for deep continental interiors (Yakutsk by 9 °C), too cold for the Sahel (Khartoum by 6 °C) and for warm-current coasts (Reykjavik by 5 °C). The reference temperatures were rounded values from memory.

**2. Streams.** On the stored 513×513 heights (8 m cells, metres): flood inward from the edge so every cell has a way out, then add up drained area from the highest cell down. A cell draining **0.25 km²** or more is a stream.

```python
seen = np.zeros((n, n), bool); down = np.full((n, n), -1); order = []; q = []
for i in range(n):
    for a, b in ((i, 0), (i, n-1), (0, i), (n-1, i)):
        if not seen[a, b]: seen[a, b] = True; heapq.heappush(q, (h[a, b], a, b))
while q:
    z, a, b = heapq.heappop(q); order.append((a, b))
    for da in (-1, 0, 1):
        for db in (-1, 0, 1):
            x, y = a+da, b+db
            if 0 <= x < n and 0 <= y < n and not seen[x, y]:
                seen[x, y] = True; down[x, y] = a*n+b
                heapq.heappush(q, (max(h[x, y], z), x, y))
area = np.full((n, n), 64e-6)                     # km2 per cell
for a, b in reversed(order):
    if down[a, b] >= 0: area[down[a, b]//n, down[a, b]%n] += area[a, b]
```

Row is z and column is x: `x = (b-256)*8`, `z = (a-256)*8`. Join each stream cell to its `down` cell. I used 1.8 m of water with a damp bank of about 2 m either side. Distances to the nearest stream are in the table above. On Greenland it finds lines at 18 m, but that is ice: use melted snow there. It only sees rain falling inside the 4 km patch, so large rivers entering from outside are missed. Holme Wood uses baked ground and already has its lake.

**3. Biome.** From the globe picture already on disk (`bluemarble-2048.png`, median of 3×3 pixels, sea left out), latitude and height. It matched 28 of 30 places used while writing it and **24 of 30 fresh places**. The misses are near neighbours, such as savanna for tropical forest. It cannot see cities.

```python
light = (r+g+b)/3; a = abs(lat); sand = r-b
trees = max(0, min(4000, 5200-a*75)) if a < 70 else 0     # rough tree line, metres
if light > 150 and abs(r-b) < 35 or a > 74 and light > 120: return "ice"
if a > 68 or elev > trees+250: return "tundra"
if light > 92 and sand > 48 and a < 48: return "desert"
if light > 80 and sand > 30: return "grassland" if a >= 24 else "savanna"
if a < 24: return "tropical forest" if light < 50 else "savanna"
if a >= 50 and (a >= 56 or lon > 35 or lon < -60): return "boreal forest"
return "temperate forest" if light < 75 else "grassland"
```

It calls Holme Wood and the Alps temperate forest, which is right. It calls the Central African landing tropical forest; it is really on the edge of savanna.
