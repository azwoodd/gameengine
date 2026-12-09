# Geographic preview (V1.5) — the wider Manchester world in Studio

A derived, read-only layer that shows the proposed playable area around the detailed, published Castlefield
world: terrain, roads, rail, water and low-detail building blockouts, with where the data comes from and where
it is missing. It never changes the world, has no collision, cannot be picked and is never published.

## Build it

```powershell
# 1. wide-area sources (once; ~1 MB OS Terrain 50 + ~220 MB Overture range reads; 8 min) -> data/cache/preview
python -B geo_worker/preview_sources.py all --world <world> --size-km 16 --reuse-probes <old project>\data\cache\overture
# 2. tiles for the active revision (8, 12 or 16 km; 47 s / 66 s / 92 s; 14 / 27 / 44 MB; 1.0 GB peak at 16 km)
python -B geo_worker/preview.py --world <world> --cache <project>\data\cache --preview-cache data\cache\preview --out build\geo-preview-16 --size-km 16
# 3. view
BobbinMill --studio --world <world> --geo-preview build\geo-preview-16\index.json
```
Run both under `scripts/guard.py` (the launch scripts do). The preview is bound to the active revision: after a
publish, regenerate (Studio says so and disables the layer rather than showing stale data).

## What is drawn

| Colour | Meaning |
|---|---|
| green-grey terrain, amber outline | EA LiDAR Composite DTM 1 m (the project's own cache) |
| tan terrain, blue outline | OS Terrain 50 (50 m grid) outside the EA tiles |
| green outline, no coarse terrain | published detailed cells (the world itself draws there) |
| red crosses at H0 | missing data: nothing is invented |
| light grey blocks | Overture footprints with measured height (or floors x 3.2 m) |
| lilac blocks | Overture footprints with unknown height: estimated 8 m |
| white / grey / blue lines | roads / rail / water (Overture, draped on measured ground) |

Studio > Outliner > Geographic preview: show/hide, lines, blocks, coverage by source, resident tiles and GPU memory.
At most 32 x 1 km tiles are resident (blockouts only in the 9 nearest), one tile is loaded per frame, and every
tile is verified against its SHA-256 before use. Measured peak: 16.8 MB GPU, 10,143 blocks (16 km, D3D11/D3D12).

## Coverage (Castlefield test world, origin E382750 N397500)

| Extent | EA 1 m | OS Terrain 50 | published | missing | buildings |
|---|---|---|---|---|---|
| 8 km | 37.7 % | 61.9 % | 0.4 % | 0 | 65,432 |
| 12 km | 16.7 % | 83.1 % | 0.2 % | 0 | 134,708 |
| 16 km | 9.4 % | 90.5 % | 0.1 % | 0 | 226,947 |

## Sources and licences

- **EA LiDAR Composite DTM 2022, 1 m** — Environment Agency, Open Government Licence v3 (as recorded in the
  world's `geo_sources.json`).
- **OS Terrain 50 (release 2026-07)** — "Contains OS data (c) Crown copyright and database right 2026",
  Open Government Licence v3. Nine 10 km ASCII grids read by HTTP range from the GB archive; member CRC and our
  SHA-256 recorded in `data/cache/preview/terrain50/terrain50.json`.
- **Overture Maps 2026-11-18.0** (transportation segments, water, buildings) — Overture Maps Foundation;
  OSM-derived data (c) OpenStreetMap contributors, ODbL; other sources under CDLA-Permissive-2.0 and others.
  See https://docs.overturemaps.org/attribution/. Extract records in `data/cache/preview/overture/*/selection.json`.

## Limitations

- OS Terrain 50 is a coarse, smoothed DTM (+-25 m registration); the EA/OS boundary can show a small step.
- Lines follow measured ground: bridges and viaducts are not yet engineered (see the road tools).
- Blocks are flat-roofed extrusions of simplified footprints; ~40 % of footprints have no height and are
  estimated (lilac). They are a scale/massing reference, not assets.
- Overture returned no `division_boundary` features in this extent, so administrative boundaries are not drawn.
- Studio's 3 km far plane and haze limit how much is visible from very high viewpoints.
