# V1.1 validation corrections: B06 route runner and Windows validation kit

Author: validation/tools agent. This file is for the lead to merge. It changes no gate status. Date: 2026-11-29.
Base commit: `c6d7284`. All changes are uncommitted in the working tree.

## B06: the packaged route runner reported success after running nothing

**Reproduced.** I built an extracted-release layout in a temporary folder whose path contains spaces, using
the paths of the real package: the runner in `tools/scripts/`, the routes in `tests/routes/`, the engine in
`bin/` and the world in `worlds/castlefield`. The v1.0 runner (`git show HEAD:scripts/run_routes.py`) set
`ROOT = parents[1]`, which is `Engine_V1.0/tools`. It globbed `tools/tests/routes`, found nothing, printed
nothing and exited **0**. The fixed runner ran all six routes in the same layout and passed (38 assertions).
Evidence: `docs/evidence/v1.1/routes-release-layout.txt`.

**Fix** (`scripts/run_routes.py`):
- Root: `--root`. Otherwise the runner walks up from its own folder, then from the current folder, to the
  nearest folder that contains `tests/routes/*.json`.
- Default engine: the first file that exists, checking only `.exe` paths on Windows and only non-`.exe`
  paths elsewhere:
  - `bin/BobbinMill.exe`
  - `build/windows-runtime/engine/BobbinMill.exe`
  - `bin/BobbinMill`
  - `build/linux/engine/BobbinMill`

  `bin/BobbinMill` is the only addition to the list you specified. It lets the Linux test layout work.
- Defaults: the world is `<root>/worlds/castlefield`, which must contain `store/active`. Data is
  `<root>/data` if present and is passed as `--data`.
- Output folder: `--out`. Otherwise `<root>/docs/evidence/v1/routes`, as before, when that folder exists
  (the source repository), or `<root>/validation_evidence/routes` (the release).
- Each route becomes PASS, FAIL or ERROR:
  - PASS: exit 0 and every assertion passed.
  - FAIL: exit 10 and at least one assertion failed.
  - ERROR: any other exit code, a timeout, an engine that cannot start, a missing or unreadable report, a
    route with zero assertions, or an exit code that contradicts the report (for example exit 0 with a
    failed assertion).
  - The runner deletes stale reports before each route, so an old report cannot hide a run that produced none.
- Selection:
  - All six mandatory routes are required unless the run is narrowed with both `--pattern` and `--allow-partial`.
  - Zero routes discovered, zero routes matched, or a missing mandatory route is a setup error (exit 2) and
    no route runs.
- Output:
  - `summary.json` holds the discovered, selected, skipped, missing_mandatory, executed, passed, failed and
    errored routes, the assertion totals, each route's result and command, the platform and the Python version.
  - The console prints one line per route, the counts, and `RESULT: PASS|FAIL (exit N)`.
  - Each route also gets a `<route>.log` file with the engine's stdout and stderr.
- Runner exit codes: 0 means every selected route ran and passed. 1 means a route failed or errored.
  2 means a setup error. 130 means Ctrl+C.
- The six routes and their assertions are unchanged. On Linux, their state hashes are identical to
  `docs/evidence/v1/routes/*.json`.

**Tests** (`tests/test_run_routes.py`, 15 cases, about 5 s; the real-engine cases skip when
`build/linux/engine/BobbinMill` is missing):
- source-repository runs: one route with `--allow-partial`, and all six;
- extracted layout with spaces, run from another folder (checks that saves land in the release world, not the
  source tree);
- the runner copied loose, finding its root from the current folder;
- a missing mandatory route, and `--pattern` without `--allow-partial`;
- a deliberately failing expectation (exit 10, then FAIL, then runner exit 1);
- a zero-assertion route (ERROR);
- no root, a wrong route folder, an empty route folder, a pattern that matches nothing, a missing engine;
- fake engines that exit 5, 0, 10 or 1 without a report (ERROR), and one that exits 0 with a failed
  assertion in its report (ERROR).

Evidence: `docs/evidence/v1.1/routes-unittest.txt`, `routes-source.txt` (a full source run; all six PASS,
38/38) and `routes-release-layout.txt`.

## Windows validation kit (untested on Windows)

`release_kit/WINDOWS_VALIDATION.md` and `scripts/windows/`:

| Script | What it does |
|---|---|
| `_common.ps1` | Shared helpers: root discovery, quoting of arguments with spaces, process runs with a time limit, guarded runs, redaction of user and computer names. |
| `Collect-SystemInfo.ps1` | Records OS, CPU, RAM, GPU and driver. |
| `Test-ReleaseLayout.ps1` | Checks every file against the manifest SHA-256 and the zips against `SHA256SUMS.txt`. |
| `Run-LaunchCheck.ps1` | Test A: a bounded windowed launch. |
| `Run-Routes.ps1` | Test B: the six routes. |
| `Test-BuildPrereqs.ps1` | Test D: reports the build prerequisites and installs nothing. |
| `run_bakeoff.ps1` | Test E: the backend comparison, guarded or `-NoGuard`. Vulkan only for the preview binary; d3d11, d3d12 and vulkan for an MSVC build. |
| `Run-Soak.ps1` | Test F: 60 s, 10 min and 30 min stages, each started only after the previous one passed. |
| `Collect-Evidence.ps1` | Builds one redacted zip of the evidence. |

