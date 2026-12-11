# S10 — Networks: paths, tracks, roads, rail, rail cart

Status: Proposed (concise; expanded before M6).

- **Player experience:** draw a path or road with curves and junctions; the ground is cut and filled, vegetation clears, the surface appears; clear and repair an overgrown rail line and ride a rail cart.
- **First demo (M6):** single-lane tracks and roads, T and X junctions, small bridges, one rail line, rail cart. **Later:** multi-lane junctions, tunnels, canals, upgrades between profiles at scale.
- **Data model (baseline ARCHITECTURE §11, kept):** Node {id, anchor}; Segment {id, a, b, cubic Bézier in the local ENU of its anchor, profile, vertical profile samples, condition}; Profile {width, surface, shoulders, ditch, kind} as era data. Entities in S6.
- **Algorithms:** snapping and T-junction splitting; minimum radius per profile; vertical profile under a grade limit (port of our own ideas in `geo_worker/grading.py`, **not LAG**: licence); cross-section sweep by arc length; junction polygons from offset-edge intersections; terrain corridor stamps (S2); vegetation exclusion and verge masks (S3/S5); bridge when deck height or water crossing exceeds thresholds; rail cart = kinematic body along the spline with speed along the tangent only.
- **Integration:** `engine/forge/network/`; traffic via `RoadRecord` → existing `LaneGraph::build`, pedestrians via `WalkNetwork::build` (Confirmed in ENGINE_AUDIT).
- **Persistence:** nodes, segments, condition.
- **Budget:** re-meshing a 200 m segment + stamps ≤ 100 ms on workers.
- **Tests:** grade limits enforced; 0 gaps between road edge and terrain (CPU check); cross-tile routes; save/restart; cart completes the line end to end.
- **Manual assets:** surface textures; rail and sleeper parts (procedural); cart model (owner).
- **Dependencies:** S2, S6, S7, S5.
- **Risks:** junction geometry edge cases → test corpus of junction angles.
- **Out of scope:** LAG code or LAG-generated content; Manchester road data.
