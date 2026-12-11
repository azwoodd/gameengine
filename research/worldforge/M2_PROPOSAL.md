# M2 proposal — real ground (refined after M1b)

**Status: APPROVED by the owner on 2026-12-11 (D-19), subject to the dataset approval M2-D2 ([M2_DATA_REQUEST.md](M2_DATA_REQUEST.md)). No data has been downloaded. §8–§10 add the owner's terrain-realism, water and playability requirements.** It refines the M2 row of [MASTER_PLAN.md](MASTER_PLAN.md) §4 and §10 using what M1b built and measured ([MILESTONE_LEDGER.md](MILESTONE_LEDGER.md) §M1b).

## 1. Goal

Replace the synthetic base height **inside one approved region** with real natural ground, baked offline from commercial-safe data, streamed through the M1b canonical tile layer, walkable, editable with the M1b brushes and saved with the M1b journal. Everything outside the region keeps the synthetic generator, so the planet stays continuous.

The owner sees: launch the WorldForge launcher on a new world, walk real valley terrain at 1:1 with true curvature, edit it, restart and find the edits.

## 2. What M1b gives M2 (reused, not rebuilt)

| M1b piece | Used by M2 as |
|---|---|
| Canonical lattice (level-23 samples, level-16 chunk tiles), exact seams and face edges | The target grid of the bake; no regional grid, no clipping |
| `BaseHeight` interface and the world's `terrain.generator` field in `world.json` | A second generator `terrain.baked` beside `terrain.synthetic` |
| Records vs caches (T-04): edits stored as ops on canonical anchors | Edits survive a re-bake; a world pins its bake version (T-06) |
| TileStreamer, render and collision adapter, brush, journal, launcher | Unchanged |
| Route harness (`scripts/worldforge/m1b_routes.py`) | Same checks on the real region, plus bake checks |

## 3. Scope

**In:**

1. **Region.** One region, recommended Loweswater, 2 × 2 km near NY 122 212 (D-06; Ennerdale as the alternative). Owner decision before WP0.
2. **Offline bake in a new tool,** `tools/worldforge_bake/` (Python, offline only, T-07). It does **not** extend the existing `geo_worker`, which carries Manchester modules and a known encoding defect (P-004); keeping it separate avoids touching protected tooling. It produces a versioned baked-height pack:
   - samples on the canonical level-23 lattice, millimetre integers, as the synthetic generator produces;
   - a manifest with dataset versions, hashes, bake parameters and the licence notice;
   - byte-identical on two runs.
3. **Data, each download approved separately with file, source and size:**
   - Copernicus GLO-30 (elevation). The commercial-use wording must be checked first (D-07); attribution notices are required;
   - a geoid grid (EGM2008 or equivalent) to turn orthometric heights into ellipsoid heights. Licence to confirm;
   - ESA WorldCover 10 m, as a mask only (CC BY 4.0, to re-check);
   - for validation only, never in game outputs: EA LiDAR DTM 1 m and OS Open Rivers (OGL).

   No FABDEM and no OSM, as already recorded.
4. **Hydrology** (flow direction and accumulation, stream carving within a bounded depth) and **canopy de-bias** (GLO-30 is a surface model: forest canopy raises it) using the WorldCover mask, plus deterministic procedural detail below 30 m.
5. **Runtime:** a C++ `BakedHeight` that reads the pack and implements `BaseHeight`. The region boundary blends into the synthetic generator over a fixed band, deterministically. A world records `terrain.baked` plus the pack's version and hash, and refuses a mismatched pack rather than silently loading different ground.
6. **Validation and measurements:**
   - 60 m low-pass height RMSE against EA LiDAR (target ≤ 4 m, reported);
   - stream network against OS rivers (target ≥ 90 % of length within 30 m, reported);
   - canopy de-bias under Holme Wood;
   - M1b frame, RAM and VRAM budgets held;
   - tile generation time with the pack.

