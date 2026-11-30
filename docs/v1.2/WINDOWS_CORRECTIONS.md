# Bobbin Mill V1.2 — Windows correction register

Source: native Windows build and play-test of V1.1 (`c1b7674`) on the development PC (Ryzen 7 5800X,
RTX 3070 8 GB, 16 GB RAM, VS 2026 Build Tools / MSVC 19.51, Python 3.14.5, CMake 4.2.3), done after the V1.1
session ended. Fixes were applied by hand on that PC; none had been pushed. This register records how each is
now resolved in the repository.

Status vocabulary: PASS = criterion met with recorded evidence; PARTIAL = fixed and checked in the Linux
container, Windows re-run pending; NOT RUN; BLOCKED; FAIL. **No V1.2 change has been re-run on Windows yet.**
PowerShell could not be executed in the container (no `pwsh`), so `.ps1` changes are reviewed but unexecuted.

| ID | Problem found on Windows | Resolution in V1.2 | Files | Status |
|---|---|---|---|---|
| W01 | `Renderer.cpp` included Diligent D3D11/D3D12 interface headers before `<d3d11.h>`/`<d3d12.h>` (ID3D11Device, ID3D12Resource, GetD3D11Device… undeclared) | Native headers included first, exactly as the manual fix on the PC | `engine/render/Renderer.cpp` | PARTIAL: identical to the fix that compiled on the PC; Linux/Vulkan build unaffected (re-built in container) |
| W02 | `atlbase.h` missing (Diligent D3D backends need ATL) | Prerequisite checker looks for `atlmfc\include\atlbase.h` under `VCToolsInstallDir` / the cl.exe toolset and names the VS component; documented | `scripts/windows/Test-BuildPrereqs.ps1`, `release_kit/BUILD_WINDOWS.md` | PARTIAL (script not run on Windows) |
| W03 | Developer PowerShell opened an x86 target; checker misread cl.exe usage output as "unavailable" | `Enter-DevShell.ps1` finds VS with vswhere and runs `Launch-VsDevShell.ps1 -Arch amd64 -HostArch amd64` (no hard-coded path); checker reports `VSCMD_ARG_TGT_ARCH`, parses the cl banner anywhere in the output (stderr/stdout order is not fixed) with a directory-layout fallback for localised banners; `build_runtime.ps1` refuses a non-x64 developer shell | `scripts/windows/Enter-DevShell.ps1`, `Test-BuildPrereqs.ps1`, `scripts/build_runtime.ps1` | PARTIAL (not run on Windows) |
| W04 | `build_runtime.ps1` aborted on harmless native stderr (`Target processor: x86_64`) because `$ErrorActionPreference='Stop'` + `2>&1` | Each native step runs with `Continue` locally; stderr lines are stringified into the log; only a non-zero exit code is fatal (exit 125 explained as a guard stop). Added `-Jobs 1|2`, `-LowMemory` (1 worker), `-SkipTools`, `-SkipPythonTests`. Guard limits unchanged | `scripts/build_runtime.ps1` | PARTIAL (not run on Windows) |
| W05 | `tools/native/CMakeLists.txt` required DirectXMath and DirectX-Headers checkouts unconditionally while `pins.json` marks them Linux-only, so MSVC configuration failed | Checkouts required only for `MINGW OR NOT WIN32`, matching DirectXTex's own CMake (REQUIRED only on MinGW/non-Windows; optional on MSVC, which uses the Windows SDK copies). Pins/versions unchanged | `tools/native/CMakeLists.txt` | PARTIAL: Linux tools build re-verified in container; MSVC configure pending |
| W06 | SPIRV-Cross files not restored (paths > 260 chars) | `fetch_deps.py` passes `-c core.longpaths=true` to its own git calls on Windows (global config untouched); missing-file failures now explain the cause; checker reports registry `LongPathsEnabled` and git `core.longpaths` | `scripts/fetch_deps.py`, `Test-BuildPrereqs.ps1`, `BUILD_WINDOWS.md` | PARTIAL (not run on Windows) |
| W07 | (found in V1.2 review) `fetch_deps.py` rewrote the reviewed toolchain/evidence notes in `dependencies/lock.json` on every verification run, leaving the tree dirty after each Windows build | Verification keeps the reviewed fields; a changed tree digest now fails unless `--record` is given | `scripts/fetch_deps.py` | PASS (container: verification run leaves `lock.json` byte-identical) |
| W08 | Guard interrupted a 2-worker build on the 16 GB PC | Not a defect: guard behaved as designed. Single-worker path documented and scripted (`-LowMemory`); limits not weakened | `scripts/build_runtime.ps1`, `BUILD_WINDOWS.md` | PASS (policy unchanged) |

## Windows re-validation needed (in order)
1. `. .\scripts\windows\Enter-DevShell.ps1`, then `.\scripts\windows\Test-BuildPrereqs.ps1` → expect READY.
2. Delete the hand-downloaded DirectXMath / DirectX-Headers checkouts only if you want to prove W05 (optional).
3. `./scripts/build_runtime.ps1 -LowMemory` → all steps exit 0; logs in `docs/evidence/v1.2/windows/`.
4. `git status` afterwards: `dependencies/lock.json` must be unchanged (W07).
