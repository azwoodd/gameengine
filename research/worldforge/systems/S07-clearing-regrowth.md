# S7 — Clearing and regrowth

Status: Proposed (concise; expanded before M4).

- **Player experience:** fell a tree, cut back bramble, mow a field; left alone, the land returns over game time: grass in days, bramble and bracken in weeks, scrub in months, saplings in a year or more. Maintained land stays clear.
- **First demo (M4):** felling individual trees (instance edit + stump entity + log items), area clearing with a tool, analytic regrowth, maintenance resets. **Later:** burning, ploughing variants, tree planting.
- **Data model:** clearing layer per touched chunk tile (S6 `field_edits`, ~1 m texels: `cleared_at` game day + kind: cut, ploughed, burned, built, maintained). Built footprints are permanent exclusions. Truth = edits; densities are computed.
- **Algorithm:** site density = base density × succession(age, species class), evaluated analytically from timestamps. **No per-frame simulation.** Succession curves are data (game-time scaled; values agreed with the owner in M4).
- **Integration:** `engine/forge/ecology/` (density modifier), S6 ops, S13 world clock (one game-time value from M4).
- **Persistence:** clearing rasters and instance edits; the regrowth state is never stored, only timestamps.
- **Budget:** clearing an area ≤ 250 ms to visible change p95; raster ~33 KB per touched tile before compression.
- **Tests:** felled tree stays felled after unload/reload/restart; accelerated-time regrowth matches the timeline curve within one sampling step; maintained areas never regrow; generator minor bump preserves all edits.
- **Manual assets:** stump and log meshes (simple; procedural from the tree generator if D-11 accepted).
- **Dependencies:** S3, S6, S13 (clock), S8 (items).
- **Risks:** regrowth reads as "popping" → fade-in by growth scale over the succession curve.
- **Out of scope:** seed dispersal, fire spread simulation.
