# WorldForge master plan

Version 0.1, 2026-12-11. Status: **Proposed — awaiting owner review.** Nothing here is approved until it appears as Accepted in [DECISIONS.md](DECISIONS.md).

Inputs: [baseline/](baseline/) (original brief, audit, architecture, research, vision), [handover/](handover/) (planet requirements, execution protocol, decisions supplement), [READINESS_AUDIT.md](READINESS_AUDIT.md). System detail lives in [systems/](systems/).

## 1. What we are building

A single-player game in which the player physically lives in an overgrown world built on Earth's natural geography, without Earth's civilisation. They explore, survive, clear, gather, farm, repair ruins, build unique buildings and lay roads and rail, and their changes persist. Long term, the world is a continuous, Earth-sized, curved globe that feels locally flat and can be circumnavigated.

The product test for every system: **can a generated world be changed during play, and does that change stay?** Persistent editing of generated content is the foundation. Believable vegetation is the identity. Both get proven before anything else is polished.

**Confirmed owner direction** (from the handover): extend BobbinMill V1.5, no new engine; Manchester and Castlefield protected and out of scope; real Earth geography with fictional history; full-scale globe as a long-term contract; player construction is fundamental; owner signs off visual quality.

**Not yet decided** are era, lore, final art style, game name, PvE scope, asset sourcing and budget. D-19 selects Loweswater. D-07 requires commercial-safe inputs.

## 2. Architecture contracts (decide early)

These shape every ID and file written from M1 on. Changing them later means migrating saves, so they are fixed first. Each is detailed in the system plan named.

| # | Contract | Proposal | Where |
|---|---|---|---|
| A1 | Canonical addressing | WGS84 ellipsoid; geodetic ↔ ECEF in double; cube-sphere quadtree tiles (face 0–5, level, i, j) with a tangent warp; a 64-bit tile key | [S18](systems/S18-planet-addressing.md) |
| A2 | Runtime chunk | **A canonical tile at one fixed level (proposed level 16, about 150 m)** is the unit of terrain, vegetation, edits and streaming for the WorldForge layer. The legacy 125 m `World` grid stays for revision content | S18, S2 |
| A3 | Positions in saves | Entities store a canonical anchor (tile key + ECEF double position + orientation). The runtime simulation frame is local ENU around an anchor that **can be re-anchored**. Region frames are not a storage concept | S18, S6 |
| A4 | Records vs caches | Saves hold records (entities, operation log, field edits, instance edits). Meshes, collision, masks, instance buffers and navigation are deletable caches keyed by inputs and versions | S6 |
| A5 | Stable identity | Natural sites: `hash64(world seed, layer, species group, generator major, tile key, site index)`. Owned entities: UUIDv7. No `std::hash`, `rand` or iteration-order dependence | S3, S6 |
| A6 | Version pinning | Each generator has major.minor versions. Majors are pinned per world (later per region) in the store. Upgrades are explicit, reported and reversible from a backup | S6 |
| A7 | Generators in C++ once | Runtime generators live in a new `engine/forge/` library; offline tools call the same code. Python `tools/worldforge_bake` handles offline WorldForge processing under D-19 | S1, S2 |
| A8 | Terrain | Heightfield on the canonical tile lattice, rendered from CPU meshes; explicit meshes for bridges, tunnels and overhangs later. No voxels | S2 |
| A9 | Save store | SQLite (public domain, single C file, WAL, R-tree), behind a small store interface | S6 |
| A10 | Eras and kits as data | Era = data bundle (materials, kits, recipes, technology rules). One era implemented | S9 |
| A11 | Commercial-safe data | Only datasets whose licence allows commercial derivative use go into the game pipeline; anything else is validation-only and quarantined | S1, [ASSET_PROVENANCE.md](ASSET_PROVENANCE.md) |
| A12 | Building plans | Grid-snapped plans (0.5 m, orthogonal plus 45°) with irregular footprints from grid cells; one generator for ruins, player, worker and NPC buildings | S9 |

### Where I depart from the earlier proposals (and why)

