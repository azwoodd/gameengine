# WorldForge evidence index

Exact measured values only. Heavy logs stay local (path + SHA-256); compact summaries here.

## Expedition camp recovery | 2026-12-12

Tested the actual CampStore against a synthetic stand. The probe compiles ExpeditionStore.cpp directly. Its SQLite commit hook exists only in the test process. No player data or renderer involved. The guarded parent launches a new probe per boundary with 25 s process and 8 s condition timeouts.

- 18 abrupt child exits at six boundaries (fall, settle, gather, mill, shelter and a later 12-op batch), once queued, once in SQLite's commit hook and once after the writer reported durable. Every recovery matched the exact CBOR prefix. These windows do not simulate a physical device failure during sector writes.
- Normal shutdown drained 12/12. A refused commit restored 9/12 and refused further work. With the first transaction stalled, the queue held 128 operations inclusive of the in-flight batch, refused 129 and then restored 128/128. A second exclusive writer was rejected. The 168-op case matched completely. Across these 22 opens the prefix histogram was {7:2, 8:3, 9:4, 10:3, 11:3, 12:2, 24:2, 36:1, 128:1, 168:1}. The verifier replayed each missing suffix once and rejected duplicate gathers without changing state.
- Wrong identity, newer version, deleted middle row, deleted tail, altered payload, altered head, swapped sequence and damaged header all refused. A planted wrong row in the comparison itself failed the byte check.
- 156 enqueues in batches of 12 measured 2.0 / 11.4 / 15.5 microseconds p50 / p95 / maximum. Median time from batch start to observed durability 201.5202 ms (max 204.7133 ms), shutdown with 12 queued 111.4478 ms. Pending state matters. This test does not prove recovery of player motion or compatibility across save schema changes.
- `D:\WorldForge\logs\expedition-1212\camp-a.log` SHA-256 `78600F421096FECF99BD1391A92D4E23DCC3DC567F466C9CF84D4A8A77899BC0`. Probe `AD08D3383EBBFA75439F1E2B1DFEA90072BCFF9F065425B38B196D95F73CA35A`. Build and run exited 0.

```powershell
& $py -B scripts\guard.py --memory-mib 1140 --cpu-percent 23 --timeout 540 -- $cm --build --preset windows-runtime --target camp_probe --parallel 1
& $py -B scripts\guard.py --memory-mib 760 --cpu-percent 23 --timeout 360 -- $py -I -B scripts\worldforge\check_camp.py
```

## Expeditions, 2026-12-12 evening

[Playable scope and save decision](EXPEDITION.md). Root `D:\WorldForge\logs\survival-1212`. Guard self-test and audit passed before and after. VS 18 x64 developer shell, Python 3.14, windows-runtime, one build worker. `build-e.log` links BobbinMill with exit 0 and peak job commit 1,144,946,688 B. Forge and pack tests both exited 0.

| Evidence | SHA-256 | Result |
|---|---|---|
| forge-suite.log | `5A5ED941CA0BC455274040B4AD79551A8F45B3BBD28038228443F336049D995E` | 82 passed, 0 failed, elapsed 257.9296183 s |
| earth-final.log | `3C505A3B0A816B954B572D3EF0404D48F7EE16A4BE8419AF03BF88D20ED75207` | 5 passed, includes network refusal, real local grid, offshore refusal and cached Swiss pair with network forbidden |
| expedition-b.log | `87768FD5527C17F08E7A80F9950E1E52440E987E60E17C24EEFDB1377A99D8F7` | Headless integration across six processes. Fall, reopen, settle, gather twice, 728,663 cm³, 14 bundles, refusal, second tree, build, restore with 42 bundles plus 4,504 cm³. Truncated scratch DB refused with exit 6. |
| hut-e.json | `008CD53E5B5463C7F3480FCAD76043C05981B70BEAE4F23ECBDF3F0B249865CB` | D3D11 reload, same tree hash 15052dd608b90b0e as play-d, 1 hut, 42 bundles, 4,504 cm³. Walked through entrance, final position (−7.0, 178.404327, −4.609841) m. |

The first build exposed a C++ type-name collision fixed by naming the new class LandingGrid. The third route expected a second oak at spawn after the first had been cleared. The recording shows that no other nearby oak was available and the underfunded hut stayed unbuilt. The revised route walks the test forward from the original harvest site using an actor teleport, with no grants. An initial test assertion counted teleports as checks. The amended test compares the recorded camp checks only. The previous pilot started idle in a fresh headless copy with no camp database. D3D11 frames include `play-a.png`, `play-b.png`, `hut-e.png`, `district-final.png` and `alps-walk.png`. `atlas.png` shows the separate startup window. These are functional runs. No new backend comparison or performance acceptance is claimed.

The N46 E007 pair totalled 41,843,318 bytes. The 46.5982, 7.9075 centre sample was 854,288 mm above the ellipsoid. A second offline bake compared equal byte for byte. `D:\WorldForge\caches\expedition-dem\Copernicus_DSM_COG_10_N46_00_E007_00_\source.json` records the hashes and acquisition times. No change to M2 field inputs, metrics or validation use.

Reproduce from the existing WorldForge worktree, one guarded command at a time. Run the guard self-test and audit on their own. For the full offline Swiss check, load Bernese Alps once on this machine under D-31. The game test copies fresh immutable assets into its own disposable test directory.

```powershell
$py = "$env:LOCALAPPDATA\Python\pythoncore-3.14-64\python.exe"
$cm = (Get-Command cmake.exe).Source
& $py -B scripts\guard.py --memory-mib 1140 --cpu-percent 18 --timeout 420 -- $cm --build --preset windows-runtime --target BobbinMill forge_tests worldforge_pack_tests --parallel 1
$tmp = Join-Path 'D:\WorldForge\tests' ('exp-check-' + [guid]::NewGuid())
& $py -B scripts\guard.py --memory-mib 920 --cpu-percent 18 --timeout 640 -- "$pwd\build\windows-runtime\engine\forge\forge_tests.exe" --golden tests\forge\golden\m1a_golden.txt --tmp $tmp
& $py -B scripts\guard.py --memory-mib 620 --cpu-percent 18 --timeout 180 -- "$pwd\build\windows-runtime\engine\worldforge_pack_tests.exe" "$tmp-pack"
& $py -B scripts\guard.py --memory-mib 900 --cpu-percent 18 --timeout 280 -- $py -I -B scripts\worldforge\check_expedition.py --game
```

## Loweswater validation and nature pilot, 2026-12-12

Use `D:\WorldForge\logs\loweswater-pilot-1212` for the logs below unless otherwise stated. Bracketed values are SHA-256 prefixes. See [validation](EA_GROUND_VALIDATION.md) and [visual plan](LOWESWATER_VISUAL_PLAN.md) for interpretation and reproduction.

