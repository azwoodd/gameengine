# Acquisition and compatibility

All entries are candidates. The five versioned entries were checked against upstream releases or release history. No third-party runtime library is linked. The starter uses Python stdlib and Windows CNG SHA-256. Retain resolved transitive licences and Diligent submodule SHAs with the exact checkout. Never bring a second copy of a Diligent submodule into the same binary.

| Candidate | Integration check | Stage | Licence to recheck at pin |
|---|---|---|---|
| [DiligentEngine](https://github.com/DiligentGraphics/DiligentEngine) 2.5.6 | Core, samples and selected FX | G0 | Apache-2.0 |
| [SDL](https://github.com/libsdl-org/SDL) 3.4.20 | window and gamepad | G0 | Zlib |
| [JoltPhysics](https://github.com/jrouwe/JoltPhysics) 5.6.0 | unified physics; double position mode | G1 | MIT |
| [meshoptimizer](https://github.com/zeux/meshoptimizer) 1.3 | offline LOD and geometry | G1 | MIT |
| [DirectXTex](https://github.com/microsoft/DirectXTex) may2026 | offline DDS conversion | G1 | MIT |
| [EnTT](https://github.com/skypjack/entt)  | active gameplay entities | G2 | MIT |
| [ozz-animation](https://github.com/guillaumeblanc/ozz-animation)  | skeleton and clips | G6 | MIT |
| [miniaudio](https://github.com/mackron/miniaudio)  | audio device and mixer | stretch | MIT-0 OR Unlicense |
| [Recast/Detour](https://github.com/recastnavigation/recastnavigation)  | tiled navigation | stretch | Zlib |
| [Lua](https://www.lua.org/)  | script command interface | stretch | MIT |
| [Zstandard](https://github.com/facebook/zstd)  | optional pack compression | defer | BSD-3-Clause OR GPL-2.0-only |
| [cgltf](https://github.com/jkuhlmann/cgltf)  | GLB ingest | G1 | MIT |
| [nlohmann/json](https://github.com/nlohmann/json)  | authoring JSON | G1 | MIT |
| [GDAL](https://gdal.org)  | raster IO | G4 | MIT family |
| [Rasterio](https://rasterio.readthedocs.io/en/stable/topics/windowed-rw.html)  | windowed elevations | G4 | BSD-3-Clause |
| [PROJ](https://proj.org/)  | coordinate transforms | G4 | MIT |
| [pyproj](https://pyproj4.github.io/pyproj/stable/)  | Python CRS | G4 | MIT |
| [Shapely](https://shapely.readthedocs.io/)  | polygon clipping | G4 | BSD-3-Clause |
| [NumPy](https://numpy.org)  | window arrays | G4 | BSD-3-Clause |
| [SQLite](https://sqlite.org)  | authoring cache | G4 | public domain |

## Pin procedure

Resolve the candidate release to its full object ID. Inspect its licence file and submodules. Acquire into third_party/checkouts, build under the guard with identical x64 CRT, SDK, flags and configuration. For Jolt record CPU instruction requirements and precision. For Ozz record offline/runtime archive compatibility. For GIS record native GDAL/PROJ versions from the actual wheels. Rebuild from an empty cache and replay a fixture. Only then write dependencies/validated.lock.json using schemas/dependency-lock.schema.json and cite the two build logs and test evidence. Pin archive hashes where source archives or wheels are used. An installed executable alone does not validate a linked library.

## Collision dependency order

G0 prepares the Jolt candidate, checks the licence, compiler and build options and records the sample build. Lock only dependencies exercised by that gate. G1 extends the lock after constructing a minimal Jolt shape from the fixture and comparing coordinates, bounds and support points. G2 adds the physics world, simulation, queries, dynamic bodies and streamed collision ownership. Ozz animation enters G6. Navigation, extra audio and Lua follow mandatory gates when needed.
