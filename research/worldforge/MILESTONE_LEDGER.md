# WorldForge milestone ledger

One section per milestone: scope, approved acceptance tests, changes, commit IDs, blockers, next steps, reproducible commands and evidence.

## M0 — Plan

- **Scope:** readiness audit, master plan, 18 system plans, contracts, decisions, first-milestone proposal. Documentation only, inside `research/worldforge/` (A-07).
- **Status:** delivered for owner review 2026-12-11; awaiting D-01.
- **Changes:** new files `READINESS_AUDIT.md`, `MASTER_PLAN.md`, `M1A_PROPOSAL.md`, `DECISIONS.md`, `CURRENT_STATE.md`, `MILESTONE_LEDGER.md`, `EVIDENCE_INDEX.md`, `ASSET_PROVENANCE.md`, `KNOWN_FAILURES.md`, `systems/*.md`; an amendments note appended to `ENVIRONMENT_BASELINE.md`.
- **Commits:** local commit on `bobbinmill/v1.5` (see `git log -- research/worldforge`); not pushed (push policy D-04 open).
- **Commands used (read-only or guarded):**
  - `python -B scripts/guard.py --timeout 60 --memory-mib 1024 -- <abs>\BobbinMill.exe --help` → exit 0
  - `ninja -C build\windows-runtime -n -d explain` (dry run)
  - memory sampling with `Get-Counter` and `Get-Process`
- **Blockers:** none for planning. M1a needs D-01, D-02, D-03 and ~7 GiB available memory for the baseline build.
- **Next:** owner review; then M1a.

## M1a — Contracts

- **Status:** implementation complete 2026-12-11; all M1a acceptance tests pass except the native runtime regression, which is **blocked** (memory, dependencies; see below). Awaiting owner review.
- **Branch / worktree:** `worldforge/main` at `C:\Users\Work\.codex\worktrees\worldforge\gameengine`, created from `74dc89a`. Data: `D:\WorldForge\` (`logs`, `tests`, `downloads` used).
- **Commits:** `6558b98` geodesy, frames, tiles, IDs · `aac8e28` terrain tiles, seams, edits · `af58a63` world store · `1f21a99`, `c10af48` store hardening · records commit (this file).
- **Changes to existing files:** root `CMakeLists.txt` +4 lines (`add_subdirectory(engine/forge)`). Everything else is new: `engine/forge/**`, `tests/forge/**`, `third_party/sqlite/**`, `research/worldforge/**`.

### Acceptance results

| # | M1A_PROPOSAL test | Result | Evidence |
|---|---|---|---|
| 1 | Geodesy round trip ≤ 1 mm over 10,000 points incl. poles, date line, h −500..9,000 m; ENU orthonormal 1e-12 | PASS: 3.2 nm; 2.2e-16 | `geodesy_round_trip_10000_points`, `enu_basis_orthonormal_and_right_handed` |
| 1b | Owner additions: frame translation/rotation; position, orientation, velocity preserved across frame changes; precision at planetary distance | PASS: 2.8 nm, 2.1e-14 m/s, 4.4e-16; 1,000-frame chain 0.47 nm; float32 local 0.17 mm vs float32 ECEF 0.28 m | `frame_*`, `float_precision_at_planetary_distance` |
| 2 | All face-edge and corner neighbour cases; shared edge samples bit-identical across all 12 cube edges | PASS: 24 face-edge cases × 5 levels; 8 corners × 3 faces; canonical owner = lowest face | `shared_lattice_points_on_all_face_edges_and_corners`, `tile_neighbors_across_all_face_edges` |
| 2b | Globally unique addressing; key format suitable at every face location; measured tile sizes | PASS: unique for levels 0–6 (32,766 keys); tile table in S18 (107.9–152.9 m) | `tile_keys_globally_unique_levels_0_to_6`, `tile_dimensions_at_chunk_level` |
| 3 | Golden ID hashes equal in Debug and Release | PASS (13 golden values) | Debug run log |
| 4 | Tile mesh determinism; neighbours share edge vertices; normals finite and unit | PASS: canonical heights and double positions exactly equal; float positions < 0.1 mm; normals < 1e-5 rad | `tile_mesh_*` |
| 5 | 1,000 random ops → reopen → identical hash; replay from empty → identical; crash at 5 points recovers last commit; template mismatch refused | PASS | `store_*` |
| 5b | Owner additions: WAL-safe backup and recovery; versioned schema; migrations with backup and rollback; generator pinning; deletable caches | PASS | `store_backup_and_restore_handle_the_wal`, `store_migrations_back_up_and_roll_back`, `store_refuses_incompatible_worlds`, `mesh_cache_is_derived_and_deletable` |
| 6 | Edit locality | PASS (150 random ops) | `brush_edits_change_only_tiles_within_bounds` |
| 7 | Regression: legacy CTest passes; Python suite has no failures outside KNOWN_FAILURES | PASS for `windows` preset CTest (3/3) and Python (no new failures). **Runtime CTest NOT RUN** | EVIDENCE_INDEX M1a |

Extra test added beyond the proposal: `store_refuses_crafted_saves` (hostile save files).

### Differences from the proposal (and why)

- Brush ops store cm deltas per tile as planned; the **smooth** brush is one Jacobi step per application (8 passes halve curvature), so a held brush repeats it.
- ECEF→geodetic uses Bowring iteration, not Heikkinen; neighbours fold integer coordinates instead of a lookup table (S18 updated).
- `tile_at` uses the ellipsoid foot point (T-13), found by a test.
- Replay determinism is claimed within one build only (T-14).
- A suspected compiler miscompile was found and worked around (T-18); test runs now use a 1.5 GiB job cap (T-17).
- The store was hardened against hostile saves after two automated security reviews (T-16).

### Blockers

1. **Native runtime regression not run.** Available memory was 6.1–6.6 GiB with Chrome using ~1.9 GB; the MSVC links need about 7 GiB available (READINESS_AUDIT §3). Not attempted, per the owner's instruction to report rather than retry.
2. The WorldForge worktree has no `third_party/checkouts` (git-ignored; `cmake/Dependencies.cmake` hard-codes it), so `windows-runtime` cannot configure there yet. Proposal D-16.

### Reproduce

```powershell
cd C:\Users\Work\.codex\worktrees\worldforge\gameengine
. .\scripts\windows\Enter-DevShell.ps1
$cmake = (Get-Command cmake.exe).Source
python -B scripts\guard.py --timeout 900 --memory-mib 2048 -- $cmake --preset windows
python -B scripts\guard.py --timeout 1800 --memory-mib 4096 -- $cmake --build build\windows --target forge_tests
python -B scripts\guard.py --timeout 1800 --memory-mib 1536 -- "$PWD\build\windows\engine\forge\forge_tests.exe" --golden "$PWD\tests\forge\golden\m1a_golden.txt" --tmp D:\WorldForge\tests\m1a
```

### Next

Owner review; native regression when memory allows; then M1b ([M1B_PROPOSAL.md](M1B_PROPOSAL.md)).