1. **Canonical tiles instead of a regional 125 m grid (A2).** A 125 m square grid cannot cover a sphere: every region would need clipping and edge-ownership rules, and a cell key from one region frame is not globally unique (raised in DECISIONS_AND_MILESTONES). Using a fixed quadtree level as the chunk gives globally unique keys, deterministic neighbours (including across cube faces) and shared edge samples by construction. The cost: tiles are not exactly square or exactly 125 m. Size spread at level 16 is measured in M1a, not assumed.
2. **Terrain collision from the tile's own triangle mesh, not `HeightFieldShape` (S2).** Jolt's heightfield is a regular planar grid. Canonical tile samples are not a regular grid in any one planar frame. The heightfield also quantises heights (8 bits per block by default) and **clamps `SetHeights` edits to the original min/max** (Confirmed in the vendored source), which conflicts with digging and raising terrain. A `MeshShape` built from the same vertices as the render mesh is exact, seamless with neighbours and already supported by `PhysicsWorld::build_shape`. M1b measures build time and memory of both; the heightfield stays as the fallback if the mesh shape misses budgets.
3. **Canonical anchors instead of region frames as storage (A3).** If records store region-frame coordinates, crossing or re-cutting regions becomes a data migration. With canonical anchors, crossing a region boundary is only a runtime re-anchor (translation plus rotation of the simulation frame). That turns M8 into an engine task rather than a save-format change.
4. **Synthetic-first first milestone.** The earlier plans put a real 2×2 km region bake first. That needs a data-download approval, licence checks and S1 tooling before any engine contract is tested. M1 proves the contracts, runtime terrain layer and persistence on deterministic synthetic terrain, with no downloads and no assets. The real region becomes M2, built on contracts that already pass tests.
5. **Persistence in M1, not M3.** The edit log, store and replay are in M1 at the smallest scale (terrain brush edits). IDs and edit rules shape every generator after that; the supplement already warns that M3 schema decisions must precede M1/M2 content IDs.
6. **Trees from a procedural generator tool, not hand-modelled or bought packs (proposal, owner decides).** Modelling a forest library by hand is the largest manual risk after animals. A parametric tree generator (trunk/branch graph, leaf cards, LODs, impostors) is software, which AI does reliably. The owner supplies or approves bark and leaf textures (CC0 sources exist) and the look. See S4 and decision D-11.

## 3. Layer stack

Unchanged from [baseline/ARCHITECTURE.md](baseline/ARCHITECTURE.md) §2, with A2/A3 applied:

| Layer | Content | Truth | Regenerated? |
|---|---|---|---|
| L0 | Dataset extracts (DEM, hydrology, climate, soil) | Cached extracts + provenance | Never |
| L1 | Baked region fields (conditioned DEM, flow, wetness, ecotope) | WorldForge offline bake, tiled on canonical tiles | Only on explicit version change |
| L2 | Runtime natural detail (amplified height, materials, vegetation, rocks) | Pure function of L1, seed, pinned versions, field edits | On demand per tile, cached |
| L3 | Initial civilisation (ruins, tracks, camps, start area) | Entities in the world template | Generated once, then owned |
| L4 | Player and NPC changes | Operation log + snapshots | Never |
| L5 | Derived products (meshes, collision, masks, instances, navigation) | Caches | Always |

## 4. Milestones

Each milestone: isolated branch/worktree, separate WorldForge world, cache and save directories, tests first, guarded heavy work, ledger entry, owner gate at the end. Manchester and Castlefield are never inputs.

```mermaid
flowchart LR
  M0[M0 Plan] --> M1a[M1a Contracts headless]
  M1a --> M1b[M1b Runtime terrain + edits]
  M1b --> M2[M2 Real ground bake]
  M2 --> M3[M3 Nature reference tile]
  M3 --> M4[M4 Clearing, felling, regrowth + greybox loop]
  M4 --> M5[M5 Buildings and ruins]
  M4 --> M6[M6 Paths, roads, rail]
  M5 --> M7[M7 Survival slice]
  M6 --> M7
  M7 --> M8[M8 Integrated playtest]
  M8 --> M9[M9 Second region + crossing]
  M9 --> L[Later: globe LOD, oceans, NPC growth, eras, aircraft]
```

