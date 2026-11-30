# Dev test world (V1.2)

A permanent, Blender-authored benchmark scene, built by **WorldBuilder > Author > Create Dev Test World**
(`blender_addon/services/testworld.py`). It replaces nothing: Castlefield stays the geographic and streaming
regression fixture. The same scene is used across versions so engine changes can be told apart from asset
changes. All geometry is original (generated boxes, slabs and a terrain grid) with the starter library
materials (`assets/starter_materials.json` records them as CC0-1.0 from Poly Haven; independent verification of the
licence page is still BLOCKED from the cloud container — the proxy refuses polyhaven.com — see V1.1 item E3). No third-party
models are included yet — Phase C/D add licensed reference vehicle and human assets.

## Contents (authoring frame: +X east, +Y north, +Z up, metres; 200 × 200 m)

| Feature | Where | Tests |
|---|---|---|
| Graded terrain (2 m grid, grass) | −100..100 | terrain never rises above a road surface (unit test) |
| Main road, 8 m, kerbed pavements (0.15 m kerbs) | along y = 0 | drive east (route) |
| Ramp road, 8 % grade, 1:2 embankments | x 36–44, y 6–66 | drive up under power (route) |
| Plateau with car park | x 20–80, y 66–98, +4.8 m | exit on the slope; parked car stays put (route) |
| Ravine (4 m deep) and road bridge with parapets and piers | south road x −3..3, bridge y −94..−76 | (interactive) |
| Pond: flat bed −2 m, steep sides, gentle east beach (14°), stone quay, water at −0.3 m, two exits | x −64..−31, y −50..−30 | swim and climb out (route) |
| Reference building: brick, glazed windows, door opening, wooden partition with doorway, flat slate roof with parapets | x −30..−18, y 14..24 | walk in (route) |
| External staircase, 0.18 m risers / 0.30 m treads, landing at roof level | east side of the building | climb to the roof (route) |
| Vehicle handling pad with slalom markers (no collision) | x 30–90, y −60..−20 | (interactive) |
| Player spawn, two hatchbacks | spawn (−6, −5) facing north; cars at (6, −2) facing east and (36, −50) on the pad facing north | all routes; `devworld_two_vehicles` |

Routes: `tests/routes_devworld/*.json`, run by `tests/blender_devworld.py --routes` on the freshly published
world (evidence `docs/evidence/v1.2/devworld_routes/`).

## Interactive checks for the development PC
1. Publish the dev world from Windows Blender, Launch Engine, drive the handling pad slalom in both backends.
2. Drive up the ramp and over the bridge; look for terrain or road seams, z-fighting, floating geometry.
3. Swim in the pond from the beach and the quay; climb out at both exits.
4. Walk through the building and up the stairs; check window glass and lighting indoors.
5. Record FPS/GPU time at the spawn looking north, and on the plateau looking south (same camera both
   backends) — the start of the controlled benchmark.
