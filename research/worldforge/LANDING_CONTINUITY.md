# Do neighbouring landings agree? | 12 December 2026

**Short answer.** Two landings on the new grid agree on the ground to 2 to 6 cm RMSE in Cumbria and 9 to 14 cm in the Alps. They do not agree on the trees: only 39 to 49 % of trees stand in both. Beside Holme Wood the ground itself differs by 3.8 m RMSE. Do not join landings yet.

This is a measurement. No terrain, placement, save or launcher code changed. It makes no claim about seams elsewhere on Earth, and the M2 stream result stays 25.5 % against 90 %.

## Method

[check_landing.py](../../scripts/worldforge/check_landing.py) runs the live sampler offline at three pins and 27 neighbours, 100 m, 500 m and 1 km away on three bearings. It compares 20,000 random WGS84 points per overlap through each landing's own frame and 8 m grid. [landing_probe.cpp](../../tests/native/landing_probe.cpp) then runs the game's own height source and tree stand at the same natural candidates. Differences are the neighbour minus the first landing. Two complete runs gave identical results. All values are in [landing-continuity.json](evidence/landing-continuity.json).

## Ground

| Site | Distance | RMSE, three bearings (m) | Largest p95 (m) | Worst point (m) |
| --- | ---: | --- | ---: | ---: |
| Loweswater | 100 m | 0.046, 0.045, 0.045 | 0.084 | +1.11 |
| | 500 m | 0.048, 0.032, 0.039 | 0.087 | −1.14 |
| | 1 km | 0.008, 0.0005, 0.056 | 0.112 | +0.98 |
| Cumbrian hills | 100 m | 0.023, 0.028, 0.023 | 0.048 | −0.56 |
| | 500 m | 0.022, 0.027, 0.020 | 0.046 | +0.53 |
| | 1 km | 0.003, 0.0004, 0.032 | 0.059 | +0.59 |
| Swiss valley | 100 m | 0.123, 0.086, 0.112 | 0.211 | −3.37 |
| | 500 m | 0.138, 0.090, 0.100 | 0.220 | −4.82 |
| | 1 km | 0.017, 0.129, 0.114 | 0.238 | +2.59 |

Signed bias never exceeded 2.3 mm. By slope, pooled RMSE:

| Slope | Loweswater | Cumbrian hills | Swiss valley |
| --- | ---: | ---: | ---: |
| 0–5° | 0.025 | 0.018 | 0.060 |
| 5–15° | 0.038 | 0.025 | 0.061 |
| 15–30° | 0.045 | 0.042 | 0.081 |
| over 30° | 0.055 | 0.031 (178 points) | 0.141 |

**Where it comes from**

- **Map position:** 0.3 mm at most. The frames are right.
- **Reading the source:** 0.3 mm at most. Both landings see the same GLO-30 and EGM2008 surface.
- **The 8 m grid:** everything else. Each pin lays its own grid, and straight lines between nodes cut GLO-30's ridges in different places.
- **Whole-cell distances look better than they are.** 1 km is 125 cells, so a neighbour due north matches to 2 mm. Due east the two frames turn slightly and the worst point is 0.19 m in Cumbria and 0.80 m in the Alps.
- **Local height is not shared.** The same point differs by up to 0.37 m in local Y at 1 km, from the planet's curve. Join through ECEF, never through local coordinates.

**Water.** 52 of 9,127 wet points (0.6 %) were wet in one landing only, all from the 4 m habitat texels. The Swiss window has no water.

**h = H + N.** Six pins on an exact post of both rasters match direct reads within 0.44 mm, which is the rounding to whole millimetres. All 789,507 nodes of three landings match a second reader, with PROJ's geoid, within 0.51 mm.

## Beside Holme Wood

Holme Wood uses the M2 pack, which lowers the ground under canopy. Every other landing uses the raw surface, trees and buildings included. A landing 100 m away is:

