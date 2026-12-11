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
| LIB-SQLITE | sqlite.org amalgamation | Public domain | Proposed for M1a (D-03) |
| LIB-LAG | Blender road add-on (Castlefield) | Personal Edition, non-commercial | **Excluded** from runtime code and game content |

## Art assets

None yet.
