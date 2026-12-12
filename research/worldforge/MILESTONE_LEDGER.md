# WorldForge milestone ledger

One section per milestone: scope, approved acceptance tests, changes, commit IDs, blockers, next steps, reproducible commands and evidence.

## M2 live surface checkpoint, 2026-12-12

`eded96c` recovered the continuation patch. `82b3ed4` added real H + N surface previews, first-pass regional drainage, the D-28 condition and an isolated C++ height source. See [Claude's next actions and scope](CLAUDE_M2_HANDOFF.md) and [evidence](EVIDENCE_INDEX.md).

- M2-D1 adjustment after the first diagnostic moved the play centre 100 m east and 250 m north. Lake cell centres inside the play area increased from 647/689 to 689/689. The approved analysis window is unchanged. Both revised outputs repeated byte for byte. The global canopy parameter, hydrology validation and reconstruction remain open.
- The original 1,800 s guarded acquisition ended at its time limit with code 125. The eight complete objects were rehashed and the WorldCover prefix preserved. Range continuation has offline coverage only. No guard change.
- Targeted checks passed 29 Python and two native tests. The runtime still opens synthetic terrain only. No new full-suite, gameplay, performance or owner acceptance claims.

## M2 offline development, 2026-12-12

Recovered and verified the WP1 fixture bridge in the authoritative worktree. See [integrated checks](M2_OFFLINE_CHECKS.md#integrated-checks) for commands, caps and results. The following paragraph describes the earlier standalone stage.

Base 42d5dd0. Guarded standalone checks on proposed changes passed (6 lattice, 4 elevation, 7 acquisition and inventory). See [offline evidence](M2_OFFLINE_CHECKS.md). Pending integrated build, live data, production bake, runtime integration and acceptance. M2 remains open.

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

## M1b — Playable vertical slice (approved 2026-12-11)

Scope and acceptance criteria: [M1B_PROPOSAL.md](M1B_PROPOSAL.md) and the owner's M1b approval. Environment for every row: Windows 11, Ryzen 7 5800, 16 GB, RTX 3070 (driver in each report), MSVC 19.51.36246, CMake 4.2.3, one build worker, every heavy job under `scripts/guard.py`. Logs under `D:\WorldForge\logs\`.

### WP0 — baseline and prerequisites

| Check | Commit | Result | Evidence |
|---|---|---|---|
| Shared dependency junction (D-16) | 1360fe6 | `third_party/checkouts` → V1.5 checkouts; `verify_checkouts`: all 9 present trees digest-match and are clean; DirectX-Headers and DirectXMath absent (Linux-only pins, as documented); Lua pinned but not locked. Integrity holds | `wp0-verify-checkouts-after-build.log` |
| Guarded `windows-runtime` configure, build, CTest (unmodified engine) | 7efae01 | configure 23 s, build 497 s, CTest 6/6 (`forge_tests` 149 s) | `20261211-163614-wp0-*.log` |
| P-005 starter materials | — | 5 sets copied read-only from the V1.4 checkout (asphalt, concrete, grass, pavement, soil; 132,535,563 B) and 7 downloaded from `dl.polyhaven.org` (brick, cobble, metal, sandstone, slate, stone, wood; 136,076,859 B); every file's size and MD5 equal its provider record; 0 failures. Gravel and rock have no provider record here and were not needed | `wp0-materials.json` |
| Native asset tools build (guarded) | 7efae01 | configure 0, build 0 in 17 s | `20261211-200001-wp0-tools-*.log` |
| Legacy synthetic world: generate, publish, probe | 7efae01 | generate 11.9 s (4,628 placements, 211 assets, 12 materials); publish 210 s, peak commit 960 MB; probe 454 objects, 1 spawn, 1 vehicle, 1 water. Active revision `4f4619d6…58a3f0`, which differs from the `c0936f8b…` quoted in `docs/SYNTHETIC_WORLD.md` (that digest is from another toolchain/material state; not investigated further) | `wp0-synth-gen.log`, `wp0-synth-publish.log`, `wp0-probe.log` |
| Engine start, legacy benchmark D3D11 | 7efae01 | exit 0; 60.1 s, 20,542 frames; mean 341.9 fps; frame p50 2.66 ms, p95 5.08 ms, p99 5.23 ms; CPU p95 5.08 ms; GPU p50 1.54 ms, p95 4.77 ms; 454 draws, 0.92 M triangles; peak commit 344 MB; GPU local 209 MB; 61 frames > 33 ms (load and revision swap) | `D:\WorldForge\baseline\reports\wp0-legacy-d3d11b.json` |
| Engine start, legacy benchmark D3D12 | 7efae01 | exit 0; 60.0 s, 20,415 frames; mean 340.1 fps; frame p50 2.80 ms, p95 4.78 ms, p99 4.99 ms; CPU p95 4.78 ms; GPU p50 0.90 ms, p95 1.09 ms; peak commit 506 MB; GPU local 222 MB; 62 frames > 33 ms | `wp0-legacy-d3d12.json` |
| Legacy benchmark stability | 7efae01 | **2 of 3 D3D11 runs crashed** at ~22 s with an uncaught C++ exception (0xe06d7363); see KNOWN_FAILURES (pre-existing engine defect, recorded, not repaired) | minidumps `D:\WorldForge\baseline\reports\BobbinMill-crash-20261211-200702.dmp`, `-200919.dmp` |

Benchmark settings: 1600×900, `--no-vsync`, route `synthetic_rapid_loop`, warm-up 10 s, `--settings D:\WorldForge\baseline\settings.json` (the user's settings untouched). These are RTX 3070 numbers on the legacy synthetic world; they say nothing about GTX 1660 or RTX 3050 class hardware (D-15).

### Runtime integration (WP1–WP5)

- `--worldforge DIR` opt-in mode in `BobbinMill.exe` (`engine/app/WorldForgeRuntime.*`, ~80 lines in `main.cpp`, 4 lines in `World`): canonical cube-sphere tiles streamed around the player (600 m load, 220 m collision priority, 2 workers, bounded queues), drawn with the existing renderer, one static Jolt MeshShape per tile in the existing PhysicsWorld, the existing character, camera and car. Without the option the engine runs exactly the old code path (legacy CTest and benchmark unchanged).
- World folder: `world.json`, `saves/world.wfsave` (SQLite journal), `config/settings.json` (own settings), `cache/`, `logs/` (`journal.log`, session logs and reports).
- Brushes: B toggles; 1 Raise, 2 Lower, 3 Flatten, 4 Smooth; `[` `]` radius; hold the left mouse button. Coalesced strokes (T-19), saved in the background.
- Launcher: `scripts/worldforge/run_worldforge.ps1` (new; existing launchers untouched).

### Defects found by the routes and fixed (all in WorldForge code)

| Defect (evidence) | Fix |
|---|---|
| Edits took 0.8–3.1 s to appear: every edit rebuilt the 3×3 block around each changed tile (`A-d3d11.json` before) | Rebuild only the tiles the brush disc reaches plus a one-sample halo (`TileStreamer::invalidate(…, false)`; test `streamer_exact_invalidation_rebuilds_only_the_given_tiles`) |
| 3 m seam cracks while an edit's tiles were rebuilt at different moments | Edit rebuilds of loaded tiles are staged and swapped together (render and collision in one frame); forced after 250 ms if rebuilds cannot keep up (counted) |
| Raising ground under the player left the feet 0.58 m inside it for 14 s | Feet lifted onto raised ground on the frame the new tiles apply |
| A collision check across the face edge missed | Not a gap: a vertical ray exactly through a mesh vertex can miss in Jolt (1.5 % of exact-vertex rays in the collision bench); checks now probe 7 mm from the vertex and still report the exact-vertex ray |
| Route steps silently skipped | Existing script runner checks zero-width steps only on exact ticks; WorldForge routes give every action a 0.3 s window |
| One 50–85 ms frame per second | Existing `runtime_status.json` flushed write on the frame thread (pre-existing, P-008); skipped in WorldForge mode only |
| Test `journal_write_failure_is_surfaced_not_dropped` timing-dependent | Accepts either thread timing, still checks that no accepted op is dropped |
| Stale objects after restoring the World hook (copy kept old timestamps; layout mismatch between `main.cpp` and `bobbin_runtime`) | Caught before any run; files touched, full dependent rebuild |

### Acceptance results (final build, 2026-12-11)

Routes: `tests/routes_worldforge/` run by `python -B scripts/worldforge/m1b_routes.py --out D:\WorldForge\tests\m1b --backend <b>` (each run guarded: 60 % CPU, 4 GiB job cap, one engine at a time, fresh world). Results: `D:\WorldForge\tests\m1b\<backend>\summary.json` and per-run reports and logs.

| Criterion | D3D11 | D3D12 | Result |
|---|---|---|---|
| Opt-in mode; engine unchanged otherwise | runtime CTest 6/6; legacy path code unchanged except the hook (unset by default) | same binary | PASS |
| Spawn on streamed terrain; collision before the player is released | spawn 0.1 s after activation with the tile's body present | same | PASS |
| Route checks (A edit/walk/face edge/unload, B restart, D after crash, E soak) | 57/57 | 57/57 | PASS |
| Edit kinds: single, repeated on one spot, rapid strokes, 4-tile corner, under the player, straddling the face edge, pending while its tiles unload | collision equals canonical heights at every checked point (≤ 1.7 mm) | same | PASS |
| Terrain never missing under the player | 0 holes, 0 frames with feet below ground in ~23,000 samples per A run; 1 lift (the edit under the player) | same | PASS |
| Seams (render positions of shared samples, up-to-date tiles) | max 0.029 mm (float32 at ~600 m), 0 transient gaps during edits, 0 forced groups | same | PASS |
| Real cube-face boundary (face 0 → 2 at lon 45°) | walked across; edits straddling it; collision checked on both sides | same | PASS |
| Restart without loss | B reopened A's 88 ops with the identical state hash (`e74bba9b…`), open 2.4 ms | 88 ops, `34114263…`, 2.3 ms | PASS |
| Crash recovery | abrupt exit (77) with op 104 pending; reopened at op 103 with the hash recorded when 103 was accepted (`d2cdb6d9…`); pending op never reported saved; new edits saved after | op 103, `11635bad…` | PASS |
| Memory stabilises in extended travel (24 × 1.2 km jumps) | loops 2 and 3 identical: 97 tiles, 115.6 MB terrain GPU, 98 bodies; max 102 / 121.6 MB / 103 | same | PASS |
| No stale result overwrites a newer edit | streamer drops superseded versions (`dropped_stale`); staged groups apply only current versions unless forced (0 forced) | same | PASS |

Note: held strokes are cut by real frame timing, so two runs of the same route produce different op lists (hashes differ between the D3D11 and D3D12 runs); each run's save, restart and recovery are exact.

### Performance (RTX 3070, 1600×900, no vsync, guarded; `scripts/worldforge/m1b_perf.py`)

| | D3D11 A | D3D11 E | D3D12 A | D3D12 E |
|---|---|---|---|---|
| Average fps | 360 | 360 | 359 | 359 |
| Frame p50 / p95 / p99 / max (ms) | 2.48 / 5.31 / 5.35 / 16.4 | 2.46 / 5.33 / 5.54 / 16.5 | 3.14 / 5.06 / 5.31 / 28.8 | 2.88 / 5.05 / 5.27 / 27.1 |
| Frames > 33 ms | 0 | 0 | 0 | 0 |
| CPU frame p95 / GPU frame p95 (ms) | 5.31 / 4.57 | 5.32 / 4.58 | 5.06 / 1.11 | 5.05 / 1.10 |
| Peak commit / working set / GPU local (MB) | 409 / 170 / 224 | 413 / 174 / 223 | 555 / 350 / 237 | 547 / 358 / 235 |
| Edit to visible = edit to collision (p50 / p95 / max ms) | 45.8 / 81.8 / 87.3 | — | 42.6 / 83.8 / 84.5 | — |
| Edit to durable (p50 / p95 / max ms) | 29.3 / 37.3 / 43.0 | — | 29.9 / 38.0 / 51.5 | — |
| Tile mesh build p50 / render + Jolt shape p50 (worker, ms) | 9.1 / 24.9 | 8.8 / 24.3 | 9.0 / 24.7 | 8.9 / 24.4 |
| GPU upload p50 / p95 / max (frame thread, ms) | 0.44 / 1.01 / 2.69 | 0.33 / 0.86 / 5.44 | 1.53 / 1.84 / 8.57 | 1.53 / 1.79 / 5.52 |
| WorldForge frame work p95 / max (ms) | 0.073 / 8.1 | 0.070 / 6.8 | 0.072 / 11.1 | 0.072 / 6.9 |
| Max save queue | 1 | 0 | 1 | 0 |

Collision comparison (`worldforge_collision_bench.exe`, one tile, 16,641 samples): mesh build 24 ms, 515–536 KB, ray 364–390 ns, error ≤ 0.6 mm; heightfield 0.57 ms, 44–47 KB, ray ~450 ns, error 42–65 mm, overlapping neighbours by 66 %. Mesh kept (T-08 outcome). Report `D:\WorldForge\tests\m1b-perf\collision_bench.json`.

Not measured: GTX 1660 / RTX 3050 class hardware (D-15). RTX 3070 figures only.

### Screenshots (actual engine frames)

`research/worldforge/evidence/m1b/`: after the edits (route A) and after a restart (route B), D3D11 and D3D12.

### Owner playtest and launcher correction (2026-12-11)

- **Owner launch (recorded as reported, not a controlled benchmark):** the owner launched M1b and entered the synthetic world. Their observations:
  - 176 fps, CPU 5.5 ms, GPU 1.8 ms;
  - 102/102 tiles loaded, none waiting or building;
  - 115.9 MB terrain GPU memory; seam gap 0.028 mm.

  Their session log (`session-20261211-222253`, D3D12, ~150 s) shows they drove the hatchback and made 0 terrain edits. The owner has not yet manually tested every editing, collision or persistence feature; those remain verified by the automated routes only.
- **Owner feedback:** the synthetic terrain looks excessively and uniformly bumpy. This is an input to M2's terrain-realism requirements.
- **Defect:** `run_worldforge.ps1` defaulted to `-TimeoutMinutes 180` (10,800 s), but `scripts/guard.py` only accepts `--timeout` from 1 to 3600 s. The default launch therefore failed on both backends; the owner worked around it with `-TimeoutMinutes 60`. My M1b acceptance runs called the engine through the guard directly rather than through the launcher, so this was never exercised. That was a gap in my verification.
- **Fix:** default 60 and `[ValidateRange(1, 60)]`, so an out-of-range value is rejected before anything starts. The header now explains that the guard ends a session abruptly at the limit (saved edits kept, pending edits lost) and that `-NoGuard` allows longer sessions. `guard.py` and the legacy launchers are unchanged.
- **Test:** the real launcher was run with its default parameters (plus `-Backend d3d12` for the second run) on the default world, after backing that world up (`D:\WorldForge\backups\synthetic-m1b-20261211-225810`):
  - **D3D11:** window opened; player spawned at 1.9 s; normal window close; flush ok; guard exit 0; engine exit 0.
  - **D3D12:** the same, with spawn at 2.9 s.
  - Out-of-range check: `-TimeoutMinutes 180` is rejected by validation.

  Screenshots: `evidence/m1b/launcher-default-d3d11.png` and `-d3d12.png`. Logs: `D:\WorldForge\tests\launcher-fix\`.
