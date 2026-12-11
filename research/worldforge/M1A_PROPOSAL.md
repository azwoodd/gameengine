# Proposed first implementation milestone — M1a "Contracts"

Status: **Approved (D-01, 2026-12-11) and implemented** on `worldforge/main`; results in [MILESTONE_LEDGER.md](MILESTONE_LEDGER.md). Where the implementation differs from this proposal, the ledger says so.

## Objective

Prove the contracts every later system depends on, headless and without data or assets:
- canonical planet addressing (S18);
- deterministic terrain tiles with exact seams (S2 generator only);
- stable IDs (S3 ID function);
- a crash-safe world store with an edit log that replays exactly (S6).

When M1a passes, the IDs and the save format are fixed and M1b (runtime terrain you can walk and edit) builds on them.

## Why this first

- It needs **no download** beyond the SQLite source, **no assets**, **no GPU** and **no change to existing engine behaviour**.
- It retires the risks that are most expensive to change later: identity, coordinates and persistence.
- It is light on the machine: the new code builds in the lightweight `windows` preset (no Diligent, SDL or Jolt), so most builds avoid the memory-heavy links that the guard stopped today.

## Exact files

All new unless marked.

| Path | Content |
|---|---|
| `engine/forge/CMakeLists.txt` | Static library `bobbin_forge` (C++20, no renderer/physics/SDL dependency) and `forge_tests` executable |
| `engine/forge/geo/Geodesy.hpp/.cpp` | WGS84, geodetic↔ECEF, ENU frames |
| `engine/forge/geo/CubeTile.hpp/.cpp` | Cube-sphere tiles, tangent warp, 64-bit keys, neighbours, canonical sample lattice |
| `engine/forge/geo/Hash.hpp/.cpp` | Integer hashing (splitmix64-style mixing, hash combine), `hash01`, site IDs |
| `engine/forge/terrain/HeightSource.hpp` | Height-source interface |
| `engine/forge/terrain/SyntheticHeight.cpp` | Deterministic synthetic hills/valleys from 3D integer-lattice noise on the unit sphere |
| `engine/forge/terrain/TileMesh.hpp/.cpp` | 129 × 129 tile samples → `MeshData`-compatible vertex/index arrays, normals from a one-sample halo |
| `engine/forge/terrain/TerrainEdits.hpp/.cpp` | Brush ops (raise, lower, flatten, smooth) → int16 cm delta rasters per tile |
| `engine/forge/store/WorldStore.hpp/.cpp`, `Ops.hpp/.cpp` | SQLite store v0 (S6 tables `meta`, `pins`, `ops`, `field_edits`), commit, state hash, replay |
| `tests/forge/forge_tests.cpp` (+ helpers) | All M1a acceptance tests |
| `tests/forge/golden/*.json` | Golden integer hashes |
| `third_party/sqlite/` | SQLite amalgamation (`sqlite3.c`, `sqlite3.h`), a README naming its version, SHA-256 and source URL. **Download approval required (D-03)** |
| `CMakeLists.txt` (**existing, one edit**) | `add_subdirectory(engine/forge)` and its CTest registration, placed outside the `BOBBIN_RUNTIME` block. Existing targets and options unchanged |
| `research/worldforge/*` | Ledger, evidence, CURRENT_STATE, KNOWN_FAILURES, S18 tile-size table |

No changes to `engine/world`, `engine/render`, `engine/physics`, `engine/gameplay`, `geo_worker`, `blender_addon`, `scripts`, worlds or launchers.

## Branch and data locations (D-02, recommended)

- Branch `worldforge/main` created from the verified `bobbinmill/v1.5` tip, in a new worktree `C:\Users\Work\.codex\worktrees\worldforge\gameengine`. The existing V1.5 worktree is not switched or modified.
- WorldForge data (worlds, caches, saves, logs) under `D:\WorldForge\`, outside the repository and away from every Manchester/Castlefield folder. M1a only writes test temp files.

## Tests (acceptance)

1. Geodesy round trips ≤ 1 mm over 10,000 seeded points including poles, dateline and h −500..9,000 m; ENU basis orthonormal to 1e-12.
2. All face-edge and corner neighbour cases; shared edge samples bit-identical across all 12 cube edges.
3. Golden ID hashes equal in Debug and Release.
4. Tile mesh: two generations give identical hashes; neighbouring tiles share identical edge vertices (after transforming to ECEF); normals finite and unit length.
5. Store: 1,000 random brush ops → close → reopen → identical state hash; replay from empty → identical hash; crash injected at 5 points in a commit (child process killed) → reopen gives the last committed hash; a template-digest mismatch is refused.
6. Edit locality: an op changes exactly the tiles inside its bounds + margin.
7. Regression: legacy CTest (`coordinates`, `mesh_fixture`; and the runtime CTest set once a full build succeeds) passes; Python suite shows no failures outside [KNOWN_FAILURES.md](KNOWN_FAILURES.md).

Measurements recorded (not pass/fail): level-16 tile edge-length spread; tile generation time per tile (single core); store commit latency; save size after 1,000 ops.

## Resources

- CPU/RAM: `forge_tests` builds and runs in seconds to minutes; each build and test run goes through `scripts/guard.py`.
- One full guarded runtime build is needed once, to re-establish the native regression baseline (the last two were stopped by the memory floor). **Owner action:** have about 7 GiB available memory at that time (for example, close Chrome).
- Disk: under 50 MB. Downloads: SQLite amalgamation only (exact file name, version and size presented for approval first).

## Risks

| Risk | Mitigation |
|---|---|
| SQLite compile warnings under project flags | Compile it as its own C target with its own flags |
| Root `CMakeLists.txt` edit affects other targets | Additive `add_subdirectory` only; verify `cmake --preset windows` and `windows-runtime` both configure unchanged otherwise |
| Float differences Debug vs Release | IDs integer-only; float outputs compared within tolerance across configurations, bit-identical within one |
| Tangent-warp corner cases | Exhaustive corner/edge tests |

## Outputs at the M1a gate

Commits on `worldforge/main`; test and measurement evidence rows; updated S18 tile table; ledger and CURRENT_STATE; a short report with anything that changed the plan; the M1b proposal refined from measured numbers.

## Explicitly not in M1a

Rendering, physics, streaming, the engine executable, real data, assets, vegetation, any UI.
