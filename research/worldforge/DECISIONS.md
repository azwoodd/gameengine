# WorldForge decisions

Every significant decision: ID, date, authority, status, alternatives, rationale, affected files. Open decisions are kept separate from accepted ones. Dates are ISO.

The owner's vault register (`D:\Projects\Aarons Brain\01 Registries\Decision Register.md`, next ID after DEC-2026-0011) is **not written** by agents until the owner authorises it (D-14).

## Accepted (owner direction)

| ID | Date | Decision | Source |
|---|---|---|---|
| A-01 | 2026-12-11 | Extend BobbinMill V1.5; no new engine or wholesale rewrite | DECISIONS_AND_MILESTONES, owner session prompt |
| A-02 | 2026-12-11 | Manchester and Castlefield paused, protected and never used as WorldForge input, test or visual reference | Same |
| A-03 | 2026-12-11 | Real natural Earth geography without modern civilisation; fictional seeds as a later option | Same |
| A-04 | 2026-12-11 | Long-term world is a continuous Earth-sized globe, 1:1, locally level, with true curvature, circumnavigable without an artificial boundary; a contract, not an immediate task. Aircraft are a possible future, not current scope | PLANET_REQUIREMENTS; owner M1a approval |
| A-05 | 2026-12-11 | Player construction (unique buildings, roads, rail, terrain changes) is fundamental and persistent | Same |
| A-06 | 2026-12-11 | Owner is the sole approver of visual quality | Same |
| A-07 | 2026-12-11 | First planning session: planning and documentation only, inside `research/worldforge/`; implementation in a separate branch and worktree. **Supersedes** EXECUTION_PROTOCOL's "docs only to an approved separate location" wording | Owner instruction, 2026-12-11 |
| A-08 | 2026-12-11 | Resource safeguards (`scripts/guard.py` limits, 89% ceilings, one heavy job) are never weakened or bypassed | Owner session prompt |
| A-09 | 2026-12-11 | No era, art style or full feature list committed yet | Owner session prompt |
| D-01 | 2026-12-11 | **M1a approved** as scoped in [M1A_PROPOSAL.md](M1A_PROPOSAL.md) | Owner M1a approval |
| D-02 | 2026-12-11 | Branch `worldforge/main`; worktree `C:\Users\Work\.codex\worktrees\worldforge\gameengine`; data `D:\WorldForge\` (worlds, caches, saves, logs, tests, downloads) | Same |
| D-03 | 2026-12-11 | Official SQLite amalgamation approved (≈3 MB); provenance recorded (LIB-SQLITE) | Same |
| D-04 | 2026-12-11 | Commit verified progress locally at logical checkpoints; fast-forward push verified work at the end of each session; never force-push, rewrite history or auto-merge WorldForge into existing branches | Same |
| D-07 | 2026-12-11 | Treat as potentially commercial from day one: every dependency, asset and dataset in the game must suit commercial use and the intended distribution | Same |
| D-08 | 2026-12-11 | No paid assets or other financial commitments without owner approval | Same |
| D-11 | 2026-12-11 | Investigate procedural tree/vegetation **asset generation** as the preferred direction (species rules, variation, bark/foliage materials, LODs, impostors, collision, wind, instancing); asset generation is separate from deterministic ecological placement. Specific looks approved at that milestone; nothing in M1a | Same |
| D-15 | 2026-12-11 | Working targets: single-player first; GTX 1660 / RTX 3050 class GPU; 1080p 60 fps; 8 GB RAM minimum, 16 GB recommended. Never claimed without measurement | Same |
| A-10 | 2026-12-11 | Technical architecture T-01…T-12 approved, with "heightfield representation with explicit geometry where required" and "mesh collision first, subject to measurement". The legacy 125 m streaming stays protected; WorldForge tiles are an additional system | Same |
| A-11 | 2026-12-11 | P-001…P-005 remain separate and unapproved. No repairs to Manchester, Castlefield, WorldBuilder or other working systems in WorldForge milestones | Same |
| D-17 | 2026-12-11 | **M1b approved** as scoped in [M1B_PROPOSAL.md](M1B_PROPOSAL.md), with `--parallel 1` builds and the WP0 baseline first | Owner M1b approval |
| D-16 | 2026-12-11 | **Accepted**: the WorldForge worktree uses a directory junction to the V1.5 worktree's `third_party/checkouts` (no download, same pinned versions), verified read-only by `scripts/worldforge/verify_checkouts.py` ([SHARED_DEPENDENCIES.md](SHARED_DEPENDENCIES.md)) | Owner M1b approval |
| D-18 | 2026-12-11 | **P-005 approved and done**: starter material sets copied read-only from the V1.4 checkout where present, otherwise downloaded from the official Poly Haven URLs in each provider record (CC0); every file verified against the record's size and MD5 (`scripts/worldforge/acquire_materials.py`) | Owner resume instruction |
| A-12 | 2026-12-11 | The Blender WorldForge Asset Factory (timber species, cuts and yields, future trees, stumps, foliage cards, LODs, GPU wind, the growth → felling → harvesting → processing → crafting → construction lifecycle, custom-dimension materials) is **future product context only**: M1b is not interrupted and does not wait for these assets | Owner resume instruction |

## Owner decisions on 2026-12-12

These decisions supersede conflicting instructions in earlier plans. Source for all entries is Aaron Wood's development authorisation, following the 11 December master handoff.

| ID | Decision | Scope and consequences |
|---|---|---|
| D-20 | M2-D2 approved on 2026-12-11 and reaffirmed. Items 1-9 plus O1 under M2_DATA_REQUEST only. D-19 settled D-06. | Retain source, size, licence and attribution limits. Items 1-4 are production inputs. Keep 5-9 and O1 separate for validation. No additional tile or alternative provider without approval. |
| D-21 | Codex takes engineering ownership from Claude Code. Maintain one authoritative WorldForge checkout on worldforge/main. | Independently research, implement, fix new regressions, measure, document and checkpoint approved scope. Owner gates remain for architecture, design, new downloads or dependencies, cost, protected systems, destructive changes, scope and visual/gameplay sign-off. Guard and Git rules stand. Coordinate with the active downloader and Blender work. |
| D-22 | Option A. Finish Loweswater M2 alongside a read-only asset catalogue and shared environmental analysis design. | Use tools/worldforge_bake and existing forge geometry. Keep geo_worker, legacy worlds and dependency junction untouched. Refine the environment proposal after M2 before shared renderer work. A separate implementation branch or Manchester test copy still needs explicit approval. |
| D-23 | Natural reconstruction B with artistic flexibility C. | Use real physical geography and plausible ecosystems with documented uncertainty. Modern crops and fields are evidence of present use. Infer woodland, meadow or wetland from conditions. Players introduce civilisation. |
| D-24 | Scalable graphics with identical gameplay on every setting. | Stable harvestable sites, physical dimensions, collision, simulation and persistent state are independent of visual quality. Scale representation, cosmetic density, draw distances, lighting, shadows, material detail, atmosphere and water. Benchmark before mapping presets to hardware. D-15 targets remain, RTX 3070 proxy only. |
| D-25 | A dense, varied forest must support permanent settlement development. | Stable tree identity from seed through sapling, young and mature tree, felling, debranching, processing, stump and root removal, reclamation and recovery. Track dimensions, stock, waste and provenance for custom construction. Extend later to stone and brick. Blender Asset Factory V0.3.0 remains a separate unapproved prototype. |
| D-26 | Player changes survive streaming, restarts and generator updates. | Future local change records affect catchment drainage, soil, farming, ecology, construction, roads and recovery. Rebuild dependent caches without discarding unrelated edits. Full lifecycle and settlement simulation remain outside M2. |
| D-27 | Visual references guide evaluation only. | Red Dead Redemption 2 for atmosphere and movement, Kingdom Come Deliverance II for European terrain and settlement fit, Sons of the Forest for interaction, Medieval Dynasty for inhabiting a settlement, Manor Lords for organic development, Flight Simulator for distant continuity. Evaluate geographic character, repetition, motion and ground-level detail with the owner. |
| D-28 | Conditional extension to D-20, owner response 2026-12-12. The existing raster 031311031 must first confirm a southern coverage gap. | Only then allow Meta/WRI 031311033, same AWS source and CC BY 4.0, canopy correction only. Height, mask and date metadata together capped at 257,776,506 bytes. Nominal quadkey calculations alone do not authorise acquisition. |
| D-29 | Owner approved an opt-in Loweswater visual pilot alongside M2 ground validation and visual planning on 2026-12-12. | Existing assets and limited rendering changes only. Preserve previous worlds, saves, the M2 criteria and owner visual acceptance. Keep the 1:1 geography and reconstruct natural cover without current human land use. |
| D-30 | Owner approved the four EA Survey URLs in Claude's handoff on 2026-12-12. | HTTPS without redirects, 110,000,000 bytes per file, ZIP CRC and raster checks, SHA-256 on receipt, validation only. All other sources keep their previous checks. |
| D-31 | On 2026-12-12 Aaron requested real Earth landings with procedural vegetation and approved on-demand Copernicus GLO-30 DEM and WBM from copernicus-dem-30m.s3.amazonaws.com. | HTTPS only, no redirects, inspect each raster, record hashes and sources, maximum 65,000,000 bytes per tile pair, four tile pairs per landing and 2,000,000,000 bytes of download cache. Decline unavailable or unsafe landings. Other data approvals stay unchanged. |
| D-32 | On 2026-12-12 Aaron approved retaining trees, wood and huts after restart in the new survival mode only. | [Camp v1 decision](EXPEDITION.md#camp-v1-decision). Separate background save per pin. Preserve old stores, launchers and builds' world formats. The shared WorldStore schema 2 proposal stays open. |
| D-33 | On 2026-12-12 Aaron approved one NASA Blue Marble texture and Natural Earth populated places for the globe and offline search. | Local only, 35,000,000 bytes combined. [Pinned resources](ASSET_PROVENANCE.md#expedition-atlas-and-interface-2026-12-12) acquired. Never transmit search text. No online geocoding or other sources approved. |
| D-34 | Aaron ruled out the inspected Meshy FBX for the player. | Leave it untouched and out of WorldForge. The next character needs continuous clothing and body surfaces on the existing rig. No new character packs or extensions approved. |
| D-35 | On 2026-12-13 Aaron approved saving the pack, fires, goals and day count between visits in the new survival mode. | [Part S](PLAYABLE_SURVIVAL_PLAN.md#part-s-save-the-visit-approved-by-aaron-d-35). New separate `camp-v2.sqlite` per pin. Existing camp saves are never written to. The same history also holds meters, picked places, worked logs and frames, because items and wood must balance. Extends D-32. Other worlds, stores and formats are unchanged. |

## Technical architecture (approved by the owner as A-10, 2026-12-11)

Details in [MASTER_PLAN.md](MASTER_PLAN.md) §2.

| ID | Recommendation | Alternatives considered | Rationale |
|---|---|---|---|
| T-01 | WGS84 + ECEF double + cube-sphere tiles with tangent warp, 64-bit keys (A1) | Lat/lon grid (pole problems); HEALPix (unequal tile shapes, harder neighbours); S2 library (dependency) | Simple, uniform, no dependency, exact neighbours |
| T-02 | Level-16 canonical tiles are the runtime chunk of the WorldForge layer (A2) | Regional 125 m grids with clipping | Globally unique keys and shared edges by construction |
| T-03 | Records store canonical anchors; the simulation frame is re-anchorable (A3) | Region-frame storage | Region crossing becomes a runtime operation, not a migration |
| T-04 | Records vs caches split (A4) | Whole-chunk saves (Minecraft style) | Generator improvements still apply to untouched nature |
| T-05 | Stable site IDs from integer hashes (A5) | Sequential per-cell indices | Density changes never renumber |
| T-06 | Pinned generator majors; conservative upgrade (lost sites → clearing edits) (A6) | Nearest-site re-matching | Never silently moves or resurrects player changes |
| T-07 | Runtime generators in C++ once; Python for offline data only (A7) | Two implementations | Determinism |
| T-08 | Terrain collision from tile meshes; heightfield as measured fallback | Jolt heightfield first | Exactness, seams, no edit clamping (vendored-source evidence) |
| T-09 | SQLite store with materialised tables + op log (A9) | Custom chunk files | Crash safety (WAL), single file, public domain |
| T-10 | Eras and kits as data (A10) | Hard-coded era | Owner requirement |
| T-11 | Commercial-safe data only in the game pipeline (A11) | — | Avoids licence contamination |
| T-12 | Grid building plans with irregular footprints (A12) | Free-form CAD; prefab slots | Freedom with valid geometry |

## Technical decisions added during M1a (agent-owned, recorded for review)

| ID | Date | Decision | Alternatives | Rationale / evidence |
|---|---|---|---|---|
| T-13 | 2026-12-11 | A point's tile is the tile of its **foot point on the ellipsoid** | Geocentric ray | Terrain columns rise along the ellipsoid normal; the geocentric ray put a point 8 km up ~26 m sideways (test `tile_at_finds_containing_tile`) |
| T-14 | 2026-12-11 | Op replay is bit-exact **within a build**; materialised rasters are the truth that loads a save. Cross-build replay is a verification tool with tolerance (≤ 1 cm per sample, to be added when a second toolchain exists) | Fixed-point brush maths | Brush weights use `tan`/`sqrt`; forcing cross-platform bit equality is not justified (owner guidance on tolerances) |
| T-15 | 2026-12-11 | Lattice points stored as integer cube coordinates (face-independent) | (face, i, j) with owner canonicalisation | Shared edge/corner samples are identical by construction; owner face still used for keys |
| T-16 | 2026-12-11 | Saves are treated as untrusted input (schema check, `quick_check`, triggers/views/foreign keys off, defensive mode) | Trust local files | Saves can be shared between players; raised by the automated security review |
| T-17 | 2026-12-11 | Tests run under `guard.py` with a 1.5 GiB job cap so a runaway test fails on its own limit before the machine-wide 4 GiB floor | Default 6 GiB cap | A miscompiled loop (T-18) consumed memory fast enough to trip the machine floor |
| T-19 | 2026-12-11 | Brush input is **coalesced, not queued per frame**: a held brush emits one op per 100 ms (earlier on fast drags: moving half the radius), each carrying the amount for the time it covers, so the result is independent of frame rate. When the save queue is full, input keeps accumulating instead of being refused, and is emitted once there is room. Flatten's target is fixed when the stroke starts | Per-frame ops with refusal (the M1b stress test refused 196 of 200); a larger queue (unbounded memory, longer crash loss) | Test `journal_realistic_held_strokes_are_never_refused`: 12 s of held strokes at 60 fps, real SQLite writer, queue 64 → 0 of 107 ops refused, max 5 queued, edit-to-durable p95 155 ms; held totals equal rate × held time to 1e-9 at 30–500 fps |
| T-20 | 2026-12-11 | WorldForge terrain collision is owned outside the legacy world revision: `World::external_collision_ready` (unset by default, 4 lines) lets the existing spawn, travel and hold logic wait for WorldForge tiles without other changes | Teaching the legacy cell system about canonical tiles | Smallest change that reuses the existing game's safety logic; the default path is unchanged |
| D-19 | 2026-12-11 | **M2 approved by the owner.** M2-D1: Loweswater, 2 × 2 km. M2-D2: one consolidated dataset request first ([M2_DATA_REQUEST.md](M2_DATA_REQUEST.md)); no downloads until approved. M2-D3: keep the 600 m detailed radius; propose distant-terrain LOD separately after the real valley is visible. M2-D4: measurements on the RTX 3070 only; no minimum-spec claims. `tools/worldforge_bake` approved as a separate offline tool; the pipeline must be reusable for other regions. Added terrain-realism, water-data and playability requirements are in M2_PROPOSAL §8–§10 | — | Owner message 2026-12-11 |
| A-13 | 2026-12-11 | Timber Workshop V0.2.1 (Blender Asset Factory) and the future tree, felling, timber-processing and free-form construction requirements are recorded as **context only**: not integrated or implemented in M2; to be aligned at M3–M5. The owner has not yet tested V0.2.1 | — | Owner message 2026-12-11 || T-21 | 2026-12-11 | An edit rebuilds only the tiles its brush disc reaches (plus a one-sample halo), and those rebuilds are swapped in together, render and collision in the same frame; if rebuilds fall behind, they are applied after 250 ms anyway and counted | Rebuild the 3×3 block around every changed tile and apply as results arrive | Route A: edit-to-visible p95 2.7 s → 82–84 ms; seam gap during edits 3 m → 0; forced groups 0 |
| T-22 | 2026-12-11 | WorldForge mode does not write the legacy `runtime_status.json` | Keep it | It is the revision-store tool interface (none in WorldForge) and its flushed write on the frame thread costs one 50–85 ms frame per second; with it off, 0 frames > 33 ms in all performance runs |
| T-08 outcome | 2026-12-11 | **Mesh collision kept** after measurement (A-10 "mesh first, subject to measurement") | Jolt HeightFieldShape | Bench: mesh error ≤ 0.6 mm vs heightfield 42–65 mm at the canonical samples (resampling to a square grid; the cube-sphere tile is not square, so the heightfield also overlaps neighbours by 66 %); heightfield builds 42× faster (0.57 vs 24 ms) and is 12× smaller — the build time is noted as the main remaining edit-latency cost || T-18 | 2026-12-11 | **Suspected MSVC 19.51.36246 /O2 miscompile**: `for (uint32_t i = 0; i < (1u << level); ++i)` nested inside `for (int level …)` never terminated in Release; adding a print or hoisting `1u << level` into a local fixed it. Forge code computes shift-based loop bounds once, outside the loop. Not yet reduced to a minimal reproduction | Ignore | Evidence: logs `D:\WorldForge\logs\*repro*`, `*hoist*`, `dbg-run.log`. Existing engine code may contain the same pattern: separate investigation proposed (P-006) |

## Open owner decisions (asked one at a time when relevant; recommendation first)

| ID | Question | Recommendation | Needed by |
|---|---|---|---|
| D-05 | PvE scope and animal sourcing | Wildlife only; decide sourcing at M7; allow "no animals" in the first slice if assets are not ready | M7 |
| D-09 | Lore and ruin era | Defer to M5; working assumption: early-industrial remnants (~1890–1930) reclaimed by nature | M5 |
| D-10 | Reference look: 5–10 photos or places | Owner's own Lake District photos if possible | M3 |
| D-12 | Proposals P-001 through P-004 | Owner has kept them separate and unapproved (A-11) | Any time |
| D-13 | Working name | No rush | — |
| D-14 | May agents write to the vault decision register? | Link-only until the owner says otherwise | Any time |
| P-006 | T-18 investigated (commit 1360fe6, [P006_MSVC_LOOP_REPORT.md](P006_MSVC_LOOP_REPORT.md)): a minimal reproduction shows /O2 running nested shift-bounded loops 11/12 of the expected iterations; /O1 and /Od are correct; no existing engine code contains the exact pattern. Whether to report it to Microsoft or add a build-time guard is the owner's choice | Report to Microsoft with the minimal reproduction; no engine change | Any time |
| P-009 | `test_synthetic_world.test_deterministic` compares a POSIX path against Windows-separator keys ([KNOWN_FAILURES.md](KNOWN_FAILURES.md)); make `tree_hashes` use `as_posix()` | Test-only fix in an existing suite; separate task | Any time |
| P-008 | Per-second 50–85 ms hitch from the flushed `runtime_status.json` write on the frame thread ([KNOWN_FAILURES.md](KNOWN_FAILURES.md)) | Move the write to a background thread or drop the flush; separate task | Any time |
| P-007 | Intermittent legacy crash at the revision-rejection path ([KNOWN_FAILURES.md](KNOWN_FAILURES.md)) | Investigate with symbols, then catch or retry the acknowledgement write; separate task, not in WorldForge milestones | Any time |

## Superseded

D-19 resolves D-06. D-18 supersedes A-11 for P-005 only. D-20 resolves the M2-D2 approval request.