- **on the pack's corrected ground:** 2.0 m higher on average, 3.8 m RMSE, 13 m at worst. Two thirds of points agree within 1 m;
- **beyond 545 m east or 645 m south:** 10 m RMSE and 38 m at worst. There the pack fades into the synthetic planet, inside the current 800 m walk radius.

This is the first joint a player would meet, and no grid change fixes it.

## Trees

| | Share of trees standing in both landings |
| --- | ---: |
| Today | 39–49 %, and 72 % for one Swiss pair |
| Without the 5 m pin clearing | the same within 0.1 points |
| With one shared origin for the woodland pattern | 92–96 % |

- **The woodland pattern is the cause.** `grid` builds it from distances to the pin, so each pin paints different woods over the same candidates.
- **The pin clearing is tiny.** It removed 0 to 3 trees per landing. Once, removing a tree let a weaker neighbour appear.
- **The last 4 to 8 %** comes from slope on two different grids and the nearest 4 m texel.
- **Roots** of trees in both landings differ by 2 to 7 cm RMSE, 0.87 m at worst.

## Options

| Option | Ground in overlaps | Cost | Advice |
| --- | --- | --- | --- |
| Keep landings separate | never seen together | none | **Now.** Correct while each pin has its own camp |
| Snap pins to whole 8 m steps | 2 mm north, up to 0.8 m east | small | No. The frames turn |
| Blend across the overlap | no visible step | medium | No. It moves ground under existing trees and huts, and depends on which landing came first |
| **One Earth-fixed grid**, every eighth terrain sample (about 9.4 m) | identical by design | new generator version, similar size | **Recommended for joining** |
| Read the source at every 1.2 m terrain sample | identical by design | about 45 times the data | No. GLO-30 resolves about 30 m |

The recommended option is a design, not a measured result.

**Moving the fields to Earth**

1. Sample height, slope, rock and water at fixed points of the planet lattice, so `height_mm` reads the same integers from any landing.
2. Replace the pin-centred waves with hashed noise over the same lattice, as `SyntheticHeight` does. Use each candidate's own latitude, not the pin's.
3. Take the clearing out of the density rule. On a first landing, save the trees inside it as cleared, by natural-site key, like felled trees. It then survives restarts and every later landing, and cannot make new trees appear.
4. Ship this as `terrain.expedition` 2.0. Camps already made keep their own pinned ground and habitat files, because their trees and huts depend on them.
5. Correct canopy for the ground around Holme Wood first, or keep Holme Wood separate.

## Refusals checked on generated rasters

Both hemispheres, every change of longitude spacing from 50° to 80°, a four-tile corner, the equator with Greenwich and the 180° line all reproduce a known surface within 2 mm. These are refused, never filled with zero: a missing neighbour tile, declared and undeclared holes, NaN, impossible heights, an unknown water code, a water pin, polar windows (before any file is opened), altered files or metadata, a raster shifted by half a post, pairs over 65 MB, a full cache and a full disk. A failed download publishes nothing.

Planted faults were all caught: a half-post shift, a doubled geoid, a zero floor, a wrong row at a tile edge, one spacing everywhere and no wrap at 180°. **Two landings with the same fault still agree with each other**, so overlap checks alone are not enough. Keep the independent read.

**Two limits to know.** A coastal pin whose window touches an ocean square that Copernicus never published is refused as "Terrain unavailable here". A file that truthfully contains zeros cannot be told from sea level, so the guard is the file hash and the water mask.

## Run it again

```powershell
python -B scripts\guard.py --timeout 1800 --memory-mib 1100 --cpu-percent 25 -- <python.exe> -I -B <worktree>\scripts\worldforge\check_landing.py --measure D:\WorldForge\tests\<new>.json
```

Build `landing_probe` with the `windows-runtime` preset first. Without `--measure` the 20 tests take about 40 seconds. One test fails if the placement lines in `Expedition.cpp` change, so that the probe is updated with them.
