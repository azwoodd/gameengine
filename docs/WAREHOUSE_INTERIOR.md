# Fictional warehouse interior in Castlefield (G5)

**Fictional:** an invented two-room brick shed. It is not a real building, floor plan or survey
record. It is added to Castlefield as **manual additions** in `worlds/castlefield/source/overrides.json`.
The meshes are in `worlds/castlefield/source/manual/warehouse/*.glb`.

| Step | Command |
|---|---|
| Author | `python3 -B tools/synth/warehouse.py` (deterministic; only replaces the additions whose ids it owns) |
| Assemble | `python3 -B geo_worker/assemble.py --world worlds/castlefield` |
| Publish | `python3 -B tools/assetc/revision.py worlds/castlefield/store $(cat worlds/castlefield/store/active) --source worlds/castlefield/source/manifest.json` |
| Validate | `build/linux/engine/bobbin_probe worlds/castlefield/store` (`interiors: 1`, `doors: 1`, `ok: true`) |
| Tests | `python3 -B -m unittest tests.test_warehouse -v` |

Published revision: `1ceca66a9257c61a09d7f46dd963ae7ec3d5684364c3b6b4d6958ca02e3a0667`. Its parent is
`e654c222547e182a195b174ad4ba0205912682416136e33d3c746eeef3f921cf`. Every generated record is
unchanged, and the revision adds 6 assets, 15 placements, 1 interior and 1 door.

## Site choice

* **Search:** every triangle of the published Castlefield meshes was rasterised to the ground plane
  at 0.5 m within 90 m of the spawn. This covered buildings, roads, pavements, bridges and viaduct
  decks and columns, and water walls. Trees were added as 3 m discs and water polygons with a 3 m
  buffer. The search then looked for a free 26 × 20 m rectangle, which is the 20 × 14 m footprint
  plus a 3 m margin, within 60 m of the spawn, with the smallest terrain height range.
* **Result:** the best site is open ground between the canal-side footway (south) and the viaduct
  band (north, y ≥ 97). The footprint is x 155.2 to 175.2 and y 80.5 to 94.5 (authoring), with no
  rotation.
* **Terrain:** the terrain meshes give 7.90 to 8.36 m inside the footprint, sloping up to the
  north-east.
* **Floor:** the finished floor is at **z = 8.40 m**, just above the highest terrain inside, so no
  terrain shows through the floor.
* **Concealing the slope:** the walls and slab continue to 7.70 m.
* **Entrance step:** the ground at the west entrance is about 8.18 m. A concrete landing with its
  top at 8.30 m gives two rises of 0.12 and 0.10 m, both within the 0.42 m step height.
* The spawn (138.17, 73.53, 6.20) is 30 m to the west-south-west. The walk up the grass bank to the
  north is at most about 18°.

## Geometry

The shell placement origin is the south-west outer corner at floor level, at authoring
**(155.2, 80.5, 8.40)**, which is runtime **(155.2, 8.40, -80.5)**. The rotation is identity, so
shell-local runtime = (east offset, up offset, -north offset). Rooms and portals below are in that
frame.

* **Shell (`manual/warehouse/shell.glb`):** mesh collision, surface brick.
  * The 0.3 m brick walls rise to 4.3 m.
  * The ceiling slab is at 4.0 m.
  * The pitched slate roof has its ridge along x at 6.3 m.
  * The concrete floor slab has a threshold and an external landing step.
  * Glass panes fill both windows, so they are physically closed.
* **Rooms:** clear height 4.0 m.

  | Room | Size | Bounds (shell-local runtime) |
  |---|---|---|
  | A (west) | 9.6 × 13.4 m | `[[0.3, 0, -13.7], [9.9, 4.0, -0.3]]` |
  | B (east) | 9.6 × 13.4 m | `[[10.1, 0, -13.7], [19.7, 4.0, -0.3]]` |

* **Partition:** 0.2 m thick at local x 9.9 to 10.1.
* **Portals:** four in all. The graph has a cycle, outside → A → B → outside, through the room B window.

| Portal | a ↔ b | Clear opening | see / walk / door |
|---|---|---|---|
| Entrance (west wall, open, no door) | outside ↔ A | 1.5 m wide × 2.4 m high | true / true / null |
| Interior doorway (partition) | A ↔ B | 1.3 m wide × 2.25 m high | true / true / door `c8cdb860-4707-5246-94fe-4d6c29c30186` |
| Window B (south wall) | B ↔ outside | 3.0 × 1.4 m, sill 1.0 m | true / false / null |
| Window A (south wall) | A ↔ outside | 3.0 × 1.4 m, sill 1.0 m | true / false / null |

* **Door:** the panel `manual/warehouse/door_panel.glb` is 1.26 × 2.22 × 0.06 m, wood, box
  collision, with handles. Its placement is at the panel centre at floor level.
  * `hinge_local_m` is `[0, 0, 0.63]`, the south jamb, in the panel's local runtime frame.
  * `open_deg` is 90, so the panel swings west into room A.
  * The door is closed by default (`open: false`).
  * Its `portal` is the A ↔ B portal, and that portal's `door` names the door feature back.
* **Furniture:** shared assets, all with box collision. Every position is inside a room's bounds:
  * `crate` (1.2 m): 5 placements.
  * `crate_small` (0.8 m): 3 placements, 2 of them stacked on crates.
  * `table`: 2 placements.
  * `shelving` (2.0 × 0.5 × 2.2 m): 3 placements.
  * Room A has 6 members and room B has 7. The door panel lies in the partition and is not a member.

## World coordinates

Authoring axes are (x east, y north, z up). Runtime axes are (x east, y up, z = -north).

