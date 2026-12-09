# Native Window material (V1.5): rooms behind flat windows

A material option, not a new pipeline of assets: any window face in Blender can show a furnished room behind
the glass in the engine (ray-box interior mapping), with glass tint, sky reflection and day/night lighting.
No interiors are modelled and no textures are needed.

## In Blender (WorldBuilder)

1. Select the window faces (Edit Mode) or the objects (Object Mode).
2. WorldBuilder > Materials > **Assign Window material**: choose the interior and how rooms are laid out:
   - **UV squares**: each 0..1 UV square of a pane is one window into one room (map every pane to 0..1).
     The pane's real size is measured in the engine, so a 1.2 m pane sits in a 3.6 m room with a sill.
   - **World grid**: rooms tile the facade every room width/height (good for continuous glazing; any UVs).
3. Fine-tune in the material panel (Window (interior mapping)): interior type, room width/height/depth,
   fraction lit at night, seed. Base Color is the glass tint.
4. **Publish Selected (Delta)**: the running engine hot-reloads and shows the rooms.

The material is created once per interior/mapping and reused (no per-object duplicates). Library materials can
also be made windows; they get a derived id so the shared library material is unchanged.

Interiors: residential mix (living room, bedroom, kitchen by window), living, bedroom, kitchen, office, shop, cafe,
commercial mix (office, shop, cafe). Shops and cafes are lit by day; homes have curtains; offices have blinds.

## In the engine

`window` record on the material (`schemas/*`, validated by WorldBuilder, assetc and `Revision.cpp`) -> the opaque
`mesh window` pipeline (`WINDOW=1` variant of the mesh pixel shader). Room identity comes from the pane's world
position, so it is stable as the camera moves and different per window. Far away the rooms fade to their average
(no shimmering). D3D11 and D3D12; ordinary materials take the unchanged pipelines.

## Verified (2026-12-09)

`tests/blender_window_material.py` (operator, reuse, publish, validated records) and
`tests/studio/window_material.json` on the published fixture: front, oblique, grazing, world-grid side, far,
day and night, D3D11 27/27 and D3D12 27/27; the same rooms are lit from different viewpoints. Castlefield Phase A
35/35 afterwards; the normals view is pixel-identical and lit views differ only within same-binary run-to-run
variation. Evidence: `docs/evidence/v1.5/windows/window-material/`.

Not yet: texture-atlas rooms (the user's own interior artwork was not found in the project; the procedural
rooms stand in), parallax furniture layers beyond one or two planes, reflections of nearby buildings.
