# V1.4 acceptance criteria (brief §33)

## Statuses

Each criterion has one of these statuses:

| Status | Meaning |
| --- | --- |
| **PASS** | Demonstrated by the cited tests or evidence in this environment. |
| **PARTIAL** | Works, but part of the criterion has not been demonstrated. Usually this is the Windows side, or a sub-feature that is still missing. |
| **BLOCKED** | Cannot be demonstrated here. |
| **NOT IMPLEMENTED** | The feature does not exist yet. |

## Test environment

- **Platforms run:** Linux (container, 4 cores, no GPU), Blender 5.3.0, and Vulkan through Mesa lavapipe (a CPU
  rasteriser).
- **Not run:**
  - Windows has not been run;
  - D3D11 and D3D12 have not been run;
  - real-GPU frame times have not been measured.

  Nothing here claims Windows or DirectX verification. `docs/v1.4/WINDOWS_PLAN.md` lists the checks to run on the
  user's PC.
- **Defect register:** row IDs (U01, B01, …) refer to `docs/v1.4/DEFECTS.md`, which has the full evidence for
  each.

## Results

| # | Criterion | Status | Evidence |
| --- | --- | --- | --- |
| 1 | Unicode geographic names work on Windows and Blender | **PARTIAL** | U01: every pipeline text read and write names UTF-8. A static guard covers every file, and fixtures cover curly apostrophes, accents, CJK, Greek, £€, Unicode world paths, CRLF and BOM. Blender 5.3 reads them. The Windows code page itself has not been exercised (Windows NOT RUN). |
| 2 | Existing affected JSON files can be repaired safely | **PASS** | U01, Repair Text Encoding: a file is converted only when its decoded text and JSON are exactly unchanged. `*.cp1252.bak` backups are kept, unrepairable files are left untouched and listed, and the repair is idempotent (`test_text_encoding`). |
| 3 | Geographic acquisition requires no routine PowerShell workarounds | **PARTIAL** | G05: dependency preflight with the exact install command, staged acquisition with progress, logs and provenance. Verified on real data on Linux (`blender_geo.py`). The Windows run that motivated the fix is NOT RUN. |
| 4 | Different geographic projects coexist without cache corruption | **PASS** | G06: coverage-aware cache. 11 tests cover small/large ordering, unrelated and overlapping projects, tampered and partial extracts, and V1.3 extracts (`test_geocache`). |
| 5 | A 36-chunk Castlefield area can be managed in bounded batches | **PARTIAL** | B01: a batch generates one worker at a time, skips completed chunks, and can be paused, cancelled, resumed and retried. Batch state persists in `batch.json`. Verified in Blender 5.3 on the real offline cache (`blender_chunk_manager.py`), but not on all 36 Castlefield_Full chunks: that cache is on the user's PC. |
| 6 | Existing worlds expand without shifting existing coordinates | **PASS** | B01, Expand World: `world.json` is untouched, a `geo.json` backup is made, and there is no recalibration once chunks exist (`blender_chunk_manager.py`, `test_chunk_manager`). |
| 7 | Reference geometry can be separated from production assets | **PASS** | B01: generation modes full / blockout / reference / terrain. Reference records are never published, and the REFERENCE role is excluded from publish (`test_generation_modes`, `blender_chunk_manager.py`, `blender_proving_ground.py`). |
| 8 | Detailed chunks can be loaded and unloaded safely | **PASS** | B01: unloading parks the chunk to `parked/c_i_j.blend` and reloading restores it exactly. Edit detection uses signatures (`blender_chunk_manager.py`). |
| 9 | Local publishing preserves unrelated content | **PASS** | B01: a delta is forced, and full snapshots are refused, while any chunk is unloaded or parked. Deletions happen only through tombstones (`blender_chunk_manager.py`). |
| 10 | Normal Blender duplication assigns appropriate IDs | **PASS** | ID01: Shift+D gives a new placement and a new asset; Alt+D gives a new placement and keeps the shared asset. Hierarchies, materials and collections are covered, and a saved duplicate is repaired on load (`blender_identity.py`). Copy-paste between files and interactive undo need a window: NOT RUN. |
| 11 | The exact Floor material fixture publishes without removing its roughness texture | **PASS** (lavapipe) | M04: the plan keeps the roughness texture, and the bake runs end to end (`test_material_graph` FloorFixture, Blender 5.3, lavapipe). D3D NOT RUN. |
| 12 | User-authored modular infrastructure assets can be registered through Blender | **PASS** | C02: all 19 templates register against their own profiles. A kerb scaled to 80 % is refused with the reason, versions go v1 → v2, connectors snap exactly, and Repeat Along Curve uses one shared mesh (`blender_infrastructure.py`). |
| 13 | Roads adapt between different widths without stretching fixed-size components | **PASS** (lavapipe) | D04: Cross-Section Change with smoothstep tapers. The kerb upstand is kept at 0.125 m, and 312 surface faces stay at 4 m per repeat, including the 42 in the taper. 132 registered HB2 kerbs on a tapering edge are all at scale 1.0 (`test_road_transitions`, `blender_road_transition.py`, `road_transition_*_lavapipe.png`). |
| 14 | Road junctions connect cleanly | **PASS** (lavapipe) | V1.3 transactional junction network (kerb returns, patch, corners, give-way lines; `blender_road_network.py`). V1.4 lays a junction out with the cross-section at the cut and per-side pavements, with no stray pavement where a side has none (`test_road_transitions` Junction, `road_transition_plan_lavapipe.png`). |
| 15 | Railway tracks maintain correct gauge through curves | **PASS** | D01: inner running faces measured 1.4350 m apart on the meshes, on the straight and through an R 300 m curve (`blender_railway.py`). |
| 16 | Repeated sleepers are placed efficiently | **PASS** (lavapipe) | D01: 945 sleepers share one mesh at 0.65 m spacing. Performance evidence: 974 placements render in about 63 draws per frame, because one sleeper asset serves 946 placements (`docs/v1.4/PERFORMANCE.md`). |
| 17 | Railway turnouts have valid geometry and connectivity | **PARTIAL** | D01: turnout stock, switch, nose and check rails, long bearers, and splitting of the railway graph at the toe are validated (`test_railway`, `blender_railway.py`). Crossover geometry is a tested service function, but has no operator yet. |
| 18 | Viaducts support variable spans and custom pier placement | **PASS** (lavapipe) | D02: piers avoid crossings, and explicit pier stations rebuild with the same IDs. Bricks stay at 0.9 m per repeat on every span, clearance is checked, and wide spans are flattened to segmental (`test_viaduct`, `blender_viaduct.py`). |
| 19 | Canal walls integrate with terrain without visible triangular intersections | **PASS** (lavapipe) | D03/D05: 1228 → 0 protrusions with walls on both banks, plus a 2 m offset-grid regression. No terrain edge crosses the wall faces, the far side slopes, re-grading is idempotent, and removing a wall restores the survey (`test_walls`, `blender_canal_wall.py`, `canal_wall_*_lavapipe.png`). |
| 20 | Infrastructure materials retain their intended physical scale | **PASS** (lavapipe) | World-metre UVs on: roads, now across as well as along (D04); viaduct brick (D02); canal brick and stone (D03); railway components; infrastructure templates (C02). |
| 21 | Production-style assets can be evaluated in a controlled proving ground | **PARTIAL** | C03/D05: 23 bays (15 built with the construction tools, 4 placeholders, 4 pending), 5 cameras each with matching engine arguments, a validation report, Replace Selected, and publishing (`blender_proving_ground.py`, `proving_ground_*_lavapipe.png`). Roundabout, dropped kerb, crossing and crossover are pending; the steel and concrete bridge bays are placeholders. Artistic approval is the user's. |
| 22 | The user receives usable modelling dimensions, templates and placement instructions | **PARTIAL** | C01/C02: the handbook (19 component sheets with SVG cross-sections), the dimension register (54 entries, each with a category and verification status), the templates and the placement tools. The primary UK standards could not be fetched here, so their values are marked secondary or unverified, never verified. |
| 23 | Existing V1.3 functionality and regression tests remain intact | **PASS** (Linux) | Python suite and native `runtime_tests` / `streaming_tests` at the release commit. Blender suites run during V1.4: smoke, worldbuilder, identity, assets, terrain_layers, osm, osm_sites, material_browser, roads, road_network, railway, viaduct, canal_wall, road_transition, infrastructure, proving_ground, chunk_manager, project_area, dds_import, road_variation and import_normals. Final counts are in `docs/v1.4/RELEASE.md`. Windows NOT RUN. |

## Summary

| Status | Count |
| --- | --- |
| PASS | 17 (7 of them rendered only through Vulkan lavapipe) |
| PARTIAL | 6 |
| BLOCKED | 0 |
| NOT IMPLEMENTED | 0 |

Every PARTIAL is missing either a Windows run, the user's real 36-chunk data, primary-standard verification, or the
named sub-features: the crossover tool, roundabouts, dropped kerbs, crossings, and steel and concrete bridges.
