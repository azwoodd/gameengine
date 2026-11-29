# Bobbin Mill — Windows validation steps

For a Windows 10/11 x64 PC (written for: Ryzen 7 5800X, RTX 3070 8 GB, 16 GB RAM). The tests go from A to F.
Do them in order. B to F are useful only after A passes. Each step says what to send back.

**Status of these scripts:** they were written and checked on Linux only. Nobody has run them on Windows
yet, so this run is their first real test. If a script fails, send its full console output.

The scripts read your system and write files under `validation_evidence\` inside the Engine folder. They never
install anything, change system settings, or start anything when the game starts. Every run has a time limit.

## 0. Preparation

1. Extract `Engine_V1.x.zip`. Any folder works, and spaces in the path are fine (for example
   `D:\Bobbin Test\Engine_V1.0`). Keep `SHA256SUMS.txt` and `WorldBuilder_V1.x.zip` next to the zip.
2. Open **Windows PowerShell** in the Engine folder: open the folder in Explorer, then File >
   Open Windows PowerShell (or Shift + right-click > "Open PowerShell window here"). Then type:
   ```powershell
   $S = ".\tools\scripts\windows"     # older archives: ".\source\scripts\windows"
   function run($n) { powershell -NoProfile -ExecutionPolicy Bypass -File "$S\$n.ps1" @args }
   ```
   `-ExecutionPolicy Bypass` applies only to that one command and changes no system setting.
   Every command below assumes this window.
3. Close games, browsers with many tabs, and video calls. The guarded runs stop when free RAM drops below 4 GiB.

## A. Precompiled Vulkan build (no compiling)

1. `run Collect-SystemInfo`. This records the Windows build, CPU, RAM, GPU name, driver version and, if
   installed, `vulkaninfo --summary`. It also creates `validation_evidence\notes.txt`. Write your
   observations there.
2. `run Test-ReleaseLayout -SumsFile ..\SHA256SUMS.txt`. This checks every file against the SHA-256 values in
   `release_manifest.json`, and checks the zips against `SHA256SUMS.txt`. Expected result: `RESULT: PASS`.
3. Double-click `Launch_Game.cmd`. A window opens on the canal towpath. Play for a minute, then close the window.
   The log is written to `bobbin_log.txt` next to the launcher.
   If Windows SmartScreen warns about an unknown publisher (the preview is unsigned), you decide whether
   to run it.
4. `run Run-LaunchCheck`. This starts the game in a window for 20 s and closes it automatically. Expected
   result: `Exit code 0 : ok`.
5. **If the game window does not open:**
   - Exit code **5** means the renderer did not start. The preview needs Vulkan 1.1. Install the current NVIDIA
     driver from nvidia.com, run on the monitor attached to the RTX card (not over Remote Desktop), close
     overlays and capture tools, then repeat step 4. Send `validation_evidence\launch\launch.log.txt`.
   - Exit code **3** or **6** means the world folder is damaged or incomplete. Extract the zip again.
   - Exit code **4** means SDL could not create a window.

## B. Basic gameplay

1. Play from `Launch_Game.cmd` (controls are in `docs\CONTROLS.md`). Write PASS or FAIL in `notes.txt` for each item:
   1. walk (W A S D) and look (mouse; click the window first, Tab or Esc releases the mouse);
   2. run (hold Left Shift); jump (Space) and land;
   3. car: walk to the hatchback, enter with E, drive with W/S/A/D and Space (handbrake), exit with E;
   4. swim: walk into the canal, swim to a low bank or the steps, keep moving forward or press Space to climb out;
   5. doors: E opens and closes them;
   6. warehouse: walk inside and through the interior door, with no loading screen;
   7. save and load: F5 saves, walk away, F9 brings you back.
   Note any stutter, visual errors or crashes.
2. Automated routes. These need **Python 3.12 or newer** from python.org (tick "Add python.exe to PATH"). Run
   `run Run-Routes`. This is the same as `python -B tools\scripts\run_routes.py`. Expected result:
   six `PASS` lines, then `assertions 38, failed assertions 0` and `RESULT: PASS (exit 0)`.
   **Send back** the console output. It is saved as `validation_evidence\routes\routes-windows.txt`, together
   with `summary.json`. Any `FAIL`, `ERROR` or a non-zero exit code means the test failed. Send the output either way.

## C. Blender WorldBuilder (Blender 4.5 LTS or newer)

The release does not yet contain everything a WorldBuilder project needs, so steps 2 and 3 work around it.
These steps are untested on Windows.
1. Blender: Edit > Preferences > Get Extensions > the drop-down (v) at top right > **Install from Disk** >
   choose `WorldBuilder_V1.x.zip`.
2. In the add-on preferences, set:
   - **Engine location**: `<Engine>\source`. This folder holds `tools\assetc`, `geo_worker` and `assets`.
   - **Native tools**: `<Engine>\tools\bin`.
3. Copy the folder `<Engine>\source\worlds\castlefield\source` into `<Engine>\worlds\castlefield\` so that
   `worlds\castlefield\source\manifest.json` exists. The world project needs `world.json`, `source\` and `store\`.
4. In the 3D Viewport, open Sidebar (N) > **WorldBuilder** and set the World project to `<Engine>\worlds\castlefield`.
   Click **Check Project** and write the result in your notes. A warning that no runtime was found is
   expected: you start the game yourself in step 5.
5. Start `Launch_Game.cmd` and leave it running.
6. Geo / Chunks: select chunk `c_0_0` and click **Load Chunk Into Scene**. Move one small prop (G, then X/Y)
   and click **Publish Collection** for that chunk's collection. Write down the new revision. The status
   should change to **active**, which means the engine acknowledged it, and the prop moves in the game.
7. Revisions panel: **Roll Back** to the previous revision. The prop returns to where it was.
8. *Optional* **Generate Adjacent** chunk. This needs a separate "GIS Python" (Python 3.12 with `numpy`,
   `shapely`, `rasterio`, `pyproj`) set in the add-on preferences. The GIS data cache is not shipped, so a new
   chunk also needs internet access to download the source data first (`docs\CASTLEFIELD_DATA.md`). Skip
   this step if you do not want to set that up.
9. Take screenshots of the panels. The collect script (last section) picks up the runtime acknowledgement
   and the revision list automatically.

## D. Native MSVC build (D3D11 + D3D12)

1. Open **"x64 Native Tools PowerShell / Developer PowerShell for VS 2022"** in the Engine folder and set `$S`
   and `run` as in step 0.2.
2. `run Test-BuildPrereqs`. This only reports. Requirements: MSVC x64, Windows SDK, CMake 3.30 or newer,
   Ninja, Git, Python 3.12 or newer, at least 4 GiB free RAM, and at least 20 GB free disk. Install anything
   marked `NO` yourself, then run it again until it says `READY`.
3. `powershell -NoProfile -ExecutionPolicy Bypass -File .\source\scripts\build_runtime.ps1`. This downloads
   the pinned dependencies from GitHub, then configures, builds and runs the tests. Each step runs under the
   resource guard (2 build workers, 60 % CPU, 6 GiB, 1 h per step), so expect a long run. Logs are written to
   `source\docs\evidence\v1\windows\`. If the build reports paths that are too long, move the Engine folder
   to a short path such as `D:\bm\` and start again.
4. Run the routes with the new build:
   `run Run-Routes -Engine .\source\build\windows-runtime\engine\BobbinMill.exe`.

## E. GPU backend comparison

Always use the same resolution, route and settings for every backend. Leave the PC alone while it runs.
- Precompiled preview (Vulkan only): `run run_bakeoff -NoGuard`
- MSVC build: `run run_bakeoff -Engine .\source\build\windows-runtime\engine\BobbinMill.exe -NoGuard`.
  This runs d3d11, d3d12 and vulkan. If the MSVC build has no Vulkan backend, the vulkan runs exit with an error. Report that.

Each backend runs 3 times, with 30 s of warm-up and 60 s measured, at 1920x1080 with vsync off. That takes
about 2 minutes per run. Results go to `validation_evidence\bakeoff\<mode>-1920x1080\summary.txt` and `.json`.
- `-NoGuard` gives **unguarded** numbers: no CPU cap, with a time limit. These are the numbers to use for
  gameplay benchmarks.
- Without `-NoGuard` the runs are **guarded**: the guard caps the game at 60 % CPU, so the frame times are
  lower than the PC can really do. Use guarded runs only to compare backends under identical caps. Never
  mix guarded and unguarded numbers.

## F. Rendered streaming soak

Start each stage only after the previous one passed. The scripts enforce this order.
1. `run Run-Soak -Stage Smoke` (60 s along `tests\benchmarks\routes\castlefield_canal.json`)
2. `run Run-Soak -Stage Ten` (10 min)
3. `run Run-Soak -Stage Thirty` (30 min)
4. Synthetic city: `run Run-Soak -World synthetic -Stage Smoke`, then `Ten` and `Thirty`. These use the
   `synthetic_rapid_loop.json` route.

Each stage prints `PASS` or `FAIL` and writes `validation_evidence\soak\<world>-<stage>.json`, `.csv`, `.log`
and `.result.json`.

You can stop safely at any time. Closing the window ends the run normally, and the report is still written,
but the stage is marked FAIL because it ended early. Ctrl+C in PowerShell stops it at once, without a report.
Add `-NoGuard` for an uncapped run. The default guarded run stops if free RAM drops below 4 GiB.

## What to send back for the independent audit

1. `run Collect-Evidence`. This creates **one zip** next to the Engine folder, named
   `validation_evidence_<date>-<time>.zip`. It contains `validation_evidence\` (system info, layout check,
   launch, routes, bake-off, soak, build checks, `notes.txt`), `bobbin_log.txt`, the WorldBuilder
   acknowledgement and logs, and the MSVC build logs if you built.
2. Before collecting, the script replaces your Windows user name, profile path and computer name with
   placeholders. It collects no saves, documents or other personal files. Only hardware, OS and driver
   details go in. Open the zip and check it before you send it.
3. Send that zip and any screenshots.
