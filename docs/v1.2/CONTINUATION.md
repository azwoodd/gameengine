# Bobbin Mill V1.2 — continuation checkpoint

**Read this first.** Updated continuously during the V1.2 session (2026-11-30, cloud Linux container,
4 cores, no GPU, no Windows, no PowerShell). Authoritative brief: the V1.2 development brief from the user
(saved in summary in `docs/v1.2/BRIEF_SUMMARY.md`).

- Branch: `claude/epic-franklin-4vhntb` (V1.2 development branch; based on V1.1 `c1b7674` of
  `claude/v1-implementation`, which is untouched). `main` is untouched.
- Latest commit: see `git log -1` (this file is updated in the same commit as each milestone).

## Completed
1. Branch established from V1.1 `c1b7674`; dependency pins re-fetched and verified (all 11 OK).
2. Windows corrections W01–W08 (`docs/v1.2/WINDOWS_CORRECTIONS.md`): Renderer D3D include order, ATL check,
   x64 dev-shell helper + detection, build script stderr handling + `-LowMemory`, DirectXMath/Headers
   platform consistency, long paths, lock.json no longer rewritten by verification.

## Current task
Phase A gameplay defects (vehicle, swimming) — see `docs/v1.2/GAMEPLAY_DEFECTS.md` once written.

## Remaining (priority order)
1. Vehicle defects: wheel render interpolation, body/wheel geometry, rollover (COM / track / grip /
   anti-roll), recovery, seat pose, water interaction, exits from water.
2. Swim direction (pose authored for +Z-forward; character faces -Z).
3. Regression tests for each (runtime_tests).
4. WorldBuilder audit (Blender 5.3/4.5 in container if available) and Blender-first authoring workflow.
5. Vehicle template (Blender) → compiled vehicle → drivable in runtime.
6. Humanoid skeleton standard + external rig import.
7. Animation import/retarget/blend; motion capture research; rendering.

## Windows verification still required
Everything in `docs/v1.2/WINDOWS_CORRECTIONS.md` "Windows re-validation needed".

## Commands to resume (Linux container)
```bash
python3 -B scripts/fetch_deps.py                 # verify pins (no lock rewrite)
python3 -m venv /tmp/venv && /tmp/venv/bin/pip install cmake==3.31.10   # runtime build needs CMake >= 3.30
sudo apt-get install -y libxcursor-dev libxi-dev libxrandr-dev libxss-dev libxtst-dev libxinerama-dev libxfixes-dev libvulkan-dev
cmake --preset linux-runtime && cmake --build build/linux --parallel 2   # policy: at most 2 workers
build/linux/engine/runtime_tests .
python3 -B -m unittest discover -s tests
```
`scripts/guard.py` is Windows-only (Job Objects); on Linux keep builds at 2 workers.

## Uncommitted work / experiments
None at the time of writing.
