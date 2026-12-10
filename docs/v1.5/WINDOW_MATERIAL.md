# Native Window material (V1.5): interiors behind flat windows

Put it on a window face in Blender and the engine shows an interior behind the glass. No interior is modelled.
Each window holds one picture, bent onto a half-sphere behind the pane, so it shifts as you walk past it. Glass
tint, sky reflection and day/night lighting are added by the engine.

## Using it (WorldBuilder)

The intended way: **Add > Mesh > Plane**, stand it up, put it in the window opening, assign. The half-sphere exists
only in the engine; in Blender it stays a flat plane. Which way the plane faces or is turned does not matter: the
engine draws the room upright from whichever side you look. (A building you can walk into would therefore show the
room from inside too; leave windows of enterable buildings as ordinary glass.)

For glass in front, make your own pane with an ordinary see-through material a few centimetres in front of the
plane. It publishes as **glass**; the plane's material publishes as its own surface type, **window**.

1. Select the window planes (Object Mode), or faces of a mesh (Edit Mode, or the window material slot active).
2. WorldBuilder > Materials > **Assign Window material**, then OK. The defaults give each window a different
   built-in room (living room, bedroom, kitchen, office, shop, cafe).
3. **Publish Selected (Delta)**: the running engine hot-reloads and shows the rooms.

No UV work is needed. Faces that touch in one plane count as one window (a pane split into triangles or by a
mullion is still one), and each gets its own upright 0..1 UV square. **This replaces the UVs of the chosen faces
only.** Untick **Fit UVs to each window** to keep UVs you mapped yourself.

Dialog options: a single room for every window, your own picture, or **Depth** (how far back the half-sphere
goes, default 0.6 of half the window). In the material panel afterwards: depth, sheet columns and rows, fraction lit
at night, seed. The Base Color image is the picture.

Not seeing depth? The Blender viewport shows the flat picture; the depth only appears in the engine.

### Glass in front

Model your own pane a few centimetres in front of the window plane and give it a see-through material.

- The library **glass** material works as it is (it publishes see-through, surface type glass). It is fairly heavy
  (60 % solid) and greys the room a little.
- For a clearer pane make your own material and set **Alpha: Blend** in WorldBuilder's material settings. A material
  that is see-through in Blender but left on Alpha: Opaque publishes solid and hides the room; publishing now says so.

## Choosing pictures in the engine (Studio)

In Blender the window material only marks a plane as a window. Which picture it shows can be changed in Studio, with no
republishing:

1. Click a window (Shift-click or Ctrl+drag for several). Selecting a building offers **Select the windows on this
   object**.
2. Under **Window pictures** pick a picture per window, **Set all to...**, or **Mix** (press again to shuffle).
   **As published** puts back what Blender published.
3. **Add picture...** copies a PNG or JPEG into the world; it is in the list at once. You can also drop files into
   `<world>/windows/pictures/` and press **Rescan**.

Choices are saved at once in `<world>/windows/choices.json` and shown by Studio and the game. They are not part of the
published revision: copy the `windows` folder with the world. Claude can do the same through the BobbinMill MCP tool
`studio_window_picture`.

## Making your own pictures

An ordinary **square** picture of a room, nothing to convert (chosen 2026-12-10 after comparing it in the engine with
round and fisheye art). Set **Own picture** to the file. A prompt for an image generator:

> A square picture looking straight into a [shop] from just outside its window. One-point perspective: the back wall
> is a rectangle in the middle, with the side walls, floor and ceiling running out to the edges of the picture. Even
> indoor lighting. No window frame, no glass or reflections, no text, no lens distortion.

Straight on, you see the middle 80% of the picture. The outer margin appears as you walk past, so put nothing there
that must always be visible. One image per room at 1024 x 1024 is sharper than six cut from one sheet.

**Sheets:** one image holding a grid of square pictures (up to 8 x 8) with no gaps or borders between them. Set
**Pictures across/down**; every window picks one.

## How it behaves

- A wide or tall window crops its picture rather than stretching it. A square picture on a very wide shopfront
  loses its top and bottom.
- By day the interior reads darker than the street. At night a stable share of windows is lit (default 55%).
- It is one surface: no separate furniture layers. From steep angles lines near the window's edge bend with the
  half-sphere; nothing is mirrored or repeated.
- The six built-in rooms are the generated pictures supplied on 2026-12-10 (about 474 px of detail each, cut from one
  sheet).

## Drawn rooms (the earlier option)

**Inside = Drawn rooms** keeps the first V1.5 behaviour: the engine draws box rooms itself (ray-box interior
mapping), with interior types (residential mix, living, bedroom, kitchen, office, shop, cafe, commercial mix),
**One per window** or **World grid** layout, and room width/height/depth in the material panel. No textures.

## In the engine

`window` record on the material (`schemas/*`, validated by WorldBuilder, assetc and `Revision.cpp`), with an
optional `picture` {columns, rows, depth} -> the opaque `mesh window` pipeline (`WINDOW=1` variant of the mesh pixel
shader, `Shaders.hpp` `PictureRoom`/`WindowShade`). Which picture and whether it is lit come from the pane's world
position, so they are stable as the camera moves. D3D11 and D3D12; ordinary materials take the unchanged pipelines.

## Verified (2026-12-10, picture interiors)

- `tests/blender_window_fit.py` (21 checks): one upright, unmirrored square per window for a small, a mullioned
  and a split-triangle window on a rotated object, in Edit and Object Mode; wall UVs untouched.
- `tests/blender_window_picture.py` (12 checks): button -> publish -> validated records with textures; an own
  picture named like a built-in room does not take over its material.
- `tests/studio/window_picture.json`: grid square-on and oblique, shopfront from both sides, facade, one small
  window, grazing, far and night; 33/33 steps on D3D11 and D3D12, no warnings.
- `tests/test_window_record.py`; the multipart session check still passes (8, 23 and 33 checks).
- Art choice: `docs/evidence/v1.5/windows/window-art-choice/` (round, fisheye and square art on the same windows;
  those sheets were rendered before the fisheye setting was removed).
- Synthetic test facades, not Castlefield buildings; nothing in Castlefield was published.

Seen while testing: striped shadows on walls almost edge-on to the sun (existing shadow rendering, not this
material). Not fixed.

## Verified (2026-12-10, planes and glass)

`tests/blender_window_picture.py` 22 checks and `tests/studio/window_picture.json` 39/39 steps on D3D11 and D3D12,
0 warnings: three new planes (facing out, facing in, turned a quarter) each draw the room upright and unmirrored;
library and hand-made glass publish as glass in front of them. `tests/blender_window_fit.py` 21 checks.
Evidence: `docs/evidence/v1.5/windows/window-planes/`.

## Verified earlier (drawn rooms)

2026-12-09: `tests/blender_window_material.py` and `tests/studio/window_material.json`, 27/27 on both backends;
Castlefield Phase A 35/35 afterwards. Evidence: `docs/evidence/v1.5/windows/window-material/`.

2026-12-10, from a multipart building session: Studio selection of walls, roof and two panes -> one isolated
Blender session -> Assign Window material -> import -> Publish Selected (Delta) (only the three changed parts) ->
Studio, 29/29 on both backends. `tests/blender_studio_group_session.py` with `BOBBIN_KEEP_PUBLISH=1`,
`tests/studio/group_window_material.json`, evidence `docs/evidence/v1.5/windows/group-window/`.
