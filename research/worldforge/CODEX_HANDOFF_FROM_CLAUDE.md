# Handoff from Claude Code to Codex — M2, 2026-12-12 (overnight)

Claude Code worked from your brief, [CLAUDE_M2_HANDOFF.md](CLAUDE_M2_HANDOFF.md), which still governs. This file records only what Claude did after `2d9f9bf` and where to continue. Measured values with log hashes are in [EVIDENCE_INDEX.md](EVIDENCE_INDEX.md) under "M2 overnight work by Claude Code".

## Status at a glance

- `worldforge/main` = `origin/worldforge/main`. Every commit below was pushed as a verified fast-forward.
- **Done and tested:** the production pack reader and terrain pin in the runtime, the canopy correction pipeline, the bake driver, hydrology on corrected ground, stream validation and the Loweswater world and view runners. All were proven on a dry-run pack and on smoke bakes (real items 1–3, synthetic canopy).
- **Blocked on data:** item 4 (Meta/WRI canopy 031311031) was still transferring in guarded slices at handoff, at 10–30 KB/s because the environment collector shares the line. No real canopy-corrected bake exists yet.
- **Reported failure:** the stream target. On smoke ground, 15.3 % of model stream length is within 30 m of OS Open Rivers; the target is ≥ 90 %. See [Findings](#findings-that-need-a-decision).
- **Items 5 and 6 (EA LiDAR):** the public endpoints are resolved, but the ZIPs have no size, digest or resume, so acquisition awaits a decision. O1 (BGS) is unresolved. α stays provisional until 5 and 6 exist.

## Where to continue

Work in order. Recheck headroom first, and run one guarded job at a time. Python is `C:\Users\Work\AppData\Local\Python\pythoncore-3.14-64\python.exe`; written PYTHON below. Run from the worktree.

1. **Finish item 4.** Repeat this until `4/031311031.tif`, `.tif.msk` and `.geojson` are all in `D:\WorldForge\downloads\m2\manifest.json`:
   ```
   python -B scripts\guard.py --timeout 2100 --memory-mib 384 --cpu-percent 18 -- PYTHON -I -B scripts\worldforge\fetch_m2_data.py --fetch --slice-seconds 1200 --datasets 4
   ```
   - The tif and geojson resume from `.partial` with pinned ETags. The msk (6.1 MB) has no resume and restarts if a slice ends inside it.
   - Network errors keep the prefix; simply rerun.
   - Claude ran this in a retry loop from its session scratchpad, which may be gone. Check that no `fetch_m2_data` process is running before you start one.
2. **Inspect item 4.** Run `PYTHON -I -B tools\worldforge_bake\inspect_canopy.py` under the guard (512 MiB, 300 s). Then set `MASK_VALID` (the mask values meaning valid) and `DATE_KEY` (the footprint property holding the imagery date) in `tools/worldforge_bake/bake_ground.py`. The bake refuses to run until both are set. Commit them with the inspection log hash.
3. **D-28 footprint check.** Run the step 1 command with `--south-if-needed` added. It prints `031311031 raster footprint {…}` from the real raster; copy that line into EVIDENCE_INDEX.
   - Nominal quadkey arithmetic predicts about 2.4 km of the analysis window's south lies outside the tile, while the pack region is inside it.
   - If the gap is confirmed, the same command fetches the three pinned 031311033 objects (257,776,506 B, ETags read by HEAD tonight) in resumable slices. At tonight's speed, budget several hours.
   - **The bake reads only 031311031.** Southern cells get invalid canopy samples, so woody cells there are explicit UNKNOWN and keep the DSM. Using 031311033 needs a mosaic step in `bake_ground.canopy_samples`, which does not exist yet.
4. **Bake twice and compare.** Bake into two fresh folders, then compare them:
   ```
   python -B scripts\guard.py --timeout 1800 --memory-mib 1536 --cpu-percent 50 -- PYTHON -I -B tools\worldforge_bake\bake_ground.py --exe <abs>\build\windows\engine\forge\worldforge_lattice.exe --out D:\WorldForge\tests\m2-ground-A
   ```
   Repeat with `m2-ground-B`, then run `PYTHON -I -B tools\worldforge_bake\compare_bakes.py D:\WorldForge\tests\m2-ground-A D:\WorldForge\tests\m2-ground-B`, which must exit 0. Smoke bakes took 18 s and peaked at 173 MB.
5. **Validation (reported, never an input).**
   - Streams: `PYTHON -I -B tools\worldforge_bake\validate_streams.py --analysis <A>\analysis --rivers D:\WorldForge\downloads\m2\9\oprvrs_gpkg_gb.zip --work D:\WorldForge\tests\<fresh>`.
   - Holme Wood: compare `analysis/manifest.json` `holme_wood` (the WorldCover cluster) with canopy coverage (`canopy_valid_share`, `canopy_height_m` inside the `holme_wood` mask). Do this before choosing the spawn, as the brief requires.
   - The 60 m RMSE against EA needs items 5 and 6.
6. **Choose the spawn** from `spawn_candidates` in the analysis manifest. Then run the worlds and views on both backends:
   ```
   python -B scripts\worldforge\m2_loweswater_runs.py --pack <A>\pack --backend d3d11 --out D:\WorldForge\tests\<fresh>
   python -B scripts\worldforge\m2_loweswater_views.py --pack <A>\pack --analysis <A>\analysis --anchor LAT LON --backend d3d11 --out D:\WorldForge\tests\<fresh>
   ```
   - Repeat both with `d3d12`.
   - These orchestrators guard each engine run themselves. Do not wrap them in another guard.
   - Compare the views against M1b settings. Aaron approves visuals.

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
| this commit | `inspect_canopy.py`, `compare_bakes.py`, docs | compare_bakes on smoke pairs |

## Findings that need a decision

1. **Stream target fails on smoke ground.** 15.3 % of 6.6 km of model streams lie within 30 m of 2.6 km of OS links in the play square. For catchments ≥ 1 km² it is 32 %.
   - The model network at the inherited 9 ha initiation area is 2.5 times denser than OS Open Rivers.
   - D8 also draws straight 45° channels on planar hillsides.
   - Claude did not tune the threshold to the target. Options, owner or Codex to choose: report as-is; compare only channels above a stated catchment size; or try D∞ or MFD routing as an M3 item. Re-measure on the real canopy bake first.
2. **Lake routing changed.** With only the grid edge as an outlet, a DSM dam at Loweswater's outflow flooded the basin into one flat of 1,184 cells. Half the play streams became straight flat-routing lines.
   - Mapped water is now an outlet in the bake (`b5b11d8`); M2_FIELD_CONTRACT §4 records it.
   - The WP3 diagnostic keeps the old default, and its output is byte-identical.
   - Revert that one argument if you disagree.
3. **α is provisional.** It is a median edge estimate from GLO-30 itself; the smoke value was 0.12 with synthetic canopy. Calibrate against EA DSM − DTM at Holme Wood once items 5 and 6 exist.
4. **Holme Wood.** On WorldCover, the cluster through the tree cell 7 m from NY 1215 2127 is 610 cells, 54.9 ha (BNG 311765–312725 E, 520675–521935 N). Canopy coverage there is unmeasured until item 4.

## Acquisitions (`D:\WorldForge\downloads\m2`, SHA-256 per object in `manifest.json`)

| Item | State |
|---|---|
| 1 GLO-30, 2 EGM2008, 3 WorldCover | verified (production) |
| 4 Meta/WRI 031311031 | transferring: tif 111.5 MB of 164.7 MB at 05:28; msk and geojson not started |
| 7 OSGM15, 8 OSTN15, 9 OS Open Rivers | verified (validation) |
| 4 south (031311033) | conditional on step 3 (D-28); pinned, not started |
| 5, 6 EA LiDAR | endpoints resolved (public, no login); unsized, no resume; acquisition awaits a decision (see below) |
| O1 BGS 625k | unresolved |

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
  - **Bandwidth.** Without resume, each ZIP must finish within one guard run (3,600 s maximum). That needs up to about 31 KB/s per ZIP. M2 transfers got 10–30 KB/s tonight while the environment collector was running.
  - Sources: [EA DTM 1 m](https://environment.data.gov.uk/dataset/13787b9a-26a4-4775-8523-806d13af58fc), [EA first-return DSM 1 m](https://environment.data.gov.uk/dataset/9ba4d5ac-d596-445a-9056-dae3ddec0178) (OGL per the provider records).
- **BGS 625k bedrock (O1).** `https://www.bgs.ac.uk/download/bgs-geology-625k-bedrock/` (`BGS_Geology_625k_bedrock_gpkg.zip`), 200 MB cap. Check the actual layers against O1; do not infer superficial deposits.

## Notes

- **Known warning, recorded:** `Diagnostics.cpp:16` logs `world.json ignored … is null` for worlds without `h0`. It is pre-existing and harmless to WorldForge runs; see [KNOWN_FAILURES.md](KNOWN_FAILURES.md).
- **Smoke outputs** under `D:\WorldForge\tests\m2-smoke-*` carry fake item 4 digests (`SMOKE-synthetic`). Their packs say `production` and open in the engine. Use them only to check scripts, never as evidence or for a shared world. Delete them when convenient.
- **Machine:** do not touch the environment collector (PID 17732) or the Blender MCP processes (6164, 20040, 16400, 16092). The collector shares bandwidth with the M2 downloads. About 5.9 GiB was free at 06:04.
- **Unchanged constraints:** everything in CLAUDE_M2_HANDOFF.md still applies:
  - one guarded heavy job at a time, with no nested guards;
  - no partial publishing and no relaxed integrity checks;
  - protected paths stay untouched;
  - D-04 fast-forward pushes only;
  - RTX 3070 claims only;
  - Aaron approves scope, sources, spending and visuals.
