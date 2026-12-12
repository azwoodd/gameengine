# M2 relief classes and believability: validation of the northern bake

Claude Code, 2026-12-12. This covers Codex M2 item 4 and M2_PROPOSAL §8.2 and §8.4.

- **Bake:** `D:\WorldForge\tests\m2-ground-D` at `ac402f7`.
  - Pack manifest `e5475677242a9882a663110d6b909b275bf262b0462bcfe48f30c4b91c9f3274`.
  - Analysis manifest `9b5246697c3a884cbaf2ebb0e7491030e473d9894d8dab93743bf6b504bdd613`.
- **Report:** `D:\WorldForge\tests\m2-relief-D.json`, SHA-256 `9ac66d48f0283bba37f9b47e35b324aacf6f5a501711e4f94315a3be1337649c`. A second run gave the identical file.
- **Tool and tests:** `tools/worldforge_bake/validate_relief.py` and `relief.py`, tested by `check_relief.py`. The analysis only reads the bake; it writes nothing into it.

## Summary

| Item 4 / §8 check | Status | Value |
|---|---|---|
| Class-dependent relief "only where supported" | **None added** | No class has measured statistics to set an amplitude from: §8.4 needs EA LiDAR. The pack records `"reconstruction": false` |
| 60 m low-pass RMSE against EA (≤ 4 m) | **BLOCKED** | EA items 5 and 6 are not acquired |
| Stream length within 30 m of OS (≥ 90 %) | **FAIL** | 23.1 % (bake A, unchanged in D: every analysis raster is identical) |
| Canopy bias | **BLOCKED** | Needs EA DSM − DTM. α = 0.504 stays provisional |
| Class roughness, baked side | Measured | Tables below |
| Class roughness, ratio to LiDAR (§8.4 band 0.6–1.5) | **BLOCKED** | EA items 5 and 6 |
| Class blend width (§8.2, ≥ 60 m) | PASS | 96.7 m at σ = 40 m |
| Final bake twice, byte for byte | PASS | Bakes D and E: 1,321 vs 1,321 files, 0 differing |
| Classes from global inputs only | PASS | GLO-30 derivatives, WorldCover, canopy height and derived hydrology. No UK data |

## Classes (§8.2)

Each 30 m analysis cell (280 × 280, 8.4 km square) gets exactly one class. Where rules overlap, priority runs in this order:

water → channel and banks → lake shore → wet → rocky → woodland → steep → valley floor → rolling (the default).

| Class | Rule |
|---|---|
| Water | GLO-30 water-body mask, the pilot lake, or WorldCover water share ≥ 0.5 |
| Channel and banks | Contributing area ≥ the bake's initiation area (90,000 m²), plus the 8 neighbouring cells |
| Lake shore | Land cell next to water |
| Wet | WorldCover herbaceous wetland (90) share ≥ 0.5, or wetness index ≥ 12 on slopes < 3° |
| Rocky | Slope > 35°, or slope ≥ 20° with WorldCover bare/sparse (60) share ≥ 0.5 |
| Woodland | Canopy > 3 m, or tree share ≥ 0.5. Unknown canopy does not count |
| Steep | Slope ≥ 20° |
| Valley floor | Slope < 3° and height above drainage < 5 m |
| Construction-suitable (analysis only) | Slope < 5°; height above drainage ≥ 2 m; not wet, channel, shore or rock |

The thresholds §8.2 names are used as given (3°, 20–35°, canopy 3 m, WorldCover 60 and 90). The others are first values: they were not tuned against LiDAR, and the sweep below shows their effect.

**Areas and 30 m roughness.** Slope comes from the bake; TRI is the mean absolute height difference to the 8 neighbours, on the canopy-corrected ground; the residual is the bake's `relief_residual_m` (height minus a 100 m Gaussian trend); HAND is height above drainage.