| Check | Result | File and SHA-256 prefix |
|---|---|---|
| EA acquisition under D-30 | Four direct deliveries verified | ea_run1.log [8889cc3ed3240319] |
| Tests | 13 acquisition and 6 EA tests passed | acqtest.log [0e8233ac850220df], ea_tests3.log [29902e26256b4adf] |
| Paired EA validation | 3,464,061 samples, 3.0913 m RMSE at 60 m. Walkability and spectral ratios outside band. | ea_validation_b1.log [74ae58edc6974f1c] |
| D3D11 L-E at 1cb3a28 | 300 s, 379,500 seam pairs, max 0.0105414 mm, frame p95 5.281 ms, 0 frames over 33.3 ms | tests/m2-seam-1212/d3d11/L-E-d3d11.guard.log [10d875b8f295eec9] |
| D3D12 L-E at 1cb3a28 | 300 s, 379,490 seam pairs, max 0.0105414 mm, frame p95 5.067 ms, 1 frame over 33.3 ms | tests/m2-seam-1212/d3d12/L-E-d3d12.guard.log [ba5c20533a08ab81] |
| Incremental runtime build | 1 worker, peak job commit 1,131,454,464 bytes, executable [38033d4d43d79097] | pilot-build-4.log [28fe9ab4dee38762] |
| Nature v2 | Reproduced identical manifest under tests/nature-v2, tests/nature-check-a and worlds/loweswater-nature | prep_loweswater-nature.log [0d2ad1fa2c97d955] |
| Wrong nature pin, wrong anchor, changed leaf texture | All refused with exit 6 | pilotcheck_a.log [6f6902384291b450] |
| D3D11 raise at (14, −14), D3D12 restart | 1 op and hash 25ab197474aac1be retained. Collision error 0.000705719 m before and after restart. | tests/nature-check-a/edit.json [f5a9a94825b3670f], restart.json [78ea653b92b217f3] |
| Existing guarded launcher with new world | D3D11, exit 0, no edits | worlds/loweswater-nature/logs/session-20261212-142352.json [6b83366ef4029e2a] |

The first incremental build stopped under guard memory pressure. A later single-worker link succeeded after free RAM recovered. No limits changed. The existing optional diagnostics warning about missing h0 persists. The WorldForge report confirms the expected pack and nature manifest.

### Final visual runs

The packaged terrain manifest is `c11b4e53095d02b6ddc0a379f0ee4a8e685e0b81ed10b6c4f7fd91f5cd5c73bd`. The nature manifest is `67e75d57c01419b0d956449d8169a43496f51be1bac4470c184c883df4f28388`. The reference world lives in `D:\WorldForge\tests\nature-v2`. All final reports and screenshots are under `D:\WorldForge\tests\pilot-frames-1212`, named `<view>-<backend>-c.json` and `.png`. Use only suffix c for the final build. The older frames use earlier geometry and shading.

The following are guarded 1600 × 900 runs on the RTX 3070 with vsync. The spawn run took 9 simulation seconds, captured at 7.8 s. For each other view the existing route `tests/m2-views-south-C-d3d11/d3d11/routes/view_<view>.json` ran for 21 simulation seconds with capture at 19.5 s. Each run used 1,460 MiB, 47% CPU and 180 s timeout limits. There were no holes or penetrations. Every route passed its landing and consistency checks. Maximum player gap was 0.00624514 m. Peak seam gap was 0.00879189 mm. Short runs include 1–2 frames over 33.3 ms each. They do not establish sustained performance.

| View | Backend | CPU p95 ms | GPU p95 ms | GPU local MiB | Peak private MiB | PNG SHA-256 prefix |
|---|---|---:|---:|---:|---:|---|
| Spawn | D3D11 | 5.62 | 5.92 | 236.9 | 470.1 | 5576c7d53064 |
| Shore | D3D11 | 5.62 | 5.87 | 241.9 | 486.3 | 800c2aa1f395 |
| Smooth | D3D11 | 5.61 | 5.85 | 243.1 | 496.6 | b805c87537f7 |
| Rolling | D3D11 | 5.60 | 5.89 | 246.7 | 494.0 | 4fd97ac66533 |
| Steep | D3D11 | 5.63 | 5.90 | 239.5 | 480.5 | 6abac5d867ea |
| Spawn | D3D12 | 5.96 | 3.14 | 248.9 | 653.8 | 460879313065 |
| Shore | D3D12 | 5.62 | 3.41 | 253.7 | 659.6 | aa0ff0e3bbb3 |
| Smooth | D3D12 | 5.63 | 3.27 | 254.9 | 661.0 | a3b554b6c2ec |
| Rolling | D3D12 | 5.64 | 3.13 | 258.4 | 668.4 | 8655557bb483 |
| Steep | D3D12 | 5.63 | 3.07 | 251.3 | 650.0 | 41aacfa23c5b |

Additional D3D11 inspection frames use `--camera X Y Z YAW PITCH` and the spawn duration. Edge (92.8 186.8 148 65 −4) [674337f87706], grove (−5 178.95 −56 42 0) [09754811483c], water (−12 178.7 −110 47 −6) [35ccab83c85d]. Fresh synthetic controls retained the hatchback and lacked nature content, D3D11 [edc7bfb2db49] and D3D12 [83b4599c9c88]. The launcher frame is `launcher.png` [e49985cba6f46cc8].

The renderer uses per-instance Extra.w ranges for the local landscape, foliage and blade lighting. The first frames showed speckling from exact comparison with an interpolated value, dark grass backs and the travel car. The final pass uses range comparisons, two-sided foliage normals and a nature-only default vehicle exclusion. Current visible limits include regular crown forms, an abrupt reduction in small vegetation at distance, streaking in the clouds near the horizon and a shallow-looking lake without a distant shore. Visual acceptance remains with the owner.

## M2 southern canopy tile (031311033) by Claude Code, 2026-12-12 afternoon

Same rules and hash convention as below. The mask evidence is in `CANOPY_MASK_EVIDENCE.md` under "Southern tile".