**Out (unchanged from the master plan):**
- vegetation and assets (M3);
- buildings, roads and rail;
- far-horizon terrain rendering beyond the 600 m streaming radius (see §6, decision M2-D3);
- multiple regions; oceans;
- any change to Manchester, Castlefield or the legacy streaming.

## 4. Work packages

| WP | Content | Acceptance |
|---|---|---|
| WP0 | Region decision; licence review of each dataset; the download list (file, source, size) for approval | Owner approvals recorded in DECISIONS and ASSET_PROVENANCE |
| WP1 | `tools/worldforge_bake` skeleton: lattice enumeration for a region, pack format v1 and manifest, round-trip tests against `forge` sample keys (Python ↔ C++ golden) | Python and C++ produce the same sample keys and positions for a fixture region |
| WP2 | GLO-30 extract, geoid correction, resampling to the canonical lattice | Two bakes byte-identical; spot heights against benchmarks reported |
| WP3 | Hydrology: flow, accumulation, bounded stream carving | Stream metric reported against OS rivers |
| WP4 | Canopy de-bias using the WorldCover mask; detail amplification | Holme Wood comparison reported |
| WP5 | Runtime `BakedHeight` and region blend, world pinning, refusal of mismatched packs | forge tests: seams exact across the region boundary and face edges; a pack mismatch is refused; M1b routes pass on the real region |
| WP6 | Measurements, screenshots, records, M3 proposal | Budgets held; ledger and evidence updated |

## 5. Risks

| Risk | Mitigation |
|---|---|
| GLO-30 commercial wording unclear | WP0 licence review before any download; stop and report if not commercial-safe |
| Geoid licence | Same; a commercial-safe alternative is chosen or the owner decides |
| Steep real slopes reveal collision or character limits not seen on synthetic ground | M1b routes rerun on the region; findings recorded, not patched in protected systems |
| A 600 m view radius looks wrong in a real valley | Decision M2-D3; measure before proposing |
| Bake determinism across machines | Integer outputs; floating-point steps confined to the bake and pinned by hashes (T-14) |

## 6. Owner decisions needed (recommendation first)

| ID | Question | Recommendation |
|---|---|---|
| M2-D1 | Region and extent | Loweswater 2 × 2 km (D-06) |
| M2-D2 | Approve each dataset download once its file, source, size and licence are listed (WP0) | Yes, after the licence review |
| M2-D3 | Far terrain: keep the 600 m radius in M2, or add a coarse distant-terrain ring | Keep 600 m in M2; propose a measured far-field LOD as a separate package once the real valley is visible |
| M2-D4 | Hardware evidence on a GTX 1660 / RTX 3050 class machine (D-15) | Needed before any performance claim for those targets; M2 reports RTX 3070 figures only |

## 7. What M1b measured that shapes M2

| M1b finding | Consequence for M2 |
|---|---|
| Per tile: mesh build 9 ms, render data + Jolt mesh shape 25 ms (workers); upload 0.4 ms (D3D11) / 1.5 ms (D3D12) | Baked heights must be at least as cheap to read as the synthetic generator: the pack is read per sample on worker threads; WP5 measures tile build time with the pack against these figures |
| Edit visible + collidable p95 82–84 ms; the 24 ms mesh-shape build is the largest part | Acceptable for M2; if real slopes need larger brushes, the measured heightfield build (0.57 ms) is not a drop-in (6.5 cm error, overlaps), so any faster collision path is a separate measured proposal |
| ~100 tiles resident, ~120 MB GPU, process commit 410–555 MB, stable over 24 long jumps | Budget baseline for WP6 |
| 600 m view radius is visibly short on open hills | Decision M2-D3 stays: measure in the real valley before proposing a far-terrain ring |
| Vertical rays exactly through a mesh vertex can miss (Jolt) | Validation probes (WP5) sample a few millimetres from vertices, as the M1b checks do |
| Pre-existing engine defects P-007 (intermittent crash, atomic replace) and P-008 (per-second hitch) | Not in M2's scope; WorldForge mode avoids P-008; P-007 needs owner approval |
| The single flat local frame tilts against gravity with distance (≈1° at 100 km) | A 2 × 2 km region is well inside it; planet-scale travel needs runtime re-anchoring (contract A3), proposed for a later milestone |

