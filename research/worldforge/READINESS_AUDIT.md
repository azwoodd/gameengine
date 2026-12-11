# WorldForge readiness audit

Date: 2026-12-11. Author: Claude (Opus 5.5), first planning session. Read-only investigation; no engine code, build script, world or launcher was changed.

Labels: **Confirmed** (checked against files, logs or command output in this session), **Inferred** (reasoned from confirmed facts), **Unknown**.

## 1. Repository

| Check | Result |
|---|---|
| Remote | `https://github.com/azwoodd/gameengine.git` (Confirmed) |
| Branch / HEAD | `bobbinmill/v1.5` at `b3b4384`, equal to the remote (Confirmed) |
| Status | Clean before this session's documentation (Confirmed) |
| Baseline ancestry | `4baa5db` (research baseline) is an ancestor of `0abced6` → `b3b4384` (Confirmed) |
| Other worktree | `...\Documents\Codex\2026-12-09\...\work\gameengine-source` on `claude/bobbin-v1.4` (Confirmed; not touched) |
| Engine size | `engine/` 18,432 lines of C++ (Confirmed) |

## 2. Hardware and toolchain

- CPU AMD Ryzen 7 5800 (8 cores), 16 GB RAM (15.87 GiB visible), NVIDIA RTX 3070 8 GB, driver 32.0.16.1060 (Confirmed; the handover says "5800X", the OS reports "5800").
- Free disk: C: 341.8 GB, D: 270.6 GB (Confirmed).
- Toolchain: see [handover/TOOLCHAIN.md](handover/TOOLCHAIN.md). CMake 4.2.3-msvc3, Ninja 1.13.2, MSVC 19.51.36246, Windows SDK 10.0.28000.0, Python 3.14.5, Blender 5.3 (Confirmed).

## 3. Why the guard stopped both builds (exit 125)

### Evidence

1. `scripts/guard.py` line 187 raises one message, "Timeout or physical memory pressure", for two different conditions: elapsed time over `--timeout`, or `GlobalMemoryStatusEx` available physical memory below 4 GiB. The CPU ceiling, cancellation, mutex and launch failures all have different messages (Confirmed, source).
2. Timing from the log files' creation and last-write times (Confirmed):
   - build 1: 14:58:50 → 14:59:22, **32 s**;
   - build 2: 14:59:29 → 14:59:33, **4 s**.
   Both were run with `--timeout 3600`. **The timeout is ruled out.** The only remaining branch is available memory below 4 GiB.
3. What the build was doing when stopped (Confirmed from `build/windows-runtime/.ninja_log` and file times):
   - build 1 compiled 5 objects (4–5 s each) and linked `bobbin_probe.exe` (finished 22.6 s into Ninja), then started the next link and was stopped about 9 s later;
   - build 2 ran the glob check (0.2 s) and started linking `runtime_tests.exe`. The file was written at 14:59:30 and the job was stopped by 14:59:33.
   - Both stops happened during MSVC **links**, which are the most memory-hungry steps of this build (Inferred; link peak was not measured).
4. Machine memory at rest while this agent ran (Confirmed, sampled 2026-12-11 ~15:20):
   - available 5.3–5.7 GiB of 15.87 GiB; free-and-zero page list only 2 MB (everything else is in use or standby);
   - committed 15.2 GB of a 36.4 GB commit limit;
   - Claude desktop: 15 processes, 2.55 GB working set; Chrome: 19 processes, 2.14 GB; Defender 0.47 GB.
   - So the guard's 4 GiB floor left about **1.3–1.7 GiB** of headroom for the compiler and linker.
