# S2 — Runtime terrain

Status: Proposed. Detailed now; generator in M1a, runtime in M1b, real inputs in M2, network stamps in M6.

## Purpose and what the player experiences

Continuous ground that looks right near and far, never has cracks or holes, can be walked and driven on, and changes immediately and permanently when the player digs, levels or builds a road.

## First-demo scope vs later

- **M1a:** pure height function on canonical samples; tile mesh generation; synthetic height source; terrain edit deltas; seam and determinism tests (headless).
- **M1b:** tile streaming beside `World`, LOD chain, rendering through `Renderer::create_mesh`, collision, brush edits at runtime.
- **M2:** baked L1 height input, procedural amplification, erosion filter.
- **M6:** corridor stamps from road/rail entities; building pads (M5).
- **Later:** overhang meshes (bridges, tunnels, cliffs), GPU terrain LOD if measurements need it.

## Data model

| Item | Truth or cache |
|---|---|
| Height function H(sample) = base + amplification + ordered stamps + stored deltas | Pure function of inputs (truth = inputs) |
| Base: synthetic (M1) or baked L1 raster (M2+), bicubic | L1 truth |
| Stamps: derived from entities (roads, pads) at generation time | Not stored; deleting the entity removes its stamp |
| Deltas: player digging/raising, int16 centimetres per sample per chunk tile | S6 `field_edits` (truth) |
| Tile mesh per LOD, collision shape | Cache |

Tile = chunk tile at level 16 (S18), 129 × 129 samples. **LOD k** = the ancestor tile at level 16 − k, also 129 × 129 samples, so spacing ≈ 1.2 m × 2^k. Every LOD samples the same height function at its own lattice, so neighbours at the same LOD share edge samples exactly.

## Algorithms

- **Mesh:** sample positions → ECEF (double) → tile-local ENU at the tile centre (float). Normals from central differences of the height function over a one-sample halo computed from the same pure function (no neighbour data needed). Output `MeshData` with one LOD level per tile mesh.
- **Placement:** each tile is drawn as one `DrawInstance` whose transform maps tile-local ENU into the camera-relative simulation frame (existing path; no renderer change in M1b).
- **LOD selection:** quadtree refinement by projected error (`Renderer::lod_distance`), with hysteresis (the `StreamingConfig::lod_hysteresis` idea). Cracks between different LODs hidden by **skirts** in M1b (simplest, robust); edge stitching is a later optimisation.
- **Collision (departure from the baseline):** a Jolt mesh shape from the **same vertices as the LOD 0 render mesh**, built off-thread with the existing thread-safe `PhysicsWorld::build_shape(CollisionData)` (CollisionData already carries vertices and indices: Confirmed). Reasons:
  1. Jolt `HeightFieldShape` requires a regular planar grid; canonical samples are not one;
  2. its heights are quantised per block;
  3. `SetHeights` **clamps** to the original min/max (Confirmed in the vendored header), which breaks digging and raising.
  M1b measures build time and memory for both and records the result here. The heightfield is the fallback only if the mesh shape misses budget.
- **Edits:** brush ops (raise, lower, flatten to height, smooth) become S6 ops. They update the delta rasters of all touched tiles, bump their epochs and enqueue regeneration of LOD 0 (and coarser LODs lazily).
- **Amplification (M2):** noise modulated by slope and roughness fields, plus a local erosion filter implemented from Johansen's 2026 description (not from Shadertoy code; licence). Must remain a pure function of position.

## Integration points

- `engine/forge/terrain/` (`HeightSource.hpp`, `TileMesh.cpp`, `TerrainEdits.cpp`): headless, M1a.
- M1b: new `engine/forge/runtime/TerrainLayer.*` owned by the game when WorldForge mode is on. It uses `Renderer::create_mesh`, `PhysicsWorld::build_shape/add_static/remove`, and a worker queue modelled on `AssetManager` (request IDs, stale rejection, per-frame upload budget). `World` itself is not modified in M1b, beyond possibly one hook to draw the layer.
- `Game` (`engine/gameplay/Game.*`) gets an opt-in path; the legacy revision path is unchanged.

## Persistence

Only deltas (S6). Everything else regenerates.

## Performance budget (proposed; measured)

- LOD 0 tile generation (heights + mesh + normals) ≤ 8 ms on one worker core (synthetic); collision build ≤ 15 ms per tile.
- Render: ≤ 1.5 ms GPU for terrain at 1080p on the 1660-proxy preset.
- Memory: about 1.2 MB per tile mesh (16,641 × 48-byte vertices + indices; can share one index buffer later); target ≤ 64 MB terrain meshes resident.
- Edit to collision ≤ 250 ms p95; edit to visible ≤ 250 ms p95.

## Tests and measurable acceptance

- Bit-identical shared edge samples between neighbouring tiles at the same LOD, including across cube faces (S18 lattice): **0 mm**.
- Skirt coverage check: no gap between LOD k and k+1 along any sampled edge (CPU ray test grid).
- Collision–render agreement: vertical rays on a 0.5 m grid hit within 1 mm of the render surface.
- Determinism: two generations → identical mesh hash.
- Edit locality: an op changes the hashes of exactly the tiles inside its bounds + margin.
- M1b runtime: 10-minute scripted walk/edit route, character never below the surface; telemetry shows zero frames with no collision under the player.

## Manual assets

None for M1. Terrain textures belong to S5.

## Dependencies

S18, S6. Feeds S3, S5, S9, S10.

## Risks

- Mesh-shape rebuild cost while editing quickly → rate-limit rebuilds per tile; measure.
- Skirts visible at grazing angles → stitching later.
- Float determinism between Debug and Release → tests run both; IDs never depend on heights.

## Explicitly out of scope

Voxels, caves, runtime global erosion, GPU tessellation, terrain holes (until tunnels), oceans.