| ID | Result | Measurable acceptance (proposed; finalised when the milestone is approved) | Owner input |
|---|---|---|---|
| **M0** | This plan, 18 system plans, contracts, ledgers | Owner approves M1a scope | Review |
| **M1a** | `engine/forge/` library and `forge_tests`: geodesy, tiles, IDs, synthetic heights, tile mesh, world store v0 with terrain-edit log. Headless only | Geodetic↔ECEF↔ENU round trip ≤ 1 mm over 10,000 seeded points incl. poles and dateline; all 24 cube-face edge cases pass neighbour and shared-sample tests (bit-identical shared edge samples); golden ID hashes fixed; two runs give identical tile and store hashes; 1,000 random edit ops → close → reopen → identical state hash; injected crash mid-commit recovers the last commit; existing CTest and Python suite show no new failures against the known-failure list | Approve SQLite vendoring (download ~3 MB, details at request time) |
| **M1b** | Opt-in WorldForge mode in `BobbinMill.exe`: synthetic world streams canonical terrain tiles (render + collision), the character walks it, a terrain brush edits it, edits persist | 10-minute scripted walk/edit route: character never below terrain; CPU seam check 0 mm; edit-to-collision p95 and edit-to-visible p95 measured (target ≤ 250 ms); restart reproduces state hash; DX11 and DX12 both run the route; existing benchmark route on the legacy synthetic world unchanged within noise; p95 frame time and process RAM recorded at the 1660-proxy preset | Walk it; confirm it feels right |
| **M2** | Real ground: Loweswater (if approved) 2×2 km baked from GLO-30 + hydrology + procedural detail, streaming in M1b's layer | Two bakes byte-identical; ≥ 60 m low-pass height RMSE against EA 1 m LiDAR reported (target ≤ 4 m, validation only); generated stream network vs mapped streams reported (target ≥ 90% of length within 30 m); canopy de-bias measured under Holme Wood; frame and RAM budgets held | Approve region, extent and each download |
| **M3** | Nature: 250×250 m reference tile and surroundings — ecology rules, trees, shrubs, undergrowth, grass, rocks, terrain materials > 4 layers | Placement deterministic (hash) and stable IDs survive density edits; seam test of vegetation across tile edges (no duplicate/missing sites); p95 frame ≤ 16.7 ms on the 1660-proxy preset at agreed density; owner approves against agreed reference photos | Reference photos; approve tree approach and textures; visual approval |
| **M4** | Felling, clearing, regrowth over game time, gathering wood and fibre, plus a greybox gather → clear → shelter loop | Felled tree stays felled after unload, reload and restart; regrowth follows the S7 timeline in accelerated tests; generator minor bump loses no edit; 15-minute greybox loop runs scripted without errors; owner plays it | Play the greybox; say whether the loop is worth polishing |
| **M5** | Building generator v1: irregular grid footprints, floors, openings, roofs, stages, ruins and repair, one kit | Invalid plans rejected with reasons; every generated building closed (watertight check) with collision; L- and U-shaped examples; extensions and demolition persist; material bill matches geometry | One kit of modular parts (or approval of procedural kit); visual approval |
| **M6** | Paths, tracks, roads, rail: drawing, junctions, grade limits, terrain corridors, vegetation exclusion, overgrown line, rail cart | Grade limits enforced; 0 terrain gaps at road edges (CPU check); cross-tile routes; persistence; traffic `RoadRecord` adapter works; cart runs end to end | Profiles and look approval |
| **M7** | Survival slice: needs, items, crafting, one farm plot, one prey and one predator (if approved), trader camp | 30-minute scripted loop without errors; save integrity; budgets | Gameplay decisions; animal assets |
| **M8** | Integrated demo and owner playtest | 30–60 minute owner session; notes recorded; regression green | Playtest |
| **M9** | Second region and crossing | Travel across and back: identical entity IDs and canonical positions, no seam or physics jump, no duplicate or lost edits, bounded memory | Approve second region data |
| Later | Coarse globe, oceans, long-distance travel, NPC growth, eras, aircraft | PLANET_REQUIREMENTS staged proofs | Product decisions |