| Check | Commit | Result | Log [SHA-256 prefix] |
|---|---|---|---|
| D-28 southern objects published | — | The last guarded slice took 271 s once the environment collector had finished. Each object was published only after its whole-file check: multipart ETag for the tif and geojson, MD5 for the msk. Tif `266f6ed284dbf67d95457a66529388baa03e84501c8a2a95217a584ca669c4f5` (215,758,038 B), msk `afc687a435b6bd58086538ba114eb9a159e4bdce2f356236999ce5185a4890e6`, geojson `f414e85bf6d40681f16b2d19864936a6af8586b0e0b9a28d2da130881c5110da`. 031311031 re-verified | `m2-acquire-4s-loop12` [a6b33b61] |
| Mask check fix: site outside the tile | `0b478e4` | The first southern run stopped at Holme Wood: rasterio raises on an empty window intersection, and no report was written. Red (14 run, 1 error), then 14/14. The northern report re-run is byte-identical to the one on record (`7937efb9…`) | `m2-mask-check-031311033` (stopped), `m2-check-vcm-red` [dcdcdf89], `-green` [37a32284], `m2-mask-check-031311031-r3` [c0bb8167] |
| **Southern mask reading, checked on its own** | `0b478e4` | **zero_valid.** Tile (196.9 M samples): 0-valid woodland ≥ 3 m 61.7 %, open 0.97 %, water median 0 m, coverage ≥ 99.8 %; 255-valid coverage ≤ 0.16 %. Analysis window: zero_valid, woodland 44.4 % (threshold 40 %). Play-square strip: inconclusive, no water samples. Holme Wood: no samples (in the other tile). Report `a4f2b834e18a0fde5ba618055c2f54871e158be6eabfe5dea930b9f7934f5c30`, identical on a second run. Listed in `canopy_mask.json` (new sha256 `4a519b97…7170`) | `m2-mask-check-031311033-a` [3fd72786], `-b` [562bfc49] |
| Bake fix: ragged footprint MultiPolygons | `0b478e4` | `bake_ground.py --south` failed twice in `_coords`: a MultiPolygon whose parts differ in vertex count is a ragged array. Both footprint files contain such shapes (north 14 of 24, south 12 of 19); the northern window happened to receive none. Empty output folders were left at `m2-ground-south-A` and `-B`; nothing was published. Red (27 run, 1 error), then 27/27 | `m2-ground-south-A` [8a5bf8fd], `-B` [4f0a5933], `m2-check-bake-ground-ragged-red` [ca304cb4], `-green` [31d3920f] |
| **Bakes with the southern tile, twice** (`D:\WorldForge\tests\m2-ground-south-C`, `-D`) | `0b478e4` | Byte-identical: 1,321 files each, 0 differing. Pack manifest `c11b4e53095d02b6ddc0a379f0ee4a8e685e0b81ed10b6c4f7fd91f5cd5c73bd`, analysis `c2a6956be8e043de13130d10c21a508094719648e217acf7b8218a56a7abef16`. Against northern-only D: UNKNOWN 3,171 → 278 (canopy_invalid 2,898 → 0, date_gap 2,900 → 0; built 278 stays); corrected 5,628 → 8,808 cells, mean 3.02 m, max 13.2 m; α 0.504 → 0.532 (755 edge cells, IQR 0.20–0.96); Holme Wood mean correction 6.17 → 6.52 m; the spawn anchor is unchanged. 76 s and about 327 MB peak commit per bake | `m2-ground-south-C` [2c2e1c7e], `-D` [49b6c51b], `m2-compare-south-CD` [b8c5e844], `m2-compare-ground-D-southC` [62d41f03] (331 differing, expected) |
| Northern-only regression after both fixes (`m2-ground-F`) | `0b478e4` | Compared with D: only `pack/manifest.json`, `analysis/manifest.json` and `report.json` differ, and only by the configuration hash (`e9d23291…` → `4a519b97…`) and the two manifest digests that depend on it. Every tile and raster is unchanged. New northern-only pack `29b7343a…a1b1` | `m2-ground-F` [2b9a27a1], `m2-compare-ground-DF` [171e623b] |
| Streams on the southern bake | `0b478e4` | **FAIL** (target ≥ 90 %): 25.5 % of 6,384 m of model streams lie within 30 m of OS (was 23.1 %); 54.2 % of 2,641 m of OS lies within 30 m of the model (was 50.6 %). Strahler ≥ 2: 26.6 %; ≥ 3: 37.0 %. Catchment ≥ 1 km²: 43.2 %. Report `2e0c69ca…` | `m2-streams-south-C` [d1935db1] |
| Relief classes on the southern bake | `0b478e4` | Analysis window: woodland 5,694 → 5,866 cells (7.3 → 7.5 %); the other classes change by −82 cells (rolling) to +2 (wet). Play square: unchanged to ±3 cells. Blend width 96.7 m. Lattice metrics as for D: no sub-30 m geometry, spectral slope −4.9 to −7.1. Report `a69e5da4dacd1a06a71b70ce9aa78509962d7e3b5771541ec62af27c3ec36e29`. 21 s, peak 0.98 GB | `m2-relief-south-C` [4b654a00] |
| **Loweswater world on the southern pack, D3D11 and D3D12** (`D:\WorldForge\tests\m2-loweswater-south-C`) | `0b478e4` | **PASS on both.** Refusals 4/4 (pin, corrupt, missing, purpose). A: 60 committed ops, hash `b3edeb41ff1ab63f` (D3D11) and `8cfe2b26eac6e9a1` (D3D12); holes 0, penetration 0, seam 9.5e-5 m, GPU 101.2 MB. B reopens 60 ops with the same hash. The substituted pack is refused and the original still opens. Summaries `0ee941bc…`, `eecddda5…` | `m2-loweswater-south-C-d3d11` [2e9aa992], `-d3d12` [2e9aa992] (identical driver text) |
| Views on the southern pack (shore, smooth, rolling, steep) | `0b478e4` | **PASS on both.** Landed error 5.8 / 1.5 / 4.1 / 4.2 mm, no holes, no penetration. The same cells as on bake A; the rolling view's bearing moved from 237.79° to 237.53°. Summaries `f1f18afc…` (D3D11), `a4ce7fed…` (D3D12). Frames in `D:\WorldForge\tests\m2-views-south-C-d3d11\d3d11` and `…-d3d12\d3d12`, awaiting Aaron's review | `m2-views-south-C-d3d11` [8f690b93], `-d3d12` [8f690b93] |
| **O1 acquired** (BGS Geology 625k, validation only) | `0b478e4` | 16,680,428 B, size-pinned, published in 9 s. SHA-256 `8dd247f9a1aee17bd91252b450642fb156c2dc4bf0ddaef3c3180c57f9e88346` | `m2-acquire-O1-r3` [02af4c78] |
| **O1 inspected read-only** (scratch `o1_inspect.py`; zip CRCs pass; manifest hash checked first) | `0b478e4` | **Contents.** One member, `625k_V5_Geology_UK_EPSG27700.gpkg` (42.9 MB, EPSG:27700), with four feature layers: BEDROCK (11,244), DYKES (3,263), FAULTS (2,741; line layer, not measured by area here) and **SUPERFICIAL (10,651)**. Despite the "bedrock" name, superficial deposits are included. **Bedrock** covers 100 % of the window: 6 units; the play square is Ordovician sandstone and conglomerate (298.7 ha) plus mudstone, siltstone and sandstone (101.3 ha). **Superficial** covers 49 % of the window and 62 % of the play square: till 164 ha, **peat 25 ha**, alluvium 15 ha, and "drift not mapped" 44 ha in play. No licence file in the archive (OGL per the product page). Report `6df187d6ab46496b9cf53df010ba27437da31c95bca018fb5efd28e45cce2d1b` | `m2-o1-inspect` [264b0008] |
| Whole M2 Python set after both fixes | `0b478e4` | **127/127.** bake_ground 27, validate_canopy_mask 14, relief 15, canopy 18, acquisition 13, loweswater 9, cover 8, lattice 6, elevation 5, validate_streams 5, drainage 4, ground 3 | `m2-suite2-*` (12 logs) |
| **Performance on the southern pack, D3D11 and D3D12** (`D:\WorldForge\tests\m2-perf-south-C`, RTX 3070) | `0b478e4` (exe from `e6d2925`) | p95: D3D11 5.30 / 5.34 / 5.31 / 5.32 ms, D3D12 5.05 / 5.02 / 5.05 / 5.06 ms (M-A, L-A, M-E, L-E). Commit and GPU memory as on the northern-only pack. **L-E exit 10 on both:** seam gap 0.11608 mm > 0.1 mm, identical to the northern-only runs. Edit → durable p95: D3D11 L 121 ms; D3D12 L 39.5 ms; D3D12 M maximum 207 ms (the tail is not Loweswater-specific). perf.json `3002b2f0…b55b` (D3D11), `6aa43f7e…236d` (D3D12) | `m2-perf-south-C-d3d11` [2202d032], `-d3d12` [8a744961] |

## M2 relief classes, material library and performance by Claude Code, 2026-12-12 midday

Same rules and hash convention as below. Full write-ups: `RELIEF_VALIDATION.md`, `MATERIAL_LIBRARY_INVENTORY.md` and `M2_PERFORMANCE.md`.

