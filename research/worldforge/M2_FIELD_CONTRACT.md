# M2 field contract, version 1

One contract for the Loweswater bake, the runtime loader and later consumers (materials, ecology). Anything not listed here is not part of version 1. A change to any listed rule needs a new version, fixtures for both versions and a migration note.

## 1. Height pack (`format: "worldforge-height"`, `version: 1`)

Written by `tools/worldforge_bake/pack.py` (`write_tiles`) and read by `engine/app/WorldForgePack.cpp` (`open_world_terrain`).

| Manifest key | Value |
|---|---|
| `format`, `version` | `"worldforge-height"`, `1` |
| `purpose` | `fixture`, `surface-preview` or `production`. **The runtime loads only `production`.** `surface-diagnostic` and anything else are refused. |
| `tile_level`, `sample_level`, `side` | `16`, `23`, `129` |
| `layout`, `datum` | `"j-major,i-fastest"`, `"WGS84 ellipsoid"` |
| `fields` | Exactly `height` `{type: int32-le, unit: mm, nodata: null}` and `blend` `{type: uint16-le, unit: "1/65535", nodata: null}` |
| `source` | The bake recipe. A production pack needs non-empty `inputs.notices` (provider attribution shown to players) and a non-empty `corrections` list. |
| `tiles` | 1 to 1,024 entries. Each name is the 16-digit lowercase hex canonical key of a level-16 chunk. Each value is exactly `{height: sha256, blend: sha256}`. |

There are no other top-level keys. Encoding is sorted-key compact JSON plus a newline. Payloads are `<key>.i32` (16,641 × int32 LE millimetres above the WGS84 ellipsoid) and `<key>.u16` (blend weights: 0 means the synthetic planet, 65535 means fully regional). Every exposed region edge has blend 0, and shared edges are identical; `BakedHeight` enforces both, so a missing interior tile is refused as an exposed nonzero edge.

**Load order (each step refuses with `DataError`):**
1. world.json pin.
2. Plain-folder path inside the world.
3. Manifest is a regular file of at most 1 MiB whose SHA-256 equals the pin. Checked before parsing.
4. Manifest keys and values as above.
5. Each payload is a regular file of the exact size and matches its digest.
6. `BakedHeight` region checks.

## 2. World pin and save identity

```json
"terrain": {"generator": "terrain.baked", "major": 1, "minor": 0, "seed": "0x57414c4b53454544",
            "pack": {"path": "terrain/height", "format": "worldforge-height", "version": 1,
                     "manifest_sha256": "<64 lowercase hex>"}}
```

- **`path`.** One or more `/`-separated components of `[A-Za-z0-9._-]`. No empty, `.` or `..` component, no leading or trailing dot, no drive or root. Every component must be a plain directory, not a link or junction.
- **`seed`.** Hex, optionally `0x`, 1–16 digits.
- **Synthetic worlds.** `terrain.synthetic` is unchanged from M1b. Template `worldforge:<name>:seed=<seed>:v1`; generators `terrain.synthetic 1.0`, `terrain.mesh 1.0`.
- **Baked worlds.** Template `worldforge:<name>:seed=<seed>:pack=worldforge-height/1/<manifest sha256>:v1`; generators `terrain.baked 1.0`, `terrain.synthetic 1.0` (outside the region), `terrain.mesh 1.0`.

A save made against one pack is refused against any other (`template digest mismatch`), even when the other pack is valid.

## 3. Canopy correction (analysis grid)

`tools/worldforge_bake/canopy.py`, on the 280 × 280 grid of 30 m BNG cells. Row-major from the north-west cell centre (308015, 525385); columns run east, rows run south.

- **`ground_m` = DSM − `correction_m`.** For woody cells, `correction_m` = α × canopy height.
  - α is one global penetration constant, passed in by the caller and recorded in the manifest.
  - It stays **provisional** until it is calibrated against EA DSM − DTM at Holme Wood.
- **`status` (uint8).**
  - `0` measured: the DSM is kept. This covers open ground and water.
  - `1` corrected.
  - `2` unknown: the DSM is kept and the cell is flagged.
