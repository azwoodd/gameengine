# Rights register

The repository includes original fixture geometry and synthetic pixels. The supplied research PDF is retained for the private project audit. There is no project-wide public redistribution grant. The Blender add-on declares GPL-3.0-or-later. The dependency matrix in docs/DEPENDENCIES.md lists candidate upstream licences. No dependency sources, vendor binaries, real map data or third-party art are bundled.

At acquisition keep each exact asset page, archive hash, licence text, attribution text, file inventory and date. Poly Haven publishes CC0 for assets and currently permits commercial live API use. Check endpoint usage terms separately. ambientCG's asset licence covers downloads. Keep website text, marketing previews and provider marks outside release packages unless separately cleared. Check OS OGL attribution against the actual product release. Keep OSM and Overture source-derived databases partitioned and review ODbL obligations at distribution. Scope licences to the actual theme, release and sources.

[Poly Haven](https://polyhaven.com/license) · [API terms](https://polyhaven.com/our-api) · [ambientCG](https://docs.ambientcg.com/license/) · [OSM](https://www.openstreetmap.org/copyright) · [Overture](https://docs.overturemaps.org/attribution/)

## V1.5 ported source (recorded per the takeover brief)

| Source | Pinned revision | Licence | Files used | Change |
|---|---|---|---|---|
| [holoduke/vibe](https://github.com/holoduke/vibe) | `fe8c16c8caa0139f73d048a478cc85ea1fa74b91` | MIT (repository licence) | `shaders/interior_window.glsl` (blob `e0204d3`) | Ported to HLSL in `engine/render/Shaders.hpp` (`#if WINDOW`): ray-box room, hashing, glass Fresnel/tint, far-distance averaging. Extended with six interior types, furniture planes, curtains, UV pane mapping from screen-space derivatives, engine sky/fog/tonemap. |
| [Gaxil/Unity-InteriorMapping](https://github.com/Gaxil/Unity-InteriorMapping) | `78194254efe646aee5c9784dc23338a263c14343` | MIT, (c) 2018 Gaxil | `Assets/Shaders/InteriorMapping.shader` | Reference only (layered decoration and blinds idea); no code copied. Texture-atlas rooms are a planned extension. |

Geographic preview data: OS Terrain 50 (OGL v3, "Contains OS data (c) Crown copyright and database right 2026")
and Overture Maps 2026-11-18.0 (ODbL for OSM-derived data and others; https://docs.overturemaps.org/attribution/)
are cached locally under `data/cache/preview` (not committed); see `docs/v1.5/GEOGRAPHIC_PREVIEW.md`.
