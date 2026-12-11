# S12 — Wildlife, hunting, PvE

Status: Proposed (concise; scope pending owner decision D-05).

- **Player experience:** deer in the woods, a predator that threatens the camp, hunting for food and hides.
- **First demo (M7, if approved):** one prey and one predator species. **Later:** more species, human enemies if approved.
- **Data model:** population as numbers per ecotope per region (S6 record); individual animals materialise near the player from those numbers and despawn far away; hunting subtracts; recovery is analytic over game time (baseline ARCHITECTURE §12).
- **Algorithms:** behaviour state machines (graze, flee, wander, hunt); off-road navigation initially by terrain-sampled steering on slope limits; Recast/Detour (zlib) only if steering proves insufficient (new dependency → review).
- **Integration:** `engine/forge/gameplay/Wildlife.*`; animation through the existing ozz runtime (`engine/anim/*`).
- **Persistence:** population numbers and kill records; individual animals are transient.
- **Tests:** population conservation under scripted hunts; spawn determinism; no spawns inside buildings or water.
- **Manual assets:** **largest asset risk**: quadruped meshes, rigs and animation sets. Licensed pack, commission or defer (owner, D-05).
- **Dependencies:** S3, S6, S13, S8.
- **Out of scope:** human AI factions, ecology simulation beyond population numbers.
