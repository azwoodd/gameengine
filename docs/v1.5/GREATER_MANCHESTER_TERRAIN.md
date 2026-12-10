# Greater Manchester playable terrain

Status (2026-12-10): the full county terrain is generated, published, verified for coverage and loads in the game on D3D11 (`docs/evidence/v1.5/greater_manchester/gate_c.json`). Not yet run: the ten-borough and long-drive route, D3D12 and Studio on the county.

## Geography and provenance

OS Boundary-Line October 2026, union of the ten metropolitan boroughs identified by GSS codes E08000001–E08000010. All ten are present; the aligned rectangle covers the complete union. Source polygon area is 1,275.962183 km² (not the provisional rounded 1,277 km²).

| Quantity | Verified value |
|---|---|
| BNG bounds | E351500, N381000 to E406250, N421250 |
| Width × height | 54,750 × 40,250 m |
| Rectangle area | 2,203.6875 km² |
| Development chunk range, half-open | east [-125,94), north [-66,95) |
| Logical 250 m chunks | 35,259 |
| Origin retained | E382750, N397500; H0=19.5 m ODN |
| CRS / height datum | EPSG:27700 / Ordnance Datum Newlyn |
| Coarse source | OS Terrain 50, July 2026 release, 50 m DTM |
| Source coverage | 30 ten-kilometre tiles, including interpolation apron |

Both OS products are Open Government Licence v3.0. Contains OS data © Crown copyright and database right 2026. Provider endpoints and exact archive members, CRCs and SHA-256 digests are in `docs/evidence/v1.5/greater_manchester/`. Large source files remain ignored under `data/cache/playable/`.

`geo_worker/playable_sources.py` reuses the existing OS tile naming and HTTP range acquisition infrastructure. It adds strict range validation, streamed boundary extraction, atomic files, per-tile checkpoints, verified cache reuse, disk-space checks and explicit missing-coverage failures. The official district layer is fetched by ZIP member ranges: no nationwide terrain download. Runtime will not need network access.

Acquisition measurements under the unchanged guard (25% process CPU cap):

- Boundary: 50,208,401 transferred bytes; 34.13 s; 565,882,880 bytes peak job commit; sampled system CPU peak 14.87%.
- Terrain: nine cached tiles reused, 21 fetched; 2,001,113 transferred bytes; 4.89 s; 33,751,040 bytes peak job commit; system CPU peak 11.11%.
- Resume: all 30 tiles reused; only 231,641 bytes of remote archive directory metadata read; 2.35 s; 33,488,896 bytes peak job commit.
- Three source integrity tests pass: polygon holes/disjoint islands, wrong/truncated ranges refused, exact bounded range accepted.

## Architecture investigation

The pinned source library was reviewed for Vibe CDLOD shared grids/min-max hierarchy and collision sampling; Mirage nearest-first queues, pinned LRU and upload budgets; Voxelot coalescing GPU allocation; and Ashlands balanced quadtree morphing and serial rendered regression gates. No third-party source was copied. These are references, not evidence that BobbinMill implements those systems.

First gate will use the existing v3 mesh/COL1 compiler and asynchronous world/asset streaming with approximately 1 km terrain regions. Such regions span at most 9×9 current runtime cells, within the existing 16×16 overlap cap. This avoids tens of thousands of asset records and unnecessary new renderer/storage formats. The 250 m logical grid remains independently addressable. Fixed terrain geometry initially keeps collision independent of visual LOD. Actual driving and residency measurements must validate this choice before full generation.

The compiler protections remain 64 MiB per object/index/source, 8 GiB aggregate verification and 4,096 operations per transaction. No limit increases are planned.

The immutable starting revision is `b0ce5ad01e820d75e823f99f979cb383716b3f66280efd9068101d8ad066a076`, containing 1,427 placements. It has 16 named published terrain assets; authored overrides will be derived from their actual published geometry, not every occupied cell. The copied Blender scene and its pending material changes are not publication inputs.

## As built

- World: `Greater-Manchester-V15-Playable`, a separate copy of the Castlefield test world (about 1.3 GB). The original
  1,427 placements are unchanged.
- 2,296 terrain regions of about 1 km, vertices every 25 m, three or more detail levels, collision from the full mesh.
  Heights are OS Terrain 50 (interpolated), with EA 1 m LiDAR blended in on the SJ89nw square around Castlefield only.
- No coarse ground exists under authored `terrain ...` geometry; the edge is joined to the authored vertices.
- Assets flagged `base_terrain` are drawn to `--terrain-radius` (default 12 km). Everything else keeps its old distances.
- Collision loads near the player and ahead of the car. Travel (F1) holds the player until the ground has streamed in.
- `places.json` in the world folder lists the Travel destinations.
- Two materials, split at 300 m above sea level. This is height shading, not land cover.

## Developing an area (unit-tested only, not yet tried on real authored ground)

1. Author ground objects named `terrain ...` in WorldBuilder against the county world; keep their outline on the 25 m
   grid. Publish.
2. Run the refine step. It rebuilds only the regions the new ground touches (including the 100 m blend), removes regions
   it covers completely, and leaves all others byte-identical.

```
python -B geo_worker/playable.py --world COUNTY --cache data/cache/playable --fine EA_TILE --publish --refine
```

`tests/verify_playable.py` checks a freshly generated county (only terrain added to Castlefield). It will refuse a world
with newly authored areas; a check for refined worlds is still to be written.

## Reproduction

Run each command through `scripts/guard.py`, using the existing preflight and heavy-job lock. `WORLD` below is the preserved Castlefield copy; acquisition only reads its geography.

```
python -B geo_worker/playable_sources.py boundary --cache data/cache/playable --world WORLD
python -B geo_worker/playable_sources.py terrain50 --cache data/cache/playable --world WORLD --reuse data/cache/preview/terrain50
python -B tests/test_playable_sources.py
python -B geo_worker/playable.py --source WORLD --world COUNTY --cache data/cache/playable --fine EA_TILE --publish
python -B tests/verify_playable.py --world COUNTY --cache data/cache/playable --complete
python -B tests/test_playable_refine.py
```

`geo_worker/playable.py` resumes by region hash if stopped. `--extent 12000` limits it to a block around Castlefield;
add `--regenerate` after changing the mesh recipe. `EA_TILE` is the existing `SJ89nw_DTM_1m.tif`.

## Outstanding acceptance

Ten-borough and long-drive route (`tests/routes/greater_manchester_county.json`), D3D12 and Studio on the county, a
repeat of the earlier routes since the haze and colour change, and a decision on view distance beyond 12 km. The whole
map has not been driven. Surrounding water, roads, buildings and scenery are outside this task. An aerial capture near
Castlefield showed a dark square patch on the ground whose cause has not been checked.