Ordering rationale:
- M1 before real data: contracts first, no approvals needed (§2.4).
- M3 (nature) before M4 (felling): felling needs vegetation with stable IDs, and vegetation is the largest performance risk, so it is measured early.
- The greybox loop sits in M4, right after the first persistent verbs exist, so the "is it fun?" risk is tested before buildings and roads get polish.
- M5 and M6 are independent of each other (both depend on M4's edit machinery) and can be ordered by owner preference.

## 5. Dependency map (systems)

```mermaid
flowchart TD
  S18[S18 Addressing] --> S6[S6 State and persistence]
  S18 --> S2[S2 Runtime terrain]
  S18 --> S1[S1 Region data]
  S1 --> S2
  S6 --> S2
  S2 --> S5[S5 Terrain materials]
  S1 --> S3[S3 Ecology and overgrowth]
  S2 --> S3
  S6 --> S3
  S3 --> S4[S4 Nature rendering]
  S5 --> S4
  S3 --> S7[S7 Clearing and regrowth]
  S6 --> S7
  S7 --> S8[S8 Items and crafting]
  S8 --> S9[S9 Buildings and ruins]
  S2 --> S9
  S2 --> S10[S10 Networks]
  S7 --> S10
  S7 --> S11[S11 Farming]
  S8 --> S11
  S3 --> S12[S12 Wildlife]
  S13[S13 Survival, time, weather] --> S11
  S8 --> S14[S14 Camps and traders]
  S6 --> S15[S15 Start-world authoring]
  S9 --> S15
  S16[S16 Light, atmosphere, water] --> S4
  S17[S17 Tests and tooling] -.-> S2
  S17 -.-> S4
```

S13's world clock is needed from M4 (regrowth), but only as a single game-time value; the rest of S13 lands in M7.

## 6. Who does what

| Work | Agent (AI) | Owner (Aaron) |
|---|---|---|
| Engine and tool code, generators, tests, measurement, documentation, commits | Yes | Reviews at gates |
| Data acquisition | Prepares exact request (file, source, size, licence) | Approves each download |
| Licence review | Summarises terms with sources | Decides commercial policy |
| Tree and plant geometry | Procedural tree/plant generator, LODs, impostors (if D-11 accepted) | Approves look; supplies or approves bark/leaf textures |
| Terrain materials | Material rules, shader layers | Chooses or approves texture sets (CC0 or own); visual approval |
| Building kit | Generator, kit specification (dimensions, sockets, naming) | Models or approves kit parts in Blender (windows, doors, trims, roof tiles) |
| Characters and animals | Animation integration, behaviour | Sourcing decision; animal meshes and animation are the largest manual risk |
| Starting world | Tools (Studio entity editing) | Authors the start area |
| Visual quality | Fixed camera routes, screenshot sets, metrics | **Sole approver** |
| Game design | Options with recommendations | Decides |

## 7. Manual asset list (first demo)

| Asset | Needed by | Proposed source | Maker |
|---|---|---|---|
| Terrain texture sets (grass, soil, rock, scree, mud, moss, leaf litter, gravel): 8–10 PBR sets | M3 | CC0 (ambientCG, Poly Haven) or owner-made | Owner approves; agent integrates |
| Bark (3–4) and leaf/needle atlases (6–8 species) | M3 | CC0 scans or owner photos processed | Owner approves |
| Rocks and boulders (6–10) | M3 | Procedural or CC0 scans | Agent / owner approves |
| Ground cover cards (grass, bracken, bramble, ferns, flowers) | M3 | Atlases from CC0 sources or owner photos | Owner approves |
| Building kit (~30–40 parts: walls, frames, doors, windows, trims, roof pieces, chimney) | M5 | Owner modelling in Blender to an agent-written spec | Owner |
| Rail and track parts (rail profile, sleepers, cart) | M6 | Mostly procedural; cart modelled | Owner (cart) |
| Player tools (axe, saw, hoe, hammer) | M4/M7 | Modelled | Owner |
| Animals (prey, predator) with animation | M7 | Biggest risk: licensed pack or commission | Owner decision (D-05) |
| Player character | M1b+ | Existing BobbinMill character | Existing |

Every asset is entered in [ASSET_PROVENANCE.md](ASSET_PROVENANCE.md) before use.

## 8. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Machine memory: 16 GB shared with the owner's apps; builds already blocked by the guard | Slow iteration | Build with ~7 GiB available; incremental builds; small new libraries and test targets; P-001/P-002 diagnostics |
| Vegetation density on a GTX 1660 | Identity of the game | Measure in M3 with per-tile static instance buffers, impostors and strict foliage-shadow budgets; density is a tunable, approved number |
| 30 m DEM looks smooth up close | Believability | Procedural amplification + erosion filter; validate against LiDAR; choose demo extents with that in mind |
| DSM canopy bias (GLO-30 includes trees) | Wrong ground under woods | Canopy mask de-bias, LiDAR comparison (S1) |
| Floating-point determinism across compilers | Hash tests and stable sites | Integer hashing for IDs; fixed `/fp:precise`; golden hashes per platform; never key identity on float results |
| Asynchronous collision rebuild exposing holes | Falling through the world | Old collision stays until new is ready; swap collision before visuals; stale-result rejection; fall-through route tests |
| Manual art throughput (one owner) | Schedule | Procedural generators where possible; small kits; one biome; batch approvals |
| Animals | Asset cost | Defer to M7; owner decides licensed pack vs commission vs no animals in the first slice |
| Scope creep from the planet goal | Nothing ships | Planet is a coordinate contract (M1a) and later staged proofs; no globe rendering before M9 |
| Data licences (commercial) | Legal | Licence register; validation-only quarantine (FABDEM, LiDAR, OSM); read the full Copernicus licence before release |
| Fun not proven until late | Product | Greybox loop in M4 |
| Copernicus maintenance stated "until 2026" in one catalogue | Data availability | Cache approved extracts with provenance; never depend on a live API at runtime |

## 9. Owner decisions and when they are needed

Full list with recommendations: [DECISIONS.md](DECISIONS.md) §Open. Asked one at a time, in this order:

1. **Approve M1a** (now). Includes the branch/worktree name, data-folder location and SQLite vendoring.
2. Push policy for the WorldForge branch (before the first M1a commit is pushed).
3. Loweswater and bounded downloads approved under D-19 and D-20. Further inputs need separate approval.
4. Commercial intent and asset budget (before M3 assets).
5. Tree approach (procedural generator vs packs) and reference photos (before M3).
6. Lore and ruin era (before M5 kit modelling).
7. PvE scope and animal sourcing (before M7).
8. Game name: whenever convenient; nothing depends on it.

## 10. Work packages (not session estimates)

Usage limits are unknown, so this lists bounded work packages rather than session counts (EXECUTION_PROTOCOL). One package = one coherent, committed, tested unit.

| Milestone | Packages |
|---|---|
| M1a | WP1 forge library skeleton + CTest target; WP2 geodesy + tests; WP3 cube-sphere tiles + neighbours + tests; WP4 hashing/IDs + golden tests; WP5 synthetic height + tile mesh + seam tests; WP6 store v0 (SQLite) + op log + replay + crash tests; WP7 measurements, ledger, handoff |
| M1b | WP1 tile streaming layer + job queue; WP2 render integration; WP3 collision (MeshShape, heightfield comparison); WP4 opt-in mode + synthetic world dir; WP5 terrain brush + persistence; WP6 route tests, measurements, screenshots |
| M2 | WP1 region bake skeleton in `tools/worldforge_bake`; WP2 GLO-30 extract + geoid + reprojection to tiles; WP3 hydrology; WP4 canopy de-bias + amplification; WP5 LiDAR/stream validation; WP6 runtime integration + measurements |
| M3+ | Planned in detail when M2 closes |

## 11. Out of scope until approved

Planet rendering, oceans, aircraft, multiplayer, NPC economy, multiple eras, multiple biomes, navmesh, GPU-driven placement, tunnels, multi-lane junctions, any change to Manchester/Castlefield worlds or launchers, any change to existing engine behaviour outside opt-in WorldForge paths.
