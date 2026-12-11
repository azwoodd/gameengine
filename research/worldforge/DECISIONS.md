# WorldForge decisions

Every significant decision: ID, date, authority, status, alternatives, rationale, affected files. Open decisions are kept separate from accepted ones. Dates are ISO.

The owner's vault register (`D:\Projects\Aarons Brain\01 Registries\Decision Register.md`, next ID after DEC-2026-0011) is **not written** by agents until the owner authorises it (D-14).

## Accepted (owner direction)

| ID | Date | Decision | Source |
|---|---|---|---|
| A-01 | 2026-12-11 | Extend BobbinMill V1.5; no new engine or wholesale rewrite | DECISIONS_AND_MILESTONES, owner session prompt |
| A-02 | 2026-12-11 | Manchester and Castlefield paused, protected and never used as WorldForge input, test or visual reference | Same |
| A-03 | 2026-12-11 | Real natural Earth geography without modern civilisation; fictional seeds as a later option | Same |
| A-04 | 2026-12-11 | Long-term world is a continuous Earth-sized globe, 1:1, locally level, circumnavigable; a contract, not an immediate task | PLANET_REQUIREMENTS |
| A-05 | 2026-12-11 | Player construction (unique buildings, roads, rail, terrain changes) is fundamental and persistent | Same |
| A-06 | 2026-12-11 | Owner is the sole approver of visual quality | Same |
| A-07 | 2026-12-11 | First planning session: planning and documentation only, written inside `research/worldforge/`; implementation later in a separate branch and worktree. **Supersedes** EXECUTION_PROTOCOL's "docs only to an approved separate location" wording | Owner instruction to Haiku, 2026-12-11; START_HERE/LAUNCH_PROMPT updated in `0abced6` |
| A-08 | 2026-12-11 | Resource safeguards (`scripts/guard.py` limits, 89% ceilings, one heavy job) are never weakened or bypassed | Owner session prompt |
| A-09 | 2026-12-11 | No era, art style or full feature list committed yet | Owner session prompt |

## Technical recommendations awaiting owner acknowledgement

The agent owns routine technical choices, but these fix the save format and IDs, so the owner sees them before M1a. Details in [MASTER_PLAN.md](MASTER_PLAN.md) §2.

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

## Open owner decisions (asked one at a time; recommendation first)

| ID | Question | Recommendation | Needed by |
|---|---|---|---|
| D-01 | Approve M1a as scoped in [M1A_PROPOSAL.md](M1A_PROPOSAL.md)? | Yes | Now |
| D-02 | Branch, worktree and data locations | `worldforge/main` from the verified V1.5 tip; worktree `C:\Users\Work\.codex\worktrees\worldforge\gameengine`; data `D:\WorldForge\` | M1a start |
| D-03 | Vendor SQLite (public domain; amalgamation download about 3 MB, exact details at request) | Yes | M1a WP6 |
| D-04 | Push policy for `worldforge/main` | Commit locally per work package; fast-forward push at the end of each session's verified work so a cold-start agent can resume; never force | First push |
| D-05 | PvE scope and animal sourcing | Wildlife only; decide sourcing at M7; allow "no animals" in the first slice if assets are not ready | M7 |
| D-06 | First real region and extent | Loweswater, 2 × 2 km near NY 122 212, reference tile on the Holme Wood shore; Ennerdale as alternative | M2 |
| D-07 | Commercial intent | Treat as potentially commercial from day one (only commercial-safe licences in the pipeline); read the full Copernicus licence before any release | M2 |
| D-08 | Asset budget | £0 until M3; decide with concrete options then | M3 |
| D-09 | Lore and ruin era | Defer to M5; working assumption: early-industrial remnants (~1890–1930) reclaimed by nature | M5 |
| D-10 | Reference look: 5–10 photos or places | Owner's own Lake District photos if possible | M3 |
| D-11 | Tree and plant geometry: procedural generator vs bought packs vs hand-made | Procedural generator tool + CC0/owner textures; buy only if the generator fails owner review | M3 |
| D-12 | Proposals P-001…P-005 from [READINESS_AUDIT.md](READINESS_AUDIT.md) (guard diagnostics, stricter preflight, add-on schema copy, encoding fix, starter materials) | P-001 and P-002 yes (stricter or diagnostic only); P-003/P-004 yes as separate small commits on `bobbinmill/v1.5`; P-005 not needed for WorldForge | Any time |
| D-13 | Working name | No rush | — |
| D-14 | May agents write to the vault decision register? | Link-only until the owner says otherwise | Any time |
| D-15 | Confirm targets: single-player; GTX 1660 / RTX 3050 at 1080p 60 fps; 8 GB minimum RAM | Confirm as working targets, verified on real hardware later | M1b |

## Superseded

None yet.
