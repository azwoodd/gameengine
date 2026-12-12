# Handoff from Claude Code to Codex — M2, 2026-12-12 (overnight and morning)

Claude Code worked from your brief, [CLAUDE_M2_HANDOFF.md](CLAUDE_M2_HANDOFF.md), which still governs. This file records only what Claude did after `2d9f9bf` and where to continue. Measured values with log hashes are in [EVIDENCE_INDEX.md](EVIDENCE_INDEX.md), in the two "by Claude Code" sections.

## Status at a glance

- `worldforge/main` = `origin/worldforge/main`. Every commit below was pushed as a verified fast-forward.
- **Real canopy-corrected ground pack: built twice, byte-identical.** Bakes `D:\WorldForge\tests\m2-ground-A` and `-B`, at `3c08045`, give 1,321 files and 77,994,591 B each.
  - Pack manifest `75f6ead2ffd15d4ab36d15fb10dd648ac960bc1ea88474d6b88d3f3182a69ea1`, 644 tiles.
  - Analysis manifest `390975269040e28389e41eaa749bb69d2fad579e7ec52a6197cbe62a2085b2fc`.
- **Playable Loweswater world: PASS on D3D11 and D3D12, RTX 3070.**
  - 4/4 refusals (wrong pin, corrupt tile, missing tile, wrong purpose).
  - Edit, walk and save: 60 ops. The restart opens with the identical op count and state hash. The substituted pack is refused and the original still opens.
  - Four views (shore, smooth, rolling, steep): landed error ≤ 0.006 m, no holes. **Aaron has not yet reviewed the visuals.**
- **Holme Wood confirmed on both sources** before the spawn was chosen:
  - WorldCover cluster: 610 cells, 54.9 ha, mean tree share 0.96;
  - canopy: valid share 1.0, heights p10/p50/p90 3.5/12.7/19.9 m, imagery 2018.5–2019.3;
  - 607 cells corrected, by a mean of 6.2 m.