| Class | Window cells (share) | Play cells (share) | Slope p50 / p90 (°) | TRI p50 / p90 (m) | Residual RMS (m) | HAND p50 (m) |
|---|---|---|---|---|---|---|
| Water | 3,573 (4.6 %) | 697 (15.5 %) | 0.0 / 1.7 | 0.00 / 1.06 | 4.46 | 0.0 |
| Channel and banks | 13,172 (16.8 %) | 667 (14.9 %) | 4.9 / 15.5 | 2.17 / 6.70 | 8.23 | 2.3 |
| Lake shore | 575 (0.7 %) | 126 (2.8 %) | 9.7 / 23.4 | 3.98 / 9.59 | 8.16 | 4.5 |
| Wet | 41 (0.1 %) | 1 (0.0 %) | 0.4 / 0.7 | 0.35 / 0.99 | 2.68 | 2.0 |
| Rocky | 1,552 (2.0 %) | 133 (3.0 %) | 38.0 / 45.0 | 17.91 / 22.72 | 17.51 | 177.8 |
| Woodland | 5,694 (7.3 %) | 636 (14.2 %) | 12.3 / 28.1 | 5.23 / 12.12 | 8.14 | 33.7 |
| Steep | 8,991 (11.5 %) | 950 (21.2 %) | 25.0 / 32.1 | 10.75 / 14.46 | 10.83 | 91.0 |
| Valley floor | 1,787 (2.3 %) | 125 (2.8 %) | 1.6 / 2.7 | 0.74 / 1.22 | 2.63 | 2.4 |
| Rolling | 43,015 (54.9 %) | 1,154 (25.7 %) | 8.2 / 16.6 | 3.39 / 6.96 | 6.44 | 33.7 |

- **Construction-suitable:** 11,506 window cells, 261 of them in the play square. This is a data layer only; no terrain changes.
- **Blending:** class weights are the class indicators smoothed by a Gaussian (σ = 40 m) and sum to 1 in every cell. The narrowest transition is 96.7 m; §8.2 requires at least 60 m. At σ = 40 m on a 30 m grid, no transition can be narrower than 72.6 m, even where two edges meet.
- **Patches:** 8-neighbour patches smaller than 4 cells hold:
  - most of the wet cells (36 of 41);
  - 211 of 1,787 valley-floor cells;
  - 433 of 5,694 woodland cells (461 patches).
  
  This fragmentation is why the weights are blended rather than used as a hard map.

**Sensitivity** (window cells):

| Threshold | Low | Used | High |
|---|---|---|---|
| Wetness index 10 / 12 / 14 | wet 707 | wet 41 | wet 2 |
| Valley HAND 3 / 5 / 8 m | valley 1,149 | valley 1,787 | valley 2,467 |
| Steep 18 / 20 / 22° | steep 11,467 | steep 8,991 | steep 6,888 |

The wet class depends almost entirely on the wetness threshold. WorldCover maps almost no herbaceous wetland (90) here.

## Baked side of §8.4 on the canonical lattice

**Lattice coverage:**
- 644 pack tiles, each verified against the pack manifest;
- 10,557,825 level-23 samples on one 3,585 × 2,945 grid, with a median spacing of 1.191 m;
- positions come from the C++ bridge;
- each sample takes the class of the 30 m cell it lies in.

**Definitions:**
- slopes are forward differences over exact chord lengths, along both lattice axes;
- walkability is the change of slope per metre between successive steps;
- the residual is measured after a Gaussian low-pass whose half-power wavelength is 30 m;
- the spectral slope is the log-log fit of the radially averaged power over 4–30 m, per 128 × 128 tile, with a plane removed and a Hann window applied. A tile counts towards a class only if that class covers at least 60 % of it.

| Class | RMS slope at 2 / 5 / 10 m | Walkability p50 / p95 / p99 (1/m) | Residual after 30 m low-pass, RMS (m) | Spectral slope, median [tiles] |
|---|---|---|---|---|
| Water | 0.070 / 0.070 / 0.069 | 0.0000 / 0.0092 / 0.0244 | 0.051 | −4.91 [27] |
| Channel and banks | 0.176 / 0.176 / 0.175 | 0.0021 / 0.0134 / 0.0234 | 0.061 | −6.65 [66] |
| Lake shore | 0.219 / 0.219 / 0.219 | 0.0035 / 0.0191 / 0.0329 | 0.089 | — |
| Wet | 0.015 / 0.015 / 0.016 | 0.0011 / 0.0028 / 0.0042 | 0.014 | — |
| Rocky | 0.593 / 0.593 / 0.592 | 0.0032 / 0.0149 / 0.0244 | 0.074 | −7.06 [7] |
| Woodland | 0.248 / 0.248 / 0.247 | 0.0042 / 0.0155 / 0.0254 | 0.074 | −6.64 [27] |
| Steep | 0.354 / 0.354 / 0.354 | 0.0021 / 0.0096 / 0.0162 | 0.047 | −6.97 [86] |
| Valley floor | 0.026 / 0.025 / 0.025 | 0.0007 / 0.0035 / 0.0085 | 0.017 | −5.70 [5] |
| Rolling | 0.153 / 0.153 / 0.153 | 0.0014 / 0.0074 / 0.0134 | 0.036 | −6.76 [273] |
| Mixed tiles | — | — | — | −6.65 [153] |

