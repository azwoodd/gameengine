# Canopy mask reading: evidence and configuration

Claude Code, 2026-12-12. This applies only to the Meta/WRI High Resolution Canopy Height Maps tiles listed in `tools/worldforge_bake/canopy_mask.json`.

## Decision

In this dataset, the `.tif.msk` sidecar marks **valid canopy pixels with 0**. GDAL's general convention (RFC 15) is the reverse: 0 means no data and non-zero means valid. That general convention is unchanged everywhere else.

The owner approved reading 0 as valid for this dataset on 2026-12-12, on condition that empirical evidence supported it. The evidence below meets that condition for tile 031311031.

The southern tile 031311033 is not covered yet. It needs its own check (see "Southern tile").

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
- **Recorded in every bake.** The configuration's SHA-256 is written to the pack and analysis manifests as `canopy_inputs.mask_convention_sha256` (currently `e9d2329156567e98b4a6e1065251132cbcd656946f15bd4dd3a8d232da77166d`).

**Regression:** the northern bake was re-run with the configuration in place (`D:\WorldForge\tests\m2-ground-D`) and compared with bake C:

- 1,318 of 1,321 files are byte-identical, including all 644 pack tiles and every analysis raster.
- Only `pack/manifest.json`, `analysis/manifest.json` and `report.json` differ. The only differences are the new hash field and the two manifest hashes it changes.
- New pack manifest: `e5475677242a9882a663110d6b909b275bf262b0462bcfe48f30c4b91c9f3274`.

## Southern tile (031311033)

- **The bake refuses it for now.** `bake_ground.py --south` stops before writing anything until the tile has its own entry. Its transfer was paused during this work and resumes afterwards.
- **What to run once it is published:**
  ```
  validate_canopy_mask.py --tile 031311033 --out D:\WorldForge\tests\m2-mask-check-031311033.json
  ```
- **Coverage:** the WorldCover overlap is again west of 3° W, which includes the southern strip of the play and analysis areas.
- **If the verdict is `zero_valid`:** add the tile's entry, with its own hashes and report digest.
- **Any other verdict:** leave the tile out and report back to the owner. The 0-valid reading is not carried over to it.

## Reproduce

All runs go through `scripts/guard.py` with the M2 thread settings (`PROJ_NETWORK=OFF`, one GDAL/OMP/BLAS thread):

```
python -I -B tools/worldforge_bake/check_validate_canopy_mask.py     # 13 tests
python -I -B tools/worldforge_bake/check_bake_ground.py              # 26 tests
python -I -B tools/worldforge_bake/validate_canopy_mask.py --tile 031311031 --out <new json under D:\WorldForge\tests>
```