| Check | Commit | Result | Log [SHA-256 prefix] |
|---|---|---|---|
| Material library, read-only verification (`D:\Downloads\environmentassets`) | — (scratch tool) | Smoke run first stopped on the CSV's UTF-8 BOM, then passed on 3 + 3 entries. The full pass over 1,016 entries, 74.2 GB, ran in 957 s and found **0 problems**: sizes, Poly Haven MD5, every ambientCG zip member CRC, listing cross-checks, no orphans. 1,011 downloaded; 3 failed (timeouts); 2 have no 2K package. All CC0-1.0 (ambientCG 692, Poly Haven 324). Report sha256 `1e2a8c6993796df1b1cc80c6889d7faf44cca82a219f3f03b4a016df34df113b`; keyword gap list `f7874507202ace30bc05077781474d1b76349a839f8e65d15a043197d92739fb` | `m2-material-library-smoke` [d1d50be3], `-smoke2` [0b3b65e7], `m2-material-library-check` [ce3b26e1] |
| `relief.py` tests | `a963c49` | Red (no module), then 13/13. A cutoff test was added, giving 14/14. Mutations caught: low-pass sigma (2 failures), class priority (1), no banks (1). The first priority mutation never applied (PowerShell quoting) and is not counted. The placement tests went red (`extent` missing), then 15/15 | `m2-check-relief-red` [619c0570], `-green` [87f3ae37], `-green2` [fef1fcba], `-mutA-sigma` [b9642136], `-mutB-priority` [87e53731] (not applied), `-mutB2-priority` [cc0dab35], `-mutC-no-banks` [4bc11c4c], `-red2` [6cdfe26b], `-green3` [c74a5dae] |
| **Relief validation of bake D** | `a963c49` | The first attempt was stopped by the guard: available memory fell below 4 GiB under the job's load, and nothing was written. The leaner version ran in 21 s, peak 0.98 GB. Classes, window / play: rolling 54.9 / 25.7 %, channel and banks 16.8 / 14.9 %, steep 11.5 / 21.2 %, woodland 7.3 / 14.2 %, water 4.6 / 15.5 %, valley floor 2.3 / 2.8 %, rocky 2.0 / 3.0 %, lake shore 0.7 / 2.8 %, wet 0.1 / 0.0 %. Blend width 96.7 m (≥ 60 m required). Lattice: 644 verified tiles, 10,557,825 samples at 1.191 m; RMS slope identical at 2, 5 and 10 m in every class; 4–30 m spectral slope −5 to −7 (no sub-30 m geometry); walkability p99 ≤ 0.033 /m. Report `9ac66d48f0283bba37f9b47e35b324aacf6f5a501711e4f94315a3be1337649c`, byte-identical on repeat. EA ratios, RMSE and canopy bias are BLOCKED | `m2-relief-D` [efcd308c] (blocked), `m2-relief-D2` [726fbd40], `m2-relief-D-repeat` [f9d42261] |
| Northern bake repeated (`D:\WorldForge\tests\m2-ground-E`) | `ac402f7` | The same manifests as D. Compared with D: 1,321 vs 1,321 files, 0 differing | `m2-ground-E` [984828c4] |
| **Performance against matched M1b settings, D3D11** (`D:\WorldForge\tests\m2-perf-20261212\d3d11`, RTX 3070) | `a963c49` (exe from `e6d2925`) | p95 5.32 / 5.32 / 5.32 / 5.33 ms for M-A, L-A, M-E and L-E. Peak commit 411 / 435 / 412 / 453 MB; GPU local 224 / 210 / 223 / 210 MB. Median tile mesh build 9.1 / 2.5 / 8.8 / 4.8 ms. Edit → visible p95 86 (M) / 38 (L) ms; edit → durable p95 37 (M) / 146 (L) ms. **L-E exit 10:** `expect_consistent` seam gap 0.116 mm exceeds the 0.1 mm limit (no holes, nothing below ground, nothing missing). perf.json `9ca83c1d46891cac0eba83b29cb503f3fdb76dc4a15af919068b4fba688a9aa5` | `m2-perf-d3d11` [5ce1f16c] |
| **Performance, D3D12** (`…\d3d12`) | as above | p95 5.04 / 5.07 / 5.05 / 5.07 ms. Commit 548 / 577 / 551 / 608 MB; GPU local 237 / 220 / 235 / 222 MB. Edit → durable p95 37 (M) / 62 (L) ms. L-E exit 10 with the same 0.116 mm seam gap (deterministic). perf.json `0f4ed579fc3af38185f200adad2776c14e7598e723a196fc8c4a854435ff0abb` | `m2-perf-d3d12` [2f3a8132] |

## M2 canopy mask reading by Claude Code, 2026-12-12 late morning

Same machine, rules and hash convention as the next section. The full evidence is in `CANOPY_MASK_EVIDENCE.md`.

| Check | Commit | Result | Log [SHA-256 prefix] |
|---|---|---|---|
| `validate_canopy_mask.py` tests | mask checkpoint | 13/13. Mutations each caught: always-zero mask (2 failures), cover row rounded up (3), bounds ignored (1); the original was restored by hash | `m2-check-vcm` [c7d58ca0], `m2-check-vcm-mutA-always-zero` [23dceea5], `-mutB-cover-row-ceil` [c2f76625], `-mutC-bounds-ignored` [0546b1d1], `m2-check-validate-canopy-mask-green` [2055f97c] |
| **Mask readings vs WorldCover, tile 031311031** | mask checkpoint | Verdict **zero_valid** at every scale. Tile (every 4th pixel, 196,853,760 samples): with 0 valid, woodland ≥ 3 m 60.3 %, open 1.46 %, water median 0 m, coverage ≥ 99.4 %. With 255 valid: no valid woodland sample, open coverage 0.11 %, water 0.60 %. 255 occurs at 379,140 samples, on open ground and water only. Analysis window, play square and Holme Wood are mask 0 at every pixel; woodland ≥ 3 m 62.2 / 78.4 / 86.0 %. Report `D:\WorldForge\tests\m2-mask-check-031311031.json` sha256 `7937efb99182acaa187b0e731b642f8f305a43e457066a77379e5b688c02eca5` (the first run, `[c9eacb3b]`, wrote CRLF, so its file did not match the printed digest; it was deleted and re-run) | `m2-mask-check-031311031-r2` [7e416acd] |
| Dataset-specific configuration | mask checkpoint | `canopy_mask.json` (sha256 `e9d2329156567e98b4a6e1065251132cbcd656946f15bd4dd3a8d232da77166d`). check_bake_ground red (6 errors: no `mask_convention`), then 26/26 | `m2-check-bake-ground-red` [cb6fcfc9], `m2-check-bake-ground-green` [c90d72dc] |
| Whole M2 Python set | mask checkpoint | bake_ground 26, validate_canopy_mask 13, canopy 18, acquisition 13, loweswater 9, cover 8, lattice 6, elevation 5, validate_streams 5, drainage 4, ground 3: 110/110 | `m2-check-ground-r` [c3d81397], `-canopy-r` [ca0d5078], `-cover-r` [8ccb2357], `-validate-streams-r` [d1258272], `-drainage-r` [07769c86], `-lattice-r2` [ded04111], `-elevation-r2` [ba66f198], `-loweswater-r2` [a16bb08f], `m2-test-acquisition-r2` [605d1019] |
| Northern re-bake with the configuration (`D:\WorldForge\tests\m2-ground-D`) | mask checkpoint | exit 0, 51 s, peak 308 MB. Vs bake C: 1,318 of 1,321 files identical (all 644 tiles and every analysis raster). Only the two manifests and report.json differ, by `mask_convention_sha256` and the manifest hashes it changes. Pack manifest `e5475677242a9882a663110d6b909b275bf262b0462bcfe48f30c4b91c9f3274`, analysis `9b5246697c3a884cbaf2ebb0e7491030e473d9894d8dab93743bf6b504bdd613` | `m2-ground-D` [f1cb15d8] |

## M2 real canopy bake by Claude Code, `054b24d`..`3c08045`, 2026-12-12 morning

Same machine and rules as the section below. Logs are in `D:\WorldForge\logs`. Each hash is the SHA-256 prefix of the `.log` followed by its `.log.err`. For the world and view orchestrators, which guard each engine run themselves, the hash is of their `summary.json`.

