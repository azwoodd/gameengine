# Decision register supplement and staged delivery

## Owner direction — confirmed from the conversation

- Continue BobbinMill V1.5; no new engine or wholesale rewrite. Existing engine/authoring pipeline is an asset, not a disposable prototype.
- Manchester/Castlefield paused and protected; no use of modern Manchester or its infrastructure for the new game's world or testing.
- Real natural Earth geography as the intended underlying world, with procedural detail and fictional human history; support fictional seeds as a later optional capability. Do not import modern human infrastructure. The long-term goal is a continuous Earth-sized spherical world, metrically 1:1, locally level, eventually traversable around the globe. See PLANET_REQUIREMENTS.md.
- Player construction is fundamental: unique-shaped buildings, roads, rail and land modifications, persisted through streaming/saves. Not a fixed prefab-slot game. Long-term civilisation growth and player freedom; no final commitment to era or full feature list.
- Preserve completed work; use guard and protected file rules. Human owner signs off visual quality.

## Proposed, not approved

- Overgrown world with fictional remnants, clearing, farming, hunting, ruins, an overgrown rail line and player-built rail cart, as captured by Claude's AGENT_BRIEF. Confirm first-slice gameplay and lore; civilisation building is the long-term identity, not just survival. Small aircraft as a later unlock is desirable, not required in first release.
- Loweswater as first real region, Copernicus 30 m DEM + generated detail, licensed regional sources only. Validate coverage, vertical datum, hydrology and rights; no assumption of pristine pre-human geography. Do not use FABDEM derivatives or LAG-generated game assets absent commercial permission.
- Grounded art direction; one kit, one biome, one short route. Art approval by owner.
- Cube-sphere + WGS84 ECEF/local frames; shared native runtime generator library; SQLite save store; sparse edits and stable IDs; grid building plans with non-rectangular footprints. Research and prototype, then approve; not code commitments yet.
- Single-player first, GTX 1660/RTX 3050 at 1080p 60 fps and 8 GB minimum RAM are working targets, not verified performance. Preserve DX11 and DX12.

## Decisions to resolve without repeating established questions

Ask in dependency order and only when they affect the next milestone. Recommend a default and explain impact. Do not insist on a game title, final lore or final economy before a terrain proof. Do not ask whether Earth should be the primary geography or whether it should be full scale again.

1. Candidate demo region and extent; authorise named, sized, licensed data extracts. Loweswater remains proposed. Fallback synthetic fixture if permission or data is missing.
2. Confirm commercial-safe asset/data policy and budget. Default: no paid assets or downloads without explicit permission; build as potentially commercial from day one.
3. Approve core architectural contracts (canonical addressing, state/cache separation, migration, runtime layer, save technology) on engineering evidence. Agent recommends technical options; owner need not choose a database arbitrarily.
4. Reference images and first biome/asset kit; visual standard, first tech era and ruin origin only when needed to make assets. Default prototype uses one modest kit, not era-specific hardcoding.
5. First playable slice and scope: clearing, gathering, construction, infrastructure; decide hunting/PvE and rail-cart priority when those stages approach. Later tech such as aviation remains deferred.
6. Approve publishing/branch policy, test hardware constraints, and manual asset responsibilities. Game name, later eras, global data service, economy, multiplayer and release scope can wait.

## Milestone ordering (proposal to reconcile with original roadmap)