- **Reported failure:** streams. 23.1 % of model stream length is within 30 m of OS Open Rivers; the target is ≥ 90 %. See [Findings](#findings-that-need-a-decision).
- **Provisional, owner to confirm:** the canopy quality-mask reading (`MASK_VALID = (0,)`, the inverse of GDAL's convention) and α = 0.504, which is uncalibrated until EA items 5 and 6 exist.
- **Open data:**
  - The D-28 southern objects (031311033) are authorised by the confirmed gap and transfer in slices. `bake_ground.py --south` will use them once all three are verified.
  - O1 (BGS 625k) is pinned, but two transfers timed out mid-way (network; nothing published).
  - EA items 5 and 6 await a decision on a cap-only download class.

## Where to continue

Work in order. Recheck headroom first and run one guarded job at a time. Python is `C:\Users\Work\AppData\Local\Python\pythoncore-3.14-64\python.exe`, written PYTHON below. Run from the worktree.

1. **Owner decisions.** See [Findings](#findings-that-need-a-decision): the mask reading, the stream target, EA acquisition, and visual sign-off of the eight view frames in `D:\WorldForge\tests\m2-views-ground-A-d3d11\d3d11` and `…-d3d12\d3d12`.
2. **D-28 southern objects.** If Claude's loop is no longer running (check for a `fetch_m2_data` process first), repeat until `4/031311033.tif`, `.tif.msk` and `.geojson` are in `D:\WorldForge\downloads\m2\manifest.json`:
   ```
   python -B scripts\guard.py --timeout 1800 --memory-mib 384 --cpu-percent 18 -- PYTHON -I -B scripts\worldforge\fetch_m2_data.py --fetch --slice-seconds 900 --datasets 4 --south-if-needed
   ```
   - Each run re-verifies 031311031 and prints its footprint, then resumes the tif and geojson from `.partial`.
   - The msk (6.2 MB) has no resume.
   - Claude started this loop at 09:03 from its session scratchpad (`C:\Users\Work\AppData\Local\Temp\claude\s\037881515607\scratchpad\south_loop.ps1`). Creating `south_loop.pause` in that folder pauses it between slices. It may still be running: each slice holds the project lock for up to about 15 minutes, followed by a 120 s gap.
   - It moves at about 13 KB/s, roughly 6 hours for all three objects.
3. **Use 031311033 in the bake.** Once all three southern objects are in the manifest, bake twice with `--south` into fresh folders and compare:
   ```
   python -B scripts\guard.py --timeout 1800 --memory-mib 2048 --cpu-percent 50 -- PYTHON -I -B tools\worldforge_bake\bake_ground.py --exe <abs>\build\windows\engine\forge\worldforge_lattice.exe --out D:\WorldForge\tests\m2-ground-south-A --south
   ```
   - The mosaic exists (`d2aa44f` onwards; see the commit table). Each point is read from the one tile that holds it, and overlap is refused.
   - First inspect the southern mask the same way as the northern one, adding the 031311033 keys to `inspect_canopy.py`. Confirm that its values follow the same 0-is-valid pattern before trusting `MASK_VALID` for it.
   - Then re-run the streams, worlds and views on the new pack, which will have a new digest.
   - Until then, southern woody cells are explicit UNKNOWN and keep the DSM.
   - In the play square that is only 5 cells: 78 play cells lack canopy samples, and the other 73 are not woody. Across the analysis window it is about 2,890 cells.
4. **O1 check (validation only).** Open the GeoPackage read-only, list its layers and coverage over the analysis window, and check them against O1. Do not infer superficial deposits.
   - It is not downloaded yet. Two attempts stalled (read timeout after 721 s and after 181 s). There is no resume: one run must carry all 16.7 MB.
   - BGS honours `Range` (206 with `Content-Range: bytes 0-0/16680428`) but sends no ETag. A resume would therefore need an integrity decision, such as a ZIP CRC check after a size-pinned resume.
   - Otherwise rerun at a quieter time:
   ```
   python -B scripts\guard.py --timeout 3500 --memory-mib 384 --cpu-percent 18 -- PYTHON -I -B scripts\worldforge\fetch_m2_data.py --fetch --slice-seconds 3300 --datasets O1
   ```
5. **Still open from the brief:**
   - the 60 m low-pass RMSE against EA (needs items 5 and 6);
   - the relief-class criteria (wavelengths ≥ 4 m, zero bias, transitions ≥ 60 m), which Claude did not evaluate on the real bake;
   - the comparison of the views against M1b settings, which Claude did not do.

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
| this commit | Two-tile canopy mosaic: `verified_inputs(south=True)`, `canopy_samples(extra=…)` with overlap refusal, `bake_ground.py --south` | check_bake_ground 20/20, check_loweswater 9/9; default bake re-run byte-identical to A; `--south` refuses while the objects are absent |

## Findings that need a decision

1. **Canopy mask semantics (provisional).** The provider ships `031311031.tif.msk`, a GDAL per-dataset mask sidecar (`INTERNAL_MASK_FLAGS_1=2`). By GDAL's convention 255 means valid, but here:
   - 0 covers 99.86 % of the tile and every one of 88,844,914 pixels in the in-tile analysis window, where the canopy is real (Holme Wood p90 19 m, p99 24 m);
   - 255 marks 14 patches (about 290 ha, the largest 156 ha on the Solway coast, none in the window) of zero canopy;
   - neither the registry page nor the model repository defines the mask.

   Claude set `MASK_VALID = (0,)`, the only reading under which this is a canopy map. Under GDAL's reading no pixel in the window is valid and the bake would make no correction. **Confirm or reverse.** In this window the choice is all-or-nothing.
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

## Acquisitions (`D:\WorldForge\downloads\m2`, SHA-256 per object in `manifest.json`)

| Item | State |
|---|---|
| 1 GLO-30, 2 EGM2008, 3 WorldCover | verified (production) |
| 4 Meta/WRI 031311031 | verified (production): tif `259a39da…`, msk `43a8cc9c…`, geojson `9c784315…` |
| 4 south (031311033), D-28 | gap confirmed: 73,502 of 176,400 analysis points and 240 of 10,000 play points lie south of the tile. The official footprint run agrees. Transfer started 09:03 in guarded 900 s slices; check the manifest for the state |
| 7 OSGM15, 8 OSTN15, 9 OS Open Rivers | verified (validation) |
| 5, 6 EA LiDAR | endpoints resolved (public, no login); unsized, no resume; awaits a decision (see below) |
| O1 BGS 625k bedrock | pinned (`0f77705`), validation. Two transfers stalled (read timeouts); nothing published |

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
- **BGS 625k bedrock (O1): resolved.** `https://www.bgs.ac.uk/download/bgs-geology-625k-bedrock/?wpdmdl=115345` returns `BGS_Geology_625k_bedrock_gpkg.zip` directly (no redirect). It is 16,680,428 B by `Content-Range`, with no ETag or MD5; OGL per the product page; validation only. It is bedrock only: do not infer superficial deposits.

## Notes

- **Bake cost:** 52–54 s and about 308 MB peak job commit per bake. Each world set took about 190 s and each view set about 105 s per backend.
- **Known warning, recorded:** `Diagnostics.cpp:16` logs `world.json ignored … is null` for worlds without `h0`. It is pre-existing and harmless to WorldForge runs; see [KNOWN_FAILURES.md](KNOWN_FAILURES.md).
- **Smoke outputs** under `D:\WorldForge\tests\m2-smoke-*` carry fake item 4 digests (`SMOKE-synthetic`). Use them only to check scripts, never as evidence. Delete them when convenient.
- **Machine:** do not touch the environment collector (PID 17732) or the Blender MCP processes (6164, 20040, 16400, 16092). The collector shares bandwidth with the M2 downloads. About 5.7 GiB was free during the engine runs.
- **Unchanged constraints:** everything in CLAUDE_M2_HANDOFF.md still applies:
  - one guarded heavy job at a time, with no nested guards;
  - no partial publishing and no relaxed integrity checks;
  - protected paths stay untouched;
  - D-04 fast-forward pushes only;
  - RTX 3070 claims only;
  - Aaron approves scope, sources, spending and visuals.
