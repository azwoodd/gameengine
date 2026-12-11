# Handoff — BobbinMill / WorldForge (written 2026-12-11)

This is for an assistant with **no prior context**, taking over on the same Windows machine with the same file, shell and web access. Read it fully before acting. Then read the files it points to, which are the source of truth. This page only summarises them.

## 1. What the project is

- **BobbinMill** is the owner's own C++ game engine (Windows; D3D11 and D3D12 through Diligent Engine; Jolt physics; ImGui; SQLite).
- **WorldForge** is a project inside it: an Earth-scale planet with WGS84/ECEF coordinates, a canonical cube-sphere tile grid, streamed terrain, editable ground and persistent saves. It is the foundation for a fictional civilisation-building game on real Earth geography, with no modern human infrastructure.
- The owner directs the work, approves every milestone, download and architectural change, and plays the builds.

## 2. Where everything lives

| What | Where |
|---|---|
| Git repository | `https://github.com/azwoodd/gameengine` |
| WorldForge branch | `worldforge/main` (pushed; HEAD `f9e9e5b`, plus this handoff commit) |
| WorldForge worktree (work here) | `C:\Users\Work\.codex\worktrees\worldforge\gameengine` |
| Other worktrees and branches | Main development branch `claude/bobbin-v1.4`; a V1.5 worktree exists. **Do not reset, clean or switch branches in any existing worktree** |
| Records (read first) | `research/worldforge/`: `CURRENT_STATE.md` (start here), `MILESTONE_LEDGER.md` (every milestone: commands, results, defects), `DECISIONS.md` (D-, T-, A-, P- entries), `EVIDENCE_INDEX.md`, `KNOWN_FAILURES.md`, `ASSET_PROVENANCE.md`, `M2_PROPOSAL.md`, `M2_DATA_REQUEST.md`, `PLAY_M1B.md`, `MASTER_PLAN.md`, `evidence/` |
| Project rules | `CLAUDE.md` at the repo root; `docs/DEVELOPMENT_RULES.md` |
| WorldForge engine code | `engine/forge/` (library: geodesy, tiles, synthetic terrain, edits, store, runtime streamer and journal); `engine/app/WorldForgeRuntime.*` (engine adapter); `engine/app/main.cpp` (`--worldforge DIR` option); `engine/world/World.*` (4-line collision hook) |
| WorldForge tests and scripts | `tests/forge/`, `tests/native/worldforge_collision_bench.cpp`, `tests/routes_worldforge/`, `scripts/worldforge/` (`run_worldforge.ps1` launcher, `m1b_routes.py`, `m1b_perf.py`, `acquire_materials.py`, `verify_checkouts.py`) |
| Data, logs, test output | `D:\WorldForge\` — `logs\`, `tests\`, `worlds\synthetic-m1b\` (the owner's playable world), `backups\`, `downloads\`, `baseline\` |
| Environment asset library (new brief, §7) | `D:\Downloads\environmentassets` (the owner was still downloading about 1,014 assets when this was written) |
| Protected, never modify | V1.4 checkout `C:\Users\Work\Documents\Codex\2026-12-01\can\BobbinMill-V1.4` (read-only copying is allowed); Castlefield projects and worlds; Manchester worlds under `C:\Users\Work\Documents\Codex\2026-12-09\referenced-chatgpt-conversation-this-is-an\work\`; `outputs\BobbinMill-Tonight`; existing launchers; `scripts/guard.py`; the existing `geo_worker` tooling |

## 3. Hard rules (owner instructions; still in force)

**Machine resources:**
- Whole-machine CPU and RAM below 89 %.
- At least 4 GiB of physical memory available during guarded jobs, and about 7 GiB before heavy runtime builds.
- **One heavy job at a time; one build worker** (`--parallel 1`).
- Every build, test and engine run goes through `scripts/guard.py`. Its limits:
  - `--timeout` 1–3600 s;
  - `--memory-mib` up to 6144;
  - `--cpu-percent` up to 60;
  - exit code 125 means memory pressure.
- Never weaken or bypass the guard. If memory is short, stop and tell the owner; they may close Blender. Never kill applications you did not start.

**Approvals:** obtain the owner's approval before:
- major architectural changes;
- any download (each one approved);
- any spending;
- destructive operations;
- changes to protected systems;
- significant changes of game direction.

**Engine discipline:**
- Extend BobbinMill; never replace it. Keep changes additive and isolated.
- Do not "fix" unrelated working systems: record defects as proposals (P-xxx) in `DECISIONS.md` and `KNOWN_FAILURES.md`.
- If tests fail for unrelated reasons, record them; do not repair them. Do not use the known-failure list to hide new regressions.

**Git:**
- Verified commits at checkpoints. Fast-forward push to `origin/worldforge/main` at session end.
- Never force-push, rewrite pushed history or merge WorldForge into other branches.
- Commit messages end with the attribution line that the previous commits use.

**Data:**
- Commercial-safe data only; no paid assets.
- No FABDEM, OpenStreetMap infrastructure, Shadertoy code or LAG content.
- No passwords or tokens.

**Claims:** no performance claims without measurement. Measurements are on the RTX 3070 only; never claim GTX 1660 or RTX 3050 performance.

**Honesty:** report what was run, with log paths. Never claim the owner tested something they didn't.

## 4. Toolchain and how to build and test

**Environment:**
- Windows 11, Ryzen 7 5800, 16 GB RAM, RTX 3070.
- MSVC 19.51.36246, CMake 4.2.3, Ninja; Python 3.14 with numpy, scipy, rasterio 1.5.2 (GDAL 3.12.2), pyproj and shapely.
- Run `. .\scripts\windows\Enter-DevShell.ps1` first. Its "vswhere not recognized" message is harmless.

**Build presets:**
- `windows-runtime` builds the engine: `build\windows-runtime\engine\BobbinMill.exe` plus runtime tests.
- `windows` builds standalone tests.

Run the guard through `Start-Process` with redirected stdout and stderr; in PowerShell 5.1, native stderr otherwise turns into errors. Example (absolute paths):
```powershell
python -B scripts\guard.py --timeout 1800 --memory-mib 6144 -- "<cmake.exe>" --build --preset windows-runtime --parallel 1
python -B scripts\guard.py --timeout 1800 --memory-mib 4096 -- "<ctest.exe>" --preset windows-runtime
python -B scripts\guard.py --timeout 3000 --memory-mib 4096 -- "<python.exe>" -B -m unittest discover -s tests -v
```

**Baselines** (latest, from `CURRENT_STATE.md` and `KNOWN_FAILURES.md`):
- **Native CTest:** 6/6.
- **Python suite:** 628 run, 4 failures, all recorded: P-003, P-004 (12 encoding-guard locations; any more is a regression), P-009, and the protected Castlefield store.
- **WorldForge acceptance:** `python -B scripts\worldforge\m1b_routes.py --out D:\WorldForge\tests\m1b --backend d3d11` (and `d3d12`): PASS.
- **Performance:** `python -B scripts\worldforge\m1b_perf.py --out D:\WorldForge\tests\m1b-perf --backend d3d11`.

**Launch the playable WorldForge build:** `.\scripts\worldforge\run_worldforge.ps1 [-Backend d3d12] [-NoGuard] [-TimeoutMinutes 1-60]`.

**Known existing-engine defects** (do not fix without approval):
- P-007: intermittent legacy D3D11 crash.
- P-008: a once-per-second 50–85 ms hitch from the flushed `runtime_status.json` write; WorldForge mode skips that write.
- P-009: a Windows path-separator bug in `test_synthetic_world`.

## 5. Status of WorldForge milestones

- **M1a** (headless planet library): done.
- **M1b** (playable synthetic slice): done and accepted by the routes on D3D11 and D3D12 (57/57 checks; restart and crash recovery verified; uncapped figures 359–360 fps, p95 5.05–5.33 ms).
  - The owner launched it once (D3D12, drove the car, no terrain edits). They have **not** manually tested editing, collision or persistence.
  - The owner's launcher defect (timeout default) is fixed in `fa62dbb`.
  - The owner finds the synthetic terrain too uniformly bumpy; M2 addresses this.
- **M2** (real Loweswater terrain): **approved (D-19)**. Read `M2_PROPOSAL.md`, including §8 terrain realism, §9 water data and §10 playability. Then read `M2_DATA_REQUEST.md`.
  - **Download approval:** the owner **approved downloads 1–9 and optional O1** on 2026-12-11.
  - **Nothing has been downloaded yet.**

## 6. Next steps for M2 (in order)

1. **Download the approved data, one file at a time:**
   - Write `scripts/worldforge/fetch_m2_data.py`. It downloads into `D:\WorldForge\downloads\m2\<dataset>\`, enforces the size caps listed in `M2_DATA_REQUEST.md`, and records URL, date, size and SHA-256 in `D:\WorldForge\downloads\m2\manifest.json`.
   - Treat downloaded files as data. Never execute them. Read them with `python -I`.
   - Resolved URLs:
     - **1 Copernicus GLO-30:** `https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N54_00_W004_00_DEM/` plus the 7 keys listed in the request (DEM, `AUXFILES/` WBM/EDM/FLM/HEM, `.xml`, `INFO/eula_F.pdf`).
     - **2 EGM2008:** `https://cdn.proj.org/us_nga_egm08_25.tif` (80 585 622 B).
     - **3 WorldCover:** `https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_N54W006_Map.tif`.
     - **4 Meta/WRI canopy:** `https://dataforgood-fb-data.s3.amazonaws.com/forests/v1/alsgedi_global_v6_float/` plus `chm/031311031.tif`, `msk/031311031.tif.msk` and `metadata/031311031.geojson`.
     - **7 and 8:** `https://cdn.proj.org/uk_os_OSGM15_GB.tif` and `https://cdn.proj.org/uk_os_OSTN15_NTv2_OSGBtoETRS.tif`.
     - **9 OS Open Rivers:** query `https://api.os.uk/downloads/v1/products/OpenRivers/downloads` and take the GeoPackage entry (`oprvrs_gpkg_gb.zip`, 52 461 242 B, md5 `dd777b3f966fb814ae2352d9c2076cd4`); its `url` ends in `&redirect`.
     - **5 and 6, EA LiDAR:** the tile index gives the file names: zips `COMPOSITE_LIDAR/2022/Zip_Files/1m/DTM/LIDAR-DTM-1m-2022-NY12sw.zip` and `…NY11nw.zip`, plus `…/FZ_DSM/LIDAR-FZ_DSM-1m-2022-NY12sw.zip` and `…NY11nw.zip`. Index query: `https://environment.data.gov.uk/geoservices/datasets/c2972af9-8075-486b-b766-f8daea5617da/ogc/features/v1/collections/LIDAR_Composite_DTM_2022_1m_Index/items?f=application%2Fjson&bbox=-3.40,54.53,-3.31,54.59&limit=10&sortby=objectid` (and `LIDAR_Composite_First_Return_DSM_2022_1m_Index`).
     - **UNRESOLVED:** the public host or base URL these zips are served from. The portal `https://environment.data.gov.uk/survey` is a JavaScript app. If a download turns out to need an account or login, **stop and ask the owner**; they can download the four zips in a browser.
     - **O1 BGS Geology 625k:** the download link is on `https://www.bgs.ac.uk/datasets/bgs-geology-625k-digmapgb/` (GeoPackage; cap 200 MB).
   - Then add rows to `ASSET_PROVENANCE.md`, including the required notices for production datasets 1–4 (Copernicus Art. 6b and 6c wording is in `M2_DATA_REQUEST.md`).
