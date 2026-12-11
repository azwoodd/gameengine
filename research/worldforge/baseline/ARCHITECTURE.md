# Proposed architecture: a world that is generated, then owned and developed

Status: **Proposed** (Claude Code, 2026-12-11). Nothing here is agreed or built.
Plan every system from this, and change it where your research shows a better answer.

## 1. Principles

1. **Generate, then own.**
   - Natural layers (terrain detail, vegetation, rocks) are regenerated on demand from seed and inputs.
   - Anything with identity is generated **once** at world creation, then stored as **entities**: ruins, tracks, camps, settlements. A later generator change can never silently alter it.
2. **One set of entity types for everyone.** A building is the same record whether a generator, Studio, the player or an NPC created it. The same goes for roads and rail, fields and clearings.
3. **Authoritative records vs derived caches.** Saves hold records: entities, operations, deltas. Meshes, collision, navigation, masks and instance lists are caches that can be deleted and rebuilt.
4. **One implementation per generator.**
   - Generators needed at play time are written **once in C++** (a shared library); offline tools call that same code.
   - Python `geo_worker` keeps the offline-only work: downloads, reprojection, hydrology, ecology maps.
   - Two implementations of one generator drift apart and break determinism.
5. **Deterministic and versioned.**
   - Seeds come from integer hashes (never `std::hash` or `rand`).
   - Every generator has a major.minor version, and the versions in use are **pinned per region in the save**.
   - Upgrades are explicit and migrated.
6. **Beside, not instead.** The offline revision pipeline (`assetc`, WorldBuilder) stays for authored hero assets and kits. The runtime world layer sits beside it inside `World`.

## 2. Layer stack

| Layer | Content | Source of truth | Regenerated? |
|---|---|---|---|
| L0 Geographic inputs | DEM, bathymetry, rivers and lakes, climate, soil, lithology, potential natural vegetation | Cached dataset extracts with provenance | Immutable per region |
| L1 Baked region fields | Conditioned DEM, flow accumulation, stream network, lakes, slope, curvature, wetness index, insolation, soil depth, ecotope or biome ID | `geo_worker` bake (Python), tiled rasters | Re-bake only on explicit version change |
| L2 Runtime natural detail | Amplified heightfield, material weights, vegetation and rock instances, small streams | Pure function of (L1, seed, versions, field edits) | On demand per cell, cached |
| L3 Initial civilisation | Ruins, camps, overgrown rail and tracks, start area (generated + authored in Studio) | Entities in the **world template** | Generated once, then owned |
| L4 Player and NPC changes | Entities (buildings, network, fields, placed objects) + **field edits** (clearing, terrain ops, paint) + **instance edits** (felled tree, mined rock) | Operation log + snapshots in the save | Never regenerated |
| L5 Derived products | Meshes, collision, lane graph, navmesh tiles, masks, instance buffers | Caches | Always regenerable |

A **new game** = L0–L3 world template + an empty L4.

## 3. Coordinates and planet addressing (decide early, implement at M8)

- **Global address:** a cube-sphere quadtree (S2-style): face 0–5, level, (i, j).
  - A level-9 node is about 20 km across: call it a **region**.
  - Each region has its own **local east-north-up (ENU) frame**: origin on the WGS84 ellipsoid, double precision.
  - Inside a region, keep the existing 125 m cell grid and camera-relative rendering.
- **Geometry is generated in true 3D:** compute ECEF from geodetic coordinates, then convert to region ENU. The ground falls away with curvature naturally (about 7.8 m at 10 km from the origin), with no flat-earth error.
  - Gravity at 10 km tilts by 0.09°: ignore it for gameplay.
  - Heights are sampled from geodetic coordinates, so neighbouring regions match at their borders whatever their frames.
- **Crossing regions:** rebase the physics and render origin with a translation *and* rotation into the neighbour's frame. This extends today's double-precision and camera-relative design.
- **Deferred:**
  - whole-sphere horizon LOD;
  - planet-scale oceans;
  - polar handling;
  - global catalogues;
  - content for every biome.

  "The planet is a coordinate system, not a content promise."

## 4. Region bake (S1, `geo_worker`, offline)

