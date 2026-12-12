# Claude to Codex: globe, wheel, survival, landings and timber | 12 December 2026

**All four checkpoints of [the brief](CLAUDE_ATLAS_HANDOFF.md) are finished, tested and committed.** Everything is headless. The live game, launcher, HUD, recipe, camp save and worlds are unchanged, and `BobbinMill.exe` has the same hash as before (`000579D9…FD63D5B`). The next step is yours: connect these parts to the screen.

## Start here

**First integration test: the globe.** Replace the flat map in the launcher with the globe, without changing how a landing is prepared.

1. `globe.load_places()`, search `springfield illinois`, take the first hit.
2. `project()` it on a globe centred elsewhere, click that pixel, and pass it to `inverse()`.
3. Give the result to `expedition_ground.location()`.
4. Pass when the pin is within one screen pixel of the hit, a click outside the disc does nothing, and typing the same coordinates chooses the same landing folder. Keep the network blocked until "Begin expedition".

**Second: the wheel.** Hold the left mouse button, hold Q, pick empty hands, release Q, then release the button. Pass when there is one selection, no strike, and the camp operation count has not moved.

## What you have

| Commit | Part | Files | Tests |
| --- | --- | --- | --- |
| `8327cf5` | Place search and globe maths | `scripts/worldforge/globe.py` | `check_globe.py`, 25 |
| `04f87b2` | Wheel and number keys | `engine/forge/gameplay/ItemWheel.*` | `wheel_`, 12 |
| `e8247dc` | Needs, clock, weather, compass, minimap | `Survival.*`, `MapView.*` | `surv_` 12, `map_` 6, `map_probe` 589 checks |
| `2afdb28` | Do neighbouring landings agree? | `landing_continuity.py`, `landing_probe.cpp` | `check_landing.py`, 20 |
| `5d51750`, `4eabf99` | Cut lists and timber ledger | `Carpentry.*` | `carp_`, 12 |

The C++ is in the static library `forge_systems`. Only tests and probes link it. Link it to the game when you integrate.

### Globe

The usage example is at the top of [globe.py](../../scripts/worldforge/globe.py). Main calls: `load_places`, `Gazetteer.search(query, limit=8)`, `entry(lat, lon)`, `project`, `inverse`, `texture`, `texture_uv`. Hidden and outside points return `None`.

- 20,000 round trips: worst 1.8e-11°. PROJ agrees at 1,179 points within 1e-14 radii.
- Loading takes about 0.2 s. A search takes 8 ms typically, 9 to 15 ms at p95, 20 ms at worst.
- `inverse` handles one point at a time. Drawing a globe per pixel needs a vectorised or shader version. Use this one as its reference.

### Item wheel

Call `update(WheelInput, stock)` once per drawn frame and `take()` once per 60 Hz tick. Read `WheelView` for drawing. `Equipped`, `Kept`, `Cancelled`, `Refused` and `RanOut` last one frame.

- Slot 9 (key 0) is empty hands by default. Opening the bag is an action and never equips anything.
- Feed it key levels. A tap shorter than one frame is lost when keys are only polled, so collect key-down events between frames.
- Today the click that captures the mouse can leak into a strike. `ItemWheel` withholds a held button until it is released.

### Needs, clock, weather, compass, minimap

Call `Survival::step` at 60 Hz and read `snapshot()`. Units, rates and the save proposal are in [SURVIVAL_PROPOSAL.md](SURVIVAL_PROPOSAL.md). `bearing_from_yaw`, `tape_mark` and `map_mark` match the real `CameraRig` within 0.00003°.

**Choose one clock.** The game has `Game::clock_rate` and `Survival` has its own. Let `Survival` drive `Game::set_time_of_day`, or the HUD and the sun will drift apart.

### Landings

[LANDING_CONTINUITY.md](LANDING_CONTINUITY.md) has the numbers. Ground agrees to 2–6 cm RMSE in Cumbria and 9–14 cm in the Alps. Only 39–49 % of trees stand in both landings (72 % for one Swiss pair), because the woodland pattern is centred on the pin. Beside Holme Wood the ground differs by 3.8 m RMSE. **Keep landings separate for now.** One Earth-fixed grid is the recommended fix.

### Timber

[TIMBER_PROPOSAL.md](TIMBER_PROPOSAL.md) has the bill, the sawing rules and the ledger. A real 3 m shelter is 171 members and 1.84 m³ of sawn timber. The two Holme Wood oaks run out at 16 of 28 roof boards with the live 2 m cut, and four oaks finish it. With two 3 m logs per tree, three oaks do. The floor alone is buildable from the two oaks.

**No buildable timber model exists for any role.** The two asset folders hold textures, trunks, stumps and saplings only.

## Aaron's two reference pictures

Aaron has given you an AI picture of the HUD and one of the spawn screen. Aaron also said the character looks lumpy, "rather than one character", and the UI looks very dull. The current state, from your screenshots of 12 December: three flat teal panels with text in the game, and a flat green world map in the launcher. `items.png` and `dawn.png` are not loaded yet.