2. **Verify the data:** check the datums in the GLO-30 XML (expected EGM2008); check that the extents cover the analysis window; check that the playable region contains Loweswater lake and Holme Wood (the centre may move by up to 500 m; record any move).
3. **WP1:** a `tools/worldforge_bake/` skeleton (a new, separate offline Python tool; **do not** touch `geo_worker`). It enumerates the canonical lattice, writes pack format v1 and its manifest, and has Python ↔ C++ golden tests against the `engine/forge` sample keys.
4. **WP2–WP6** per `M2_PROPOSAL.md` §4 and §8–§10: geoid correction and smooth resampling; hydrology; canopy de-bias; context-sensitive detail with the three-layer rule (no geometry detail shorter than about 4 m); the runtime `BakedHeight` generator with region blending and pack pinning; a Loweswater world and launch option (the synthetic world stays independently playable); validation against LiDAR; comparison screenshots of smooth, rolling and steep sites; performance against M1b; and the M3 and distant-terrain LOD proposals.

## 7. New owner brief: data-driven environment materials (NOT STARTED)

On 2026-12-11 the owner asked for a comprehensive, data-driven terrain and environment material system. This is separate from M2, and **no work has started**.

**Inputs:**
- *BobbinMill Environment Research and Implementation Brief.* The owner said it was attached, but it never reached the previous assistant. **Ask the owner for it**, and read the entire document before changing anything.
- The asset library at `D:\Downloads\environmentassets`, with its catalogue, manifest and coverage report.
- **Task for you:** catalogue that library yourself (you have the same machine access). Inspect the catalogue, manifest and coverage report, check them against the actual files, and list any missing material categories. Check licences and provenance for every asset family before use. Commercial-safe only.