| Check | Commit | Result | Log [SHA-256 prefix] |
|---|---|---|---|
| Item 4 published (guarded 1,200 s slices; the geojson finished in slice 11) | — | tif 164,740,478 B sha256 `259a39da37ef656d54bb9ef0d649658d250e50b8eeb5d8b67822915785ecddf8`; msk 6,126,889 B `43a8cc9c09f3da9a4066bddfe03496812ef8127d4853a1835dd5febfb7406f57`; geojson 38,629,966 B `9c784315f3f347c0772e0328b241b297d86ad80d70aa10f53c38a21e0eb4c176` | `m2-acquire-4-loop10` [4447a8d6], `-loop11` [42e1883c] |
| Item 4 inspection (`inspect_canopy.py`) | `054b24d` | Canopy EPSG:3857 uint8, 65,536², 1.194 m, deflate, no nodata. Msk: GDAL sidecar, no CRS, identity transform, `INTERNAL_MASK_FLAGS_1=2`. Over every one of 88,844,914 in-tile analysis-window pixels the msk is 0. Holme Wood 1 km window: canopy p50/p90/p99 0/19/24 m, 42.6 % ≥ 3 m. Geojson: 24 footprints, lon/lat (−3.5156..−2.8125, 54.572..54.978), property `acq_date`, 19 dates 2011-03-14..2018+ | `m2-inspect-canopy2` [05b285ab] |
| Mask semantics (scratch diagnostics) | — | Whole tile, every 16th pixel: msk 0 at 99.86 %; 255 at 23,783 samples in 14 patches (about 290 ha, the largest 156 ha at BNG 303883 547775), canopy 0 inside and in a ring around each. None in the analysis window | `m2-mask-semantics` [4a5fcad9], `m2-mask-where` [999fe448] |
| Footprint (D-28) | — | 031311031 covers 9,760 of 10,000 play points and 102,898 of 176,400 analysis points. Play south 240, analysis south 73,502: southern gap confirmed. The official `--south-if-needed` run printed the same counts and raster sha256 `259a39da…`, then started the southern transfer (10,878,976 B of the tif after its first 900 s slice) | `m2-preview-canopy2` [90dcbfa3], `m2-acquire-4s-loop01` [c2f4f2e5] |
| Sidecar and notice fixes | `054b24d` | check_bake_ground red (sidecar `ValueError`; notice assertion), then 16/16. check_cover 8/8 | `m2-red-sidecar` [8b649e82], `m2-green-sidecar-check_bake_ground` [cb3c68a3], `m2-red-notices` [6b6b619c], `m2-green-notices` [aa65d5f0] |
| Whole M2 Python set | `054b24d` | bake_ground 16, canopy 18, cover 8, drainage 4, ground 3, validate_streams 5, lattice 6, elevation 5, loweswater 8, acquisition 13: 86/86 | `m2-suite-*` (bake_ground [f4ce6a81], canopy [c4487e52], cover [22dbcf8c], drainage [b8e47198], ground [aa575921], validate_streams [40eaf003]), `m2-suite2-*` (lattice [437794d9], elevation [9510b67e], loweswater [a8faefa9], acquisition [ed5aa8ac]) |
| Isolated-mode CLI | `3c08045` | The first real bake stopped at import (`No module named 'analyse_loweswater'`) before writing anything. Fixed; red then 17/17 | `m2-ground-A` [198a57a3], `m2-red-cli` [daa923a2], `m2-green-cli` [5f58e263] |
| **Real bake twice** (`D:\WorldForge\tests\m2-ground-A`, `-B`) | `3c08045` | exit 0, 54 and 53 s, peak 308 MB. 644 tiles; pack manifest `75f6ead2ffd15d4ab36d15fb10dd648ac960bc1ea88474d6b88d3f3182a69ea1`; analysis manifest `390975269040e28389e41eaa749bb69d2fad579e7ec52a6197cbe62a2085b2fc`. `compare_bakes`: 1,321 vs 1,321 files, 77,994,591 B, 0 differing | `m2-ground-A2` [3aaabf04], `m2-ground-B` [554c8b45], `m2-compare-ground-AB` [797d96e5] |
| Canopy correction (real) | `3c08045` | α 0.504 (provisional; IQR 0.20–0.87, 586 woody cells). Cells: measured 69,601, corrected 5,628, unknown 3,171 (canopy_invalid 2,898, date_gap 2,900, built 278; overlapping). Correction mean 3.14 m, max 12.53 m. Play square (4,489 cells): measured 3,493, corrected 987 (mean 4.90 m), unknown 9 (built 4; no canopy and unknown date 5); 78 play cells have no canopy samples (south of the tile) | report.json [8fd8af7b]; `m2-ground-A-play-canopy` [8f1744ae] (scratch count) |
| Holme Wood (WorldCover and canopy) | `3c08045` | 610 cells, 54.9 ha, BNG 311765–312725 E, 520675–521935 N; mean tree share 0.965; canopy valid share 1.0; canopy p10/p50/p90 3.54/12.72/19.87 m; imagery 2018.49–2019.27; 607 corrected (mean 6.17 m), 3 measured, 0 unknown | report.json [8fd8af7b] |
| Hydrology (real) | `3c08045` | Lake level 120.5 m (interior p05–p95 120.50–120.50), 689 lake cells; 173 play stream cells, 6 exposed to the margin | report.json [8fd8af7b] |
| Streams vs OS (real) | `3c08045` | **FAIL**: 23.1 % of 6,206 m model length within 30 m of OS (target ≥ 90 %); OS within 30 m of model 50.6 % of 2,641 m; 19 OS links. By area ≥ 1 km² 43.7 %, ≥ 2 km² 44.3 %. By order ≥ 2 26.8 % of 4,033 m, ≥ 3 34.6 % of 821 m, no order-4 channel. Not tuned | `m2-ground-streams-A` [94579610]; streams_report.json [05284491] |
| Spawn | `3c08045` | Candidate 1: BNG (312755, 521095), lat 54.57750791559553, lon −3.351243678446849; slope 0.25°, 4 cells from the wood. Used as the world anchor | report.json [8fd8af7b] |
| Loweswater world, D3D11 (`D:\WorldForge\tests\m2-loweswater-ground-A\d3d11`) | `3c08045` | PASS. NVIDIA GeForce RTX 3070. Refusals: pin, corrupt tile, missing tile, purpose and substituted pack all refused (exit 6); the original still opens. A: 60 committed ops, hash `11259819e88b7e94`, holes 0, penetration 0, seam 9.5e-5 m. B: opened 60 ops with the same hash | summary.json [5469a2e7] |
| Loweswater world, D3D12 | `3c08045` | PASS. RTX 3070. Same refusals and restart identity; holes 0, penetration 0 | summary.json [64f6e85e] |
| Four views, D3D11 and D3D12 (`D:\WorldForge\tests\m2-views-ground-A-d3d11`, `-d3d12`) | `3c08045` | PASS 4/4 each; landed error ≤ 0.006 m; 0 holes; 180 FPS (vsync) in frame. No water or trees are rendered; the shore view shows flat ground. Visuals not yet reviewed by Aaron | summary.json [5f48aaf7], [bed8e1f7] |
| Two-tile mosaic (`--south`) | `b981ec7` | check_bake_ground red (`extra` unknown) then 20/20; check_loweswater red (`south` unknown) then 9/9. Default bake re-run `D:\WorldForge\tests\m2-ground-C`: same manifests; vs A 1,321 files, 77,994,591 B, 0 differing. `--south` with the objects absent stops at the missing 031311033.tif and writes nothing | `m2-red-mosaic-bake_ground` [5ffe6860], `m2-red-mosaic-loweswater` [0d92caa7], `m2-green-mosaic3-bake_ground` [94d8bdc1], `m2-green-mosaic-loweswater` [b734ee72], `m2-ground-C` [a74d2563], `m2-compare-ground-AC` [53bd01f2], `m2-ground-south-refusal` [2373c4e3] |
| O1 BGS 625k bedrock | `0f77705` | Two transfers, both read timeouts (40 s without data): after 721 s and after 181 s. Nothing published, temporary folders removed. The server honours Range but sends no ETag, so a resume would need an integrity decision | `m2-acquire-O1` [c75e8c32], `m2-acquire-O1-retry1` [fdfc6a26] |

