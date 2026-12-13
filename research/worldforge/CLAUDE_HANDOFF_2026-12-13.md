# Claude to GPT handoff, 13 December 2026

Branch `worldforge/main`, worktree `C:\Users\Work\.codex\worktrees\worldforge\gameengine`.
This session started from GPT's checkpoint `9b27f2a` and made three gameplay checkpoints:

| Commit | What it holds |
| --- | --- |
| `11d5a51` | Timber cut stroke by stroke, carried or dragged by weight, split along the grain |
| `78b3605` | Rope tied anywhere, loose pieces lashed together, trunks resting clear of stumps |
| `d58b1e1` | Cultivated ground, cleared ground and paths, kept in the save and blended into the terrain |

Aaron sent no corrections during the session, so there is no new player feedback beyond his handoff message.
His stated direction: the physical material system is the centrepiece. Cut something down, divide it into
independent pieces, move them by hand, connect them with rope, and build from them.

## What works now, and its controls

| Tool | Control | Result |
| --- | --- | --- |
| 1 Axe | Hold LMB on a tree, branches or a log | One stroke after another. A click gives one. Progress stays on the piece |
| 1 Axe | R, wheel on a log | Change between splitting along the grain and firewood, turn the split |
| 2 Saw | Look along the log, wheel, C | Places the cut. R changes to boards or a 100 mm beam |
| none | E on a log | Carry, or drag by the nearer end, or pack a quarter log of 65 cm or less |
| 9 Rope | LMB on a piece | Ties at the point looked at. Hold LMB to heave, E unties |
| 9 Rope | C while tied, looking at a second piece | Lashes the two together there. C on a lashing undoes it |
| 6 Hoe | Hold LMB on the ground | Turns soil. Neighbouring strokes join into one bed. Birch planting is kept |
| 7 Rake | Hold LMB, R | Clears snow first. R changes between clearing weeds and making a path |
| 8 Chisel | LMB on a stump | Takes the stump out level with the ground |
| 3 Hammer | B | Build from carried or nearby timber, as before |

Details worth knowing before changing anything:

- **Strikes.** `Handwork.cpp` decides the number of strokes from the section: crosscut 2-9, limbs 1-4,
  splitting 2-5, boards 4-9. Contact is `JobView.progress == 1`, reported as `Phase::Struck` with the position
  in `Report.at`. Time your swing animation to that. An axe stroke is 44 ticks, a saw stroke 40, at 60 Hz.
- **Weight.** `Field::handle()` returns the grip (carry, drag, rope), the mass, the weight in the hands,
  `effort` 0..1 and `pace` 0..1. Up to 18 kg the player can run, 62 kg (as it feels) is the most that is carried.
- **Rope.** `FieldView.rope` gives path, knot position, tension, slack, pull direction, `effort`, `braced`,
  `caught` and the mass of the whole load. `Field::lashings()` gives both points, slack and tension of each lashing.
- **Lashings.** One is loose and pivots, two at opposite ends are stable. Pieces keep identity and mass and are
  never fused. Connected wood cannot be cut until it is undone. Up to 4 on a pair and 8 pieces in a load.
- **Stumps.** Falling trunks come to rest clear of their stump. A lodged tree gets no Settle until released.
- **Ground.** `Groundwork.hpp`: 25 cm cells holding soil, path and cleared, each 0..255. `surface_at()` names
  the surface (grass, litter, stone, sand, mud). `WorldForgeNature::show_ground()` writes a 512 x 512 map that
  `Renderer::set_ground_map()` hands to the terrain shader and to the plant shaders.
- **Plants on worked ground.** Every blade keeps its foot in the mesh tangent, and `Rooted()` in `Shaders.hpp`
  shrinks it when that foot is on cleared ground. This also applies to its shadow.

## Saves