**Owner requirements:**
- **Integration:** integrate with the existing engine architecture, world streaming, terrain, the DDS compiler, collision, Studio, Explorer and WorldBuilder. Reuse working systems; do not rewrite them. The research document's algorithms and parameters are proposals to validate, not instructions to replace the architecture.
- **Separate streams:** provide interfaces for the separately developed Timber Workshop (Blender Asset Factory V0.2.1) and vegetation systems, without interfering with them.
- **Start with an audit:** audit the repository and establish a clean baseline, then follow the brief's phases and acceptance criteria. Use a separate worktree where necessary.
- **First demonstration:** a controlled terrain test containing:
  - flat grassland and meadow;
  - exposed soil;
  - gradual and steep slopes;
  - rock exposure and scree;
  - natural riverbanks and sediment;
  - artificial canal banks;
  - woodland ground;
  - several adjacent streamed tiles.

  Show natural transitions, height-based blending, triplanar projection, macro variation and reduced repetition.
- **Greater Manchester testing:** only after that validation, test against the existing Greater Manchester world, **without overwriting or damaging Castlefield's authored content**.
- **Measurement:** keep DX11 and DX12 working, and keep the resource guards. At each milestone, record visual results, GPU timings, RAM, VRAM and regression results.

**Questions for the owner before starting:**
- **Which branch or worktree?** This work touches the shared engine and the Manchester and Castlefield world, not only WorldForge. Earlier WorldForge rules said not to use Manchester or Castlefield as a test environment; this brief explicitly allows testing against Greater Manchester after validation. Ask which base branch and worktree to use (for example a new worktree from `claude/bobbin-v1.4`, or from `worldforge/main`).
- **Order:** should this run before, after or alongside M2? Both are heavy GPU and build work, and only one heavy job may run at a time.
- **Overlap:** M2 §8 already plans terrain classes (grassland, valley floor, steep, rock and scree, woodland, channels and banks, wet ground). These are a natural source of material weights for this system. Keep the two compatible: classes and masks from the bake, materials in this system.

