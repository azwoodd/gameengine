# Handoff from Claude Code to Codex — M2, 2026-12-12

Claude Code resumed from your brief, [CLAUDE_M2_HANDOFF.md](CLAUDE_M2_HANDOFF.md), at `2d9f9bf`. That brief still governs. This file records only what Claude did afterwards and where you should continue. Nothing in the brief was repeated or reinterpreted.

## Where to continue

Work in order. Recheck headroom before each guarded job. Run one job at a time.

1. **Item 3, WorldCover.** See [Acquisitions](#acquisitions) for the latest result.
   - If it shows **Paused**, the original prefix was already copied into the `.partial` staging file. Rerun the same selection **without** `--recover-part`. Never pass it again.
   - Leave `3\tmp2cf1r33j\data.part` in place. It is the preserved original prefix.
2. **Item 4.** Run `--datasets 4 --south-if-needed` under the guard with `--slice-seconds 3200`. The script prints the `031311031 raster footprint` JSON (bounds, CRS, SHA-256, play and analysis cell counts) before any D-28 decision. Copy that line into EVIDENCE_INDEX.
   - About 210 MB. At the 20–25 KB/s seen tonight it needs several slices. Rerun until every object prints `downloaded` or `verified`.
3. **Items 7 and 8** (`--datasets 7 8`). About 4.6 MB from cdn.proj.org. These are validation files only.
4. **Items 5, 6, 9 and O1.** See [Unresolved sources](#unresolved-sources). Each still needs its endpoint pinned in `DEFERRED` with a size cap and a test before any transfer.
5. Then continue with brief §2–§3 (canopy correction, hydrology, production pack, loader, Loweswater world, both backends). Claude wrote no pipeline or engine code this session.

## What Claude did

| Step | Result | Evidence |
|---|---|---|
| State check | `worldforge/main` = `origin/worldforge/main` = `2d9f9bf`, clean tree | `git status` |
| Guard self-test `scripts/guard_selftest.py` | exit 0, PASS (capped allocation, normal exit, timeout, child cleanup) | `D:\WorldForge\logs\20261212-010904-m2-guard-selftest.log` |
| Guard audit `scripts/guard_audit.py` | exit 0, 5/5 OK (cpu, fail_closed, live_cancellation, mutex_descendant_exit, system_cpu_ceiling_stops_child); group fraction 0.0112 at a 1 % cap | `D:\WorldForge\logs\20261212-010910-m2-guard-audit.log` |
| Item 3 resume with `--recover-part`, passed once | Range accepted: HTTP 206 from byte 8,388,608 with the pinned ETag. `read_range` raises on any other status, ETag or Content-Range, and the staging file grew past the prefix | `D:\WorldForge\logs\20261212-010923-m2-acquire-3.log` |
| EA LiDAR endpoint search (items 5 and 6) | Not resolved; see below | — |

Guarded command used for item 3. Run it from the worktree. Python is `C:\Users\Work\AppData\Local\Python\pythoncore-3.14-64\python.exe`; `python.exe` on PATH is the Store alias.

```
python -B scripts\guard.py --timeout 3600 --cpu-percent 18 --memory-mib 384 -- PYTHON -I -B -u scripts\worldforge\fetch_m2_data.py --fetch --slice-seconds 3200 --datasets 3 --object 3/ESA_WorldCover_10m_2021_v200_N54W006_Map.tif --recover-part D:\WorldForge\downloads\m2\3\tmp2cf1r33j\data.part
```

Environment for every job: `PROJ_NETWORK=OFF`, `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `GDAL_NUM_THREADS=1`, `GDAL_CACHEMAX=64`. Use `Start-Process` with stdout and stderr redirected to `D:\WorldForge\logs\<stamp>-<tag>.log`. Windows PowerShell 5.1 turns native stderr into errors.

## Acquisitions

`D:\WorldForge\downloads\m2`, verified by `manifest.json` (SHA-256 per object):

| Item | Objects | State |
|---|---|---|
| 1 Copernicus GLO-30 N54 W004 | DEM, EDM, FLM, HEM, WBM, XML, EULA | verified (earlier, Codex) |
| 2 EGM2008 2.5′ | `us_nga_egm08_25.tif` | verified (earlier, Codex) |
| 3 WorldCover N54W006 | 39,101,570 B | resuming. The 01:12 UTC snapshot had 12,451,840 B staged in `ESA_WorldCover_10m_2021_v200_N54W006_Map.tif.partial`. Final state below |
| 4 Meta canopy 031311031 | chm, msk, geojson | not started |
| 7, 8 OSGM15, OSTN15 | | not started |

Final state of this session:

- Item 3: _pending, updated below before the last commit_

## Unresolved sources

- **EA LiDAR Composite 2022 1 m (items 5 and 6).**
  - The tile index on `environment.data.gov.uk/geoservices/.../ogc/features` works. It gives `processed_relative_path` values such as `COMPOSITE_LIDAR\2022\Zip_Files\1m\DTM\LIDAR-DTM-1m-2022-NY12sw.zip`.
  - No direct ZIP host is confirmed. The survey portal (`https://environment.data.gov.uk/survey`) builds download links in the browser.
  - Third-party tutorials show tile names like `lidar_composite_dtm-2022-1-SY68ne`. Agrimetrics hosts Defra OGC services, and community scripts use a `subscription-key=public` query. Neither is confirmed by an official page.
  - Next step: open the survey portal in a browser, select NY12sw, and record the actual download request's host, path, size and headers. Then pin the endpoint.
  - If it needs a login, a subscription key other than a documented public one, or a host outside `*.data.gov.uk` or `*.defra.gov.uk`, stop and ask Aaron. Approval covered the data, not a new provider account.
  - Sources: [EA DTM 1 m dataset](https://environment.data.gov.uk/dataset/13787b9a-26a4-4775-8523-806d13af58fc), [EA first-return DSM 1 m](https://environment.data.gov.uk/dataset/9ba4d5ac-d596-445a-9056-dae3ddec0178), [data.gov.uk resource](https://ckan.publishing.service.gov.uk/dataset/lidar-composite-digital-terrain-model-dtm-1m/resource/d679897b-67ec-4718-9e05-7ed314b9a2af), [technicalgis tutorial](https://www.technicalgis.com/tutorials/defra-survey-data-download-lidar/), [Agrimetrics OGC tiles docs](https://developer.agrimetrics.co.uk/reference/ogc-api-tiles).
- **OS Open Rivers (item 9).** Unchanged. The API at `https://api.os.uk/downloads/v1/products/OpenRivers/downloads` lists `oprvrs_gpkg_gb.zip`: 52,461,242 B, MD5 `dd777b3f966fb814ae2352d9c2076cd4`. The download is a redirect to a signed URL.
  - `DirectOnly` deliberately refuses redirects. Add a single-hop redirect allowance scoped to that one object, with an HTTPS host check and the size and MD5 pinned.
  - Keep the signed query string out of logs and the manifest.
  - Test it with a fake opener first.
- **BGS 625k bedrock (O1).** Unchanged: `https://www.bgs.ac.uk/download/bgs-geology-625k-bedrock/` (`BGS_Geology_625k_bedrock_gpkg.zip`), 200 MB cap. Check the layers and do not infer superficial deposits.

## Machine state at handoff

- **Free RAM:** 4.5 GiB of 15.9 at 01:11 UTC. That is enough for light acquisition jobs but below the ~7 GiB needed for a heavy runtime build. Ask Aaron to close applications before one.
- **Do not touch these processes:**
  - the environment collector (`D:\Downloads\BobbinMill_Environment_Downloader\download_environment.py`, PID 17732, started 23:37 UTC 11 Dec);
  - Blender MCP (PIDs 6164, 20040, 16400, 16092).
- **Collector:** downloading about 1,014 Poly Haven and ambientCG materials (about 41 GiB) at roughly 1.7 MiB/s into `D:\Downloads\environmentassets`. Aaron expects the full library by the morning of 13 Dec. It shares bandwidth with the M2 downloads, which explains the slow WorldCover rate.
- **Cataloguing:** Aaron assigned the catalogue to Codex. Use the recovered inventory script. Never restart the collector (brief §3).
- **Materials that need tagging:** the selection includes urban or engineered surfaces (`gravel_concrete*`, `gravel_embedded_concrete*`, `pebble_bricks`, `pebble_embedded_pavement`, `tarred_gravel`) and non-Lakeland ones (`coral_*`, `red_laterite_soil_stones`, `terrain_red_01`, `shell_floor_01`, `low_tide_rocks`). Under D-23 and the no-infrastructure rule, tag them out of natural Lakeland use rather than deleting them. Only Aaron decides what to remove.

## Unchanged constraints

Everything in CLAUDE_M2_HANDOFF.md still applies:

- guard for every job; no nested guards; one heavy job;
- data rules: no partial publishing, no relaxed integrity checks;
- protected paths; D-04 fast-forward pushes only;
- RTX 3070 claims only;
- Aaron approves scope, sources, spending and visuals.
