# S1 — Region data pipeline (`tools/worldforge_bake`)

Status: M2 in progress. D-19 and D-20 govern scope. Historical design suggestions below defer to M2_PROPOSAL and M2_DATA_REQUEST.

## Purpose and what the player experiences

Real Earth landforms (valleys, fells, lakes, becks) under a world with no modern civilisation. The player feels the land is real without it being a copy of the present day.

## First-demo scope vs later

- **M2:** one region (proposed Loweswater, 2 × 2 km play area plus a margin) from global-resolution inputs: GLO-30 heights, geoid, hydrology computed from the DEM, a canopy de-bias, ecology fields at 10–30 m. Validation against EA 1 m LiDAR and mapped rivers (validation only).
- **Later:** more regions on demand, climate/soil/lithology layers in full, fictional-seed generation, distribution policy (bundled coarse data plus region extracts).

## Data model

| Layer | Content | Truth or cache |
|---|---|---|
| L0 extracts | DEM window, geoid grid window, validation data | Truth (immutable, digested, provenance recorded) |
| L1 fields, tiled on canonical tiles (level 12 ≈ 2.4 km tiles, 10–30 m samples) | Conditioned orthometric→ellipsoidal height, flow accumulation, stream network, lakes, slope, aspect, wetness index, insolation, soil depth class, ecotope ID | Truth for the runtime (re-baked only on explicit version change) |
| Bake manifest | Inputs, digests, versions, commands | Truth |

## Algorithms

1. **Extract** only the window needed. GLO-30 is already a latitude/longitude grid, so sampling it at canonical sample latitudes/longitudes needs **no projection library** (bicubic in lat/lon). Cloud-optimised range reads where approved.
2. **Vertical datum:** GLO-30 is relative to EGM2008 (Confirmed, READINESS_AUDIT §8). Convert with h = H + N using a small geoid grid window (source and licence to confirm in the M2 data request; across 2 km N varies by centimetres).
3. **Canopy de-bias:** GLO-30 is a surface model. Estimate canopy from a tree-cover mask (ESA WorldCover 10 m, CC BY 4.0, as a *mask only*) and subtract a calibrated canopy height, then smooth. Calibrate and measure against EA LiDAR DTM under Holme Wood (validation-only data).
4. **De-civilise:** at 30 m most human imprints vanish; reservoirs and cuttings are handled only where flagged. Choose demo extents without major reservoirs (Loweswater is a natural lake).
5. **Hydrology:** Priority-Flood depression filling with epsilon (Barnes, Lehman & Mulla 2014), D8 flow directions (D-infinity later if needed), flow accumulation; channel initiation at area × precipitation threshold; width w = k·Q^0.5. Lakes are depressions kept as lakes, checked against lake polygons.
6. **Ecology fields:** slope, aspect, insolation, TWI = ln(a / tan β), distance to water, soil/climate class (coarse) → ecotope ID + continuous fields for S3.
7. **Write** tiles with provenance and SHA-256 digests; byte-identical reruns (fixed ordering, no timestamps in payloads), following existing `geo_worker` practice (`provenance.py`, manifests).
8. **Geodesy** comes from the one C++ implementation (S18) via a small `forge_cli` that lists sample coordinates for a tile, so Python and C++ never disagree on where a sample is (A7).

## Integration points

- Separate tool `tools/worldforge_bake/` (D-19), reusing `provenance.py`, `deps.py` style and manifest patterns. Existing modules are not modified.
- `forge_cli` (C++ tool from `engine/forge/`) for sample coordinates and tile keys.
- Output to the WorldForge data directory (D-02), never under the Manchester work folders.
- Python dependencies: prefer the standard library + NumPy (if already present; to verify in M2). GDAL/rasterio are not required by this design. Any new dependency needs a licence review.

## Persistence

L1 bake digests are pinned in the world template (S6). A re-bake never changes an existing world unless the owner explicitly upgrades it.

## Performance budget

A 2 × 2 km region bake (plus margin) ≤ 10 minutes under the guard on this machine, resumable per tile, peak memory ≤ 2 GiB (proposed; measured).

## Tests and measurable acceptance (M2)

- Two bakes → byte-identical outputs and manifest.
- Low-pass (≥ 60 m) height RMSE against EA LiDAR DTM reported; target ≤ 4 m (validation, not a promise of exactness).
- Canopy de-bias: mean height error under mapped woodland before vs after, reported.
- Generated streams: share of length within 30 m of mapped streams (OS Open Rivers, validation only); target ≥ 90%.
- No validation-only data reaches game outputs (provenance check in tests).

## Data licence register (game pipeline vs validation only)

| Data | Use | Licence status |
|---|---|---|
| Copernicus GLO-30 | Game pipeline | Free incl. reproduction; source and modified-data notices; full licence to be read before commercial release (D-07) |
| Geoid (EGM2008 grid) | Game pipeline | To confirm at the M2 request |
| ESA WorldCover | Mask for de-biasing | CC BY 4.0 (to re-check at request) |
| HydroSHEDS / HydroLAKES | Validation, maybe game | Licence varies by version; check at request |
| EA LiDAR DTM 1 m, OS Open Rivers | **Validation only** | OGL |
| FABDEM | **Never** (non-commercial) | CC BY-NC-SA |
| OpenStreetMap | **Never** for infrastructure | ODbL |

## Manual assets

None. Owner approves each download.

## Dependencies

S18. Feeds S2, S3, S5, S16 (lakes).

## Risks

- Smooth 30 m terrain up close → amplification (S2) and honest validation.
- Canopy de-bias calibration may be poor in steep woods → fall back to stronger smoothing in masked areas; report.
- Dataset availability (one catalogue says maintained "until 2026") → cache approved extracts with provenance.

## Explicitly out of scope

Global downloads, planet bakes, ocean bathymetry, satellite imagery, any modern infrastructure layer.