| Point | Authoring | Runtime |
|---|---|---|
| Shell origin (SW corner, floor) | (155.20, 80.50, 8.40) | (155.20, 8.40, -80.50) |
| Entrance centre (west wall mid-plane, floor) | (155.35, 91.85, 8.40) | (155.35, 8.40, -91.85) |
| Landing step (top 8.30) | x 153.7–155.2, y 90.85–92.85 | x 153.7–155.2, z -92.85…-90.85 |
| Room A centre (floor) | (160.30, 87.50, 8.40) | (160.30, 8.40, -87.50) |
| Room B centre (floor) | (170.10, 87.50, 8.40) | (170.10, 8.40, -87.50) |
| Door panel placement (panel centre, floor) | (165.20, 86.15, 8.40) | (165.20, 8.40, -86.15) |
| Door hinge axis (south jamb) | (165.20, 85.52, 8.40) | (165.20, 8.40, -85.52) |
| Doorway A ↔ B opening | x 165.2, y 85.5–86.8, z 8.40–10.65 | x 165.2, z -86.8…-85.5, y 8.40–10.65 |
| Window B centre | (169.70, 80.65, 10.10) | (169.70, 10.10, -80.65) |
| Window A centre | (159.70, 80.65, 10.10) | (159.70, 10.10, -80.65) |
| Player spawn (existing) | (138.171, 73.532, 6.202) | (138.171, 6.202, -73.532) |

## Suggested walking route (runtime x, y, z; y = ground or floor height)

The route goes from the spawn into room A, opens the door, enters room B, and returns.

| # | Runtime point | Note |
|---|---|---|
| 0 | (138.17, 6.20, -73.53) | Spawn on the canal footway |
| 1 | (139.70, 6.21, -76.50) | Step north off the footway onto grass |
| 2 | (139.70, 7.84, -86.00) | Up the bank (rise 1.6 m over 9.5 m) |
| 3 | (139.70, 7.97, -91.85) | Turn east |
| 4 | (152.50, 8.18, -91.85) | In front of the landing |
| 5 | (154.50, 8.30, -91.85) | On the landing step |
| 6 | (156.50, 8.40, -91.85) | Through the open entrance: **room A** |
| 7 | (161.00, 8.40, -88.50) | Room A, clear of the table at (158.2, -86.5) |
| 8 | (163.50, 8.40, -86.60) | Stand outside the door's swing (1.93 m from the hinge; panel radius 1.26 m). **Interact** to open: the nearest door is within the 2.0 m reach (1.76 m to the panel centre). Wait ≥ 0.6 s (90° at 160°/s); the portal is walkable once the angle is > 60° |
| 9 | (166.50, 8.40, -86.15) | Through the doorway: **room B** |
| 10 | (170.10, 8.40, -87.50) | Room B centre |
| 11 | (166.50, 8.40, -86.15) | Back towards the door |
| 12 | (163.50, 8.40, -86.60) | Room A |
| 13 | (161.00, 8.40, -88.50) | |
| 14 | (156.50, 8.40, -91.85) | |
| 15 | (152.50, 8.18, -91.85) | Outside again |
| 16 | (139.70, 7.97, -91.85) | |

### Suggested checks for the automated route test

* `classify` gives room A at points 6 to 8, room B at points 9 to 11, and the exterior at points 4
  and 15.
* With the door closed, room B is not visible from point 7. It becomes visible after the door is
  opened.
* From outside, room B is visible through window B from about (169.7, 10.1, -70.0), looking north.
* Window portals are never walkable.
* A capsule pushed south against the window at (169.7, 9.3, -81.0) is stopped by the glass and the
  sill.
* Closing the door while standing at point 8 does not sweep the player.

## Files and tests

* `tools/synth/warehouse.py` is the generator. `tools/synth/meshkit.py` provides the meshes and GLB output.
* `worlds/castlefield/source/overrides.json` holds 17 additions: 15 placements, 1 `interiors`
  feature and 1 `doors` feature. No generated records were altered.
* `worlds/castlefield/source/manual/warehouse/` holds `shell.glb`, `door_panel.glb`, `crate.glb`,
  `crate_small.glb`, `table.glb` and `shelving.glb`.
* `tests/test_warehouse.py` checks the following:
  * The overrides match the generator.
  * The manifest has the interior, the door, the shell and the furniture.
  * Room sizes are at least 6 × 6 m with a 3.5 to 4.5 m ceiling.
  * The portal graph is valid: reachability on foot, the cycle, and the portal kinds.
  * Walkable portals are at least 1.0 × 2.1 m.
  * No shell triangle lies inside a walkable opening, and both windows are glazed. This uses a
    separating-axis test against the GLB.
  * The door is bound to its portal in both directions and its panel covers the opening.
  * Furniture lies inside rooms and the door is not a room member.
  * No terrain pokes through the floor, and each entrance rise is 0.2 m or less.

### Pipeline note: manual interior and door additions

* **`geo_worker/assemble.py` (changed):** `features.interiors` and `features.doors` records carry no
  position, so before this change they could not reach the manifest through the chunk path.
  Assembly now passes through any `overrides.json` addition that no complete chunk already carries.
  * Placements join the collection of the chunk that contains their position.
  * Features are appended to their list.
  * IDs already carried by a chunk are skipped, so additions that were regenerated into a chunk are
    not duplicated.
* **`geo_worker/generate.py` (not changed, open issue):** `_position_of` / `apply_overrides` raises
  `TypeError` on a feature addition without a position, such as an interior or a door. As a result,
  the `--order-test` run and the `--force` regeneration of a chunk fail while these additions exist,
  and so does `tests.test_geo_castlefield.CastlefieldCacheTests.test_order_independence_and_offline_rerun`.
  The fix, which the owner of geo_worker still has to apply, is to return `None` from `_position_of`
  when there is no position and skip such additions in `apply_overrides`. Assembly then passes them
  through.
