# BobbinMill build toolchain (confirmed 2026-12-11)

Future agents: use these paths. Do not repeat the search for CMake.

## Confirmed toolchain

| Tool | Path / version |
|---|---|
| CMake 4.2.3 (`4.2.3-msvc3`) | `C:\Program Files (x86)\Microsoft Visual Studio\18\BuildTools\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\cmake.exe` |
| CTest | `...\BuildTools\Common7\IDE\CommonExtensions\Microsoft\CMake\CMake\bin\ctest.exe` (same folder as CMake) |
| Ninja | `...\BuildTools\Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe` |
| MSVC | 19.51.36246, `...\BuildTools\VC\Tools\MSVC\14.51.36231\bin\Hostx64\x64\cl.exe` |
| Windows SDK | 10.0.28000.0 (also 10.0.26100.0 and 10.0.22621.0 installed) |
| Visual Studio | Visual Studio Build Tools 2026 (install folder `18\BuildTools`) |
| Python | 3.14.5 (`python.exe` on PATH) |
| Blender | 5.3 at `C:\Program Files\Blender Foundation\Blender 5.3\blender.exe` |

Evidence: the existing CMake caches `build\tools\CMakeCache.txt` and `build\windows-runtime\CMakeCache.txt` record `CMAKE_COMMAND` at the path above, and `CMAKE_MAKE_PROGRAM` at the Ninja path above. `docs/evidence/v1.5/windows/configure.txt` records MSVC 19.51.36246 from the same BuildTools install. `release_kit/BUILD_WINDOWS.md` records CMake 4.2.3.

**Do not use** the Android SDK's CMake, `C:\Users\Work\AppData\Local\Android\Sdk\cmake\3.22.1\bin\cmake.exe`. It is older than the documented minimum of CMake 3.30 and is not the toolchain used for previous builds.

## Developer shell requirement

The build scripts call `Get-Command cmake.exe`, `ctest.exe` and `python.exe`. `cmake.exe` is not on the normal PATH, so the x64 developer shell must be opened first, in a PowerShell session at the repository root:

```powershell
. .\scripts\windows\Enter-DevShell.ps1
Get-Command cmake.exe | Select-Object -ExpandProperty Source
```

The output should be the CMake path above. `Enter-DevShell.ps1` uses vswhere and `Launch-VsDevShell.ps1 -Arch amd64 -HostArch amd64`. Do not use an x86 developer shortcut. Note that `Enter-DevShell.ps1` locates Visual Studio with `-latest`, which returned the BuildTools 18 instance in this check.

## Resource requirement

`scripts/guard.py` refuses to start a job while free physical RAM is below 4 GiB. On 2026-12-11 free RAM was about 3.8 GiB of 15.9 GiB, so guarded builds will not start until memory is freed. Close other applications first. Do not change the guard limits.
