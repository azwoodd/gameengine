# BobbinMill V1.5 - notes for later passes (started 2026-12-10)

Not done in this pass, or worth improving. Roughly in order of usefulness.

## Not done from the takeover brief
- **Staged delete and duplicate in Studio.** Design: Del stages a hidden preview; studio_edits.json v2 adds
  {"op":"delete"} (keep v1 for transforms only); WorldBuilder apply checks the transform and records a tombstone like
  Delete From World, included by Publish Selected (it currently drops tombstones). Duplicate: "Copy to here" stages a
  copy and returns the original; WorldBuilder apply copies the object with a new placement ID.
- Pivot options (individual origins, active object, cursor).
- Roads: bridge approaches, terrain transitions, foundations. Duke Street's two clearance findings remain (gameplay
  defaults, not certified limits).
- Rendering/optimisation beyond the D3D12 parity check; nothing was measured for speed.

## Windows
- Picture choices live in <world>/windows and are not part of the published revision; fold them into publishing, and
  show them in Explorer.
- Windows sharing one material slot on one mesh cannot differ; separate planes or slots can.
- Picture thumbnails in the picker, drag-and-drop of files onto Studio, remove/rename of added pictures.
- Rooms draw from both sides of the plane, so an enterable building would show the room from inside too.
- Library glass is heavy over rooms: add a clear glass. Albedo debug view shows blended glass as solid.
- Surfaces nearly edge-on to the sun show shadow acne.

## Scripts
- Only window pictures can be changed; add doors, lights, moving objects. No on-screen prompt or error panel.
- Long string pattern matches are not interrupted by the instruction budget.
- F7 reload and the interact key were not exercised by an automated test (load, on_hour and interaction logic are).

## Tests and checkout
- Failing before any 2026-12-10 change: test_synthetic_world (setUpClass), two Castlefield checks in
  test_worldbuilder. test_textures needs assets/materials/, absent from the V1.5 worktree.
- Full Castlefield .blend loading was blocked by the memory guard on 2026-12-10.