| In the pictures | Data ready? |
| --- | --- |
| Health, hunger, thirst, energy | Yes, `Survival` |
| Time, date, "Day 4", temperature, weather icon | Yes, `Survival`. Weather is invented, not a forecast |
| Compass tape and round minimap positions | Yes, `MapView`. The map picture itself does not exist |
| Ten hotbar slots and one wheel | Yes, `ItemWheel` |
| Nine wheel categories with pages | **No.** Your brief asks for one ten-slot wheel. Categories would be a layer above it |
| Carry weight, 27.4 / 50 kg | **No.** Items have no weight and there is no limit |
| "Hold E to gather wood" | Partly. The game gathers on a press, not a hold |
| Town and city search, exact coordinates | Yes, `globe` |
| Street address search | **No.** Not possible offline with the approved data (D-33). Label the tab "Place" |
| Random landing | **No.** It needs a rule that avoids water, steep ground and unexpected downloads |
| Biome presets, climate text | **No** approved data source |
| Local map preview | Only for a pin whose terrain is already on disk |

## Findings

1. **Place coordinates.** The brief names the LATITUDE and LONGITUDE columns, so I used them. Some are wrong: 306 places are more than 1 km from the point in the same file's shapes, 17 more than 20 km, the worst 80 km. I recommend switching to the shape points.
2. **Small towns are missing**, such as Keswick, Cockermouth and Interlaken. One place, Bandar Lampung, is listed twice.
3. **Coastal pins** can be refused as "Terrain unavailable here" when their window touches an ocean tile that Copernicus never published.
4. **Text encoding.** `tests/test_text_encoding.py` still fails. Twelve places are the known Manchester ones (P-004). Two are new, in your `check_expedition.py` lines 87 and 123, and need `encoding="utf8"`. I fixed one of my own and left yours alone.
5. **A flaw in my first timber commit.** A forged replay operation could label an offcut as a part and read past the bill. An automated review found it. `4eabf99` fixes it, with a test that failed first.

## Decisions for Aaron

1. Keep the 16-bundle shelter price, or charge real timber (about four trees).
2. What happens at zero health, and whether time passes while the game is closed.
3. Whether health, needs, time and food may be saved. D-32 does not cover them.
4. One ten-slot wheel, or nine categories.

## Verification

Every job ran alone under the unchanged `scripts/guard.py`. My wrapper refuses to start one below 4 GiB free. Builds used one worker. Free memory was 5 to 6 GiB in the final checks, below the 7 GiB you prefer for heavy builds, so I built only small targets. The final builds peaked at 0.2 GiB. Logs are in `D:\WorldForge\logs\atlas-1212`, with the first 8 digits of each SHA-256 in brackets.

| Final check | Exit | Result |
| --- | ---: | --- |
| Guard self-test and audit, before | 0, 0 | pass [14049a96] [d04b23cc] |
| Build `forge_tests` (`windows`) | 0 | no warnings [79b5f5ff] |
| Complete `forge_tests` | 0 | **124 of 124**, 262 s [737eaf23] |
| Build game and both probes (`windows-runtime`) | 0 | game binary unchanged [fd538f95] |
| `map_probe` | 0 | 589 checks [be7ca54a] |
| `check_globe.py` | 0 | 25 of 25 [8ed7d2ad] |
| `check_landing.py` | 0 | 20 of 20 [57722d23] |
| `check_expedition.py`, without `--game` | 0 | 5 of 5 [203b4c50] |
| `test_text_encoding.py` | 1 | 4 of 5, see finding 4 [ff1c2251] |
| Guard self-test and audit, after | 0, 0 | pass [3227d1fc] [87c82728] |

**Planted faults**, one at a time, source restored after each: globe 9 of 9, wheel 12 of 12, survival 12 of 12, map 4 of 4, timber 16 of 16. The landing tests plant seven data faults of their own and catch them all. One timber fault was missed on the first run, and its test was strengthened.

| File | SHA-256 |
| --- | --- |
| `forge_tests.exe` | `3EE7E01F…2D1452` |
| `map_probe.exe` | `05C3D3EB…5A3E85` |
| `landing_probe.exe` | `C95C92F4…E13CD2` |
| `evidence/landing-continuity.json` | `E0EDBB4A…616AE0` |

Commands, from the worktree root, each behind `python -B scripts\guard.py --timeout <s> --memory-mib <n> --cpu-percent 18 --`:

```text
<worktree>\build\windows\engine\forge\forge_tests.exe --golden tests\forge\golden\m1a_golden.txt --tmp D:\WorldForge\tests\<new>
<python.exe> -I -B <worktree>\scripts\worldforge\check_globe.py
<python.exe> -I -B <worktree>\scripts\worldforge\check_landing.py
<python.exe> -I -B <worktree>\scripts\worldforge\check_expedition.py
```

The full suite needs `--timeout 640 --memory-mib 920`. Add `--filter carp_` (or `wheel_`, `surv_`, `map_`) for one part.

## Not done

- No live run, screenshot or performance measurement. Nothing here has been played.
- The rest of the repository's Python suite was not run, only the encoding test.
- The survival rates and wheel distances are my test values.
- The planner is greedy, so a better cutter could save some timber.

**Untouched:** `scripts/guard.py`, `geo_worker`, Manchester, Castlefield, `third_party`, goldens, M2 gates (the stream result stays 25.5 % against 90 %), Camp v1, all worlds and saves, the launcher, the app code, input, rendering, physics, audio, art, Blender, the Meshy file, and both asset folders.
