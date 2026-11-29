# Bobbin Mill V1.0 — notices

## Engine and tools
Bobbin Mill engine code and tools in this archive are the project's own work. No public licence has been
chosen for the engine yet (see docs/DECISIONS.md); the WorldBuilder Blender extension is GPL-3.0-or-later.

## Third-party software (statically linked or used by tools)
Licence texts are in `LICENSES/third_party/`: Diligent Core (Apache-2.0) and its third-party components
(glslang, SPIRV-Tools, SPIRV-Headers, SPIRV-Cross, Vulkan-Headers, volk, xxHash, ...), SDL3 (zlib),
Jolt Physics (MIT), ozz-animation (MIT), Dear ImGui (MIT), nlohmann/json (MIT), meshoptimizer (MIT),
DirectXTex (MIT, used by tools), stb (MIT/public domain). The Windows preview executables are linked
statically against the MinGW-w64 GCC runtime (GCC Runtime Library Exception).

## Geographic data in worlds/castlefield
- Contains Environment Agency information © Environment Agency copyright and/or database right 2022.
  All rights reserved. Licensed under the Open Government Licence v3.0 (LIDAR Composite DTM/DSM 1 m, 2022).
- Contains data derived from Overture Maps Foundation releases (2026-11-18.0), which include
  © OpenStreetMap contributors, available under the Open Database Licence (ODbL) 1.0, and other
  sources listed in `LICENSES/data/castlefield-provenance.json`. The derived Castlefield database in
  `worlds/castlefield/store` is made available under the ODbL; produced works (rendered images) need the
  attribution "© OpenStreetMap contributors, Overture Maps Foundation".
- Building heights, road widths, roofs and façades are estimates; this is not an exact reconstruction.

## Textures
Starter PBR textures are from Poly Haven and are recorded as CC0 1.0 (`LICENSES/materials/starter_materials.json`
lists every source file, URL and SHA-256). The provider's licence page could not be fetched during
acquisition; re-confirm before commercial redistribution.

## Original content
The character, its animations, the car, the warehouse interior, furniture and the synthetic city are
original procedural content made for this project. The warehouse is fictional.
