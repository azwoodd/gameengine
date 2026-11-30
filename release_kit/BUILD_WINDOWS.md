# Building Bobbin Mill on Windows (MSVC, D3D11 + D3D12)

Verified on the development PC with V1.1 plus the manual corrections now integrated in V1.2 (Ryzen 7 5800X,
RTX 3070, 16 GB, Visual Studio 2026 Build Tools / MSVC 19.51, Python 3.14.5, CMake 4.2.3). The V1.2 script
changes themselves have **not yet been re-run on Windows** — see `docs/v1.2/WINDOWS_CORRECTIONS.md`.

## Prerequisites

- Windows 10/11 x64.
- Visual Studio 2022 or newer (Community or Build Tools) with the **Desktop development with C++** workload
  (MSVC x64/x86 tools, Windows SDK) **and the individual component "C++ ATL for latest build tools
  (x86 & x64)"** — DiligentCore's D3D11/D3D12 backends include `atlbase.h` (correction W02).
- CMake 3.30+ (ozz-animation 0.17), Ninja (the developer shell ships one), Git, Python 3.12+.
- Roughly 20 GB free disk; keep the source path short if possible (e.g. `D:\bm\BobbinMill`).

## 1. Open an x64 developer environment

Some "Developer PowerShell" shortcuts open an **x86** target (correction W03). From a normal PowerShell in
the source root:

```powershell
. .\scripts\windows\Enter-DevShell.ps1
```

It locates Visual Studio with `vswhere` and runs its `Launch-VsDevShell.ps1 -Arch amd64 -HostArch amd64`.
Then check the machine (reports only; installs nothing):

```powershell
.\scripts\windows\Test-BuildPrereqs.ps1
```

It reports the shell target architecture, `cl.exe` version/target, ATL headers, Windows SDK, CMake, Ninja,
Git, Python, free RAM/disk and long-path settings.

## 2. Build

```powershell
./scripts/build_runtime.ps1             # 2 build workers
./scripts/build_runtime.ps1 -LowMemory  # 1 build worker — use this if the guard stopped the build (exit 125)
```

`build_runtime.ps1` re-runs the resource-guard self-tests, fetches and verifies the pinned dependencies
(`dependencies/pins.json` → `dependencies/lock.json`, which a verification run no longer rewrites), then
configures, builds and tests under `scripts/guard.py`, then builds the native asset tools and runs the
Python suite. Native stderr output such as `Target processor: x86_64` is no longer treated as a failure;
any non-zero exit code still stops the script (correction W04). Logs go to `docs/evidence/v1.2/windows/`.

The guard limits are unchanged (6 GiB job commit, 60 % CPU, 4 GiB free physical reserve, child cleanup).
Do not raise them to make a build faster; use `-LowMemory` instead.

Equivalent manual single-step build (as used on the development PC):

```powershell
$py = (Get-Command python.exe).Source; $cmake = (Get-Command cmake.exe).Source
& $py -B scripts/guard.py --timeout 3600 --memory-mib 6144 -- $cmake --build --preset windows-runtime --parallel 1
```

### Long paths (correction W06)

DiligentCore's SPIRV-Cross submodule contains paths longer than 260 characters. `scripts/fetch_deps.py`
now passes `-c core.longpaths=true` to its own git commands only; your global git configuration is not
changed. If a checkout under `third_party\checkouts` still reports missing files, delete that checkout folder
and rerun `python -B scripts/fetch_deps.py`. Setting `git config --global core.longpaths true` yourself, as
done on the development PC, also works.

### DirectXMath / DirectX-Headers (correction W05)

These two pins are only needed for MinGW and Linux builds of the asset tools. MSVC builds use the Windows SDK
copies, so `fetch_deps.py` skips them on Windows and `tools/native/CMakeLists.txt` no longer requires them.

## 3. Run

```powershell
build\windows-runtime\engine\BobbinMill.exe --world worlds\castlefield --backend d3d11
build\windows-runtime\engine\BobbinMill.exe --world worlds\castlefield --backend d3d12
python -B scripts/run_routes.py --engine build\windows-runtime\engine\BobbinMill.exe
```

To rebuild world stores from source (needs the native tools built above and the starter textures):

```powershell
python -B scripts/fetch_materials.py
python -B geo_worker/assemble.py --world worlds/castlefield
python -B tools/assetc/revision.py worlds/castlefield/store none --source worlds/castlefield/source/manifest.json
```

G0 backend comparison on the target PC (writes `benchmarks/results/bakeoff/summary.json`). Use the same
camera route for both backends; the screenshots recorded in V1.1 were taken from different positions and
are not a backend comparison:

```powershell
./scripts/backend_bakeoff.ps1 -Engine build\windows-runtime\engine\BobbinMill.exe
```
