# S16 — Light, atmosphere and water

Status: Proposed (concise; expanded before M3).

- **Player experience:** soft morning light over a lake, distant fells fading into haze, clear becks and still water.
- **First demo:** reuse existing sky, volumetric clouds, cascaded shadows, SSAO and water material (all Confirmed in `Renderer.hpp`); add aerial perspective tuned for valley distances (M3); lake and stream surfaces from S1 hydrology (M2/M3). **Later:** precomputed atmospheric scattering (Hillaire 2020 / Bruneton, BSD-licensed reference code to be reviewed), rivers with flow, planet-scale oceans.
- **Data model:** lake polygons and stream centrelines from S1 (L1); water meshes as caches.
- **Integration:** `Lighting`, `submit_water`; `engine/gameplay/Water.*` for swimming.
- **Tests:** fixed-camera screenshot sets at fixed times of day; water–terrain shoreline gap check (CPU).
- **Manual assets:** none required; owner approves the look.
- **Dependencies:** S1, S2, S13 (time of day).
- **Out of scope:** ray-traced lighting, oceans, waterfalls physics.
