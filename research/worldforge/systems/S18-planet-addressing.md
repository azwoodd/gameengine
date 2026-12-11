# S18 — Planet addressing, frames and canonical identity

Status: Proposed. Detailed now; implemented in M1a (contracts) and M9 (crossing). Owner direction: [PLANET_REQUIREMENTS.md](../handover/PLANET_REQUIREMENTS.md).

## Purpose and what the player experiences

The player never sees this system. They experience a world that is curved at planet scale, flat underfoot, has no map edges, and keeps every change in place however far they travel. Every other system stores positions and IDs through this contract, so it is fixed first.

## First-demo scope vs later

- **M1a:** geodesy, cube-sphere tiles, tile keys, neighbours across faces, canonical sample lattice, ENU simulation frame, ID hashing. Headless tests only.
- **M1b–M8:** one fixed simulation anchor per world (demo areas are under 5 km across).
- **M9:** re-anchoring the simulation frame while moving (region crossing).
- **Later:** coarse globe rendering, horizon LOD, oceans, fast-travel streaming.

## Data model

| Item | Definition |
|---|---|
| Ellipsoid | WGS84: a = 6,378,137.0 m, f = 1/298.257223563. Heights inside the engine are **ellipsoidal** (h). DEM orthometric heights convert with h = H + N (geoid undulation, S1) |
| ECEF | Double precision, metres. The canonical position of everything |
| Cube face | 0..5 = +X, −X, +Y, −Y, +Z, −Z of the ECEF axes (fixed numbering, never changed) |
| Face coordinates | (s, t) ∈ [−1, 1]; warped with u = tan(π/4 · s) so tiles subtend equal angles along each axis (less area distortion than a plain cube) |
| Tile | (face, level, i, j), i, j ∈ [0, 2^level). **Tile key** = 64-bit: face 3 bits, level 5 bits, i 28 bits, j 28 bits (levels 0–28; level 28 ≈ 4 cm) |
| Chunk level | **Level 16** proposed (≈ 153 m along the axis at a face centre; the full spread is measured in M1a and recorded here) |
| Sample lattice | Chunk tiles carry 128 × 128 quads (129 × 129 samples), so samples are the level-23 lattice. A sample's identity is (face, i23, j23). Samples on face edges and corners are **canonicalised to one owner face** (lowest face number containing the point) before computing its position, so both neighbours compute bit-identical coordinates |
| Simulation frame | Local ENU at an **anchor** (a chunk-tile centre): runtime +X east, +Y up, −Z north (matches `engine/core/Math.hpp`). Double positions relative to the anchor; render stays camera-relative as today |
| Persistent anchor | Every owned record stores: chunk tile key + ECEF double position + orientation quaternion in the local ENU of its own position. Never a simulation-frame coordinate |
| L1 bake unit ("region") | A coarser tile (level 9–12) used only to organise offline baked fields. It is **not** a coordinate frame |

## Algorithms (with references)

