# Building Bobbin Mill on Windows (MSVC, D3D11 + D3D12)

Prerequisites: Windows 10/11 x64, Visual Studio 2022 or newer with the "Desktop development with C++"
workload (MSVC, Windows SDK), CMake 3.30+ (ozz-animation 0.17 requires it), Ninja, Git, Python 3.12+.

```powershell
# x64 Developer PowerShell, from the source root
./scripts/build_runtime.ps1
build\windows-runtime\engine\BobbinMill.exe --world worlds\castlefield --backend d3d11
build\windows-runtime\engine\BobbinMill.exe --world worlds\castlefield --backend d3d12
```

`build_runtime.ps1` re-runs the resource-guard self-tests, fetches and verifies the pinned
dependencies (`dependencies/pins.json` → `dependencies/lock.json`), then configures, builds and tests
under `scripts/guard.py`. Logs go to `docs/evidence/v1/windows/`.

To rebuild world stores from source (needs the native tools built above and the starter textures):

```powershell
python -B scripts/fetch_materials.py
python -B geo_worker/assemble.py --world worlds/castlefield
python -B tools/assetc/revision.py worlds/castlefield/store none --source worlds/castlefield/source/manifest.json
```

G0 backend comparison on the target PC (writes `benchmarks/results/bakeoff/summary.json`):

```powershell
./scripts/backend_bakeoff.ps1 -Engine build\windows-runtime\engine\BobbinMill.exe
```
