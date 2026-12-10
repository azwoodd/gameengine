# BobbinMill V1.5 - notes for later passes (started 2026-12-10)

Things noticed during development that are worth doing, but were not done in this pass.

## Tests and checkout
- On `bobbinmill/v1.5` these Python tests fail before any 2026-12-10 change: `test_synthetic_world` (setUpClass),
  `test_text_encoding` (locale-dependent text IO), two Castlefield checks in `test_worldbuilder`.
- `test_textures` needs the starter material images (`assets/materials/`), absent from the V1.5 worktree.

## Windows
- Window rooms draw from both sides of the plane, so an enterable building would show the room from inside too.
- The library glass is heavy for use over window rooms; add a "clear glass" library material.
- Albedo debug view shows blended glass as solid.
- Surfaces nearly edge-on to the sun show shadow acne.