**Reading:**
- **No sub-30 m geometry.** RMS slope does not change between 2, 5 and 10 m in any class. The 4–30 m spectral slopes (about −5 to −7) sit at the Hann window's leakage limit, which means almost no power at those wavelengths. The baked ground is the smooth interpolation of the 30 m model and nothing more, as `"reconstruction": false` requires. This is the opposite of M1b's uniform bumpiness.
- **Walkability.** The worst 1 % of steps change slope by at most 3.3 % per metre (lake shore). Most classes stay under 2.5 %. Nothing in the geometry jolts the character.
- **What this means for §8.4.** Natural ground measured by LiDAR typically keeps much more power at 4–30 m. The ratios against EA will therefore probably fall well below the 0.6–1.5 band for every class. That is the expected first result once items 5 and 6 arrive. It would be the evidence base for adding class-dependent detail, at amplitudes set by the measured statistics. Until then, surface detail belongs to the materials (M3), not to the geometry.

## Failures and uncertain areas

- **Streams (FAIL).** The derived network is denser than OS Open Rivers: 6,206 m in the play square against 2,641 m of OS. The channel class inherits this and covers 16.8 % of the window. The stream target and initiation area are open owner questions.
- **Canopy.** In bake D, 3,171 window cells have unknown canopy correction: invalid mask 2,898, unknown imagery date 2,900, built-up 278 (the causes overlap). 78 play cells lie south of tile 031311031 and have no canopy samples. Woodland there comes from WorldCover tree share alone. The southern pack below resolves all but the 278 built-up cells.
- **Wet ground.** It is almost absent, and its extent depends on the wetness threshold (2 to 707 cells).
- **Rocky versus steep.** The split rests on the 35° repose rule and WorldCover 60, which is rare here. Scree and outcrop cannot be told apart without LiDAR or imagery.
- **Thresholds.** None were tuned against measured data. Every class boundary is provisional until EA validation.

## Re-run on the pack with both canopy tiles (2026-12-12 afternoon)

- **The run.** The same script and rules on `D:\WorldForge\tests\m2-ground-south-C` (pack `c11b4e53…`, which adds tile 031311033 after its own mask check). Report `D:\WorldForge\tests\m2-relief-south-C.json`, SHA-256 `a69e5da4dacd1a06a71b70ce9aa78509962d7e3b5771541ec62af27c3ec36e29`. Log `m2-relief-south-C`.
- **Analysis window:**
  - woodland rises from 5,694 to 5,866 cells (7.3 → 7.5 %), now that southern canopy heights are known;
  - the other classes change by at most 82 cells each:

    | Class | Change (cells) |
    |---|---|
    | Rolling | −82 |
    | Steep | −49 |
    | Rocky | −19 |
    | Channel | −10 |
    | Lake shore | −7 |
    | Valley floor | −7 |
    | Wet | +2 |
    | Water | 0 |
  - the play square changes by ±3 cells per class.
- **Unchanged:** the blend width (96.7 m) and every conclusion above. The lattice metrics are the same within rounding: RMS slope is identical at 2, 5 and 10 m, and the spectral slope is −4.9 to −7.1.
- **Canopy unknowns:** 278 cells, all built-up.

## Reproduce

All runs go through `scripts/guard.py`.

| Run | Command | Result |
|---|---|---|
| Tests | `python -I -B tools/worldforge_bake/check_relief.py` | 15/15 |
| Report | `python -I -B tools/worldforge_bake/validate_relief.py --bake D:\WorldForge\tests\m2-ground-D --exe build\windows\engine\forge\worldforge_lattice.exe --out <new json under D:\WorldForge\tests>` | 21 s, peak commit 0.98 GB |