## 8. Terrain realism (owner requirement, 2026-12-11)

The owner found the M1b synthetic terrain uniformly bumpy. M2 must not repeat that by adding uniform noise to real elevation. The design below separates **measured shape**, **reconstructed geometry** and **visual surface detail**, and makes every reconstructed detail depend on where it is.

### 8.1 Three layers, recorded separately

| Layer | Content | Where it lives | Affects walking |
|---|---|---|---|
| Measured | GLO-30 heights corrected to the WGS84 ellipsoid (EGM2008), with canopy removed; the lake surface; drainage derived from these heights | The bake pack (millimetre integers) plus a per-cell "measured / corrected / reconstructed" flag | Yes |
| Reconstructed geometry | Deterministic detail below 30 m whose amplitude and spectrum depend on the terrain class: channel and bank shaping, scree and rock texture at metre scale, gentle field undulation | The bake pack, flagged as reconstructed, with the class and parameters in the manifest | Yes, but only at wavelengths of about 4 m and longer |
| Visual detail | Everything shorter than about 4 m: tussocks, stones, ruts, bark-litter unevenness | Not in geometry. Recorded per class for M3 materials, normal maps and decals | No |

This addresses "every tiny irregularity should not move the character". The geometry band has a lower wavelength limit, and its slope contribution is capped per class. That keeps ground the character can walk on smooth at the scale of a footstep, while the shading can still look rough.

### 8.2 Context-sensitive terrain classes (global inputs only)

Every 30 m cell is classified from data available everywhere on Earth: GLO-30, WorldCover, canopy height, and the derived hydrology. UK data is used only to check the classes.

| Class | Rule (thresholds tuned in WP3/WP4 and recorded) | Reconstructed geometry |
|---|---|---|
| Flat valley floor | Low slope (< ~3°), low height above the nearest drainage | Almost none: long gentle swells only |
| Smooth grassland / gentle rolling | Low to moderate slope and low local relief residual | Low amplitude at long wavelengths (tens of metres); no metre-scale bumps |
| Steep hillside | Slope ~20–35° | Moderate; small steps aligned along the contour (terracettes) where measured statistics support them |
| Rocky slope / exposed rock / scree | Steep slope plus bare or sparse cover (WorldCover 60), or high measured relief | Higher amplitude; scree relaxed towards its angle of repose (~33–37°) by deterministic thermal erosion; outcrop steps |
| Woodland | Canopy > ~3 m or WorldCover tree cover | Ground under trees from the canopy-corrected model; mild amplitude; root and litter detail left to the visual layer |
| Channels and banks | Flow accumulation above a threshold | Channel cut to a width and depth that scale with upstream area, within a fixed depth limit; bank slopes smoothed |
| Lake shore | Adjacent to WorldCover water / the GLO-30 water-body mask | Shore profile graded to the measured lake level; no ripples into the lake bed |
| Wet / marshy ground | WorldCover herbaceous wetland (90), or a high wetness index on low slopes | Very smooth, slightly hummocky at long wavelengths |
| Construction-suitable (analysis only) | Low slope, not wet, not in a channel or flood zone, stable ground | **No change to the terrain.** A data layer for later gameplay; no plots and no roads are created |

Class boundaries are blended over at least 60 m, so no seams or sudden texture changes appear in the geometry.

### 8.3 Methods investigated, and how each is used

