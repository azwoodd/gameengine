# Canopy mask reading: evidence and configuration

Claude Code, 2026-12-12. This applies only to the Meta/WRI High Resolution Canopy Height Maps tiles listed in `tools/worldforge_bake/canopy_mask.json`.

## Decision

In this dataset, the `.tif.msk` sidecar marks **valid canopy pixels with 0**. GDAL's general convention (RFC 15) is the reverse: 0 means no data and non-zero means valid. That general convention is unchanged everywhere else.

The owner approved reading 0 as valid for this dataset on 2026-12-12, on condition that empirical evidence supported it. The evidence below meets that condition for tile 031311031.

The southern tile 031311033 was checked on its own once it arrived, and the evidence supports the same reading there (see "Southern tile").

## Question and method

The question was which mask value marks valid canopy. Both readings were scored against ESA WorldCover 2021, which is independent of the canopy model. Each reading treats one mask value as valid (`zero_valid`: 0; `gdal_255_valid`: 255).

- **Woodland** is WorldCover 10. **Open ground** is WorldCover 30, 40 and 60. **Water** is WorldCover 80.
- A reading is supported only if every check below passes. The thresholds are fixed in `validate_canopy_mask.py`, and its tests ran before the real-data run.

| Check | Threshold |
|---|---|
| Samples per class | at least 1,000 |
| Valid coverage per class | at least 90 % |
| Woodland canopy ≥ 3 m | at least 40 % |
| Open ground canopy ≥ 3 m | at most 15 % |
| Woodland share ≥ 3 m, divided by the open share | at least 4 |
| Water median canopy | at most 1 m |

- The verdict is the single reading that passes, or "inconclusive".
- The whole tile was sampled at every 4th pixel. Three named sites were sampled at every pixel: the analysis window, the 2 km play square and Holme Wood (BNG 311765–312725 E, 520675–521935 N).
- **Limits on coverage:** WorldCover tile N54W006 ends at 3° W. So only the western part of the canopy tile (−3.5156° to −3°) is scored. That part contains the analysis window, the play square and Holme Wood.
- **No LiDAR:** EA items 5 and 6 are still unacquired, so the comparison uses land cover only. WorldCover is a 10 m classification, not ground truth. The check therefore tests relative canopy statistics per class, not absolute heights.

**Inputs (verified hashes):**

| Input | SHA-256 |
|---|---|
| canopy `4/031311031.tif` | `259a39da37ef656d54bb9ef0d649658d250e50b8eeb5d8b67822915785ecddf8` |
| mask `4/031311031.tif.msk` | `43a8cc9c09f3da9a4066bddfe03496812ef8127d4853a1835dd5febfb7406f57` |
| WorldCover `3/ESA_WorldCover_10m_2021_v200_N54W006_Map.tif` | `c5be63c29f08db25ce8d44e313c6ed1292dc642fd27badc7bd813b7c88fe973f` |

**Report:** `D:\WorldForge\tests\m2-mask-check-031311031.json`, SHA-256 `7937efb99182acaa187b0e731b642f8f305a43e457066a77379e5b688c02eca5`. Log: `m2-mask-check-031311031-r2`. Guarded, 26 s, peak commit 347 MB.

## Results

**Whole tile (every 4th pixel, 196,853,760 samples in the WorldCover overlap):**

| Reading | Woodland (15.68 M samples) | Open ground (138.9 M) | Water (38.7 M) | Verdict |
|---|---|---|---|---|
| 0 valid | coverage 100 %; ≥ 3 m 60.3 %; median 5 m, p90 16 m | coverage 99.89 %; ≥ 3 m 1.46 %; median 0 m | coverage 99.40 %; median 0 m; ≥ 3 m 0.017 % | **all checks pass** |
| 255 valid | coverage 0 % (no valid woodland sample) | coverage 0.11 % | coverage 0.60 % | fails samples, coverage, woodland canopy and the ratio |

