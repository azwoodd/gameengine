# BobbinMill V1.5 - notes for later passes (started 2026-12-10)

Not done in this pass, or worth improving. Roughly in order of usefulness.

## Not done from the takeover brief
- Roads: bridge approaches, terrain transitions, foundations (not started). Duke Street's two clearance
  findings remain (gameplay defaults, not certified limits).
- Pivot at a placeable 3D cursor (centre, active and each are done).
- A staged copy cannot be picked or moved before publishing.
- A Studio deletion applied in Blender stays marked for Publish Selected until published or undone, even
  after saving and reopening; the publish notes say how many are included. Consider asking first.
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
