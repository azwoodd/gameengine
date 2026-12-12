# WorldForge evidence index

Exact measured values only. Heavy logs stay local (path + SHA-256); compact summaries here.

## M2 overnight work by Claude Code, `e6d2925`..`5f52fc9`, 2026-12-12

Same machine. Every job ran under `scripts/guard.py` with one heavy job at a time. Logs are in `D:\WorldForge\logs`; each hash below is the SHA-256 of the `.log` followed by its `.log.err`. **Smoke** means real items 1–3 with synthetic canopy stand-ins for item 4 (scratch `smoke_bake.py`, not committed). Smoke outputs check scripts and determinism only. They are not evidence of ground quality, and their packs must not be published.

| Check | Commit | Result | Log [SHA-256 prefix] |
|---|---|---|---|
| Synthetic M1b regression, D3D11 and D3D12 (`D:\WorldForge\tests\m2-synthetic-regression`) | `e6d2925` | PASS A–E on both; C exit 77 as designed; restart identical; template unchanged `worldforge:synthetic-m1b:seed=0x57414c4b53454544:v1` | `m2-synthetic-d3d11` [9e019211], `m2-synthetic-d3d12` [015f1dd6] |
| Items 7 and 8 (validation) | — | OSGM15 1,540,925 B, sha256 `bf0ac81f…`; OSTN15 3,035,814 B, `5d6ed64d…`; published | `m2-acquire-7-8` [9e343268] |
| Item 9, OS Open Rivers 2026-10 (validation) | `2d43d0b` | `9/oprvrs_gpkg_gb.zip` 52,461,242 B, sha256 `abc676f979424772a9f52525b6acb30e1ae8ff6baa178e89c72a8a17e4f80678`, provider MD5 matched. Exactly one reviewed redirect to the pinned Azure host and path. No signed query in the manifest or logs | `m2-acquire-9b` [0f3f1210] |
| Dry-run pack (zero correction, labelled DRY RUN) `D:\WorldForge\tests\m2-dryrun-ground` | `9a4e347` | 644 tiles, manifest `ff9c51cacd1699e025d77799cf9c704abc9648fecbdae47b4278c56d7b4df1e3`, 17 s, peak 131 MB | `m2-dryrun-ground2` [0e742048] |
| Dry-run world, anchor 54.5778033, −3.3489327 (`m2_loweswater_runs.py`) | `9a4e347` | PASS on both. 4/4 refusals (pin, corrupt, missing, purpose). Route A: D3D11 60 ops, D3D12 59 ops; holes 0, penetration 0, seam 7.7e-5 m, GPU 105–108 MB. B restart identical. Substituted pack refused; the original still opens | `m2-dryrun-world-d3d11` [b4ae4351], `-d3d12` [425f50b2] |
| Smoke bake twice (before the outlet change) | `709ab1e` | exit 0, 18 s, peak 173 MB, 644 tiles; 1,321 files, 77,994,040 B, byte-identical. WorldCover Holme Wood cluster: 610 cells, 54.9 ha | `m2-smoke-bake` [5ada70fe], `-B` [fdd7dd7b], `m2-smoke-compare` [79a5ce5e] |
| D-28 objects, HEAD only (no transfer) | `709ab1e` | 031311033 tif 215,758,038 B ETag `…-26`; msk 6,215,877 B ETag (= MD5) `dc127580…`; geojson 35,802,591 B ETag `…-5`; total 257,776,506 B = D-28 cap | `m2-probe-south` [c981fb32] |
| Acquisition tests | `709ab1e` | 13/13 | `m2-green-south-pins` [8bb06b58] |
| OS Open Rivers layout | — | `Data/oprvrs_gb.gpkg`; `watercourse_link` LINESTRING EPSG:27700, 193,722 links; forms inlandRiver, lake, tidalRiver, canal | `m2-inspect-rivers` [9710444a] |
| Stream measure fixtures | `5f52fc9` | 5/5 | `m2-green-streams` [d20ccecd] |
| Lake basin flooding (smoke diagnostic) | — | Edge-only outlets: one filled flat of 1,184 play cells; 137 of 274 play stream cells on fill (121 deeper than 1 m); straight 45° channels along both shores | scratch `diag_flats.py`, `diag_streams.py` |
| Mapped water as outlets | `b5b11d8` | check_drainage 4/4 and check_bake_ground 13/13 (each new test seen failing first). WP3 default re-run reproduces manifest `545f9699…75bb` | `…check_drainage` [4d2d41cd], `…check_bake_ground` [1a1943a2], `m2-wp3-default-regression` [84b17ca9] |
| Smoke bake twice (with outlets) | `b5b11d8` | 1,321 files, 77,994,079 B, byte-identical. Filled play cells 11; stream cells on fill 5 | `-C` [729dd8d1], `-D` [cf3b40cf], `m2-smoke-compare-CD` [723c7967] |
| Streams vs OS (smoke ground) | `5f52fc9` | **FAIL**: 15.3 % of 6,617 m model length within 30 m of OS (target ≥ 90 %); 34.3 % of 2,641 m OS within 30 m of the model; 32 % for catchments ≥ 1 km². Not tuned | `m2-smoke-streams-C` [9961ce67] |
| Four-view runner on the smoke pack, D3D11 | `5f52fc9` | 4/4 screenshots; landed error ≤ 0.01 m; 0 holes. No water rendering yet, so the shore view shows flat ground. The car travels with the player | `m2-smoke-views-d3d11` [8f690b93] |

