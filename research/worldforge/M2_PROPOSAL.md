# M2 proposal — real ground (refined after M1b)

**Status: proposal. Not approved; nothing here is implemented, and no data has been downloaded.** It refines the M2 row of [MASTER_PLAN.md](MASTER_PLAN.md) §4 and §10 using what M1b built and measured ([MILESTONE_LEDGER.md](MILESTONE_LEDGER.md) §M1b).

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