1. **Fetch** only the region's extract. Cloud-optimised GeoTIFF range reads where available (Copernicus DEM is published as COGs); ask Aaron before each download.
2. **Reproject** to the region ENU grid: 2 m for heights near play, 10–30 m for ecology fields.
3. **De-civilise.**
   - Detect and fill reservoirs, quarries and cuttings where datasets flag them (Unknown: availability per region).
   - At 30 m most small human features vanish already.
   - Choose early demo regions without major reservoirs.
4. **Hydrology:**
   - Priority-Flood depression filling with an epsilon gradient (Barnes 2014) to get D8 or D-infinity flow, then flow accumulation.
   - A channel starts where accumulated area × precipitation passes a threshold (tuned per climate).
   - Width w = k·Q^0.5 (hydraulic geometry).
   - Lakes are depressions kept as lakes, checked against lake polygons.
5. **Coarse erosion** at region scale (small grid, offline), then store the **result**: erosion is non-local and must not run per tile at runtime.
6. **Ecology fields:**
   - slope, aspect and insolation;
   - wetness index TWI = ln(a / tan β);
   - climate (temperature, precipitation), soil depth and texture, lithology;
   - potential natural vegetation class;
   - distance to water;
   - → **ecotope ID** plus continuous fields.
7. **Write** tiled rasters with provenance and digests. Use a deterministic bake (byte-identical reruns), matching `geo_worker` practice.

## 5. Runtime terrain (S2, C++)

- **Representation:** one heightfield per 125 m cell.
  - About 1 m near the player (126×126 samples sharing edges with neighbours); 2, 4, 8 and 16 m for distant LODs, with skirts or edge stitching.
  - Each cell's render mesh comes from the CPU through `create_mesh` (it rebuilds in milliseconds). GPU CDLOD (Strugar 2009) is an optimisation for later, if measurements need it.
- **Collision:** a Jolt `HeightFieldShape` per resident cell, with `SetHeights` for edits. Holes use Jolt's no-collision value where tunnels or overhang meshes take over (Inferred; verify).
- **Height function:**
  1. baked L1 height (bicubic);
  2. procedural amplification: noise modulated by slope and roughness, plus a local, chunk-friendly **erosion filter** (Johansen 2026 describes one; implement it from the description);
  3. ordered **terrain operations**: road and rail corridor stamps (computed from network entities), building pads, player dig and raise brushes (int16 cm delta rasters per cell).

  Operations apply in log order, so deleting the entity removes its stamp.
- **Seams:** every sample is a pure function of absolute position and inputs, which is the existing `HeightModel` rule. The test is 0 mm difference on shared edges.

## 6. Ecology and overgrowth (S3, S4)