5. The 6 GiB **job commit cap** was not involved. Exceeding it makes an allocation inside the compiler fail (an "out of heap space" style error from the tool, with the tool's own exit code). Neither log shows that. The guard does not stop a job because of its own commit (Confirmed, source).
6. The same refusal happened on 2026-12-09 (`docs/v1.5/VALIDATION_2026-12-09.md` §"Preservation and environment"); it passed after the owner freed memory (Confirmed, document).

### Conclusion

| Possible cause | Verdict |
|---|---|
| Real whole-machine memory pressure (other applications + link) | **Cause** (Confirmed by elimination plus memory sampling; the exact dip below 4 GiB was not captured because the guard does not log the available value) |
| Guard accounting error | Not indicated. The available-memory reading is the Windows value the guard is designed to use |
| Timeout | Ruled out (32 s and 4 s against 3600 s) |
| CPU ceiling | Ruled out (different message; peak sampled CPU in the guarded test run was 32%) |
| Compiler or code error | Ruled out for these two runs (no compiler diagnostic; configure passed) |

**This is the guard working as designed.** It must not be weakened. The fix is operational: run builds when at least about 7 GiB is available (for example with Chrome closed), and diagnose with better logging.

### Proposals (not applied; owner approval needed because they touch safeguards or scripts)

- **P-001 guard diagnostics:** split the message into "Timeout after N s" and "Available physical memory X GiB below 4 GiB floor", and log the available value and the job's current commit at the moment of the stop. This adds evidence and does not change any limit.
- **P-002 preflight threshold:** `scripts/windows/Test-Preflight.ps1` passes at 80% memory load, which on this machine is about 3.2 GiB available, below the guard's own 4 GiB floor. It could refuse unless available memory ≥ 4 GiB + an expected job peak (proposed 2.5 GiB for a link). This makes it stricter, not looser.
- **Operational rule (no change needed):** before a guarded build, close Chrome and other large applications, then check available memory ≥ 7 GiB.

## 4. Existing binaries

| File | State | Evidence |
|---|---|---|
| `build/windows-runtime/engine/BobbinMill.exe` | **Usable.** Complete PE image; `--help` runs under the guard and exits 0 | Built 2026-12-11 03:56; sections end exactly at file size |
| `bobbin_probe.exe` | Complete; relinked by build 1 | PE intact |
| `streaming_tests.exe`, `BobbinMillExplorer.exe`, `bobbin_catalogue.exe` | Complete but **stale**: their objects were recompiled in build 1 and they were not relinked | `.ninja_log` |
| `runtime_tests.exe` | **Corrupt.** 2,097,152 bytes, no PE signature, zero-filled: the output of the killed link | PE header check |
| `build/tools/bobbin_texc.exe`, `bobbin_meshtool.exe` | Present (2026-12-09) | Not exercised |

Whether `BobbinMill.exe` includes the last engine commit `eb832b1` (04:13 UTC) is **Unknown**. It was built 17 minutes before that commit was recorded, which is consistent with "built, then committed" but not proof. Ninja will relink `runtime_tests.exe` on the next build (its build-log entry predates its recompiled object; Inferred from Ninja's rules). Nobody should run that file directly until then.

## 5. Python test suite

Command: `python -B -m unittest discover -s tests -v` under the guard (600 s). The full log was kept outside the repository.

### Totals, reconciled

- Runner summary: `Ran 619 tests`, `FAILED (failures=6, errors=1, skipped=25)`.
- Actual output: **588 passed** + 6 failed + 25 skipped = 619. The earlier "584 passed" in ENVIRONMENT_BASELINE.md was a counting error: four tests print output before their `ok`, so `ok` appeared on its own line.
- The error is a **class set-up** error in `SyntheticWorldTest`. Its **9 tests did not run** and are not in the 619.
- Skip reasons (25): Linux builds or POSIX scripts absent (13), Castlefield data or GIS caches absent (10), Windows probe or `jsonschema` absent (2).

### Each failure

| Test | Classification | Root cause (Confirmed) | Pre-existing? | Blocks WorldForge? |
|---|---|---|---|---|
| `test_synthetic_world` set-up (ERROR) | Asset / environment | `assets/materials/**/*.jpg` and `*.png` are git-ignored; only `provider_record.json` files are tracked. The image files were never acquired in this worktree | Yes. The cause is repository state | No |
| `test_textures` ×2 | Asset / environment | Same missing images. The tests' skip guard checks the folder exists, not the files, so they fail instead of skipping (weak guard) | Yes | No |
| `test_worldbuilder` `test_library_records_match_castlefield` | Asset / environment | Same missing images make texture paths `None` | Yes | No |
| `test_worldbuilder` `test_castlefield_world_and_chunks` | Environment (protected data) | Needs a compiled Castlefield store; `worlds/castlefield` holds only tracked source. Castlefield is protected and out of WorldForge scope | Yes | No |
| `test_worldbuilder` `test_bundled_schemas_identical_to_repo` | **Genuine repository defect** | `schemas/source.v2.schema.json` gained a `base_terrain` property in Manchester commits `f60e0f4` and `7694c6b`. The Blender add-on's bundled copy was last changed in `2dbb94d` and lacks it (3-line difference) | Yes, introduced 2026-12-10/11 | No |
| `test_text_encoding` `test_no_locale_dependent_text_io` | **Genuine code-hygiene defect** | 12 `read_text()` calls without `encoding=` in Manchester `geo_worker` modules (`city_blockouts.py`, `infrastructure.py`, `playable.py`, `playable_sources.py`) added in later Manchester commits | Yes | **Indirectly.** A test that is already red cannot reveal a new violation in new `geo_worker` code (S1) |

"Pre-existing" means the root cause is in committed history or ignored local data from before this session. No earlier full-suite Windows log exists in `docs/evidence/` to compare against (Confirmed by search), so it cannot be shown which run first failed.

### Proposals (not applied)

- **P-003:** copy `schemas/source.v2.schema.json` into `blender_addon/schemas/` (touches the WorldBuilder add-on, so it is a separate approval).
- **P-004:** add `encoding="utf-8"` to the 12 calls (mechanical; touches paused Manchester modules, so it needs the owner's approval).
- **P-005:** acquire the starter material images from their `provider_record.json` sources (a download; needs the download approval rule), or leave them absent and keep these 4 results on a known-failure list.
- Until then, the WorldForge branch will record the 7 known failures by test ID. Any **new** failure is a regression (see S17).

## 6. Native tests

`runtime_tests` and `streaming_tests` (CTest) were **NOT RUN** in this session because the build did not complete. The last recorded Windows results are 425/0 and 536/0 at V1.4 (`docs/v1.4/WINDOWS_PLAN.md`) and CTest 5/5 at V1.5 (`docs/evidence/v1.5/windows/ctest.txt`).

## 7. Does anything block WorldForge?

- **Planning: nothing blocks it.**
- **Implementation (M1)** needs one guarded baseline build to finish, followed by CTest and the Python suite with the known-failure list. Prerequisite: about 7 GiB available memory at build time (owner action: close large applications). No code change is required to unblock it.
- No WorldForge system depends on the failing Castlefield, Manchester or starter-material tests.

## 8. Data facts checked for M1 planning

- Copernicus DEM GLO-30 heights are relative to the **EGM2008 geoid** (EPSG:3855), horizontal WGS84 (EPSG:4326). They are not ellipsoidal heights. ECEF conversion therefore needs geoid undulation N (h = H + N). Sources: [Copernicus dataspace collection](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM), [Earth Engine catalogue](https://developers.google.com/earth-engine/datasets/catalog/COPERNICUS_DEM_GLO30_2024_1?hl=en) (Confirmed from search snippets; the handbook datum section itself was not read).
- GLO-30 is a **surface** model: woodland canopy raises it. Holme Wood at the proposed Loweswater site is exactly such an area, so S1 needs canopy de-biasing and LiDAR comparison (Inferred).
- Licence: free, worldwide, including reproduction; a source notice is required, and a modified-data notice for derivatives ([licence PDF](https://documentation.dataspace.copernicus.eu/APIs/SentinelHub/Data/DEM/resources/license/License-COPDEM-30.pdf)). The search did not surface an explicit sentence on commercial use. **Read the full licence before any commercial release** (open item D-07).
- Jolt `HeightFieldShape` (vendored copy, Confirmed in source): sample count must be at least 2 blocks; `SetHeights` regions must be multiples of the block size; heights are quantised to 8 bits per block by default; **`SetHeights` clamps values to the original shape's min/max range**. This affects the terrain-collision choice (see S2).
