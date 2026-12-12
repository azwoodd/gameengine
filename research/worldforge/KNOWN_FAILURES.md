# Known pre-existing test failures (baseline `b3b4384`)

Any failure **not** on this list is a regression. Remove an entry only when it passes, recording the commit. Causes: [READINESS_AUDIT.md](READINESS_AUDIT.md) §5.

| Test ID | Kind | Cause (short) | Proposal |
|---|---|---|---|
| `test_synthetic_world.SyntheticWorldTest` (setUpClass; 9 tests not run) | ~~ERROR~~ RESOLVED 2026-12-11 | Materials acquired (P-005, D-18); setUpClass now runs and 8 of 9 tests pass | P-005 done |
| `test_synthetic_world.SyntheticWorldTest.test_deterministic` | FAIL (pre-existing, newly visible) | Hidden until P-005 by the setUpClass error. The two generated trees hash identically (the determinism assertion passes); the next line looks up `"source/manifest.json"` but the test's `tree_hashes` keys use the Windows separator (`source\manifest.json`). Test-side path issue, last changed in V1.4; not repaired | P-009 |
| `test_textures.TextureCompiler.test_real_material_round_trip` | ~~FAIL~~ PASSES since P-005 | Same | P-005 done |
| `test_textures.TextureCompiler.test_sixteen_bit_normal_map` | ~~FAIL~~ PASSES since P-005 | Same | P-005 done |
| `test_worldbuilder.MaterialTests.test_library_records_match_castlefield` | ~~FAIL~~ PASSES since P-005 | Same | P-005 done |
| `test_worldbuilder.PathTests.test_castlefield_world_and_chunks` | FAIL | Needs compiled Castlefield store (protected, out of scope) | none |
| `test_worldbuilder.SchemaTests.test_bundled_schemas_identical_to_repo` | FAIL | Add-on schema copy lacks `base_terrain` | P-003 |
| `test_text_encoding.StaticGuard.test_no_locale_dependent_text_io` | FAIL | 12 `read_text()` calls without encoding in Manchester `geo_worker` modules | P-004 |

Expected totals with these only: 619 run, 588 passed, 6 failed, 25 skipped, 1 error (environment-dependent skips may vary).

**Caution for new `geo_worker` code:** `test_no_locale_dependent_text_io` is already red, so it cannot flag a new violation. Until P-004 lands, check its output list: any entry outside the 12 listed files/lines is a regression.

## Pre-existing runtime defect found in M1b WP0 (recorded, not repaired)

| Check | Kind | Observation | Proposal |
|---|---|---|---|
| Legacy synthetic world, guarded D3D11 run with the `synthetic_rapid_loop` route | CRASH (intermittent) | 2 of 3 runs ended at ~22 s with an uncaught C++ exception (0xe06d7363), at the same moment as the existing "revision rejected after swap: collision around the player did not become ready" path; the third run and the D3D12 run completed (exit 0). An early screenshot (8 s) succeeded, so screenshots are not the cause. Minidumps: `D:\WorldForge\baseline\reports\BobbinMill-crash-20261211-200702.dmp`, `-200919.dmp`. Unconfirmed hypothesis (no PDB/cdb available): the acknowledgement write at the rejection point (`store.write_ack`, `main.cpp`) is not wrapped in try/catch, and `write_file_atomic` (`Core.cpp`) throws "replace failed" when `MoveFileExW` fails, for example while another process (antivirus, indexer) holds the file — consistent with an intermittent crash. **Supporting evidence (M1b):** a WorldForge run logged `runtime status: replace failed: …\runtime_status.json` once in 130 s (`D:\WorldForge\tests\m1b\d3d11\A-d3d11.log`, 100.5 s) — the same `write_file_atomic` replace failing intermittently on this machine; that call is caught, so the run continued | P-007: catch or retry that write as the status write already does; investigate with symbols first. Separate from WorldForge; owner approval needed |

## Pre-existing runtime warning seen in M2 (recorded, not repaired)

| Check | Kind | Observation | Proposal |
|---|---|---|---|
| Any run whose `world.json` has no `h0` key: every M2 dry-run world run (`D:\WorldForge\tests\m2-dryrun-world\d3d11\*.log`) and the synthetic restart runs | WARNING (run continues, checks pass) | The log shows `world.json ignored: [json.exception.type_error.302] type must be number, but is null`. In `engine/app/Diagnostics.cpp:16` (`load_world_info`, last changed `f60e0f4`, before WorldForge), the default makes `is_number()` true. `j["h0"]` on the non-const object then inserts a null, and `get<double>()` throws. The catch leaves `chunk_m`, `crs`, `name` and `has_origin` at their defaults, so the diagnostics panel shows no world name. WorldForge terrain, saves and routes do not read `WorldInfo`. | Not filed. A one-line fix (`j.value("h0", 0.0)`) needs owner approval, because it changes legacy diagnostics |

## WorldForge launcher default timeout (found by the owner, fixed 2026-12-11)

`run_worldforge.ps1` defaulted to 180 minutes, beyond the guard's 3600 s maximum, so the default launch failed on D3D11 and D3D12. Fixed (default 60, validated 1-60) and retested with default parameters on both backends: MILESTONE_LEDGER §M1b "Owner playtest and launcher correction".

## M1b Python suite (2026-12-11, final M1b code)

628 run, 4 failed, 0 errors, 25 skipped (`D:\WorldForge\logs\m1b-python-suite.log`). Failures: `test_deterministic` (P-009, newly visible), `test_no_locale_dependent_text_io` (P-004), `test_castlefield_world_and_chunks` (protected store), `test_bundled_schemas_identical_to_repo` (P-003). The first suite run listed 21 encoding-guard locations: 9 were new WorldForge scripts (`acquire_materials.py`, `m1b_routes.py`, `m1b_perf.py`), a regression of mine caught by the caution below and fixed (explicit UTF-8); rerun of the guard lists exactly the original 12.

## Pre-existing performance defect found in M1b (recorded, not repaired in the existing engine)

| Check | Kind | Observation | Proposal |
|---|---|---|---|
| Frame-time trace, any world | HITCH (every second) | `main.cpp` writes `runtime_status.json` once per second on the frame thread through `write_file_atomic`, which calls `FlushFileBuffers` and a write-through `MoveFileExW`: one 46–86 ms frame per second on this machine. Legacy synthetic world baseline: 61 frames > 33 ms in 60 s (D3D11), 62 (D3D12). WorldForge route A with the write: 130 frames > 33 ms in 130 s, clustered at 1 s intervals; unchanged at a 30 % guard CPU cap (131), so not CPU throttling. Trace: `D:\WorldForge\tests\m1b-perf\d3d11-with-status-write\*.frames.csv`. WorldForge mode no longer writes this file (it has no revision store for tools to watch); the legacy path is unchanged | P-008: write the status file from a background thread, or without the flush (it is a monitoring file, not a save). Owner approval needed |

## In the WorldForge worktree (M1a check, 2026-12-11)

The same suite in `C:\Users\Work\.codex\worktrees\worldforge\gameengine` gives 619 run, 4 failed, 1 error, 56 skipped. All failures are on the list above. The differences are environmental: that worktree has no native tool builds (`build/tools`, `bobbin_texc`), so 31 more tests skip, including the two `test_textures` tests that fail in the V1.5 worktree. The encoding guard lists exactly the same 12 locations (no new violation). Log: `D:\WorldForge\logs\m1a-python-suite.log`.