## M2 overnight work by Claude Code, `e6d2925`..`5f52fc9`, 2026-12-12

Same machine. Every job ran under `scripts/guard.py` with one heavy job at a time. Logs are in `D:\WorldForge\logs`; each hash below is the SHA-256 of the `.log` followed by its `.log.err`. **Smoke** means real items 1–3 with synthetic canopy stand-ins for item 4 (scratch `smoke_bake.py`, not committed). Smoke outputs check scripts and determinism only. They are not evidence of ground quality, and their packs must not be published.

| Check | Commit | Result | Log [SHA-256 prefix] |
|---|---|---|---|
| Synthetic M1b regression, D3D11 and D3D12 (`D:\WorldForge\tests\m2-synthetic-regression`) | `e6d2925` | PASS A–E on both; C exit 77 as designed; restart identical; template unchanged `worldforge:synthetic-m1b:seed=0x57414c4b53454544:v1` | `m2-synthetic-d3d11` [9e019211], `m2-synthetic-d3d12` [015f1dd6] |
| Items 7 and 8 (validation) | — | OSGM15 1,540,925 B, sha256 `bf0ac81f…`; OSTN15 3,035,814 B, `5d6ed64d…`; published | `m2-acquire-7-8` [9e343268] |
| Item 9, OS Open Rivers 2026-10 (validation) | `2d43d0b` | `9/oprvrs_gpkg_gb.zip` 52,461,242 B, sha256 `abc676f979424772a9f52525b6acb30e1ae8ff6baa178e89c72a8a17e4f80678`, provider MD5 matched. Exactly one reviewed redirect to the pinned Azure host and path. No signed query in the manifest or logs | `m2-acquire-9b` [0f3f1210] |
| Dry-run pack (zero correction, labelled DRY RUN) `D:\WorldForge\tests\m2-dryrun-ground` | `9a4e347` | 644 tiles, manifest `ff9c51cacd1699e025d77799cf9c704abc9648fecbdae47b4278c56d7b4df1e3`, 17 s, peak 131 MB | `m2-dryrun-ground2` [0e742048] |
| Dry-run world, anchor 54.5778033, −3.3489327 (`m2_loweswater_runs.py`) | `9a4e347` | PASS on both. 4/4 refusals (pin, corrupt, missing, purpose). Route A: D3D11 60 ops, D3D12 59 ops; holes 0, penetration 0, seam 7.7e-5 m, GPU 105–108 MB. B restart identical. Substituted pack refused; the original still opens | `m2-dryrun-world-d3d11` [b4ae4351], `-d3d12` [425f50b2] |
| Smoke bake twice (before the outlet change) | `709ab1e` | exit 0, 18 s, peak 173 MB, 644 tiles; 1,321 files, 77,994,040 B, byte-identical. WorldCover Holme Wood cluster: 610 cells, 54.9 ha | `m2-smoke-bake` [5ada70fe], `-B` [fdd7dd7b], `m2-smoke-compare` [79a5ce5e] |
| D-28 objects, HEAD only (no transfer) | `709ab1e` | 031311033 tif 215,758,038 B ETag `…-26`; msk 6,215,877 B ETag (= MD5) `dc127580…`; geojson 35,802,591 B ETag `…-5`; total 257,776,506 B = D-28 cap | `m2-probe-south` [c981fb32] |
| Acquisition tests | `709ab1e` | 13/13 | `m2-green-south-pins` [8bb06b58] |
| OS Open Rivers layout | — | `Data/oprvrs_gb.gpkg`; `watercourse_link` LINESTRING EPSG:27700, 193,722 links; forms inlandRiver, lake, tidalRiver, canal | `m2-inspect-rivers` [9710444a] |
| Stream measure fixtures | `5f52fc9` | 5/5 | `m2-green-streams` [d20ccecd] |
| Lake basin flooding (smoke diagnostic) | — | Edge-only outlets: one filled flat of 1,184 play cells; 137 of 274 play stream cells on fill (121 deeper than 1 m); straight 45° channels along both shores | scratch `diag_flats.py`, `diag_streams.py` |
| Mapped water as outlets | `b5b11d8` | check_drainage 4/4 and check_bake_ground 13/13 (each new test seen failing first). WP3 default re-run reproduces manifest `545f9699…75bb` | `…check_drainage` [4d2d41cd], `…check_bake_ground` [1a1943a2], `m2-wp3-default-regression` [84b17ca9] |
| Smoke bake twice (with outlets) | `b5b11d8` | 1,321 files, 77,994,079 B, byte-identical. Filled play cells 11; stream cells on fill 5 | `-C` [729dd8d1], `-D` [cf3b40cf], `m2-smoke-compare-CD` [723c7967] |
| Streams vs OS (smoke ground) | `5f52fc9` | **FAIL**: 15.3 % of 6,617 m model length within 30 m of OS (target ≥ 90 %); 34.3 % of 2,641 m OS within 30 m of the model; 32 % for catchments ≥ 1 km². Not tuned | `m2-smoke-streams-C` [9961ce67] |
| Four-view runner on the smoke pack, D3D11 | `5f52fc9` | 4/4 screenshots; landed error ≤ 0.01 m; 0 holes. No water rendering yet, so the shore view shows flat ground. The car travels with the player | `m2-smoke-views-d3d11` [8f690b93] |

EA Survey endpoints for items 5 and 6, header-only (no body read). Search `POST https://environment.data.gov.uk/tiles/collections/survey/search`, no login. Tiles NY1020 (NY12sw) and NY1015 (NY11nw), `lidar_composite_dtm` and `lidar_composite_first_return_dsm`, 2022, 1 m. GET gives 200 application/zip with no redirect; transfer is chunked with no Content-Length, ETag or MD5; HEAD gives 405; `Range` is ignored (200). Logs `m2-probe-ea` [64e6f852], `m2-probe-ea2` [8acae8a9].

Item 4 (031311031: tif 164,740,478 B, msk 6,126,889 B, geojson 38,629,966 B) was still transferring in guarded 1,200 s slices at handoff. See CODEX_HANDOFF_FROM_CLAUDE.md.

## M2 live diagnostics at `82b3ed4`, 2026-12-12

Windows 11, Python 3.14.5, MSVC x64. All commands below were run from the WorldForge worktree under `scripts/guard.py` at 18% CPU. Use absolute executable paths. Set `PROJ_NETWORK=OFF`, one OpenBLAS, GDAL and OMP thread. Logs and the independent comparison script live in `D:\WorldForge\logs\m2-20261212`. Use fresh output paths.

- Build with CMake `--build --preset windows --target forge_tests worldforge_lattice --parallel 1` (512 MiB, 180 s). Run `build/windows/engine/forge/forge_tests.exe --golden tests/forge/golden/m1a_golden.txt --filter baked_height --tmp D:\WorldForge\tests\m2-baked` (512 MiB, 120 s). 2/2 passed.
- Python `-I -B` (384 MiB, 120–140 s). Run `tests/test_worldforge_m2_acquisition.py -v` and `tools/worldforge_bake/check_drainage.py`. Run `check_lattice.py`, `check_elevation.py` and `check_loweswater.py` in the same tools folder with `--exe` pointing to `build/windows/engine/forge/worldforge_lattice.exe`. Add `--golden tests/forge/golden/m1a_golden.txt` for lattice. 29/29 passed.
- Python `-I -B -u tools/worldforge_bake/loweswater.py --exe EXE --out DIR` (512 MiB, 480 s) twice into `D:\WorldForge\tests\m2-surface-A` and `m2-surface-B`. 644 tiles, 14.58 and 14.17 seconds, peaks 131,112,960 and 129,843,200 job commit bytes. Manifest SHA-256 `55624da65d7f9b35adc26017e595d5258dd073b32e14f9286b0587e42c8c57b3`.
- Python `-I -B tools/worldforge_bake/analyse_loweswater.py --out DIR` (384 MiB, 180 s), twice into `D:\WorldForge\tests\m2-drainage-shift-A` and `m2-drainage-shift-B`. Manifest SHA-256 `545f96994657a3d40ac7fe614594b9609403a025e8950f452b7e8a7a66e575bb`. `compare_pairs.py` (192 MiB, 120 s) compared every file in both pairs and checked payload hashes, 1,289 surface and 19 analysis files per run. All matched.

