# Claude, resume WorldForge M2 from 82b3ed4

**Engineering brief from Codex for Claude Code · 12 December 2026**

Claude, you know BobbinMill and built the M1 foundation. Take over implementation now. I want your first deliverable to be a verified, canopy-corrected Loweswater ground pack, followed by a separate playable world with edit and restart evidence. Keep the architecture and order below unless a reproducible finding requires a change. Aaron retains approval of scope, protected systems, new sources, major design changes, expenditure and visual acceptance. Work independently between those gates.

Stay on `worldforge/main` in `C:\Users\Work\.codex\worktrees\worldforge\gameengine`. Do not create a checkout or worktree. Verify status, HEAD, free RAM, disk and current jobs first. Preserve any newer work. Read `research/worldforge/CURRENT_STATE.md`, D-19 through D-28 in `DECISIONS.md`, `M2_PROPOSAL.md` §§4, 8–10, `M2_DATA_REQUEST.md` and `ASSET_PROVENANCE.md`. The older handoff is background. Skip the onboarding audit and do not reapply the patch.

## 1. Resume WorldCover first

The recovered offline work is committed at `eded96c`. My next implementation checkpoint is `82b3ed4`. All seven Copernicus objects and the EGM2008 grid are in `D:\WorldForge\downloads\m2`, eight verified files totalling 112,288,971 bytes. The acquisition manifest holds their exact identities. The initial 1,800-second guard ended during item 3. The remaining 8,388,608 bytes in `3\tmp2cf1r33j\data.part` are an incomplete prefix. No acquisition job was left running. The new resume path passed offline tests and still needs its first live range response.

Use a fresh PowerShell session. Check the real Python path, memory and workloads again. Run the guard assurance scripts sequentially, as they launch their own guarded children. If any assurance fails, stop heavy work.

```powershell
Set-Location -LiteralPath 'C:\Users\Work\.codex\worktrees\worldforge\gameengine'
$ErrorActionPreference = 'Stop'
git status -sb
git log -3 --oneline
if ((git branch --show-current) -ne 'worldforge/main') { throw 'Wrong branch' }
$py = 'C:\Users\Work\AppData\Local\Python\pythoncore-3.14-64\python.exe'
$env:PROJ_NETWORK = 'OFF'
$env:OMP_NUM_THREADS = '1'
$env:OPENBLAS_NUM_THREADS = '1'
$env:GDAL_NUM_THREADS = '1'
$env:GDAL_CACHEMAX = '64'
$root = 'D:\WorldForge\downloads\m2'
$logs = 'D:\WorldForge\logs'
Get-CimInstance Win32_OperatingSystem | Select-Object FreePhysicalMemory
Get-CimInstance Win32_Processor | Select-Object LoadPercentage
Get-PSDrive C,D
Get-Process -Name python*,blender*,ninja,cl,link,BobbinMill -ErrorAction SilentlyContinue
& $py -B scripts\guard_selftest.py
if ($LASTEXITCODE) { throw 'Guard preflight failed' }
& $py -B scripts\guard_audit.py
if ($LASTEXITCODE) { throw 'Guard audit failed' }
function Invoke-ForgeDownload([string[]]$Selection) {
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $log = Join-Path $logs "$stamp-m2-acquire.log"
    & $py -B scripts\guard.py --timeout 3600 --cpu-percent 18 --memory-mib 384 -- $py -I -B -u scripts\worldforge\fetch_m2_data.py --fetch --slice-seconds 3200 @Selection 2>&1 | Tee-Object -FilePath $log
    if ($LASTEXITCODE) { throw "Inspect $log before continuing" }
}
$name = 'ESA_WorldCover_10m_2021_v200_N54W006_Map.tif'
$target = Join-Path $root "3\$name"
$old = Join-Path $root '3\tmp2cf1r33j\data.part'
$selection = @('--datasets','3','--object',"3/$name")
if (!(Test-Path -LiteralPath $target) -and !(Test-Path -LiteralPath "$target.partial")) {
    if (!(Test-Path -LiteralPath $old) -or (Get-Item -LiteralPath $old).Length -ne 8388608) {
        throw 'Check the interrupted transfer before proceeding'
    }
    $selection += @('--recover-part',$old)
}
Invoke-ForgeDownload -Selection $selection
```

