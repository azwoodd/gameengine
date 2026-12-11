# S15 — Starting-world authoring

Status: Proposed (concise; expanded before M5).

- **Owner experience:** author the start area (a camp, a ruin, a cleared patch, an old track) in Studio and Blender; generators respect it and never overwrite it.
- **First demo:** Studio places and edits WorldForge entities (ruins, tracks, clearings) as operations in the world **template**; Blender for hero meshes through the existing WorldBuilder/assetc pipeline. **Later:** procedural placement of initial civilisation (settlement and ruin generators).
- **Data model:** authored content = L3 entities in `template.db` flagged `authored`; generated content in the same tables flagged `generated`. Natural generators receive exclusion and abandonment fields from them.
- **Integration:** extend `engine/studio/*` (Editing, Panel) with an entity mode beside the existing revision-placement mode; hero meshes keep using the offline revision pipeline (A6 "beside, not instead"). No runtime edits go through `assetc` (5-minute store verification: Confirmed in ENGINE_AUDIT).
- **Persistence:** template entities; saves never modify the template.
- **Tests:** regeneration never alters an `authored` entity (hash); template digest pinned in saves.
- **Manual assets:** the start area itself (owner).
- **Dependencies:** S6, S9, S10.
- **Out of scope:** Manchester/Castlefield content, LAG.
