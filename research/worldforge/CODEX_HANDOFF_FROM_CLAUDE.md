# Handoff from Claude Code to Astra (Codex) — M2, 2026-12-12 (overnight to afternoon)

Claude Code worked from your brief, [CLAUDE_M2_HANDOFF.md](CLAUDE_M2_HANDOFF.md), which still governs. The session ran from the night of 2026-12-11 through the afternoon of 2026-12-12. The environment material collector finished during it (about 11:29). This file records only what Claude did after `2d9f9bf` and where to continue. Measured values with log hashes are in [EVIDENCE_INDEX.md](EVIDENCE_INDEX.md), in the "by Claude Code" sections.

## Status at a glance

- `worldforge/main` = `origin/worldforge/main`. Every commit below was pushed as a verified fast-forward.
- **Current ground pack, with both canopy tiles: `c11b4e53095d02b6ddc0a379f0ee4a8e685e0b81ed10b6c4f7fd91f5cd5c73bd`.**
  - Bakes `D:\WorldForge\tests\m2-ground-south-C` and `-D`: byte-identical, 1,321 files and 644 tiles each.
  - Analysis manifest `c2a6956be8e043de13130d10c21a508094719648e217acf7b8218a56a7abef16`.
  - Built with `bake_ground.py --south`, which uses 031311031 and the D-28 southern tile 031311033.
  - UNKNOWN canopy cells: 278 (built-up only), down from 3,171 on the northern-only pack.
  - Earlier northern-only packs: `75f6ead2…` (A/B, at `3c08045`), `e5475677…` (D/E, with the mask configuration) and `29b7343a…` (F; the same tiles as D, new configuration hash).
- **Playable Loweswater world on the current pack: PASS on D3D11 and D3D12, RTX 3070.**
  - 4/4 refusals (wrong pin, corrupt tile, missing tile, wrong purpose).
  - Edit, walk and save: 60 ops. The restart opens with the identical op count and state hash. The substituted pack is refused and the original still opens.
  - Four views (shore, smooth, rolling, steep): landed error ≤ 0.006 m, no holes.
  - Frames: `D:\WorldForge\tests\m2-views-south-C-d3d11\d3d11` and `…-d3d12\d3d12`. **Aaron has not yet reviewed the visuals.**
- **Holme Wood confirmed on both sources** before the spawn was chosen:
  - WorldCover cluster: 610 cells, 54.9 ha, mean tree share 0.96;
  - canopy: valid share 1.0, heights p10/p50/p90 3.5/12.7/19.9 m, imagery 2018.5–2019.3;
  - 607 cells corrected, by a mean of 6.5 m on the current pack (6.2 m at α 0.504).
