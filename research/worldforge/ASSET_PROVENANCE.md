# WorldForge asset and data provenance

Every asset or dataset used by WorldForge is listed **before** it is used. Unknown or non-commercial items are quarantined: they may be used for validation but never enter game outputs, including derived data. Never publish unlicensed assets.

Columns: asset ID · source URL / version · author · licence · allowed use (commercial / redistribution / derivatives) · modifications · attribution text · approval (who, date) · storage location · status.

## Datasets

| ID | Source | Licence | Allowed use | Status |
|---|---|---|---|---|
| DATA-COPDEM-GLO30 | Copernicus DEM GLO-30 (AWS `copernicus-dem-30m` COGs) | Copernicus WorldDEM-30 licence | Reproduction free; source notice and modified-data notice required; commercial wording to verify (D-07) | Proposed for M2; not downloaded |
| DATA-GEOID | Geoid grid (EGM2008 or equivalent) | To confirm | To confirm | Proposed for M2 |
| DATA-WORLDCOVER | ESA WorldCover 10 m | CC BY 4.0 (to re-check) | Mask only | Proposed for M2 |
| DATA-EA-LIDAR | Environment Agency LiDAR DTM 1 m | OGL | **Validation only** | Proposed for M2 |
| DATA-OS-RIVERS | OS Open Rivers | OGL | **Validation only** | Proposed for M2 |
| DATA-FABDEM | FABDEM | CC BY-NC-SA 4.0 | **Never in the game pipeline** | Excluded |
| DATA-OSM | OpenStreetMap | ODbL | **Never for infrastructure** | Excluded |

## Code and libraries

| ID | Source | Licence | Status |
|---|---|---|---|
| LIB-SQLITE | `https://www.sqlite.org/2026/sqlite-amalgamation-3550000.zip`, version 3.55.0 (source ID 2026-12-07 c63252be…), 3,076,745 bytes, SHA3-256 `d1ae05ff834bde94ce8d795034d3727ea12fae09711b96703539ba580b824214` (matches sqlite.org) | Public domain ("The author disclaims copyright"); commercial use and redistribution allowed, no attribution required | **Approved** (owner D-03, 2026-12-11). Vendored unmodified in `third_party/sqlite/` (sqlite3.c, sqlite3.h; hashes in its README). Download kept at `D:\WorldForge\downloads\sqlite\` |
| LIB-LAG | Blender road add-on (Castlefield) | Personal Edition, non-commercial | **Excluded** from runtime code and game content |

## Art assets

| ID | Source | Licence | Allowed use | Status |
|---|---|---|---|---|
| MAT-STARTER (12 sets) | Poly Haven (polyhaven.com), via each set's `provider_record.json` in the repository: Brick Wall 001, Sandstone Blocks 04, Roof Slates 03, Cobblestone Pavement, Asphalt 01, Concrete Pavement, Precast Stone Paving, Rusty Metal 02, Sparse Grass, Brown Mud 02, Wood Floor Worn, Mossy Sandstone (3 maps each) | CC0-1.0 | Commercial use, redistribution and derivatives; no attribution required | **Approved** (owner P-005, 2026-12-11). Asphalt, concrete, pavement, grass and soil copied read-only from the V1.4 checkout; the other 7 downloaded from the recorded `dl.polyhaven.org` URLs into `D:\WorldForge\downloads\materials\`. Every file's size and MD5 equal the provider record (`D:\WorldForge\logs\wp0-materials.json`). Used by the legacy synthetic world baseline only; WorldForge M1b terrain uses no textures. Gravel and rock: no provider record in this worktree, not acquired |