- **`unknown_reason` (uint8 bits).**
  - `1` canopy invalid: too few valid canopy pixels.
  - `2` built: built-up share above the limit.
  - `4` date gap: canopy imagery too far from the elevation epoch.
  - `8` outlier: the correction exceeds the bound.
- **Thresholds.** `canopy.DEFAULTS`; every bake records them.
  - tree share ≥ 0.5 or valid canopy ≥ 3 m;
  - valid canopy share ≥ 0.5;
  - built share > 0.25 makes a cell unknown;
  - water share ≥ 0.5 keeps the measured surface;
  - date gap ≤ 5 years;
  - correction ≤ 30 m.
- **Onto the lattice.** Cardinal cubic interpolation on the BNG grid, clamped to each point's 4 × 4 data range. This is exact at nodes and on planes, never goes below 0, never overshoots the canopy, and stays monotone across an edge.

The per-cell inputs (tree, built and water shares from WorldCover; mean canopy and valid share from the Meta/WRI CHM; imagery date gap) are sampled at sub-cell points by `tools/worldforge_bake/cover.py`. Nodata is reported, never filled.

- **Sampling.** WorldCover at 6 × 6 points per cell; the canopy raster at 15 × 15 points per cell (2 m). A canopy sample is valid only where the raster has data, the same-grid quality mask (`.tif.msk`, applied explicitly, never auto-attached) holds a valid value, and the point lies inside the tile. Points outside the tile (the D-28 southern gap) are invalid samples, so woody cells there become unknown (canopy invalid) until the southern tile is acquired.
- **Imagery dates.** From the footprint polygons in the tile's GeoJSON: the earliest and latest date covering each cell centre. The date gap is the worst case against the GLO-30 acquisition years 2011–2015. A cell no footprint covers gets gap 99 (unknown).

## 4. Ground analysis (`format: "worldforge-analysis"`, `version: 1`, `purpose: "ground-analysis"`)

Written by `tools/worldforge_bake/bake_ground.py` next to the production pack. Same grid as section 3. Each field is one little-endian 280 × 280 array, `<name>.bin`, listed in `manifest.json` with dtype, shape, SHA-256 and nodata.

| Field | Meaning |
|---|---|
| `dsm_orthometric_m`, `geoid_m` | GLO-30 DSM and EGM2008 undulation at the cell centre |
| `ground_orthometric_m`, `canopy_correction_m`, `canopy_status`, `canopy_unknown_reason` | Section 3 |
| `canopy_height_m` (NaN = no valid sample), `canopy_valid_share` | Canopy inputs |
| `tree_share`, `built_share`, `water_share` | WorldCover classes 10, 50 and 80 |
| `imagery_year_min`, `imagery_year_max` (NaN = no footprint) | Canopy imagery dates |
| `conditioned_m`, `fill_depth_m`, `flow_d8` (255 = outlet), `catchment_outlet`, `contributing_area_m2`, `strahler`, `touches_margin`, `height_above_drainage_m` (NaN = none), `slope_deg`, `aspect_deg` (NaN = flat), `laplacian_per_m`, `wetness_index`, `relief_residual_m` | Hydrology and derivatives recomputed on `ground_orthometric_m`. The pilot lake is levelled at the median of its interior on a routing copy only. Mapped water (`water_body_mask` ≠ 0) and the grid edge are outlets: streams end where mapped water begins, and `flow_d8` is 255 there. |
| `water_body_mask`, `pilot_lake`, `play`, `holme_wood` | Masks. `holme_wood` is the 4-connected WorldCover tree cluster through the tree cell nearest NY 1215 2127. |

The outlet rule was set on 2026-12-12, before any production analysis existed (only smoke and dry-run analyses), so nothing needs migrating. Without it, a DSM dam at Loweswater's outflow flooded the lake basin (1,184 cells) into one flat, and 137 of 274 play stream cells were straight-line flat routing. With it, 11 cells are filled. The WP3 diagnostic (`analyse_loweswater.py`) keeps the default (edge outlets only), and its output is unchanged.

The manifest also records the canopy summary, the α estimate and its provisional status, the hydrology summary, the Holme Wood statistics and the ranked spawn candidates. The production pack's `corrections[0]` records the same α, thresholds and canopy inputs, plus the analysis manifest digest.