EA Survey endpoints for items 5 and 6, header-only (no body read). Search `POST https://environment.data.gov.uk/tiles/collections/survey/search`, no login. Tiles NY1020 (NY12sw) and NY1015 (NY11nw), `lidar_composite_dtm` and `lidar_composite_first_return_dsm`, 2022, 1 m. GET gives 200 application/zip with no redirect; transfer is chunked with no Content-Length, ETag or MD5; HEAD gives 405; `Range` is ignored (200). Logs `m2-probe-ea` [64e6f852], `m2-probe-ea2` [8acae8a9].

Item 4 (031311031: tif 164,740,478 B, msk 6,126,889 B, geojson 38,629,966 B) was still transferring in guarded 1,200 s slices at handoff. See CODEX_HANDOFF_FROM_CLAUDE.md.

## M2 live diagnostics at `82b3ed4`, 2026-12-12

Windows 11, Python 3.14.5, MSVC x64. All commands below were run from the WorldForge worktree under `scripts/guard.py` at 18% CPU. Use absolute executable paths. Set `PROJ_NETWORK=OFF`, one OpenBLAS, GDAL and OMP thread. Logs and the independent comparison script live in `D:\WorldForge\logs\m2-20261212`. Use fresh output paths.

- Build with CMake `--build --preset windows --target forge_tests worldforge_lattice --parallel 1` (512 MiB, 180 s). Run `build/windows/engine/forge/forge_tests.exe --golden tests/forge/golden/m1a_golden.txt --filter baked_height --tmp D:\WorldForge\tests\m2-baked` (512 MiB, 120 s). 2/2 passed.
- Python `-I -B` (384 MiB, 120–140 s). Run `tests/test_worldforge_m2_acquisition.py -v` and `tools/worldforge_bake/check_drainage.py`. Run `check_lattice.py`, `check_elevation.py` and `check_loweswater.py` in the same tools folder with `--exe` pointing to `build/windows/engine/forge/worldforge_lattice.exe`. Add `--golden tests/forge/golden/m1a_golden.txt` for lattice. 29/29 passed.
- Python `-I -B -u tools/worldforge_bake/loweswater.py --exe EXE --out DIR` (512 MiB, 480 s) twice into `D:\WorldForge\tests\m2-surface-A` and `m2-surface-B`. 644 tiles, 14.58 and 14.17 seconds, peaks 131,112,960 and 129,843,200 job commit bytes. Manifest SHA-256 `55624da65d7f9b35adc26017e595d5258dd073b32e14f9286b0587e42c8c57b3`.
- Python `-I -B tools/worldforge_bake/analyse_loweswater.py --out DIR` (384 MiB, 180 s), twice into `D:\WorldForge\tests\m2-drainage-shift-A` and `m2-drainage-shift-B`. Manifest SHA-256 `545f96994657a3d40ac7fe614594b9609403a025e8950f452b7e8a7a66e575bb`. `compare_pairs.py` (192 MiB, 120 s) compared every file in both pairs and checked payload hashes, 1,289 surface and 19 analysis files per run. All matched.

| Log | SHA-256 |
|---|---|
| acquisition-final.log | `c3c4842dc0f5c164b4e04c206d66da9b3e32f152e4ebdc60356ae1da66ffb513` |
| baked-build.log | `cc2513acca79580b6cdb3cac6b7632ed1eadff9a0c8c3d7d488b6d16dfb9d899` |
| baked-test.log | `492c31283cd9af891f5759371e8da94c1b5de724e877dbf6c7eeddf6dc46dd18` |
| compare-pairs.log | `018188ca359f4ce254e7706295169e114675ed22043b81a4883a5ad1c65f9c99` |
| data-check.log | `d43a99e1afc4ee7f9ebf8e99a1778d012f61648a7349a0847f9c51b303742ee8` |
| download-1-4-7-8.log | `1f566a2259f4c5637f65718413f8b4dfdd4689e6d111d1eec03f1989eb22fa47` |
| drainage-tests.log | `9d1ed0ede5ecc41c8e672e8e57206d9a1eb3f7198bf64231f2fa8946c2e3cbfe` |
| elevation-final.log | `c171bf2c49d023737af8ad8e51621ce56b53a2b372d05241c4aa90a6dd97b2f9` |
| lattice-final.log | `d559c4deb3b4029c6725f0bf0c607e8833b17fca1b8f53c1d54e052d9ad48270` |
| region-tests.log | `01954afd54b3b2cc2f81ca20be72a6ccbdd6c5b67d4bc22d0a4abeca98ed8c81` |
| wp2-realA.log | `72a05ccdcee2507787afece3290ce05fb9543f6634f63944a7e141e4b1584f06` |
| wp2-realB.log | `1d7bc887cadf64397e530ae10fb13482879c89dc9faa7019bda38c29c0265722` |
| wp3-shiftA.log | `2952cbde4174b123f2dd6728edfbca5a02e595cce266b9e90c499e5c4b46495a` |
| wp3-shiftB.log | `1ea6b5853ec3e670dea0d2166a8c764f47bd0804acd7f8d545a2ec1c5a0466b4` |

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