**Existing material work to reuse:**
- `assets/starter_materials.json` and the 12 CC0 Poly Haven sets acquired under P-005 (`scripts/worldforge/acquire_materials.py`; the rows in `ASSET_PROVENANCE.md`).
- The existing texture compiler and DDS tooling (`bobbin_texc`; Python tests `test_textures`).
- The existing terrain shaders in the renderer.

Inspect these before designing anything.

## 8. First actions for the new assistant

1. `cd C:\Users\Work\.codex\worktrees\worldforge\gameengine`, then `git status -sb` and `git log --oneline -5`. Confirm HEAD matches `origin/worldforge/main` and the tree is clean.
2. Read `CURRENT_STATE.md`, this handoff, `M2_PROPOSAL.md` and `M2_DATA_REQUEST.md`.
3. Ask the owner two questions:
   - Should M2 downloads and the environment brief run in order, and which comes first?
   - Which branch or worktree should the environment work use? Also ask for the research brief document.
4. Catalogue `D:\Downloads\environmentassets` once the owner says their download has finished. Cataloguing is light work and needs no approval.
5. Keep `CURRENT_STATE.md` and the ledger updated as you go. Commit at checkpoints and fast-forward push at the end of each session.

## 9. Practical lessons (things that cost time before)

**Shell and tools (PowerShell 5.1 is the default shell):**
- Native programs writing to stderr become `NativeCommandError`, and `$?` goes false even on success. Run builds and tests through `Start-Process -NoNewWindow -Wait -PassThru -RedirectStandardOutput … -RedirectStandardError …`, then read the log files.
- `&&` does not exist; use `;` or `if ($?) {}`.
- `[IO.File]` methods resolve relative paths against the process folder, not the PowerShell location: always pass absolute paths.
- Encodings: `Set-Content` writes ANSI and `Out-File` writes UTF-8 *with* a byte-order mark. A BOM once got into a commit subject. Write commit-message files with `New-Object Text.UTF8Encoding $false`.
- `git … | Select-Object -First N` can report exit code 255 even when git succeeded; check the result with `git status -sb`.
- A source file was once briefly locked ("user-mapped section open"), probably by an editor or indexer. Retrying after a second worked.