- **Rules as data:** ecotope → species list, each with a density curve over the fields (wetness, slope, elevation, aspect, soil, distance to water), a footprint radius, a scale range and a succession class. Artists tune the tables.
  - Matches Far Cry 5: forest density follows soil humidity, and species compete (Confirmed via Carrier's write-up).
- **Placement:** density maps → discrete points via an ordered threshold over a global **jittered lattice**, as in Horizon Zero Dawn (density maps dithered into points, Confirmed).
  - Big species first; smaller ones respect exclusion radii.
  - Lattice sites are global, so cells need no shared state at their borders.
- **Stable site ID** = hash64(world seed, layer, species group, generator **major** version, global lattice i, j).
  - A density change only switches a site on or off; it never renumbers the others.
  - That is what lets a felled tree stay felled.
- **Overgrowth on ruins and tracks:** vegetation density is raised by an "abandonment" field around L3 entities. Ivy and moss decals or cards on walls get a density from each entity's `overgrowth` value.
- **Rendering at overgrown density (main performance risk):**
  - build per-cell **static instance buffers** when a cell is generated (not per-frame submission);
  - tree LOD0 < 40 m, LOD1 < 120 m, octahedral **impostors** beyond;
  - grass and undergrowth cards only within about 40–60 m;
  - wind in the vertex shader; alpha-to-coverage with MSAA;
  - only the first two shadow cascades draw foliage.

  Budgets are set and measured in M2 at the 1660-class preset.

## 7. Terrain materials (S5)

- Use a texture array of N layers (DX11 SM5 `Texture2DArray`). Per pixel, take the top 4 weights.
- **Weights from rules:**
  - slope → rock;
  - wetness → mud and moss;
  - height → scree;
  - canopy → leaf litter;
  - masks for clearing, path wear and roads;
  - macro noise.
- Use triplanar mapping above about 45° slope.
- **Keep** the existing 4-layer shader as the fallback.

## 8. World state and persistence (S6)

- **Records:**
  - `Entity {uuid (v7, time-ordered), type, region, bounds, params (JSON or flatbuffer), generator versions used, owner, condition, stage, created_by, schema version}`;
  - `FieldEdit {cell, layer (clearing | terrain | paint), sparse raster delta, op seq}`;
  - `InstanceEdit {site id, kind (felled | mined | moved), time}`.
- **Operation log:** append-only `Op {seq, uuid, type, params, actor, game time, versions}`. Snapshots per region are compacted periodically. Recovery = latest valid snapshot + replay, with checksums per chunk and the existing atomic write + `.bak` pattern.
- **Store:** SQLite is recommended: public domain, a single C file, WAL for crash safety, and an R-tree for "entities in this cell". The alternative is chunked files. **Aaron decides.**
- **Generator upgrades:**
  - pinned versions keep old regions reproducible;
  - on an explicit upgrade, instance edits are re-resolved spatially (nearest site of the same class within 1 m), or turned into clearing-mask edits;
  - report the counts;
  - entities are never dropped: if a parameter is no longer valid, flag it for the player and keep it.
- **Caches** live in a separate, deletable folder keyed by (cell, input digests, versions).
- **Change propagation:** an entity or field edit → the affected cells (bounds + margin) → invalidate their L5 products → regenerate on workers with generation tokens (the streaming spec's pattern) → swap on the main thread. Order: collision first, then visuals, then navigation.

## 9. Clearing and regrowth (S7)

- A clearing layer per touched cell (about 1 m texels) storing `cleared_at` (game day) and kind (cut, ploughed, burned, built, maintained). About 31 KB per 125 m cell before compression, and only for touched cells.
- Vegetation density at a site = base density × **succession(age, species class)**. Grass returns in days, bramble and bracken in weeks, scrub in months, saplings in a year or more (game-time scaled; values set in S7).
- This is computed analytically from timestamps, with **no per-frame simulation**.
- Maintenance (mowing, paths, buildings) resets or freezes the clock. Built footprints are permanent exclusions.
- A felled tree = instance edit + a stump entity + log items. Regrowth at that site follows the same succession rules.

## 10. Buildings, ruins, construction (S9)

**Plan record:**
- a grid origin and rotation;
- per floor, a **wall graph on a 0.5 m grid** (orthogonal, optional 45°);
- openings (wall, offset, type);
- rooms derived from enclosed regions;
- roof sections (gable, hip, lean-to; pitch, overhang);
- material kit;
- **condition** (ruin damage parameters) and **stage**.

**Generator:**
1. Validate: closed walls, minimum room size, reachable doors, stairs, maximum spans. Return reasons, not silent fixes.
2. Build wall slabs with openings cut as rectangles, plus kit trims (frames, doors, sills, quoins, chimneys).
3. Build floors and ceilings from room polygons.
4. Build roofs: rectangle decomposition with gable or hip per section. A straight-skeleton roof (Felkel & Obdržálek 1998) is the later upgrade.
5. Output LODs (full / shell / box with roof), simple collision, and a **bill of materials** from areas and volumes.

**Ruins and repair:**
- ruin = the same plan + damage (missing roof sections, broken walls up to height h, rubble) + overgrowth;
- repair and construction move through stages: `planned → site prepared → foundations → frame → walls → roof → interior → complete`;
- the geometry is generated *per stage*;
- work is in work-hours per stage, done by the player or abstract workers.

**Shared generator:** one generator serves generated ruins, Studio-authored buildings, player designs and (later) NPC builders.

## 11. Networks and the rail cart (S10)

- **Graph:**
  - `Node {id, position}`;
  - `Segment {id, a, b, cubic Bezier, profile, vertical profile samples, condition}`;
  - `Profile {width, surface, shoulders, ditch, kind: path | track | road | rail}`.

  Profiles are era-kit data.
- **Drawing:**
  1. Snap to nodes and segments (splitting a segment makes a T-junction).
  2. Enforce a minimum radius per profile.
  3. Solve the vertical profile under a grade limit (port the ideas of our own `geo_worker/grading.py`).
  4. If the deck is more than about 1.5 m above the ground for longer than a threshold, or the segment crosses water → a small bridge (deck + piers).
  5. Tunnels are deferred.
- **Geometry:**
  - sweep the cross-section along arc length, adaptive to curvature;
  - junction polygons from intersecting the offset edges of neighbouring segments, sorted by angle;
  - terrain corridor stamps;
  - vegetation exclusion and verge material masks.
- **Traffic:** convert segments to `RoadRecord` → existing `LaneGraph::build`.
- **Rail cart:** a kinematic vehicle following the rail spline, with speed physics along the tangent only. That is far simpler than wheeled physics.
- **Overgrown track:** the segment's `condition` holds clear and repair state, and overgrowth density around it comes from the abandonment field.

## 12. Hooks for a living world later (reserve now; don't build)

- A single **world clock** (game time) drives all growth, regrowth, construction and population recovery.
- Every entity has an **owner** (player / NPC faction / none) and optional **inventory**.
- **Population as fields:**
  - wildlife per ecotope as numbers per region;
  - hunting subtracts, recovery is analytic over time;
  - animals materialise near the player from those numbers.
- **NPC state must be computable from schedules at any time t,** so what appears when the player arrives matches the abstract simulation.
- Settlement growth (later) can use **parcels along road frontage** (Cities: Skylines zoning idea) feeding the same building generator.

## 13. Integration points in today's engine

| New piece | Hooks into |
|---|---|
| Dynamic per-cell layer (generated + entity meshes, colliders, instance buffers) | `engine/world/World.*` streaming state machine, beside revision placements |
| Terrain tiles | `World` cell activation; `Renderer::create_mesh`; new `HeightFieldShape` in `engine/physics/Physics.*` |
| Generators (C++ library `engine/forge/` suggested) | Called from world worker threads, and from a CLI for offline tests and bakes |
| World store | Extends `engine/gameplay/Save.*`. The save v1 stays as the player record; world state lives in its own store |
| Roads → traffic | `RoadRecord` adapter → `Traffic`/`Pedestrians` `build()` |
| Region bake | New `geo_worker` modules; the existing manifest, provenance and `guard.py` patterns |
| Studio | Entity editing (place ruins, tracks, clearings) as **operations** in the world template, not as revision placements |

## 14. Storage sense-check (Inferred, to be measured)

- A 2×2 km region at 2 m float16 heights is about 2 MB, and ecology fields about 1 MB. Clearing deltas are only for touched cells.
- Baking every land area on Earth at 30 m would be hundreds of GB. So generate on demand and cache. Never ship a baked planet.

## 15. Decide early vs deferred

**Decide early:**
1. global addressing and region frames;
2. records vs caches;
3. C++ for runtime generators;
4. the stable site-ID scheme;
5. heightfield terrain + overhang meshes;
6. version pinning and migration;
7. save store technology;
8. eras and kits as data;
9. a commercial-safe dataset list;
10. grid-based building plans.

**Deferred:**
- sphere-wide rendering and oceans;
- economy, NPC growth and simulation LOD;
- multiplayer;
- tunnels;
- multi-lane junctions;
- navmesh (until NPCs leave roads);
- GPU-driven placement (until the CPU baseline is measured);
- non-temperate biomes;
- extra eras.

## 16. Complexity to avoid

- Voxel terrain.
- Runtime global erosion.
- Free-form CAD buildings.
- Arbitrary-angle walls in v1.
- Agent-based economy.
- Duplicate Python + C++ generators.
- Routing runtime edits through `assetc`.
- GPU-only techniques without a DX11 fallback.
- Ray tracing as a requirement.