| Log | SHA-256 |
|---|---|
| acquisition-final.log | `c3c4842dc0f5c164b4e04c206d66da9b3e32f152e4ebdc60356ae1da66ffb513` |
| baked-build.log | `cc2513acca79580b6cdb3cac6b7632ed1eadff9a0c8c3d7d488b6d16dfb9d899` |
| baked-test.log | `492c31283cd9af891f5759371e8da94c1b5de724e877dbf6c7eeddf6dc46dd18` |
| compare-pairs.log | `018188ca359f4ce254e7706295169e114675ed22043b81a4883a5ad1c65f9c99` |
| data-check.log | `d43a99e1afc4ee7f9ebf8e99a1778d012f61648a7349a0847f9c51b303742ee8` |
| download-1-4-7-8.log | `1f566a2259f4c5637f65718413f8b4dfdd4689e6d111d1eec03f1989eb22fa47` |
| drainage-tests.log | `9d1ed0ede5ecc41c8e672e8e57206d9a1eb3f7198bf64231f2fa8946c2e3cbfe` |
| elevation-final.log | `c171bf2c49d023737af8ad8e51621ce56b53a2b372d05241c4aa90a6dd97b2f9` |
| lattice-final.log | `d559c4deb3b4029c6725f0bf0c607e8833b17fca1b8f53c1d54e052d9ad48270` |
| region-tests.log | `01954afd54b3b2cc2f81ca20be72a6ccbdd6c5b67d4bc22d0a4abeca98ed8c81` |
| wp2-realA.log | `72a05ccdcee2507787afece3290ce05fb9543f6634f63944a7e141e4b1584f06` |
| wp2-realB.log | `1d7bc887cadf64397e530ae10fb13482879c89dc9faa7019bda38c29c0265722` |
| wp3-shiftA.log | `2952cbde4174b123f2dd6728edfbca5a02e595cce266b9e90c499e5c4b46495a` |
| wp3-shiftB.log | `1ea6b5853ec3e670dea0d2166a8c764f47bd0804acd7f8d545a2ec1c5a0466b4` |

## M2 offline development, 2026-12-12