Inspect the new log and manifest. **Paused** is an intentional incomplete slice even when exit code is zero. Rerun the selection logic above after checking headroom. Pass `--recover-part` only once, preserving the original. For the first range expect HTTP 206 starting at 8388608, same ETag, total 39,101,570. The resume verifier assumes 8 MiB multipart chunks. If that assumption fails, retain the staged bytes and verify the provider's actual part layout before changing verification. Never publish a partial or relax an integrity check. Re-run on a completed object to verify and skip it.

Then use `Invoke-ForgeDownload -Selection @('--datasets','4','--south-if-needed')`. Finish the three approved 031311031 files first. Log the verified TIFF bounds, CRS, hash and actual 20 m cell counts for both the revised pilot and the fixed analysis window. **Aaron explicitly approved 031311033 only if the actual 031311031 raster confirms a southern coverage gap.** The switch enforces that condition. Nominal quadkey counts, cloud holes or a failed open do not satisfy it. The same AWS prefix, CC BY 4.0 and canopy-only purpose apply. Stay within 257,776,506 additional bytes for the three D-28 files. The current multipart table covers the large original objects only. Before a slow southern transfer, verify its ETags and extend tested resume support if needed. Keep missing pixels unknown.

Next verify items 7 and 8 using `Invoke-ForgeDownload -Selection @('--datasets','7','8')`. Resolve 5, 6, 9 and O1 in the guarded downloader, one object at a time. No substitution, registration or spending. Other sources need Aaron's approval.

- Both EA provider records state OGL. Index metadata confirmed the four relative ZIP names in HANDOFF §6. Resolve the public Survey download URLs for NY12sw and NY11nw, DTM and FZ_DSM, 2022 1 m. Cap 110,000,000 bytes per ZIP. Pause that item for Aaron if login is required.
- Requery OS Open Rivers. The 2026-10 GB GeoPackage was 52,461,242 bytes, MD5 `dd777b3f966fb814ae2352d9c2076cd4`. Use the official API's redirect with a narrowly checked HTTPS destination. The blob path alone returned 409. Keep temporary signed parameters out of logs and manifests. Preserve default redirect refusal for all other sources.
- BGS 625K lists a GeoPackage at `https://www.bgs.ac.uk/download/bgs-geology-625k-bedrock/`. Its download header names `BGS_Geology_625k_bedrock_gpkg.zip`. Check actual layers and coverage against O1 before using it. Do not infer that superficial deposits are included. Keep the 200 MB cap.
- Validation files and derived local features are excluded from production. Use the one global canopy penetration parameter allowed in M2 §8.3 only after recording calibration and independent checks. Keep EA, OS and BGS inputs out of the production process. Do not commit GIS files, generated packs or source textures.

## 2. Keep one terrain pipeline

I moved the play centre from BNG (312200, 521200) to **(312300, 521450)**, 100 m east and 250 m north, within the 500 m allowance. Keep the new 2 km square and 500 m blend. The analysis window stays E 308000–316400, N 517000–525400. The original play area captured 647 of 689 lake cell centres. The new one captures all 689. Confirm Holme Wood against WorldCover and canopy coverage before choosing the spawn. Keep the synthetic world independent.

1. Build on `tools/worldforge_bake/loweswater.py`, `pack.py`, `drainage.py` and `analyse_loweswater.py`. The bridge already calls the authoritative C++ lattice. Keep level-16 tiles, level-23 samples, WGS84 ellipsoid millimetres and a single conversion h = H + N. Use orthometric H for drainage. Preserve the grid-free OSGB36 operation (6) for the production window. Use the exact OS validation grids separately.
2. My surface preview is a DSM. Do not present it as corrected ground or let the production loader accept `fixture`, `surface-preview` or `surface-diagnostic`. Combine WorldCover, canopy validity and imagery dates, handle built-up outliers, and preserve source hashes, quality, distinct measured/corrected/reconstructed provenance and notices. Keep unknowns explicit. Modern land use is a mask, never a prescription for the natural world.
3. Recompute regional hydrology after correction. D8, priority flood, Strahler, catchment outlets, slope/aspect, signed Laplacian, relief and wetness now run. The 90,000 m² initiation threshold is exploratory. In the shifted preview 53 of 274 stream cells have upstream margin uncertainty. Resolve it from already approved coverage where possible. Do not tune to the OS network. Keep filling on a separate analysis surface. Complete the remaining §8–9 fields, centre-lines, lake edges, channel and bank treatment, terrain classes, suitability and confidence. No invented bathymetry. Export one versioned field contract shared by terrain, materials and ecology.
4. Add deterministic class-dependent relief only where supported, with wavelengths about 4 m and longer, bounded slopes, zero local bias and transitions at least 60 m wide. Leave microdetail to M3. Measure 60 m low-pass RMSE against EA (target ≤4 m), stream length within 30 m of OS (target ≥90%), canopy bias and class roughness. Report failures and uncertain areas explicitly. Repeat the final bake twice and compare every byte.