| Gate | Output | Key acceptance evidence |
|---|---|---|
| M0 Plan | Readiness audit; master plan; 18 system plans (near-term detailed, later scoped); contracts and decisions | Owner approves isolated first scope; data and asset licence plan; no engine/world changes |
| M1a Contracts | On approved isolated branch: synthetic coordinate/edge proof, canonical IDs and edit/storage schema contract | ECEF/local roundtrips, polar/dateline/face neighbour cases, deterministic IDs; no need for full globe rendering; regression baseline on independent fixtures |
| M1b Ground | Walkable 2×2 km candidate from small global-resolution data extract and generated detail | Repeat bake hashes, seam/LOD/collision tests, height/stream comparison with appropriate validation data (quantify tolerance), bounded CPU/RAM; owner walkthrough; no unapproved assets |
| M2 Nature | 250×250 m high-quality reference tile and reproducible surrounding vegetation/materials | Stable IDs, deterministic placement, correct exclusions, visual reference comparisons, foliage/LOD budgets and real DX11/DX12 measurements |
| M3 State | Runtime edit layer, felling, clearing/regrowth, saved deltas | Random edits, unload/reload, restart, crash recovery, cache rebuild, generator pinning, migration preserves edits; local collision/visual consistency |
| M3b Greybox | Gather timber → clear land → construct a basic shelter | Playable short loop with rough assets, player feedback before expensive polish |
| M4 Buildings | Shared plan-to-building generator (irregular grid footprint, floor/room/opening/roof, build stages, repair) | L/U-shaped examples, extensions, collision/access and material counts, preview/undo, save reload; reject invalid plans clearly; no prefab-only restriction |
| M5 Networks | Player roads/paths/rail, junctions, terrain changes; rail cart if approved | Curved/cross-cell routes, grade limits, terrain and vegetation reconciliation, collision, save/reload; no Blender or offline publish required to play |
| M6–7 Playable slice | Selected survival/farming/trading/ruin repair and optional wildlife, integrated user playtest | Short enjoyable loop, owner review, save integrity, frame and memory budgets; prioritise depth over unrelated systems |
| M8 Region expansion | Adjacent geographic regions and frame transitions | Persistent world edits/IDs, cross-border roads, smooth physics, cache and catalogue bounds, rebase tests |
| Later planet | Coarse globe, global data policy, oceans, varied biomes, long-distance traversal | PLANET_REQUIREMENTS staged proofs; full-scale circumnavigation, not merely a flat map that wraps |
| Later game | Industry, NPC settlement growth, abstract economy, additional era kits and optional aircraft | Approved gameplay and resource budgets; persistent shared world entity model |

The M1a proof is deliberately early because global address/identity choices affect every future edit. It is not an excuse to implement planetary rendering first. M3 schema decisions must happen before M1/M2 content IDs are locked. Prototype persistence early if research suggests higher risk. The detailed roadmap is subject to owner approval and measured results.

## Architecture issues the planning agent must explicitly resolve

- No global uniform 125 m grid on a curved Earth: canonical region IDs, edge ownership, shared samples, vegetation exclusion across boundaries, datum and precision.
- `World::set_revision` and existing catalogue are whole-revision paths; runtime layer must have bounded metadata and separate state, not create a revision every time a tree is cut. No 5-minute compiler in play loop.
- Collision/visual/navigation replacement must be an atomic or safely staged coherent transaction; don't expose invisible obstacles or holes during asynchronous rebuild. Cancellation tokens, worker ownership and stale result rejection; rollback and fault injection.
- Deterministic natural sites vs owned entities: stable IDs including region/global anchor; migrations must never silently discard a tombstone or player building. Avoid nearest-site migration as an unreviewed default when ambiguous. Test boundary edits and cache eviction.
- Jittered lattice alone doesn't prove cross-cell species competition or unbiased distribution; use halo/ownership/tie-breaking and seam tests. Heightfields cannot represent arbitrary caves/overhangs; explicit geometry later. Jolt heightfield API limits/sample sizing must be verified, not assumed.
- Terrain data is surface elevation, not pristine ground; modern footprints and reservoirs cannot be reliably removed everywhere. Low-resolution input can't recreate exact 1 m truth. Use LiDAR comparison to assess plausibility, not promise exact reconstruction. Verify licence and attribution for every derivative.
- Player building system must be intuitive and flexible: grid/angle limits for first kit, geometry validation and stable component/room IDs, material costs and stages, no arbitrary full CAD requirement. Avoid promising general structural engineering or every interior initially.
- Art kit and wildlife are real manual-cost risks. Produce a small reference library before expanding; define who creates, licences and approves each asset. Stage complex animal animation after core interaction if necessary.
- Planetary scale, fuel/aviation, hydrology across regions and data distribution are significant deferred work. Coarse global representation and region caches need a product strategy before worldwide gameplay is promised.
