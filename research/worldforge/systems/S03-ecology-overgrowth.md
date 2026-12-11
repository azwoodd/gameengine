# S3 — Ecology and overgrowth generation

Status: Proposed. Detailed now; implemented in M3. IDs are fixed by the S18/S6 contracts in M1a.

## Purpose and what the player experiences

Vegetation that belongs where it grows: alder and willow by becks, oak and birch on the slopes, bracken and bramble over abandoned ground, moss on north faces and ruins. The world reads as nature reclaiming land, and every tree the player fells stays felled.

## First-demo scope vs later

- **M3:** one temperate biome (Lake District uplands/valley), 6–8 tree species, 6–10 shrub and ground-cover types, grass as a density field, rocks. Deterministic placement with stable site IDs; abandonment field around L3 entities.
- **M4:** succession classes feed regrowth (S7).
- **Later:** more biomes, seasonal state, species competition models beyond priority/exclusion.

## Data model

| Item | Truth or cache |
|---|---|
| Species table (JSON, versioned): ecotope → species; density curves over fields (wetness, slope, elevation, aspect, soil, distance to water, abandonment); footprint radius; scale range; succession class; harvest yield (S8) | Data (truth, versioned with the generator) |
| Site lattice per layer (trees, shrubs, rocks): jittered points in canonical tile parameter space at a fixed spacing per layer | Pure function |
| Site ID = `hash64(world seed, layer, species group, generator major, tile key, site index)` | Pure function (S18 hashing) |
| Accepted sites with species, transform | Cache |
| Instance edits (felled, harvested) | S6 truth |
| Grass/undergrowth cards near the player | Cache, regenerated; removed through the clearing mask (S7), never per-blade identity |

## Algorithms

1. **Density maps** from L1 fields and rules (Far Cry 5's artist-tuned, field-driven densities; Horizon Zero Dawn's density maps dithered into points — both Confirmed in RESEARCH.md).
2. **Dithering:** each lattice site has a deterministic value r = hash01(site ID). The site is active for species s if r falls in s's interval of the cumulative density at that position. A density change only flips sites on or off; **it never renumbers others**.
3. **Competition:** larger classes first (trees → shrubs → rocks → cover). A smaller site is rejected if inside an accepted larger site's exclusion radius. Ties broken by the hash.
4. **Tile borders:** each tile evaluates the sites of the higher classes in a halo around itself (the halo width = the largest exclusion radius) using the same pure function, so neighbouring tiles agree without shared state (addresses the supplement's concern about lattices at borders).
5. **Abandonment field:** distance-based falloff around L3 entities (ruins, old track) raising bramble, scrub and sapling density; ivy and moss intensity on entity surfaces from each entity's `overgrowth` value.
6. **Instance edits** remove sites by ID before rendering and collision.

## Integration points

- `engine/forge/ecology/` (C++; one implementation for runtime and offline checks).
- Fields from S1 bakes; heights and normals from S2's height function.
- Output to S4 (instance sets) and collision for trunks (capsules via `PhysicsWorld::add_static`).

## Persistence

Only instance edits (S6) and the pinned generator version. Species-table changes within a major version must not invalidate site IDs (only on/off changes allowed); anything else is a major bump with the S6 upgrade rules.

## Performance budget (proposed)

Per tile (≈ 150 m) site evaluation ≤ 10 ms on one worker for trees + shrubs + rocks, including the halo; grass cards generated within 40–60 m only.

## Tests and measurable acceptance (M3)

- Determinism: identical site lists and hashes across runs.
- Border test: union of sites from adjacent tiles has no duplicates and no gaps (compared with a single-pass evaluation over the combined area).
- ID stability: increasing a species' density changes only the active flags of existing IDs; no existing active ID changes position or species.
- Statistics: realised density within ±10% of target over 1 km² of uniform fields.
- Instance edits remove exactly the edited sites.
- Owner visual approval against reference photos (S17 gate).

## Manual assets

Tree, shrub and cover assets come from S4 (procedural generator or approved sources). The species table values are tuned with the owner.

## Dependencies

S18, S6, S1 (fields), S2 (heights). Feeds S4, S7, S8, S12.

## Risks

- Uniform-looking forests → clustering via low-frequency noise in density, and species groups; owner reviews.
- Too many sites per tile → lattice spacing and budgets are data.

## Explicitly out of scope

Simulated growth over years in real time, seed dispersal simulation, per-blade grass identity.
