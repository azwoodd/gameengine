# WorldForge evidence index

Exact measured values only. Heavy logs stay local (path + SHA-256); compact summaries here.

## M2 offline development, 2026-12-12

[Integrated checks](M2_OFFLINE_CHECKS.md#integrated-checks) passed after the earlier standalone stage below.

Base 42d5dd0. Guarded standalone checks on proposed changes passed (6 lattice, 4 elevation, 7 acquisition and inventory). See [offline evidence](M2_OFFLINE_CHECKS.md). Pending integrated build, live data, production bake, runtime integration and acceptance. M2 remains open.

## Historical readiness checks

| Test / check | Commit | Environment | Command | Timestamp | Expected | Actual | Result | Artifact |
|---|---|---|---|---|---|---|---|---|
| Guard self-test | b3b4384 | Win 11, dev shell | `python -B scripts/guard_selftest.py` | 2026-12-11 14:58 | PASS | PASS | PASS | Haiku session log (not kept) |
| Guard assurance | b3b4384 | same | `python -B scripts/guard_audit.py` | 2026-12-11 14:58 | 5 OK | 5 OK | PASS | scratch `audit.log` (not kept) |
| Configure `windows-runtime` | b3b4384 | same | guarded `cmake --preset windows-runtime` | 2026-12-11 14:58 | exit 0 | exit 0, 5.9 s, peak commit 106 MB | PASS | scratch `configure.log` |
| Build `windows-runtime` #1 | b3b4384 | same, ~5 GiB available | guarded `cmake --build --preset windows-runtime --parallel 1` | 2026-12-11 14:58:50 | exit 0 | guard exit 125 after 32 s during a link | BLOCKED | READINESS_AUDIT §3 |
| Build `windows-runtime` #2 | b3b4384 | same | same | 2026-12-11 14:59:29 | exit 0 | guard exit 125 after 4 s during `runtime_tests.exe` link | BLOCKED | READINESS_AUDIT §3 |
| Python suite | b3b4384 | same | guarded `python -B -m unittest discover -s tests -v` | 2026-12-11 14:59 | all pass | 619 run: 588 pass, 6 fail, 25 skip; 1 class set-up error (9 not run) | FAIL (pre-existing causes) | READINESS_AUDIT §5, [KNOWN_FAILURES.md](KNOWN_FAILURES.md) |
| Engine binary smoke | b3b4384 | same | guarded `BobbinMill.exe --help` | 2026-12-11 (Opus) | exit 0 | exit 0, usage printed | PASS | this row |
| Binary integrity | b3b4384 | same | PE section check (PowerShell) | 2026-12-11 (Opus) | complete PE | `BobbinMill.exe`, `bobbin_probe.exe`, `streaming_tests.exe` complete; `runtime_tests.exe` 2 MiB zero-filled, no PE header | PARTIAL | READINESS_AUDIT §4 |
| Native CTest | — | — | — | — | — | — | NOT RUN | build incomplete |

## M1a (branch `worldforge/main`, 2026-12-11)

Logs are under `D:\WorldForge\logs\` (SHA-256 prefix in brackets). Environment: Windows 11, Ryzen 7 5800, 16 GB; MSVC 19.51.36246 via BuildTools 18; CMake 4.2.3; preset `windows` (Release) unless stated; every build and test ran under `scripts/guard.py`.

| Test / check | Commit | Command | Expected | Actual | Result | Artifact |
|---|---|---|---|---|---|---|
| SQLite download verification | — | SHA3-256 of `sqlite-amalgamation-3550000.zip` | matches sqlite.org | `d1ae05ff…b824214`, 3,076,745 bytes | PASS | `third_party/sqlite/README.md` |
| Clean rebuild, all `windows` targets | af58a63 | `cmake --build build\windows --clean-first` | exit 0, 0 warnings | exit 0, 0 warning lines | PASS | `20261211-155324-clean-build.log` [18ba6b84] |
| CTest `windows` | af58a63 | `ctest --test-dir build\windows` | 3/3 | `mesh_fixture`, `coordinates`, `forge_tests` passed (100%) | PASS | `20261211-155324-ctest.log` [f7de1c3d] |
| Golden values, Debug build | af58a63 | Debug `forge_tests --filter golden` | equal to Release goldens | 3/3 golden tests pass | PASS | `20261211-155324-debug-golden.log` [d8a30e3c] |
| forge_tests full | c10af48 | `forge_tests --golden … --tmp D:\WorldForge\tests\m1a` | 40/40 | 40 passed, 0 failed; build 0 warnings | PASS | `20261211-155832-hardening2-tests.log` [9ccb835a] |
| Python suite in WorldForge worktree | 1f21a99 | `python -B -m unittest discover -s tests -v` | no failure outside KNOWN_FAILURES | 619 run: 4 fail, 1 error, 56 skip; all on the known list; encoding guard lists the same 12 locations | PASS (no regression) | `m1a-python-suite.log` [a21fbe2c] |
| Native runtime build + runtime CTest | — | — | — | not run: 6.1–6.6 GiB available (Chrome open); WorldForge worktree has no `third_party/checkouts` | BLOCKED | CURRENT_STATE |
| Loop miscompile reproduction (T-18) | working tree | `forge_tests --filter tile_keys_globally` under a 512 MiB cap | pass | original loop: job cap hit, exit 0xC0000409; hoisted bound: pass, 2.4 MB | FINDING | `repro-run.log` [ca8d2453], `hoist-run.log` [0a04dc16] |

Key measurements (`MEASURE` lines in the forge_tests log): geodesy round trip 3.2 nm; re-anchoring 2.8 nm; 1,000-frame drift 0.47 nm; level-16 tile edges 107.92–152.87 m (mean 142.04 m); seams exact (heights and double positions) on all 24 face edges and 8 corners, float gap < 0.1 mm; 1,000-op store commit mean 34.6 ms, p95 44.2 ms; store file 2.51 MB; replay 42.5 s; naive WAL-less copy kept 20 of 23 ops.

## M1b (branch `worldforge/main`, 2026-12-11)

Same environment as M1a plus RTX 3070 for runtime runs. Full WP0 table: [MILESTONE_LEDGER.md](MILESTONE_LEDGER.md) §M1b.

| Test / check | Commit | Command | Expected | Actual | Result | Artifact |
|---|---|---|---|---|---|---|
| Shared checkouts integrity | 1360fe6 | `python -B scripts/worldforge/verify_checkouts.py` | present pins match | 9/9 present trees match and are clean; 2 Linux-only pins absent (documented) | PASS | `wp0-verify-checkouts-after-build.log` |
| Runtime build + CTest (unmodified engine) | 7efae01 | guarded `cmake --build --preset windows-runtime --parallel 1`; `ctest --preset windows-runtime` | exit 0; 6/6 | build 497 s; 6/6 | PASS | `20261211-163614-wp0-*.log` |
| Starter materials (P-005) | b0ca654 | `python -B scripts/worldforge/acquire_materials.py --reference <V1.4> --download` | every file equals its provider record | 12 sets, 36 files, 0 failures | PASS | `wp0-materials.json` |
| Legacy benchmark D3D11 / D3D12 | 7efae01 | guarded `BobbinMill.exe --world <synthetic> --camera-route synthetic_rapid_loop --benchmark …` | exit 0 | D3D11 p95 5.08 ms; D3D12 p95 4.78 ms (RTX 3070) | PASS (1 of 3 D3D11 runs; 2 crashed: KNOWN_FAILURES) | `D:\WorldForge\baseline\reports\wp0-legacy-*.json` |
| forge_tests incl. brush coalescing | b0ca654 | `forge_tests --tmp D:\WorldForge\tests\…` | all pass, 0 warnings | 52/52; held strokes: 0 of 107 refused, max 5 queued, edit-to-durable p95 155 ms | PASS | `20261211-201730-m1b-coalesce2-tests.log` |
| Acceptance routes A–E, D3D11 | M1b commit | `python -B scripts/worldforge/m1b_routes.py --out D:\WorldForge\tests\m1b --backend d3d11` | summary PASS | 57/57 checks; restart identical (88 ops); crash recovered op 103 with the accepted hash; soak loops identical | PASS | `D:\WorldForge\tests\m1b\d3d11\`, `evidence/m1b/routes-summary-d3d11.json` |
| Acceptance routes A–E, D3D12 | M1b commit | same with `--backend d3d12` | summary PASS | same results | PASS | `D:\WorldForge\tests\m1b\d3d12\`, `evidence/m1b/routes-summary-d3d12.json` |
| Uncapped performance, routes A and E | M1b commit | `python -B scripts/worldforge/m1b_perf.py --out D:\WorldForge\tests\m1b-perf --backend <b>` | measured (D-15) | 359–360 fps; p95 5.05–5.33 ms; 0 frames > 33 ms; edit visible p95 82–84 ms; durable p95 37–38 ms (RTX 3070 only) | MEASURED | `evidence/m1b/perf-*.json` |
| Hitch attribution | M1b commit | same, with and without the status write, and at a 30 % guard CPU cap | cause found | per-second 46–86 ms frame = existing `runtime_status.json` flushed write (P-008); not CPU throttling (130 vs 131 long frames) | RECORDED | `D:\WorldForge\tests\m1b-perf\d3d11-with-status-write\` |
| Mesh vs heightfield collision | M1b commit | guarded `worldforge_collision_bench.exe <json>` | measured | mesh ≤ 0.6 mm error, 24 ms build; heightfield 42–65 mm, 0.57 ms | MEASURED; mesh kept | `evidence/m1b/collision_bench.json` |
| Screenshots (actual engine frames) | M1b commit | taken by routes A and B | edits visible, saved state shown | after edits and after restart, both backends | OWNER REVIEW | `evidence/m1b/*.png` |
| Python suite | M1b commit | guarded `python -B -m unittest discover -s tests -v` | no new failures | 628 run, 4 F, 0 E, 25 skipped; all 4 recorded; 9 new encoding-guard hits in WorldForge scripts fixed, guard back to the original 12 | PASS (no unrecorded failure) | `m1b-python-suite.log` |