- Under the 0-valid reading, woodland ≥ 3 m is about 41 times the open-ground share.
- Only 379,140 samples carry mask 255 (0.19 %). All fall on WorldCover open ground (147,450) or water (231,690), and none on woodland. Their canopy is zero at 99.0 % (open) and 99.99 % (water).
- An earlier scratch diagnostic found the same pattern across the whole tile. The 255 pixels form 14 compact patches (about 290 ha), with zero canopy inside and in a ring around each. That looks like a flagged-area or fill mask, not a validity mask.

**Named sites (every pixel; the mask is 0 at every pixel of each site):**

| Site | Samples | Woodland ≥ 3 m / median / p90 | Open ground ≥ 3 m | Water ≥ 3 m | Verdict |
|---|---|---|---|---|---|
| Analysis window | 88,844,914 | 62.2 % / 6 m / 15 m | 2.1 % | 0.32 % | 0 valid |
| Play square | 8,373,211 | 78.4 % / 10 m / 20 m | 2.3 % | 0.29 % | 0 valid |
| Holme Wood | 2,620,893 | 86.0 % / 13 m / 21 m | 2.2 % | 0.40 % | 0 valid |

At all three sites the 255-valid reading leaves no valid sample in any class. If it were adopted, every pixel of the play area would count as having no canopy data.

**Conclusion:** the evidence supports reading 0 as valid for tile 031311031, at every scale tested. It contradicts the GDAL-convention reading.

## How the configuration is enforced

- **The config file.** `tools/worldforge_bake/canopy_mask.json` (format `worldforge-canopy-mask-convention` v1) lists:
  - the valid values (`[0]`);
  - the evidence document;
  - for each validated tile: its raster and mask SHA-256, the check's verdict and the report's SHA-256.
- **Checks at bake time.** `bake_ground.mask_convention` reads this file before the output folder is created. It refuses the bake if:
  - a tile is not listed;
  - a tile's verified file hashes differ from the listed ones;
  - the recorded verdict does not name exactly the configured values;
  - the values are malformed.
  
  The six `MaskConvention` tests in `check_bake_ground.py` cover these cases, plus the real northern-tile entry.
- **The canopy sampler stays generic.** `canopy_samples` reads no hard-coded mask convention: the caller passes the valid values in. Its own tests still use the GDAL reading (255).
- **Recorded in every bake.** The configuration's SHA-256 is written to the pack and analysis manifests as `canopy_inputs.mask_convention_sha256`.
  - With both tiles listed it is `4a519b97e2c64f8b174cb8fe0c9ec13243209d1cf8f1fc565f42161200c07170`.
  - It was `e9d23291…` with the northern tile alone, as in bakes D and E. Adding the southern entry therefore changes the manifests of any later northern-only bake, but not its tiles or rasters.

**Regression:** the northern bake was re-run with the configuration in place (`D:\WorldForge\tests\m2-ground-D`) and compared with bake C:

- 1,318 of 1,321 files are byte-identical, including all 644 pack tiles and every analysis raster.
- Only `pack/manifest.json`, `analysis/manifest.json` and `report.json` differ. The only differences are the new hash field and the two manifest hashes it changes.
- New pack manifest: `e5475677242a9882a663110d6b909b275bf262b0462bcfe48f30c4b91c9f3274`.

## Southern tile (031311033): checked on its own, 2026-12-12 12:41

The southern objects were published at 12:38. Each passed its whole-file provider check first: the multipart ETag for the tif and geojson, the MD5 for the msk.

The tile was then scored with the same script and the same fixed criteria. Nothing was carried over from the northern tile.

**Inputs:**

| Input | SHA-256 |
|---|---|
| canopy `4/031311033.tif` | `266f6ed284dbf67d95457a66529388baa03e84501c8a2a95217a584ca669c4f5` |
| mask `4/031311033.tif.msk` | `afc687a435b6bd58086538ba114eb9a159e4bdce2f356236999ce5185a4890e6` |
| WorldCover | the same file as above |

