# Planet requirement — owner direction, 2026-12-11

## Product requirement (confirmed direction)

- Long-term playable world is a continuous Earth-sized globe at 1:1 metre scale, based on natural Earth geography; real modern civilisation is not imported. A globe here means an Earth-like curved surface (WGS84 ellipsoid is a recommended implementation, not an approved library choice). At ground level the terrain and controls feel locally level, with ordinary metric dimensions.
- Circumnavigation is a long-term acceptance requirement: a continuous path around the globe can return to the same geographical point without a map-edge teleport, coordinate discontinuity, or loss of persistent changes. Ocean and air traversal are later systems. The first demo is not expected to provide global travel or all biomes.
- Long-term player-built aircraft are desirable (small early aircraft/glider/engine-powered craft if the eventual technology rules allow). This is a future candidate, not an approved implementation milestone, mandatory era choice or promise of seamless flight in the initial release.
- The first Earth region is not Manchester. Loweswater remains proposed. Earth geometry is real-scale, not necessarily an accurate reconstruction of pristine historical Earth; source data and procedural detail are approximate.

## Design contract to establish in M0 (proposed)

1. Define an explicit canonical geographic address, datum and units: latitude/longitude/height; ECEF double-precision conversion; ellipsoidal vs orthometric DEM heights; deterministic handling of longitude wrap and poles. WGS84 ellipsoid plus geoid/vertical datum conversion where needed. Avoid treating degrees as metres.
2. Specify cube-sphere or equivalent hierarchical tile addressing and cross-face neighbours. Choose projection, canonical edge/corner ownership, exact shared sample coordinates and stable region IDs. A fixed 125 m local grid is not a global square grid: regions will need edge clipping/ownership rules and globally stable generation anchors. A cell key from one local frame is not globally unique.
3. Keep region-local east/north/up frames, map to BobbinMill runtime axis conventions explicitly (+X east, +Y up, -Z north), and store world positions/orientations in canonical frames. Translation alone is insufficient; orientation and velocity must be transformed when rebasing, including physics constraints, cameras and transient objects. Store road/building geometry in consistent local frames with a global anchor and stable IDs. Do not accumulate drift by repeatedly converting already-rounded local coordinates.
4. Gravity and local vertical must be coherent throughout a physics bubble. Initially use a validated small local frame; later test smooth frame transitions and local gravity direction. Specify how Jolt broadphase/contact caches, velocities, sleep state and constraints are preserved or safely rebuilt. Do not promise support that is not tested. Curvature on the tangent plane at 10 km is about 7.8 m; local up varies by about 0.09 degrees, so a flat constant-up region is an approximation, not global physics.
5. Terrain hierarchy, coarse ocean coverage and horizon LOD must be separate from local cells. Stream high-quality geometry only where needed. View/velocity-dependent priorities and a bounded lookahead matter much more for aircraft than today's 650 m ground-object streaming radius. Fast traversal must not lead to invisible collision, terrain holes or blocking downloads on the frame thread.
6. Pin natural generator inputs/versions and world-store schema per region, so global tile transitions or source updates cannot move authored or player-owned content. Define deterministic cross-border vegetation exclusion, hydrological drainage and road intersections using shared canonical coordinates and neighbourhood rules. Do not rely on region-local randomness or generation order.
7. Plan data distribution. Do not assume a remote DEM API is free, permanently available, or permitted as a game CDN. Compare bundled coarse global data, region extracts, an optional on-demand cache and a clearly declared deterministic fallback. Decide what happens offline or when a tile is missing. Do not silently change a developed region when data later becomes available. Licence review must include redistribution, derivative notices, caching and data attribution. No full global download now.

## Scale sense-check (illustrative)

- Mean radius about 6,371 km; equatorial circumference about 40,075 km. An ideal 150 km/h continuous flight around the equator takes about 267 hours (~11 days), not counting fuel/stops/weather. Nonstop walking/rail across oceans is not possible without infrastructure.
- At uniform 30 m spacing and 16-bit height samples, the theoretical raw data for 149 million km² of land is ~331 decimal GB, or ~1.13 TB over the full surface. This is a rough lower-level storage illustration, not a measured downloadable product size; compression, geographic sampling, ocean treatment, metadata and other fields change it. 1 m dense height samples over land alone would be ~298 TB raw. Avoid dense whole-world storage.
- A planet is not a promise of uniform content quality. Region-specific ecology, asset libraries and geographical inputs need coverage, testing and human art direction.

## Staged verification (proposed thresholds; approve in plans)

**M0 / M1 foundation (small tests only):** roundtrip geodetic↔ECEF↔local, negative/positive longitudes, poles, dateline, canonical tile neighbour/edge checks, local orientation and metric scale. Test roundtrip error <= 1 mm for representative double positions and a declared tolerance at singularities; no arbitrary longitude expectation exactly at poles. Deterministic shared-edge coordinates across cube faces (same canonical sample ID or an agreed numerical tolerance). Use CPU synthetic fixtures, no planet data required. Do not block the first small regional terrain demo on the complete global renderer.

**M8 region crossing:** two adjacent regions of a separate WorldForge world, different ENU frames, roads/terrain/vegetation across the boundary, an object and building anchored on either side. Travel across and back; verify retained entity IDs, unchanged canonical positions, no visible seam/physics jump, no duplicate or missing edits, and bounded memory. Test under actual rendering and physics as well as headless geometry.

**Later global terrain:** render a coarse globe with all six faces, dateline and poles; demonstrate coarse-to-fine handover and bounded cache. Use synthetic data first, then properly licensed real extracts. Test real-scale elevations, oceans and deterministic fallbacks.

**Later fast traversal:** scripted high-speed flight/camera route across face boundaries and polar/dateline cases, with incremental data loading and controlled network/disk failures. Verify no terrain gaps at playable elevations and no resource runaway. A high-speed debug camera is not proof of completed aircraft gameplay.

**Long-term circumnavigation:** a continuous equatorial route (or other well-defined closed great-circle/geodesic route) over land and water, returning to the same anchor and world state. Test accelerated headless traversal first, then representative real rendered flight sections and continuous end-to-end flight when available. Test save/reload midway and at the origin. Distinguish accelerated test evidence from a real-time flight and from a complete explorable planet.

## Technical references to verify before implementation

- Cesium globe-aware actors and local frame/origin shifting: https://cesium.com/learn/unreal/unreal-placing-objects/ ; https://cesium.com/learn/cesium-unreal/ref-doc/classUCesiumGlobeAnchorComponent.html ; https://cesium.com/learn/cesium-unreal/ref-doc/classUCesiumOriginShiftComponent.html . Checked as public documentation 2026-12-11; reference principles, not a directive to adopt Unreal or copy code.
- Outerra developer introduction (2008): https://outerra.blogspot.com/2008/07/intro.html . Checked 2026-12-11; describes globe terrain from elevation plus fractal detail and cube faces. Study its later publications; do not assume proprietary implementation or assets are available to copy.
- NASA Earth dimensions: https://science.nasa.gov/earth/facts/ . Checked 2026-12-11.
- Existing `ARCHITECTURE.md` §§3, 4, 14 and 15, and `RESEARCH.md` dataset and terrain LOD references. Verify proposed algorithms against current code and licences.