The scripts are written for Windows PowerShell 5.1 and are ASCII only. I could not run them or even parse
them here. I tried to syntax-check them with a downloaded PowerShell, but the sandbox did not allow running
it, so the only check was a balanced-bracket count. **They are untested on Windows.**

## Findings for the lead, release owner and tools owner (I did not edit these files)

1. **Packaging the kit.** In the base commit, `package_release.py` copied only named scripts. The working
   tree now has a concurrent edit by another owner. It copies `scripts/windows` to `tools/scripts/windows/`
   and `WINDOWS_VALIDATION.md` to the release root. The guide and the script help text use
   `tools\scripts\windows`. The scripts find the root through `release_manifest.json`, so they work from any
   folder inside the release, including the `source/` snapshot. The existing `release/Engine_V1.0.zip`
   predates them.
2. **`backend_bakeoff.ps1` cannot run from the release root.** It uses `scripts\guard.py` and
   `benchmarks\routes\castlefield_canal.json`. The release has `tools\scripts\guard.py` and
   `tests\benchmarks\routes\...`. It also runs only d3d11 and d3d12, while the preview binary is Vulkan only.
   `scripts/windows/run_bakeoff.ps1` resolves both locations. I did not edit the original.
3. **WorldBuilder cannot use the release layout directly.** The add-on's `engine_report` expects these under
   the engine location: `tools/assetc/revision.py`, `geo_worker/`, a runtime in `bin/` or `build/`, and
   `assets/starter_materials.json`.
   - `Engine_V1.0/` lacks `geo_worker/`. It is shipped as `tools/geo_worker/`, so chunk generation is
     unavailable.
   - `Engine_V1.0/` also lacks `assets/starter_materials.json`. It exists only in `LICENSES/materials/` and
     `source/assets/`.
   - `Engine_V1.0/source/` has the tools but no runtime.
   - `worlds/castlefield/` has `store/` but no `source/`. Load Chunk needs `source/chunks`, and a full publish uses `source/manifest.json` as its base when it exists.
     `source/worlds/castlefield/` has `source/` but no `store/`.

   The guide works around this: engine location `source\`, native tools `tools\bin`, copy
   `source\worlds\castlefield\source` into `worlds\castlefield\`, and start the engine with `Launch_Game.cmd`.
   That workaround is unverified.

   Fix options for the lead:
   - (a) ship `worlds/castlefield/source/` plus `geo_worker/` and `assets/starter_materials.json` at the release root;
   - (b) have the add-on also look in `tools/geo_worker` and `LICENSES/materials`.

   Also, `source/tex/` is not tracked in git, so it is absent from both copies. Whether a transform-only
   delta publish needs it has not been checked.
4. **Benchmark route paths in the docs are wrong for the release.** `BUILD_WINDOWS.md`, the help text of
   `backend_bakeoff.ps1` and the task text say `benchmarks\routes\...`. In the release the path is
   `tests\benchmarks\routes\...`.
5. **The guard stops on low free memory.** `guard.py` aborts a run with exit 125 when available physical
   memory falls below 4 GiB. On a 16 GB PC with the game and a browser open, a 30-minute soak may stop this
   way. The guide tells the user to close heavy applications and offers `-NoGuard`.
6. **Stopping a run early.** When the window closes, the engine receives `SDL_EVENT_QUIT`, ends its loop and
   still writes `--report`; I confirmed this by reading the code. What Ctrl+C in the console does on Windows
   (immediate termination, with the guard's Job Object cleaning up) has not been verified. The guide says no
   report is written in that case.
7. **The data cache is not shipped.** The release packages `data/` without `cache`. Generating a new chunk
   needs network acquisition (`geo_worker/acquire.py`) and a GIS Python with numpy, shapely, rasterio and
   pyproj. The guide marks this step optional.
8. **The MSVC build has no world of its own.** `source/worlds/castlefield` has no `store/`, because the store
   is not tracked in git. Runs with the MSVC build therefore use the release `worlds\castlefield`, which
   `Run-Routes.ps1` and `run_bakeoff.ps1` pick by default. Whether the MSVC build includes the Vulkan backend
   is unknown. `run_bakeoff.ps1` records the exit code and continues.
9. **Proposed schema change (needs lead approval).** The mandatory route list is hard-coded in
   `run_routes.py`. A small route manifest, such as `tests/routes/manifest.json` with names and a mandatory
   flag, would let packaging and the runner share one list. Not done.
10. **Behaviour kept from v1.0.** A source-repository run without `--out` still overwrites the tracked
    `docs/evidence/v1/routes/`, as v1.0 did. The runs I recorded used a scratch `--out`.

## Remaining checks

- Everything on Windows:
  - the PowerShell scripts themselves;
  - `run_routes.py` with `bin\BobbinMill.exe`;
  - paths with spaces under Windows quoting.
- The full `python -B -m unittest discover -s tests` suite was not rerun by this agent. Other agents are
  editing engine files at the same time. Only `tests.test_run_routes` was run.