**Report:** `D:\WorldForge\tests\m2-mask-check-031311033.json`, SHA-256 `a4f2b834e18a0fde5ba618055c2f54871e158be6eabfe5dea930b9f7934f5c30`. A second run (`…-r2.json`) is byte-identical. Logs: `m2-mask-check-031311033-a` and `-b`. Guarded, 21 s, peak commit 346 MB.

**Whole tile** (every 4th pixel, 196,853,760 samples west of 3° W):

| Reading | Woodland (27.1 M) | Open ground (131.9 M) | Water (35.4 M) | Verdict |
|---|---|---|---|---|
| 0 valid | coverage 99.84 %; ≥ 3 m 61.7 %; median 6 m, p90 17 m | coverage 99.88 %; ≥ 3 m 0.97 % | coverage 99.92 %; median 0 m | **all checks pass** |
| 255 valid | coverage 0.16 % | coverage 0.12 % | coverage 0.08 % | fails coverage and woodland canopy |

**Mask 255 in this tile.** 272,846 samples (0.14 %) carry mask 255, in a different spread from the north:

| WorldCover class | Mask-255 samples |
|---|---|
| Open ground | 159,815 |
| Built-up | 42,413 |
| Woodland | 42,737 |
| Water | 27,881 |

Their canopy has median 0 m, and only 3.1 % is ≥ 3 m. Under the 0-valid reading these pixels count as no data, so the bake marks them UNKNOWN and does not treat them as bare.

**Named sites** (every pixel; the mask is 0 at every pixel of each site):

| Site | Samples | Woodland ≥ 3 m / median / p90 | Open ≥ 3 m | Water | Verdict |
|---|---|---|---|---|---|
| Analysis window (southern part) | 63,850,339 | 44.4 % / 1 m / 13 m | 1.16 % | ≥ 3 m 0.13 % | 0 valid |
| Play square (southern strip) | 285,083 | 44.0 % / 1 m / 10 m | 0.59 % | none in the strip | inconclusive: 0 water samples, below the 1,000 minimum. Woodland and open-ground checks pass |
| Holme Wood | 0 | — | — | — | no samples: it lies in the northern tile |

- **The woodland margin is thinner here.** In the southern analysis window, woodland ≥ 3 m is 44.4 % against the 40 % threshold, with a median of 1 m, against 62–86 % in the north. Many WorldCover tree cells there hold low canopy, such as young plantation, scrub or clear-fell. Woodland is still 38 times the open-ground share, and under 255-valid no sample is valid at all.
- **The tile verdict is `zero_valid`.** No site supports the other reading. This tile is now listed in `canopy_mask.json` with its own hashes and report digest.

**Fix needed to run this check:** the first southern run stopped at Holme Wood. That box lies wholly in the other tile, and `rasterio`'s window intersection raises on an empty overlap. `tabulate_window` now returns empty counts in that case, which the report already records as "no samples".

- The new test `test_bounds_wholly_outside_the_tile_give_no_samples` was seen failing first. The suite is now 14/14.
- The northern report re-run after the fix is byte-identical to the one on record (`7937efb9…`, `m2-mask-check-031311031-r3`).

## Reproduce

All runs go through `scripts/guard.py` with the M2 thread settings (`PROJ_NETWORK=OFF`, one GDAL/OMP/BLAS thread):

```
python -I -B tools/worldforge_bake/check_validate_canopy_mask.py     # 14 tests
python -I -B tools/worldforge_bake/check_bake_ground.py              # 26 tests
python -I -B tools/worldforge_bake/validate_canopy_mask.py --tile 031311031 --out <new json under D:\WorldForge\tests>
python -I -B tools/worldforge_bake/validate_canopy_mask.py --tile 031311033 --out <new json under D:\WorldForge\tests>
```