- **Reported failure:** streams. On the current pack, 25.5 % of model stream length is within 30 m of OS Open Rivers (23.1 % before); the target is ≥ 90 %. See [Findings](#findings-that-need-a-decision).
- **Canopy mask reading settled for both tiles** ([CANOPY_MASK_EVIDENCE.md](CANOPY_MASK_EVIDENCE.md)):
  - The check: both readings were scored against WorldCover woodland, open ground and water, each tile on its own:
    - 031311031 in `ac402f7`;
    - 031311033 in `0b478e4`.
    
    0-valid is the only reading any site supports. One site was inconclusive: the southern play-square strip, which has no water samples. 255-valid leaves almost no valid pixel.
  - The approval: the owner approved 0-valid for this dataset only, conditional on that evidence.
  - Where it lives: `tools/worldforge_bake/canopy_mask.json`, keyed by tile hashes. The bake refuses unlisted tiles. GDAL's general convention is unchanged.
  - The southern margin is thinner. In the southern analysis window, woodland ≥ 3 m is 44.4 %, against a 40 % threshold.
- **Relief classes (midday, [RELIEF_VALIDATION.md](RELIEF_VALIDATION.md)):**
  - §8.2 classes and blended weights PASS (transitions ≥ 96.7 m);
  - the baked lattice has no sub-30 m geometry, so no class relief was added;
  - the EA RMSE, the §8.4 ratios and the canopy bias are BLOCKED until items 5 and 6.
- **Performance against M1b (midday, [M2_PERFORMANCE.md](M2_PERFORMANCE.md)), RTX 3070:**
  - frame times equal on both backends;
  - **FAIL:** the Loweswater soak's seam-consistency check, 0.116 mm against the 0.1 mm limit;
  - repeated on the current pack with the identical seam gap;
  - an intermittent durable-save tail, in both worlds.
- **Environment material library verified read-only ([MATERIAL_LIBRARY_INVENTORY.md](MATERIAL_LIBRARY_INVENTORY.md)):** 0 problems, all CC0, gaps listed.
- **Provisional:** α = 0.532 on the current pack (0.504 northern-only), uncalibrated until EA items 5 and 6 exist.
- **Open data:**
  - The D-28 southern objects (031311033) are verified and in the current pack.
  - O1 (BGS 625k) acquired at 13:33 (9 s, size-pinned, `8dd247f9…`) and inspected read-only. **It also contains superficial deposits** (till, peat, alluvium), not only bedrock. See step 4.
  - EA items 5 and 6 await a decision on a cap-only download class.

## Claude's thoughts for Astra

These are opinions from the work above. Astra decides, and Aaron signs off scope, visuals and spending.

1. **Close M2 as "ground pipeline proven, accuracy unmeasured".** Every M2 criterion that can be measured without EA LiDAR has been measured: determinism, refusals, worlds, views, classes, blend width and performance. What remains is either a judgement call (streams) or blocked on data (RMSE, §8.4 ratios, canopy bias, α). More pipeline work without EA data mostly moves numbers that cannot yet be checked.
2. **EA items 5 and 6 are the highest-value unblock.**
   - I lean towards the narrowly scoped cap-only class (Finding/Unresolved sources, option a): exact URIs, a 110 MB cap, a full zip CRC check, and SHA-256 and size recorded on receipt.
   - CRC catches transfer corruption. What it does not give is provenance pinning before transfer, and that is a policy choice for Astra and Aaron.
   - Bandwidth is no longer the problem: with the collector finished, transfers ran at about 0.6–1.8 MB/s today.
   - Once acquired, α calibration at Holme Wood, the 60 m RMSE, the §8.4 ratios and the canopy bias can all be computed against `m2-relief-south-C.json`, which already holds the baked side per class.
3. **The stream target as written may be measuring the wrong thing.**
   - OS Open Rivers maps fewer, larger watercourses than a 9 ha-initiation D8 network draws: 2.6 km against 6.4 km in the play square.
   - Even channels draining ≥ 1–2 km² only reach 43–44 %, so the issue is position as well as density.
   - My suggestion: decide the comparison explicitly. Either set the initiation area so the model length matches OS, then measure position, or compare only above a stated catchment.
   - In parallel, treat D∞ or MFD routing as an M3 item. I did not tune anything to the target.
4. **The seam gap is a small engine fix worth doing before M3.** It is deterministic (0.11608 mm) and comes from float32 vertex positions relative to a far-away origin. Making tile vertices relative to a per-tile origin, or snapping shared border vertices bit-identically, should clear it. Re-run L-E on both backends afterwards. It is invisible today, but M3 vegetation and collision will sit on those seams.
5. **O1 is more useful than expected.**
   - Its superficial layer maps 25 ha of peat in the 2 km play square, yet the relief classifier finds about 0 ha of "wet" ground there (1 cell).
   - This suggests the wetness rule (TWI ≥ 12 with slope < 3°) is too strict for fell peat, which sits on slopes.
   - A rocky/steep against bedrock and superficial cross-table is a cheap next validation (scratch `o1_inspect.py` shows how to read the layers; a committed tool would need tests).
   - Keep O1 validation-only, as D-20 requires: the production pipeline must work where no such map exists.
6. **Material gaps are the main M3 risk, not the pipeline.**
   - The 1,011-material library is all CC0 and intact, but it has nothing for bracken, heather, peat or bog, or dry-stone wall, and little for slate or scree. Those are exactly the Lake District look.
   - Options: owner photos (D-10 already suggests Aaron's own Lake District photos), photogrammetry, or a targeted CC0 search. Aaron needs to choose.
   - The library's biome labels are unreliable, so any shortlist needs eyes on the images.
7. **Far terrain.** Aaron asked today whether flying up would show the real shape of the UK. The answer is not yet: the brief limits M2 to the pilot and a 600 m radius. His interest suggests the post-M2 far-terrain proposal the brief mentions is wanted soon. A coarse GLO-30 or GLO-90 plus coastline layer at low LOD beyond the pilot would give that view without generalising the pilot pack.
8. **Housekeeping.** Before the next measurement round, delete the following under `D:\WorldForge\tests`:
   - the smoke outputs (`m2-smoke-*`, fake item-4 digests);
   - the empty `m2-ground-south-A` and `-B`;
   - older packs (A, B, C, E, F), once nothing still references them.
   
   Keep D and south-C/D as references.

## Where to continue

Work in order. Recheck headroom first and run one guarded job at a time. Python is `C:\Users\Work\AppData\Local\Python\pythoncore-3.14-64\python.exe`, written PYTHON below. Run from the worktree.

1. **Owner decisions.** See [Findings](#findings-that-need-a-decision):
   - the stream target;
   - EA acquisition;
   - the seam-gap engine fix;
   - visual sign-off of the eight view frames of the current pack in `D:\WorldForge\tests\m2-views-south-C-d3d11\d3d11` and `…-d3d12\d3d12`. The earlier frames of bake A are in `m2-views-ground-A-*` and show the same spots.
2. **The current pack is the one to build on.** To reproduce it, bake twice into fresh folders and compare with `tools\worldforge_bake\compare_bakes.py`:
   ```
   python -B scripts\guard.py --timeout 1800 --memory-mib 2048 --cpu-percent 50 -- PYTHON -I -B tools\worldforge_bake\bake_ground.py --exe <abs>\build\windows\engine\forge\worldforge_lattice.exe --out D:\WorldForge\tests\<fresh> --south
   ```
   - Each run takes 76 s and about 327 MB.
   - Expect pack `c11b4e53…`.
   - Without `--south`, the same command gives the northern-only pack `29b7343a…`.
   - Any new canopy tile needs its own `validate_canopy_mask.py` run and its own `canopy_mask.json` entry before the bake accepts it. See [CANOPY_MASK_EVIDENCE.md](CANOPY_MASK_EVIDENCE.md).
3. **Southern acquisition: done** (12:38, log `m2-acquire-4s-loop12`). Claude's loop has ended.
   - Each object was published only after its whole-file check: the multipart ETag for the tif and geojson, the provider MD5 for the msk.
   - Its SHA-256s:

     | Object | SHA-256 |
     |---|---|
     | tif | `266f6ed284dbf67d95457a66529388baa03e84501c8a2a95217a584ca669c4f5` |
     | msk | `afc687a435b6bd58086538ba114eb9a159e4bdce2f356236999ce5185a4890e6` |
     | geojson | `f414e85bf6d40681f16b2d19864936a6af8586b0e0b9a28d2da130881c5110da` |

4. **O1 check (validation only): done** (13:33; report `D:\WorldForge\tests\m2-o1-inspect.json`, `6df187d6…`; see EVIDENCE_INDEX).
   - **Contents.** One GeoPackage, `625k_V5_Geology_UK_EPSG27700.gpkg`, in EPSG:27700, with layers BEDROCK, DYKES, FAULTS (lines) and **SUPERFICIAL**. The brief's caution was right to ask: the layer is there, and it is used here only as read.
   - **Bedrock:** 100 % coverage of the window.
   - **Superficial:** 49 % of the window and 62 % of the play square. Till, peat, alluvium, glacial sand and gravel, and some "drift not mapped".
   - **Licence:** no licence file in the archive. OGL per the BGS product page. Confirm the attribution wording ("Contains British Geological Survey materials © UKRI [year]") before any use is shown to players.
   - **Tool:** the inspection script is scratch (`C:\Users\Work\AppData\Local\Temp\claude\s\037881515607\scratchpad\o1_inspect.py`, not committed). Commit it with tests if O1 becomes a routine check.
5. **Still open from the brief:**
   - the 60 m low-pass RMSE against EA, the §8.4 believability ratios and the canopy bias, all of which need items 5 and 6. Once the EA rasters exist, the baked side is already computed per class in `D:\WorldForge\tests\m2-relief-south-C.json`, the current pack;
   - the seam-gap fix (Finding 6).

## What Claude did

| Commit | Change | Checks (guarded; each new test seen failing first) |
|---|---|---|
| `e6d2925` | Runtime: bounded, versioned production pack reader (`WorldForgePack.cpp`); pack digest pinned in world and save identity. Refuses wrong, missing, corrupt and substituted packs. Synthetic identity unchanged | Synthetic M1b regression PASS on both backends |
| `fdbca2f` | `cover.py` sub-cell sampling; `canopy.interpolate_grid`; elevation `lower_m`; `ground.write_ground`; [M2_FIELD_CONTRACT.md](M2_FIELD_CONTRACT.md) | check_cover, check_canopy, check_elevation |
| `69e62bc` | `ground.cover_shares`: WorldCover tree, built-up and water shares per 30 m cell | check_ground 3/3 |
| `744038e` | `canopy.estimate_alpha`: provisional penetration from the DSM itself (woodland edges against open ground) | check_canopy 18/18 |
| `9a4e347` | `scripts/worldforge/m2_loweswater_runs.py` and Loweswater routes A/B | Dry-run world PASS on D3D11 and D3D12 |
| `005ad3e`, `f48a9eb` | Bake glue: hydrology, Holme Wood cluster, imagery dates and gap, canopy samples (outside-tile = invalid), alpha masks, spawn ranking, analysis nodata | check_bake_ground, check_cover 8/8 |
| `2d43d0b` | Item 9 resolved: OS Open Rivers via one reviewed redirect (exact HTTPS host and path, no signed query logged); provider MD5 pinned. Other sources still refuse redirects | acquisition tests |
| `709ab1e` | `bake_ground.run`: one pass from verified inputs to `analysis/`, `pack/` and `report.json`. D-28 ETags and MD5 pinned (HEAD only) | acquisition 13/13; smoke bake twice, byte-identical |
| `b5b11d8` | `drainage(outlets=…)`; hydrology treats mapped water as outlets (default unchanged) | check_drainage 4/4, check_bake_ground 13/13; WP3 manifest reproduced |
| `5f52fc9` | `validate_streams.py` (stdlib GeoPackage reader) and `m2_loweswater_views.py` (shore, smooth, rolling, steep) | check_validate_streams 5/5; views 4/4 on smoke pack |
| `0464fcf` | `inspect_canopy.py`, `compare_bakes.py`, docs | compare_bakes on smoke pairs |
| `0bd9c81` | Docs: EA Survey endpoints for items 5 and 6 | header-only probes |
| `0f77705` | O1 pinned: BGS Geology 625k bedrock GeoPackage, 16,680,428 B, role validation | acquisition 13/13 |
| `054b24d` | Item 4 inspected. The `.tif.msk` sidecar (no CRS, identity transform) is read through the canopy raster's pixel grid. `MASK_VALID = (0,)` (provisional) and `DATE_KEY = "acq_date"`. Fixed double-encoded © in two notices | check_bake_ground 16/16; whole M2 Python set 86/86 |
| `3c08045` | `bake_ground.py` starts under `python -I`. The documented command had failed at import before writing anything | check_bake_ground 17/17 |
| `7338d60` | Docs: real bake, worlds, views, streams; handoff | — |
| `d2aa44f` | Docs: O1 transfer stalls; D-28 loop started, official footprint recorded | — |
| `b981ec7` | Two-tile canopy mosaic: `verified_inputs(south=True)`, `canopy_samples(extra=…)` with overlap refusal, `bake_ground.py --south` | check_bake_ground 20/20, check_loweswater 9/9; default bake re-run byte-identical to A; `--south` refuses while the objects are absent |
| `ac402f7` | `validate_canopy_mask.py` (both readings against WorldCover); `canopy_mask.json` replaces `MASK_VALID`; `bake_ground.mask_convention` refuses unlisted or changed tiles before writing; config hash in both manifests | check_validate_canopy_mask 13/13 (three mutations caught); check_bake_ground 26/26; whole M2 set 110/110; re-bake D matches C in all tiles and rasters |
| `a963c49` | `relief.py` and `validate_relief.py` (classes, blend weights, baked-side §8.4 metrics on the lattice); `scripts/worldforge/m2_perf.py`; RELIEF_VALIDATION, M2_PERFORMANCE and MATERIAL_LIBRARY_INVENTORY docs | check_relief 15/15 (three mutations caught); relief report repeated byte-identical; bake E = D; perf on both backends |
| `0b478e4` | `canopy_mask.json` lists 031311033 after its own check. Fixes: `validate_canopy_mask.tabulate_window` returns empty counts for a site wholly in another tile; `bake_ground._coords` reads footprint nesting from the structure, so MultiPolygons with parts of different vertex counts work. [CANOPY_MASK_EVIDENCE.md](CANOPY_MASK_EVIDENCE.md) "Southern tile" | check_validate_canopy_mask 14/14, check_bake_ground 27/27 (each new test red first); northern mask report re-run byte-identical; bakes south-C = D; northern-only F matches D in every tile; worlds and views PASS on both backends |

## Findings that need a decision

1. **Canopy mask semantics: resolved for 031311031** (`ac402f7`).
   - **The check.** `validate_canopy_mask.py` scored both readings against WorldCover with fixed criteria. Under 0-valid, woodland ≥ 3 m is 60.3 % tile-wide and 86.0 % at Holme Wood, against 1.5 % for open ground. Under 255-valid, no woodland pixel is valid.
   - **The approval.** The owner approved 0-valid for this dataset, conditional on this evidence.
   - **How it is held.** It is dataset-specific configuration in `canopy_mask.json`, keyed by file hashes. GDAL's convention is unchanged.
   - **What is left.** The southern tile needs its own check (step 3).
2. **Stream target fails on the real bake.** 23.1 % of 6,206 m of model streams lie within 30 m of OS links (target ≥ 90 %). 50.6 % of 2,641 m of OS lies within 30 m of the model.
   - By catchment: ≥ 1 km² 43.7 %, ≥ 2 km² 44.3 %.
   - By Strahler order: ≥ 2 26.8 % of 4,033 m; ≥ 3 34.6 % of 821 m. The play square holds no order-4 channel.
   - The smoke ground gave 15.3 %. The model network at the inherited 9 ha initiation area is still about 2.3 times longer than OS, and D8 draws straight 45° channels on planar slopes.
   - Claude did not tune anything to the target. Options: report as-is; compare only channels above a stated catchment size; or try D∞ or MFD routing as an M3 item.
3. **α = 0.504 is provisional** (IQR 0.20–0.87 over 586 woody cells). It is a median edge estimate from GLO-30 against open-ground planes. Calibrate against EA DSM − DTM at Holme Wood once items 5 and 6 exist.
   - The real bake corrected 5,628 cells by a mean of 3.1 m (max 12.5 m).
   - 3,171 cells are UNKNOWN: canopy_invalid 2,898 and date_gap 2,900 (overlapping; mostly south of the tile), and built 278.
4. **Lake routing** (unchanged since `b5b11d8`). Mapped water is an outlet in the bake, so Loweswater sits at 120.5 m with no flooded basin. The WP3 diagnostic keeps the old default. Revert that one argument if you disagree.
5. **Spawn.** Candidate 1 is BNG (312755, 521095), lat 54.57750791559553, lon −3.351243678446849. It lies 4 cells from Holme Wood, on measured ground with slope 0.25°, and serves as the world anchor. Candidates 2 and 3 are within 60 m.
6. **Seam-consistency FAIL in the Loweswater soak** ([M2_PERFORMANCE.md](M2_PERFORMANCE.md)).
   - **What failed.** Route E (24 jumps of 900 m) ends with `wf expect_consistent` failing (exit 10) on both backends. The current seam gap is 0.116 mm, against the 0.1 mm limit; it is deterministic. Everything else holds: no holes, nothing below ground, nothing missing. Route A measured 0.095 mm; the synthetic world 0.029 mm.
   - **Cause.** Border positions are the tile's double offset plus float32 vertex coordinates (`WorldForgeRuntime.cpp:314`). Fell tiles with more relief round further.
   - **What Claude did not do:** relax the limit or change the engine.
   - **Options (an engine change and rebuild):** vertex positions relative to a bounded per-tile origin, or bit-identical shared border vertices. Then re-run L-E on both backends.
7. **Intermittent durable-save tail.**
   - **Midday (northern pack).** Loweswater edit → durable p95 was 146 ms (D3D11) and 62 ms (D3D12), against 37 ms on the synthetic world.
   - **Afternoon (current pack).** Loweswater p95 was 121 ms (D3D11) and 39.5 ms (D3D12). A synthetic D3D12 run reached a 207 ms maximum, so the tail is not specific to Loweswater.
   - **Constants.** Medians are 28–31 ms everywhere. This morning, while a download was writing to the same hard disk, p95 reached 4.47 s. Every edit committed and every restart identity held.
   - **Status.** Not diagnosed. Profiling fsync latency per op would settle it.
8. **Material library gaps** ([MATERIAL_LIBRARY_INVENTORY.md](MATERIAL_LIBRARY_INVENTORY.md)).
   - **State.** The files match their listings and all are CC0.
   - **Missing.** No candidates for bracken, heather or moorland, peat or bog, or dry-stone wall. Slate has 1 candidate and scree 4.
   - **Labels.** These are automatic: bark is filed as forest floor, and 313 materials are tagged for every biome. Visual review is needed before any M3 shortlist.
   - **Owner decisions.** Whether to source the gaps (CC0 only) or make them in-house, and when M3 integration starts.

## Acquisitions (`D:\WorldForge\downloads\m2`, SHA-256 per object in `manifest.json`)

| Item | State |
|---|---|
| 1 GLO-30, 2 EGM2008, 3 WorldCover | verified (production) |
| 4 Meta/WRI 031311031 | verified (production): tif `259a39da…`, msk `43a8cc9c…`, geojson `9c784315…` |
| 4 south (031311033), D-28 | verified (production), 12:38: tif `266f6ed2…`, msk `afc687a4…`, geojson `f414e85b…`. The gap is confirmed: 73,502 of 176,400 analysis points and 240 of 10,000 play points lie south of tile 031311031, and the official footprint run agrees. Not usable in a bake until its own mask check lists it in `canopy_mask.json` |
| 7 OSGM15, 8 OSTN15, 9 OS Open Rivers | verified (validation) |
| 5, 6 EA LiDAR | endpoints resolved (public, no login); unsized, no resume; awaits a decision (see below) |
| O1 BGS 625k | verified (validation), 13:33: 16,680,428 B, `8dd247f9…`. Contains bedrock, dykes, faults **and superficial** layers (see step 4) |

## Unresolved sources

- **EA LiDAR Composite 2022 1 m (items 5 and 6): the endpoint is resolved; acquisition needs a decision.**
  - **Where the URIs come from.** The survey portal's own client (read in the built-in browser, nothing downloaded) posts a GeoJSON polygon to `https://environment.data.gov.uk/tiles/collections/survey/search`. It needs no login or key. Each result carries an official `uri`.
  - **The four URIs:**
    - `https://environment.data.gov.uk/tiles/collections/survey/lidar_composite_dtm/2022/1/NY1020` (NY12sw DTM)
    - `…/lidar_composite_first_return_dsm/2022/1/NY1020` (NY12sw first-return DSM)
    - `…/lidar_composite_dtm/2022/1/NY1015` (NY11nw DTM)
    - `…/lidar_composite_first_return_dsm/2022/1/NY1015` (NY11nw first-return DSM)
  - **What the server returns** (guarded header probes, no body read; logs `m2-probe-ea`, `m2-probe-ea2`):
    - HEAD gets 405. GET gets `200 application/zip` directly, with no redirect, and `Content-Disposition: attachment; filename="lidar_composite_dtm-2022-1-NY12sw.zip"` (and the like).
    - Transfer is chunked, with **no Content-Length, ETag or MD5**. A `Range: bytes=0-0` request still gets 200, so **there is no resume**. The portal says the ZIPs are prepared on request.
  - **Why it is blocked.** `fetch_m2_data.py` pins an exact size, plus ETag or MD5, before transfer. These objects cannot be pinned. Claude did not add a weaker mode, because that changes an integrity rule. Options for Aaron or Codex:
    - **(a)** A narrowly scoped cap-only class for these four URIs: refuse anything over 110,000,000 bytes, require a valid ZIP whose member CRCs all pass (`zipfile.testzip`), and record SHA-256 and size on receipt.
    - **(b)** Wait for a sized distribution.
  - **Bandwidth.** Without resume, each ZIP must finish within one guard run (3,600 s maximum). That needs up to about 31 KB/s per ZIP. M2 transfers got 10–30 KB/s overnight while the environment collector was running.
  - Sources: [EA DTM 1 m](https://environment.data.gov.uk/dataset/13787b9a-26a4-4775-8523-806d13af58fc), [EA first-return DSM 1 m](https://environment.data.gov.uk/dataset/9ba4d5ac-d596-445a-9056-dae3ddec0178) (OGL per the provider records).
- **BGS 625k bedrock (O1): resolved.** `https://www.bgs.ac.uk/download/bgs-geology-625k-bedrock/?wpdmdl=115345` returns `BGS_Geology_625k_bedrock_gpkg.zip` directly (no redirect). It is 16,680,428 B by `Content-Range`, with no ETag or MD5; OGL per the product page; validation only. Despite the name, the archive also holds a superficial-deposits layer (checked by reading it, 13:33).

## Notes

- **Bake cost:** 52–54 s and about 308 MB peak job commit per bake. Each world set took about 190 s and each view set about 105 s per backend.
- **Known warning, recorded:** `Diagnostics.cpp:16` logs `world.json ignored … is null` for worlds without `h0`. It is pre-existing and harmless to WorldForge runs; see [KNOWN_FAILURES.md](KNOWN_FAILURES.md).
- **Smoke outputs** under `D:\WorldForge\tests\m2-smoke-*` carry fake item 4 digests (`SMOKE-synthetic`). Use them only to check scripts, never as evidence. Delete them when convenient.
- **Machine:**
  - The environment collector finished at about 11:29 (1,011 downloaded, 3 failed). Do not modify its library.
  - Do not touch the Blender MCP processes (6164, 20040, 16400, 16092).
  - About 5.2–5.6 GiB was free at midday. A validation job that pushed available memory under 4 GiB was stopped by the guard. Keep analysis jobs near 1 GiB.
- **Unchanged constraints:** everything in CLAUDE_M2_HANDOFF.md still applies:
  - one guarded heavy job at a time, with no nested guards;
  - no partial publishing and no relaxed integrity checks;
  - protected paths stay untouched;
  - D-04 fast-forward pushes only;
  - RTX 3070 claims only;
  - Aaron approves scope, sources, spending and visuals.