## 3. Connect the verified pack and prove playability

- `engine/forge/terrain/BakedHeight.*` is compiled and tested in isolation. It accepts decoded single-face chunks with signed heights and uint16 blend weights. The 1,024-tile maximum bounds this one pilot. Keep the 600 m runtime radius. Do not generalise this into a planet-sized resident map.
- Implement a bounded, versioned pack reader in the WorldForge adapter. Reuse `engine/core/Core.hpp` bounded reads, SHA-256 and the existing JSON stack. Validate purpose, pin, units, layout, key set, lengths, hashes, missing interior tiles and exposed edges before opening a save. Make `WorldForgeRuntime::Impl::base` a `HeightSource`. Preserve the synthetic generator and existing save template identity exactly. Pin the baked manifest digest and version in the new world's terrain and save identity. Test refusal of wrong, missing, corrupt and substituted packs, including a world.json change on a previously saved world.
- Use the existing launcher's `-World` parameter for a new Loweswater folder. Never modify `D:\WorldForge\worlds\synthetic-m1b`. Put route outputs under fresh `D:\WorldForge\tests` paths. Re-run synthetic regressions and prove real terrain traversal, brush edits, collision, reload and crash recovery on D3D11 and D3D12. Capture actual screenshots of shore, smooth, rolling and steep ground. Compare timings, RAM, VRAM, jitter and streaming against matched M1b settings. Report RTX 3070 measurements only.
- Keep the read-only material inventory provisional while the collector runs. Use the recovered inventory script, never restart the collector. Defer shared renderer changes, Timber Workshop integration, vegetation and distant LOD until the appropriate gates. After M2 bring Aaron the measured M3 and far-terrain proposals.

## 4. What I verified and where to look

The guard self-test and five audit checks passed. At `82b3ed4` the targeted Python checks passed 29/29 (10 acquisition, 6 lattice, 4 elevation, 6 region, 3 drainage). The new C++ `baked_height` filter passed 2/2 after a one-worker `windows` build. I did not run the full native or Python suites, runtime build or backend routes in this checkpoint. Begin the regression pass when resources permit. See `KNOWN_FAILURES.md` for the four historical Python failures.

Under `D:\WorldForge\tests`, `m2-surface-A` and `m2-surface-B` matched across 1,289 files each, including 644 height tiles and their weights. The two `m2-drainage-shift-A/B` outputs matched across 19 files each. Every payload hash was rechecked. The lake interior median was 120.5 m EGM2008. At BNG (312200, 522000), N was +53.870 m and the resulting ellipsoid height 174.370 m. These are internal consistency checks. Independent accuracy is open. See `D:\WorldForge\logs\m2-20261212` and `research/worldforge/EVIDENCE_INDEX.md`.

**Keep the safeguards.** One heavy job globally and one build worker. Use `scripts/guard.py` for every build, test, acquisition, GIS job and engine run, absolute executables, no nested guards or `-NoGuard`. Keep total CPU and RAM below 89%, ≥4 GiB physical memory free, about 7 GiB before a heavy runtime build. Respect the 60% CPU, 6 GiB commit and 3,600 s hard limits. Use lower caps for small work. Stop on pressure, failed guard assurance or OOM. Coordinate with Blender and the downloader. Never kill unrelated apps. Keep shared checkouts read-only. Protect Manchester, Castlefield, existing launchers, `geo_worker`, other worktrees and the guard itself.

Record each verified step, limitations, commands, evidence and next action in the project records. Commit small, tested checkpoints. Follow D-04 for a verified fast-forward push only to `origin/worldforge/main`. No force push, reset, clean, branch change or history rewrite. Aaron signs off gameplay and visuals.