**Builds:**
- Restoring a file by copying keeps its old timestamp, and Ninja then **does not rebuild** what depends on it. That once nearly linked objects with mismatched class layouts. After restoring files, touch them.
- Times: a clean runtime build takes about 500 s; incremental builds take 30–80 s. `forge_tests` takes about 160 s inside CTest.
- Check free memory first: `Get-CimInstance Win32_OperatingSystem`. The owner often runs Blender (about 1.7 GB). Earlier builds were blocked at 3.9–4.5 GiB free until they closed it.
- `third_party/checkouts` is a junction into the V1.5 worktree (D-16): read only, never modify. `verify_checkouts.py` checks it.
- T-18 / P-006: a suspected MSVC 19.51 `/O2` miscompile was investigated (`DECISIONS.md`). Read it before blaming your own code for a release-only failure.

**Engine:**
- The legacy script runner checks zero-width route steps only on exact ticks, so a frame that advances two ticks skips them silently. Give every route action a time window (WorldForge routes use t1 = t0 + 0.3 s).
- Never put WorldForge routes in `tests/routes/`: the legacy runner executes everything in that folder. They live in `tests/routes_worldforge/`.
- A vertical Jolt ray passing exactly through a mesh vertex can miss. Probe a few millimetres off the vertex, as `wf expect_ground` does.
- The display refreshes at 180 Hz, so frame rates with vsync on are capped. Only `--no-vsync` runs count as performance figures.
- Don't edit the owner's world `D:\WorldForge\worlds\synthetic-m1b`. Back it up before running anything on it, as was done in `D:\WorldForge\backups\`. Tests use fresh worlds under `D:\WorldForge\tests\`.
- Engine runs write reports (`--report`), logs (`--log`) and frame traces (`--camera-trace`). Those, plus `wf` route actions such as `expect_*` and `crash_after`, are how WorldForge behaviour is verified; see `engine/app/WorldForgeRuntime.cpp` and `scripts/worldforge/m1b_routes.py`.

**Python:**
- Always pass `encoding="utf-8"` to `read_text`, `write_text` and `open` in new Python. `test_text_encoding` already fails on 12 known places; any new location is a regression you caused, and this happened once.

**Web and data:**
- The owner approves each download. Metadata, meaning public bucket listings (`?list-type=2&prefix=…`) and HTTP HEAD requests, is fine for finding sizes.
- Several government portals are JavaScript apps; their OGC feature services (`…/ogc/features/v1/collections/…/items?f=application%2Fjson&bbox=…&sortby=…`) often give exact file names.

**Working with the owner:**
- They want evidence, plain reporting and honest limits. They catch overstated claims.
- Record their observations as theirs, not as controlled measurements.
- Continue independently within an approved scope; stop for approvals, downloads, protected systems or resource blocks.
- Don't rewrite the master plan.
- Propose, don't fix, anything outside the current milestone.
- They run other work on the same machine (Blender, a ChatGPT workflow for the Asset Factory). Keep heavy jobs single and announce when one needs them to close applications.