- **Large shape:** smooth (C1-continuous) interpolation of the 30 m grid onto the canonical level-23 lattice, so the 30 m cells do not show as facets or creases. The interpolation is checked against EA LiDAR after both are low-pass filtered to 60 m.
- **Slope, curvature and roughness analysis** on the 30 m model: slope; plan and profile curvature; the terrain ruggedness index; local relief after removing the 90–150 m trend. These are computed in a projected local frame of the region, which is the same frame the canonical lattice gives.
- **Elevation-dependent variation:** only where the data supports it (for example more exposed rock high on the fells), expressed through the classes rather than a direct height rule.
- **Hydrology:** priority-flood depression handling (lakes stay flat at the measured level); D8 and D-infinity flow; flow accumulation; stream extraction; height above the nearest drainage; a topographic wetness index; catchment identifiers. Channels are cut into the reconstructed layer only, and never deeper than a fixed limit relative to the measured shape.
- **Erosion:** no large-scale erosion simulation, which would move the measured landform. Only bounded, deterministic steps in the reconstructed layer: thermal relaxation on scree, and channel and bank shaping.
- **Canopy de-biasing:** GLO-30 is an X-band radar surface model that partly penetrates canopy. The correction subtracts a calibrated fraction of canopy height where canopy exists; the penetration fraction is one global parameter. It is calibrated once against EA DSM − DTM at Holme Wood and recorded. Only the constant comes from UK data; the UK data never enters the outputs.
- **Avoiding repetition:** detail is generated from canonical sample keys, with several frequency bands, random phases, rotation and domain warping. Repetition is checked by autocorrelation over 0.5–2 km: there must be no secondary peaks above a threshold.
- **Avoiding excessive collision geometry:** the reconstructed geometry has the lower wavelength limit and slope cap above. M2 measures the collision mesh triangle count against M1b.
- **Not flattening real relief:** reconstructed detail has zero mean at 30 m scale, so it cannot shift the measured shape. The validation checks that the bake keeps the 60 m low-pass shape of the LiDAR.

### 8.4 Believability checks (WP4, using the validation data)

The question is whether the detail matches nature, not whether there is more of it. For each class, at representative sites, compare the baked terrain with EA LiDAR (with walls, drains and cuttings masked out):
- the root-mean-square slope at 2, 5 and 10 m;
- the residual height spread after a 30 m low-pass filter;
- the power-spectrum slope between 4 and 30 m;
- the walkability measure: the change in slope per metre along walking lines.

Each is reported as a ratio, baked to measured, with a target band per class (initially 0.6–1.5), reviewed with comparison screenshots of a smooth, a rolling and a steep site.

## 9. Water and environment data produced in M2 (no water rendering)

The bake writes analysis layers beside the heights, versioned with the pack:
- the lake outline and surface level (from the GLO-30 water mask and WorldCover, compared with LiDAR water surfaces);
- stream and river centre-lines with upstream area and Strahler order;
- catchment and sub-catchment identifiers;
- channel and bank masks;
- a wetness index and wet-ground mask;
- terrain class;
- canopy height and canopy-corrected ground;
- the construction-suitability mask.

**Still needed later (not M2):**
- water surface rendering, shoreline shading and lake depth (the lake bed is not measured: GLO-30 shows the surface, so lake bathymetry needs a source or a plausible reconstruction);
- flowing-water meshes and flow direction for streams;
- wet-ground materials;
- vegetation placement rules using the canopy and class layers (M3);
- weather and seasonal water levels.

## 10. Playability and delivery additions

- **Launch:** a separate Loweswater world folder and a launch option (`run_worldforge.ps1 -World …` with a Loweswater preset or `-Region loweswater`). The synthetic world and its saves stay independently playable.
- **Routes:**
  - the M1b routes, adapted for the region;
  - plus walking and running on flat, gentle and steep ground; jumping;
  - camera and character jitter measured from the frame trace (vertical acceleration of the feet while walking);
  - editing and restart on real ground.
- **Character controller:** not changed to hide terrain problems. Findings are recorded.
- **Comparison with M1b:** frame time, RAM, VRAM, tile build and upload, collision shape build, and streaming queue depth.
- **Later proposals:** distant-terrain LOD (M2-D3) and an M3 proposal for natural environments, written after the real valley is visible in the game.