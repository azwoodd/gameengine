# Known pre-existing test failures (baseline `b3b4384`)

Any failure **not** on this list is a regression. Remove an entry only when it passes, recording the commit. Causes: [READINESS_AUDIT.md](READINESS_AUDIT.md) §5.

| Test ID | Kind | Cause (short) | Proposal |
|---|---|---|---|
| `test_synthetic_world.SyntheticWorldTest` (setUpClass; 9 tests not run) | ERROR | Starter material images git-ignored and absent | P-005 |
| `test_textures.TextureCompiler.test_real_material_round_trip` | FAIL | Same | P-005 |
| `test_textures.TextureCompiler.test_sixteen_bit_normal_map` | FAIL | Same | P-005 |
| `test_worldbuilder.MaterialTests.test_library_records_match_castlefield` | FAIL | Same | P-005 |
| `test_worldbuilder.PathTests.test_castlefield_world_and_chunks` | FAIL | Needs compiled Castlefield store (protected, out of scope) | none |
| `test_worldbuilder.SchemaTests.test_bundled_schemas_identical_to_repo` | FAIL | Add-on schema copy lacks `base_terrain` | P-003 |
| `test_text_encoding.StaticGuard.test_no_locale_dependent_text_io` | FAIL | 12 `read_text()` calls without encoding in Manchester `geo_worker` modules | P-004 |

Expected totals with these only: 619 run, 588 passed, 6 failed, 25 skipped, 1 error (environment-dependent skips may vary).

**Caution for new `geo_worker` code:** `test_no_locale_dependent_text_io` is already red, so it cannot flag a new violation. Until P-004 lands, check its output list: any entry outside the 12 listed files/lines is a regression.

## Pre-existing runtime defect found in M1b WP0 (recorded, not repaired)

| Check | Kind | Observation | Proposal |
|---|---|---|---|
| Legacy synthetic world, guarded D3D11 run with the `synthetic_rapid_loop` route | CRASH (intermittent) | 2 of 3 runs ended at ~22 s with an uncaught C++ exception (0xe06d7363), at the same moment as the existing "revision rejected after swap: collision around the player did not become ready" path; the third run and the D3D12 run completed (exit 0). An early screenshot (8 s) succeeded, so screenshots are not the cause. Minidumps: `D:\WorldForge\baseline\reports\BobbinMill-crash-20261211-200702.dmp`, `-200919.dmp`. Unconfirmed hypothesis (no PDB/cdb available): the acknowledgement write at the rejection point (`store.write_ack`, `main.cpp`) is not wrapped in try/catch, and `write_file_atomic` (`Core.cpp`) throws "replace failed" when `MoveFileExW` fails, for example while another process (antivirus, indexer) holds the file — consistent with an intermittent crash | P-007: catch or retry that write as the status write already does; investigate with symbols first. Separate from WorldForge; owner approval needed |

## In the WorldForge worktree (M1a check, 2026-12-11)

The same suite in `C:\Users\Work\.codex\worktrees\worldforge\gameengine` gives 619 run, 4 failed, 1 error, 56 skipped. All failures are on the list above. The differences are environmental: that worktree has no native tool builds (`build/tools`, `bobbin_texc`), so 31 more tests skip, including the two `test_textures` tests that fail in the V1.5 worktree. The encoding guard lists exactly the same 12 locations (no new violation). Log: `D:\WorldForge\logs\m1a-python-suite.log`.
