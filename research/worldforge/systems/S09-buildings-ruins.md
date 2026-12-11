# S9 — Buildings, ruins, construction and repair

Status: Proposed (concise; expanded before M5).

- **Player experience:** draw a footprint (rectangles combine into L, U, T shapes), choose floors, place doors and windows, pick a roof and a material; the game generates a valid building, its material bill and construction stages. Ruins are the same buildings, damaged and overgrown, that the player can repair.
- **First demo (M5):** one era kit (timber and stone), grid plans, stages, ruin damage and repair. **Later:** straight-skeleton roofs for any footprint, interiors furnishing, worker and NPC construction, more kits.
- **Data model (from baseline ARCHITECTURE §10, kept):** plan = grid origin + rotation, per-floor wall graph on a 0.5 m grid (orthogonal plus 45°), openings, rooms derived from enclosed regions, roof sections, kit, **condition** and **stage**. Stored as an S6 entity; geometry is cache.
- **Algorithms:** validation with reasons (closed walls, minimum room size, reachable doors, stairs, max spans); wall slabs with rectangular openings + kit trims; floors from room polygons; roofs by rectangle decomposition (gable/hip/lean-to), straight skeleton later (Felkel & Obdržálek 1998); LODs (full/shell/box); simple collision; bill of materials from areas and volumes. Stages: planned → site prepared → foundations → frame → walls → roof → interior → complete; geometry per stage. One generator serves ruins, player, worker and NPC buildings (owner requirement).
- **Integration:** `engine/forge/building/`; meshes via `create_mesh`; collision via `build_shape`; terrain pads via S2 stamps; vegetation exclusion via S7 "built" footprints.
- **Persistence:** plan entity + condition + stage + work progress.
- **Budget:** a 2-storey L-shaped building generates in ≤ 50 ms on a worker (proposed).
- **Tests:** invalid plans rejected with specific reasons; watertight check on every generated shell; L/U examples; extension and demolition persist; bill of materials matches geometry within 1%.
- **Manual assets:** the kit (~30–40 parts) modelled by the owner to an agent-written spec; visual approval.
- **Dependencies:** S2, S6, S7, S8, era data (A10).
- **Risks:** freedom vs ease of use → constrained grid with good defaults; owner playtests the editor UX.
- **Out of scope:** structural engineering simulation, free-form CAD, arbitrary-angle walls in v1.