- Geodetic → ECEF: closed form (standard WGS84 formulas).
- ECEF → geodetic: Bowring's iteration on the parametric latitude, 4 iterations, height from the pole-stable form h = p·cos φ + z·sin φ − a·√(1 − e² sin² φ); explicit pole branch when x = y = 0. (Planned: Heikkinen; changed in M1a for simplicity. Measured error 3.2 nm.)
- ENU basis at (φ, λ): e = (−sin λ, cos λ, 0), n = (−sin φ cos λ, −sin φ sin λ, cos φ), u = (cos φ cos λ, cos φ sin λ, sin φ).
- Cube-sphere tiling with tangent warp: the same idea as Google's S2 cells (quadratic warp) and Outerra's cube faces; implemented from first principles, no S2 dependency. Neighbour lookup across the 12 cube edges folds the overhanging integer cube coordinate onto the adjacent face (no lookup table), verified by tests (the neighbour's neighbour returns the tile; shared edges have exactly two common corners).
- Re-anchoring (M9): new anchor A′; for each live object, p′ = R·(p − Δ), v′ = R·v, q′ = R⊗q, where R rotates A's ENU into A′'s ENU. Jolt bodies are moved with `SetPositionAndRotation` and velocity set; contact caches are allowed to rebuild (one frame). Proposed trigger: player more than 4 km from the anchor; tested in M9.

## Integration points

- New `engine/forge/geo/` (`Geodesy.hpp/.cpp`, `CubeTile.hpp/.cpp`, `Hash.hpp`). No dependency on renderer or physics.
- `engine/core/Math.hpp` axis convention reused, not changed.
- Later: `World`, `Game`, `CameraRig`, physics bodies receive a frame-change callback (M9).

## Persistence

Tile keys, face numbering, warp function, chunk level and lattice resolution are **format constants**, versioned as `addressing v1`. Changing any of them is a save-format major change. Stored once in each world store's `meta` table.

## Performance budget

Point → tile key under 1 µs; neighbour lookup under 100 ns; tile sample positions for one 129 × 129 chunk under 2 ms on one core (proposed; measured in M1a).

## Tests and measurable acceptance (M1a)

1. Geodetic ↔ ECEF ↔ geodetic round trip ≤ 1 mm (position) over 10,000 seeded points: latitude −90..90 including exactly ±90, longitude −180..180 including ±180 and 0, h −500..9,000 m. At the poles the longitude check is skipped (declared singularity).
2. ENU ↔ ECEF round trip ≤ 1 mm within 50 km of the anchor; ENU basis orthonormal to 1e-12.
3. Every face and every edge: neighbour(neighbour(t, d), d⁻¹) = t; the 3 tiles meeting at each of the 8 cube corners agree (only three faces meet at a cube corner; the diagonal step off a corner does not exist and is reported as such).
4. Shared-edge samples between all neighbouring chunk pairs tested (same face and across each of the 12 cube edges): **bit-identical** ECEF doubles.
5. Point in tile: for 10,000 random points, the point lies inside the returned tile's bounds.
6. Tile size table at level 16 (min, max, mean edge length in metres) recorded in this file.
7. Golden 64-bit hashes of fixed inputs (keys and site IDs) identical across Debug and Release builds.

## Manual assets

None.

## Dependencies

None (foundation). S6, S2, S1 and S3 depend on it.

## Risks

- Tangent warp edge cases near cube corners. Mitigation: exhaustive corner tests.
- Float determinism of `tan`/`atan` between compilers. Identity never depends on floats (keys are integers), and positions only need to be bit-identical **within** one build; cross-platform golden values cover the ID functions only.
- Very large Jolt coordinates are not used: physics runs in the anchored frame (values within a few km).

## M1a implementation notes and measurements (2026-12-11)

Code: `engine/forge/geo/` (commits `6558b98`, `aac8e28` on `worldforge/main`). Tests: `tests/forge/test_geo.cpp`, `test_tiles.cpp`.

- **Lattice points are integer cube coordinates** (`CubeInt`): component values in [−2^L, 2^L], one of them ±2^L. The same physical point has the same integers from every face, so its direction is computed without choosing a face and is bit-identical by construction. The owner face (lowest index) is still used for sample keys and edit ownership.
- **Tile of a point = tile of its foot point on the ellipsoid.** Terrain columns rise along the ellipsoid normal, not along the geocentric ray; using the raw ray moved a point 8 km up by ~26 m sideways (a test found this). `tile_at` now drops the point along the normal first.
- Key format: max tile level 27 (i, j < 2^27; sample keys need 2^L inclusive). Level 27 tiles are ~7 cm, so the format is not a limit.

Measured level-16 tile sizes (edge chord between corner points on the ellipsoid, a 257 × 257 grid of tiles per face, all six faces):

| Measure | Value |
|---|---|
| Edge min / max / mean | 107.92 m / 152.87 m / 142.04 m |
| Edge max ÷ min | 1.417 (equal-angle warp; the smallest edges are at face corners) |
| Area min / max | 16,470 m² / 23,370 m² (ratio 1.419) |
| Polar faces (±Z) edge max | 152.62 m (flattening; equatorial faces 152.87 m) |
| Sample spacing (level 23), mean | 1.11 m |

Precision: geodetic round trip max 3.2 nm (10,000 points incl. poles, date line); frame round trip within 10 km 0.65 nm; re-anchoring position/velocity/orientation max 2.8 nm / 2.1e-14 m/s / 4.4e-16; drift after 1,000 successive frames 0.47 nm. float32 local coordinates within 4 km: 0.17 mm max error; float32 ECEF: 0.28 m (why simulation uses local frames).

Not yet measured: the per-call performance budgets above (point → key, neighbour lookup). Test 5 is implemented as "tile centre maps back to its tile at levels 0–20, and height does not change the tile", not as random points against bounds.

## Explicitly out of scope

Globe rendering, horizon LOD, oceans, polar gameplay, gravity variation, re-anchoring before M9, any external geodesy library.