`kChangeFormat` is still 1. New actions have their own numbers (33 Strike, 34 Lash, 35 Unlash, 36 Till, 37 Weed,
38 Tread, 39 Flush) and only those carry the new fields, so camps from before this session still load. Never
reuse a number. A camp that contains the new actions will not open in an older build.

## Tests and results

All runs on `d58b1e1`, guarded, one at a time, in disposable worlds.

| Check | Result |
| --- | --- |
| Full `forge_tests` | 217 passed, 0 failed |
| `check_tree_contact` (lodged tree) | passed, no Settle before release |
| Timber routes ground, snow, plant, rope, haul, lash, split, cuts, work, beam, build, hands, foliage | all passed |
| `check_survival` holme, day and rack | passed |
| Python suite | 641 run, 4 failed, 25 skipped |
| Guard self-test and audit after the work | Passed, including all five audit checks. Verified in `handling-1213/post-selftest.log` and `post-audit.log` |

The four Python failures are in code this session did not change. The suite was not run on `9b27f2a`, so that
they are older is an inference from the diff, not a measurement:
`test_no_locale_dependent_text_io` (12 reads under the protected `geo_worker`, already recorded in
ASTRA_INTEGRATION_RESULTS.md), `test_synthetic_world.test_deterministic` (looks for `/` in Windows paths),
`test_castlefield_world_and_chunks` (finds no world) and `test_bundled_schemas_identical_to_repo`
(`source.v2.schema.json` differs between the bundled copy and the repository).

Not run: `check_expedition`, `check_camp`, `check_visit`, the map route, and survival in the africa world.


## Looked at in captures

`D:\WorldForge\logs\handling-1213\ground-8\` holds `bed.png`, `way.png`, `edge.png`; `plant-c3\birch.png` shows
a planted birch. The black raised shapes are gone, soil is brown with soft edges, the path is continuous, and
plants stay off both. In `bed.png` some tall reeds still stand along the far edge of the bed.
No capture of a felled trunk beside its stump has been looked at. That alignment is only tested in numbers.

## Not finished

1. **Stacking by hand.** Drafted, never applied, compiled or run. It puts a carried log beside another or in the
   hollow between two, and a board back on its stack. It is in `D:\WorldForge\handoff-1213\stacking-draft\`:
   run `1_tests_and_stub.py` from the repository root and watch the tests fail, then `2_stacking.py`. The app
   still needs a ghost and an E prompt that use `Field::preview_down()`. Today loose round logs meet each other
   as boxes, so a round log can balance along the top of one other log.
2. **One continuous play-through.** `3_camp_route.py` in the same folder adds a `camp` view to `check_timber.py`
   and a `stump` route action. Also never run. Until then the handoff's 19 steps are only covered by separate routes.
3. **Not started:** stockpiles, timber on uneven ground beyond what the tests cover, farming on turned soil,
   firewood balance, targeting in clutter, performance with many loose pieces.
4. **Mature birches.** Growth to maturity is in place from before. Felling one was not tested this session.

## Visual notes for GPT

- Cut timber: check whether bark texture coordinates restart on every cut piece. This was not investigated.
- Brass preview lines are hard to tell from dry grass. Rope previews use cyan for that reason.
- The path looks much the same on every surface that has been captured, which is woodland and grass only. Sand,
  mud and rock have rules and shader blends but no capture has been looked at.
- Hauling a trunk straight back over its own stump snags. That is the physics working, but it needs a visible cue.
- Aaron's four screenshots: the 118 kg section can now be dragged by one end or roped, the black soil is gone,
  cuts are strokes, and boards are laid in a compact stack. The repeated bark texture is still open.

## Running things

Logs are in `D:\WorldForge\logs\handling-1213\`. The scripts used are in `D:\WorldForge\handoff-1213\helpers\`:
`bt.sh <log> <filter>` builds and tests, `route.sh <view> <folder>` plays one route in a disposable world,
`allroutes.sh <tag> <views>` plays several in turn. All go through `scripts/guard.py` with one worker.
`build.log` in the repository root was there before this session and is not part of it.