[Integrated checks](M2_OFFLINE_CHECKS.md#integrated-checks) passed after the earlier standalone stage below.

Base 42d5dd0. Guarded standalone checks on proposed changes passed (6 lattice, 4 elevation, 7 acquisition and inventory). See [offline evidence](M2_OFFLINE_CHECKS.md). Pending integrated build, live data, production bake, runtime integration and acceptance. M2 remains open.

## Historical readiness checks

| Test / check | Commit | Environment | Command | Timestamp | Expected | Actual | Result | Artifact |
|---|---|---|---|---|---|---|---|---|
| Guard self-test | b3b4384 | Win 11, dev shell | `python -B scripts/guard_selftest.py` | 2026-12-11 14:58 | PASS | PASS | PASS | Haiku session log (not kept) |
| Guard assurance | b3b4384 | same | `python -B scripts/guard_audit.py` | 2026-12-11 14:58 | 5 OK | 5 OK | PASS | scratch `audit.log` (not kept) |
| Configure `windows-runtime` | b3b4384 | same | guarded `cmake --preset windows-runtime` | 2026-12-11 14:58 | exit 0 | exit 0, 5.9 s, peak commit 106 MB | PASS | scratch `configure.log` |
| Build `windows-runtime` #1 | b3b4384 | same, ~5 GiB available | guarded `cmake --build --preset windows-runtime --parallel 1` | 2026-12-11 14:58:50 | exit 0 | guard exit 125 after 32 s during a link | BLOCKED | READINESS_AUDIT §3 |
| Build `windows-runtime` #2 | b3b4384 | same | same | 2026-12-11 14:59:29 | exit 0 | guard exit 125 after 4 s during `runtime_tests.exe` link | BLOCKED | READINESS_AUDIT §3 |
| Python suite | b3b4384 | same | guarded `python -B -m unittest discover -s tests -v` | 2026-12-11 14:59 | all pass | 619 run: 588 pass, 6 fail, 25 skip; 1 class set-up error (9 not run) | FAIL (pre-existing causes) | READINESS_AUDIT §5, [KNOWN_FAILURES.md](KNOWN_FAILURES.md) |
| Engine binary smoke | b3b4384 | same | guarded `BobbinMill.exe --help` | 2026-12-11 (Opus) | exit 0 | exit 0, usage printed | PASS | this row |
| Binary integrity | b3b4384 | same | PE section check (PowerShell) | 2026-12-11 (Opus) | complete PE | `BobbinMill.exe`, `bobbin_probe.exe`, `streaming_tests.exe` complete; `runtime_tests.exe` 2 MiB zero-filled, no PE header | PARTIAL | READINESS_AUDIT §4 |
| Native CTest | — | — | — | — | — | — | NOT RUN | build incomplete |

## M1a (branch `worldforge/main`, 2026-12-11)

Logs are under `D:\WorldForge\logs\` (SHA-256 prefix in brackets). Environment: Windows 11, Ryzen 7 5800, 16 GB; MSVC 19.51.36246 via BuildTools 18; CMake 4.2.3; preset `windows` (Release) unless stated; every build and test ran under `scripts/guard.py`.

| Test / check | Commit | Command | Expected | Actual | Result | Artifact |
|---|---|---|---|---|---|---|
| SQLite download verification | — | SHA3-256 of `sqlite-amalgamation-3550000.zip` | matches sqlite.org | `d1ae05ff…b824214`, 3,076,745 bytes | PASS | `third_party/sqlite/README.md` |
| Clean rebuild, all `windows` targets | af58a63 | `cmake --build build\windows --clean-first` | exit 0, 0 warnings | exit 0, 0 warning lines | PASS | `20261211-155324-clean-build.log` [18ba6b84] |
| CTest `windows` | af58a63 | `ctest --test-dir build\windows` | 3/3 | `mesh_fixture`, `coordinates`, `forge_tests` passed (100%) | PASS | `20261211-155324-ctest.log` [f7de1c3d] |
| Golden values, Debug build | af58a63 | Debug `forge_tests --filter golden` | equal to Release goldens | 3/3 golden tests pass | PASS | `20261211-155324-debug-golden.log` [d8a30e3c] |
| forge_tests full | c10af48 | `forge_tests --golden … --tmp D:\WorldForge\tests\m1a` | 40/40 | 40 passed, 0 failed; build 0 warnings | PASS | `20261211-155832-hardening2-tests.log` [9ccb835a] |
| Python suite in WorldForge worktree | 1f21a99 | `python -B -m unittest discover -s tests -v` | no failure outside KNOWN_FAILURES | 619 run: 4 fail, 1 error, 56 skip; all on the known list; encoding guard lists the same 12 locations | PASS (no regression) | `m1a-python-suite.log` [a21fbe2c] |
| Native runtime build + runtime CTest | — | — | — | not run: 6.1–6.6 GiB available (Chrome open); WorldForge worktree has no `third_party/checkouts` | BLOCKED | CURRENT_STATE |
| Loop miscompile reproduction (T-18) | working tree | `forge_tests --filter tile_keys_globally` under a 512 MiB cap | pass | original loop: job cap hit, exit 0xC0000409; hoisted bound: pass, 2.4 MB | FINDING | `repro-run.log` [ca8d2453], `hoist-run.log` [0a04dc16] |

Key measurements (`MEASURE` lines in the forge_tests log): geodesy round trip 3.2 nm; re-anchoring 2.8 nm; 1,000-frame drift 0.47 nm; level-16 tile edges 107.92–152.87 m (mean 142.04 m); seams exact (heights and double positions) on all 24 face edges and 8 corners, float gap < 0.1 mm; 1,000-op store commit mean 34.6 ms, p95 44.2 ms; store file 2.51 MB; replay 42.5 s; naive WAL-less copy kept 20 of 23 ops.

## M1b (branch `worldforge/main`, 2026-12-11)

Same environment as M1a plus RTX 3070 for runtime runs. Full WP0 table: [MILESTONE_LEDGER.md](MILESTONE_LEDGER.md) §M1b.

| Test / check | Commit | Command | Expected | Actual | Result | Artifact |
|---|---|---|---|---|---|---|
| Shared checkouts integrity | 1360fe6 | `python -B scripts/worldforge/verify_checkouts.py` | present pins match | 9/9 present trees match and are clean; 2 Linux-only pins absent (documented) | PASS | `wp0-verify-checkouts-after-build.log` |
| Runtime build + CTest (unmodified engine) | 7efae01 | guarded `cmake --build --preset windows-runtime --parallel 1`; `ctest --preset windows-runtime` | exit 0; 6/6 | build 497 s; 6/6 | PASS | `20261211-163614-wp0-*.log` |
| Starter materials (P-005) | b0ca654 | `python -B scripts/worldforge/acquire_materials.py --reference <V1.4> --download` | every file equals its provider record | 12 sets, 36 files, 0 failures | PASS | `wp0-materials.json` |
| Legacy benchmark D3D11 / D3D12 | 7efae01 | guarded `BobbinMill.exe --world <synthetic> --camera-route synthetic_rapid_loop --benchmark …` | exit 0 | D3D11 p95 5.08 ms; D3D12 p95 4.78 ms (RTX 3070) | PASS (1 of 3 D3D11 runs; 2 crashed: KNOWN_FAILURES) | `D:\WorldForge\baseline\reports\wp0-legacy-*.json` |
| forge_tests incl. brush coalescing | b0ca654 | `forge_tests --tmp D:\WorldForge\tests\…` | all pass, 0 warnings | 52/52; held strokes: 0 of 107 refused, max 5 queued, edit-to-durable p95 155 ms | PASS | `20261211-201730-m1b-coalesce2-tests.log` |
| Acceptance routes A–E, D3D11 | M1b commit | `python -B scripts/worldforge/m1b_routes.py --out D:\WorldForge\tests\m1b --backend d3d11` | summary PASS | 57/57 checks; restart identical (88 ops); crash recovered op 103 with the accepted hash; soak loops identical | PASS | `D:\WorldForge\tests\m1b\d3d11\`, `evidence/m1b/routes-summary-d3d11.json` |
| Acceptance routes A–E, D3D12 | M1b commit | same with `--backend d3d12` | summary PASS | same results | PASS | `D:\WorldForge\tests\m1b\d3d12\`, `evidence/m1b/routes-summary-d3d12.json` |
| Uncapped performance, routes A and E | M1b commit | `python -B scripts/worldforge/m1b_perf.py --out D:\WorldForge\tests\m1b-perf --backend <b>` | measured (D-15) | 359–360 fps; p95 5.05–5.33 ms; 0 frames > 33 ms; edit visible p95 82–84 ms; durable p95 37–38 ms (RTX 3070 only) | MEASURED | `evidence/m1b/perf-*.json` |
| Hitch attribution | M1b commit | same, with and without the status write, and at a 30 % guard CPU cap | cause found | per-second 46–86 ms frame = existing `runtime_status.json` flushed write (P-008); not CPU throttling (130 vs 131 long frames) | RECORDED | `D:\WorldForge\tests\m1b-perf\d3d11-with-status-write\` |
| Mesh vs heightfield collision | M1b commit | guarded `worldforge_collision_bench.exe <json>` | measured | mesh ≤ 0.6 mm error, 24 ms build; heightfield 42–65 mm, 0.57 ms | MEASURED; mesh kept | `evidence/m1b/collision_bench.json` |
| Screenshots (actual engine frames) | M1b commit | taken by routes A and B | edits visible, saved state shown | after edits and after restart, both backends | OWNER REVIEW | `evidence/m1b/*.png` |
| Python suite | M1b commit | guarded `python -B -m unittest discover -s tests -v` | no new failures | 628 run, 4 F, 0 E, 25 skipped; all 4 recorded; 9 new encoding-guard hits in WorldForge scripts fixed, guard back to the original 12 | PASS (no unrecorded failure) | `m1b-python-suite.log` |

## Atlas systems by Claude Code, 8327cf5 to 4eabf99 (2026-12-12, night)

Globe search, item wheel, survival state, landing continuity and timber cut lists, all headless. Commands, exits, hashes and planted faults: [CLAUDE_ATLAS_RESULTS.md](CLAUDE_ATLAS_RESULTS.md#verification). Logs: `D:\WorldForge\logs\atlas-1212`.

| Test / check | Commit | Expected | Actual | Result | Artifact |
|---|---|---|---|---|---|
| forge_tests full | 4eabf99 | all pass | 124 passed, 0 failed | PASS | `final-native2.log` [737eaf23] |
| map_probe against the real camera | 4eabf99 | 0 failed | 589 checks, 0 failed | PASS | `final-map-probe.log` [be7ca54a] |
| check_globe, check_landing, check_expedition | 4eabf99 and the encoding fix after it | all pass | 25, 20 and 5 pass | PASS | `final-globe.log` [8ed7d2ad], `final-landing2.log` [57722d23], `final-expedition.log` [203b4c50] |
| Landing overlaps, 27 pairs | 2afdb28 | measured | ground 0.0004 to 0.138 m RMSE; 39 to 72 % of trees shared | MEASURED | [landing-continuity.json](evidence/landing-continuity.json) |
| Encoding guard | 4eabf99 and the fix after it | known locations only | 12 known, 2 new in `check_expedition.py` | FAIL (reported) | `final-encoding2.log` [ff1c2251] |
| Guard self-test and audit, after | 4eabf99 | pass | pass | PASS | `final-after-selftest.log` [3227d1fc], `final-after-audit.log` [87c82728] |

## Field gameplay by Claude Code, fed3c01 to 9db851d (2026-12-13)

Foraging, crafting, fires, rest, timber handling, ropes, hanging trees, hand building and wildlife, all headless. Commands, limits and measurements: [CLAUDE_GAMEPLAY_RESULTS.md](CLAUDE_GAMEPLAY_RESULTS.md#checks). Logs: `D:\WorldForge\logs\claude-1213`.

| Test / check | Commit | Expected | Actual | Result | Artifact |
|---|---|---|---|---|---|
| forge_tests full | 9db851d | all pass | 172 passed, 0 failed | PASS | `final-tests.log` [52e88bc6] |
| check_expedition.py --game | 9db851d | pass | pass | PASS | `final-expedition.log` [c7aacb02] |
| Game build, one worker | 9db851d | exit 0 | exit 0 | PASS | `final-build-game.log` [01a153d1] |
| Guard self-test and audit, after | 9db851d | pass | pass | PASS | `final-self.log` [e5232f9d], `final-audit.log` [5e4eec82] |
