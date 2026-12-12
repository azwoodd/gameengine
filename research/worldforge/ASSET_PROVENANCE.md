# WorldForge asset and data provenance

## Loweswater visual pilot, 2026-12-12

The local CC0 library at `D:\Downloads\environmentassets` was verified in [the inventory](MATERIAL_LIBRARY_INVENTORY.md). The pilot selects Poly Haven 2K albedo, OpenGL normal and ARM maps. Each is resized to 512 px and mipmapped for the pilot. The derived world's `nature/manifest.json` records source and output hashes. The library remains read-only.

| ID | Provider asset and licence | Use |
|---|---|---|
| PH-leafy-grass | [Poly Haven, leafy_grass](https://polyhaven.com/a/leafy_grass), CC0 1.0 | Meadow |
| PH-forest-floor | [Poly Haven, forest_floor](https://polyhaven.com/a/forest_floor), CC0 1.0 | Leaf litter |
| PH-mossy-rock | [Poly Haven, mossy_rock](https://polyhaven.com/a/mossy_rock), CC0 1.0 | Outcrop and boulder |
| ACG-bark | [ambientCG, Bark001](https://ambientcg.com/a/Bark001), CC0 1.0 | Colour and OpenGL normal maps for trunks, roots and branches |
| PH-river-small-rocks | [Poly Haven, river_small_rocks](https://polyhaven.com/a/river_small_rocks), CC0 1.0 | Wet margin |
| WF-nature-v2 | Original code in `WorldForgeNature.cpp` and `prepare_nature.py` | Procedural models, leaf sprays and field weights |

The four EA Survey 2022 deliveries under D-30 are validation-only and carry the acquisition URLs, hashes and sizes in the local M2 manifest. Contains Environment Agency information © Environment Agency and/or database right. Contains OS data © Crown copyright and database right 2026. The UK grids and comparison data are excluded from the nature world.

Every asset or dataset used by WorldForge is listed **before** it is used. Unknown or non-commercial items are quarantined: they may be used for validation but never enter game outputs, including derived data. Never publish unlicensed assets.

Columns: asset ID · source URL / version · author · licence · allowed use (commercial / redistribution / derivatives) · modifications · attribution text · approval (who, date) · storage location · status.

## Datasets

| ID | Source | Licence | Allowed use | Status |
|---|---|---|---|---|
| DATA-COPDEM-GLO30 | [Copernicus DEM 2021](https://registry.opendata.aws/copernicus-dem/) N54 W004 | [WorldDEM-30](https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM) | M2 surface, mask and quality, mandatory notices | D-20 #1 |
| DATA-GEOID | NGA EGM2008 2.5′ via [PROJ grids](https://github.com/OSGeo/PROJ-data/blob/master/copyright_and_licenses.csv) | Public domain | Add undulation once, metres | D-20 #2 |
| DATA-WORLDCOVER | [ESA WorldCover 2021 v200](https://esa-worldcover.org/en/data-access) N54W006 | CC BY 4.0 | Mask only | D-20 #3 |
| DATA-CANOPY | [Meta / World Resources Institute v1](https://registry.opendata.aws/dataforgood-fb-forests/) 031311031 | CC BY 4.0 | Canopy correction only | D-20 #4. D-28 conditionally covers 031311033 |
| DATA-EA-LIDAR | Environment Agency [DTM](https://environment.data.gov.uk/dataset/13787b9a-26a4-4775-8523-806d13af58fc) and [first return DSM](https://environment.data.gov.uk/dataset/df4e3ec3-315e-48aa-aaaf-b5ae74d7b2bb), 2022 1 m | Both provider pages state OGL, checked 2026-12-12 | **Validation only** | D-20 #5–6 |
| DATA-OS-GRIDS | [OSGM15 and OSTN15](https://github.com/OSGeo/PROJ-data/blob/master/copyright_and_licenses.csv) | BSD-2-Clause | **Validation only** | D-20 #7–8 |
| DATA-OS-RIVERS | [OS Open Rivers GB GeoPackage](https://api.os.uk/downloads/v1/products/OpenRivers/downloads) | OGL | **Validation only** | D-20 #9 |
| DATA-BGS | [BGS Geology 625K](https://www.bgs.ac.uk/datasets/bgs-geology-625k/) | OGL | **Validation only** | D-20 O1 |
| DATA-FABDEM | FABDEM | CC BY-NC-SA 4.0 | **Never in the game pipeline** | Excluded |
| DATA-OSM | OpenStreetMap | ODbL | **Never for infrastructure** | Excluded |

### M2 notices and acquisition records

The owner approved the bounded [data request](M2_DATA_REQUEST.md) on 2026-12-11, with the D-28 condition added 2026-12-12. The approval table is separate from actual receipt. Each completed object has a URL, UTC time, length, role and SHA-256 in `D:\WorldForge\downloads\m2\manifest.json`. Verify the local file against that record. Keep the XML, EULA and masks with their sources. No raw data in Git. No validation inputs in game files.

Carry these notices with the modified terrain, in documentation and credits where used. Include the [CC BY 4.0 licence](https://creativecommons.org/licenses/by/4.0/), credits, links and modifications. See M2_DATA_REQUEST for redistribution conditions and validation acknowledgements.

- produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved
- The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30
- EGM2008, NGA. GLO-30 elevations resampled and converted to ellipsoid heights.
- © ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium. [Zanaga et al. 2022](https://doi.org/10.5281/zenodo.7254221). Reclassified for masking.
- Meta and World Resources Institute (WRI), 2024. High Resolution Canopy Height Maps. Source imagery for CHM © 2016 Maxar. Tolan et al. 2024, Remote Sensing of Environment. Aggregate for canopy bias estimation and record imagery dates from the provider metadata before use.

## Code and libraries

| ID | Source | Licence | Status |
|---|---|---|---|
| LIB-SQLITE | `https://www.sqlite.org/2026/sqlite-amalgamation-3550000.zip`, version 3.55.0 (source ID 2026-12-07 c63252be…), 3,076,745 bytes, SHA3-256 `d1ae05ff834bde94ce8d795034d3727ea12fae09711b96703539ba580b824214` (matches sqlite.org) | Public domain ("The author disclaims copyright"); commercial use and redistribution allowed, no attribution required | **Approved** (owner D-03, 2026-12-11). Vendored unmodified in `third_party/sqlite/` (sqlite3.c, sqlite3.h; hashes in its README). Download kept at `D:\WorldForge\downloads\sqlite\` |
| LIB-LAG | Blender road add-on (Castlefield) | Personal Edition, non-commercial | **Excluded** from runtime code and game content |

## Art assets

| ID | Source | Licence | Allowed use | Status |
|---|---|---|---|---|
| MAT-STARTER (12 sets) | Poly Haven (polyhaven.com), via each set's `provider_record.json` in the repository: Brick Wall 001, Sandstone Blocks 04, Roof Slates 03, Cobblestone Pavement, Asphalt 01, Concrete Pavement, Precast Stone Paving, Rusty Metal 02, Sparse Grass, Brown Mud 02, Wood Floor Worn, Mossy Sandstone (3 maps each) | CC0-1.0 | Commercial use, redistribution and derivatives; no attribution required | **Approved** (owner P-005, 2026-12-11). Asphalt, concrete, pavement, grass and soil copied read-only from the V1.4 checkout; the other 7 downloaded from the recorded `dl.polyhaven.org` URLs into `D:\WorldForge\downloads\materials\`. Every file's size and MD5 equal the provider record (`D:\WorldForge\logs\wp0-materials.json`). Used by the legacy synthetic world baseline only; WorldForge M1b terrain uses no textures. Gravel and rock: no provider record in this worktree, not acquired |
