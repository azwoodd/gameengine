# WorldForge environment baseline (2026-12-11)

Permanent record for the next agent. Planning and documentation only; no engine code, build scripts, worlds or launchers were changed.

## Git

- Local HEAD and remote `bobbinmill/v1.5`: `0abced6` (Reorganise WorldForge research pack and add handover docs). Pushed; local and remote agree.
- Previous baseline commit: `4baa5db`.
- Working tree: clean at the time of the check (`git status --short` empty). The `build/` folder is not tracked.

## Toolchain (confirmed)

- CMake 4.2.3 (`4.2.3-msvc3`): `C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe`
- CTest, Ninja: same BuildTools folder (`...\CMake\bin\ctest.exe`, `...\CMake\Ninja\ninja.exe`)
- MSVC 19.51.36246, cl.exe under `...\BuildTools\VC\Tools\MSVC\14.51.36231\bin\Hostx64\x64\`
- Windows SDK 10.0.28000.0
- Python 3.14.5 (on PATH)
- Blender 5.3: `C:\Program Files\Blender Foundation\Blender 5.3\blender.exe`
- Not used: Android SDK CMake 3.22.1 (too old; the build docs require CMake 3.30+).

The existing caches `build\windows-runtime\CMakeCache.txt` and `build\tools\CMakeCache.txt` record the same CMake path. Developer shell steps are in [handover/TOOLCHAIN.md](handover/TOOLCHAIN.md).

## Guard and resources

- Guard self-test (`scripts/guard_selftest.py`): PASS, exit 0.
- Guard assurance tests (`scripts/guard_audit.py`): 5 tests, OK, exit 0.
- Guarded CMake configure `--preset windows-runtime`: exit 0 (peak job commit about 106 MB).
- Guarded build `cmake --build --preset windows-runtime --parallel 1` (3600 s timeout): **blocked by the guard, exit 125**, twice.
  - First attempt: stopped at step 10 of 16 (`bobbin_probe.exe` linked). Guard reason: "Timeout or physical memory pressure". Free RAM was about 3.8 GiB at the start of the session and about 5 GiB at the time of the stop.
  - Retry: blocked at step 2 with the same reason. Free RAM about 5.4 GiB.
  - Cause is the guard's memory-pressure check, not a compiler error. No compile error was logged. Not yet resolved.
- Free RAM is about 16 GB total. Close other applications before retrying.

## Tests

Command (run under `scripts/guard.py`, 600 s timeout): `python -B -m unittest discover -s tests -v`

- Ran 619 tests in 57 s.
- Result: 584 passed, 6 failed, 1 error, 25 skipped, exit 1.
- Failures and errors (not repaired):
  - ERROR `test_synthetic_world.SyntheticWorldTest` (setUpClass)
  - FAIL `test_text_encoding.StaticGuard.test_no_locale_dependent_text_io`
  - FAIL `test_textures.TextureCompiler.test_real_material_round_trip`
  - FAIL `test_textures.TextureCompiler.test_sixteen_bit_normal_map`
  - FAIL `test_worldbuilder.MaterialTests.test_library_records_match_castlefield`
  - FAIL `test_worldbuilder.PathTests.test_castlefield_world_and_chunks`
  - FAIL `test_worldbuilder.SchemaTests.test_bundled_schemas_identical_to_repo` (the Blender add-on's bundled `source.v2.schema.json` differs from `schemas/`)
- Full log was written to a session scratch folder (`C:\Users\Work\AppData\Local\Temp\claude\s\037881515607\scratchpad\tests.log`) and is not committed. Re-run the command above to regenerate it.

## Remaining blockers

1. The guarded native build is blocked by the memory guard. Retry once free RAM is stable above the guard's requirements, or confirm the guard's job limits suit this machine.
2. Six failing and one erroring Python tests (listed above). Each needs owner or Opus review; they were not repaired.
3. The developer shell prints `'vswhere.exe' is not recognized` at start-up. It does not stop the shell, but `Enter-DevShell.ps1` looks for vswhere on PATH; worth noting in future.
4. Planned next stage: WorldForge planning, handled by Opus.

## Amendments (2026-12-11, planning session)

This record is kept as written. Corrections from the follow-up investigation, with evidence in [READINESS_AUDIT.md](READINESS_AUDIT.md):

- Test totals: **588 passed**, not 584 (four tests print output before `ok`, so `ok` landed on its own line). 588 + 6 failed + 25 skipped = 619. The set-up error left 9 `SyntheticWorldTest` tests unrun.
- Guard stops: the 3600 s timeout is ruled out (runs lasted 32 s and 4 s). The cause is available physical memory dropping below the 4 GiB floor during MSVC links.
- `runtime_tests.exe` is a corrupt partial link output; do not run it until the next build relinks it. `BobbinMill.exe` is intact and runs.
- Blocker 3 (vswhere message) is cosmetic: the developer shell still opened correctly as x64.
