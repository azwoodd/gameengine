# Native Window material (V1.5): interiors behind flat windows

Put it on a window face in Blender and the engine shows an interior behind the glass. No interior is modelled.
Each window holds one picture, bent onto a half-sphere behind the pane, so it shifts as you walk past it. Glass
tint, sky reflection and day/night lighting are added by the engine.

## Using it (WorldBuilder)

1. Select the window faces (Edit Mode), or the objects with the window material slot active (Object Mode).
2. WorldBuilder > Materials > **Assign Window material**, then OK. The defaults give each window a different
   built-in room (living room, bedroom, kitchen, office, shop, cafe).
3. **Publish Selected (Delta)**: the running engine hot-reloads and shows the rooms.

No UV work is needed. Faces that touch in one plane count as one window (a pane split into triangles or by a
mullion is still one), and each gets its own upright 0..1 UV square. **This replaces the UVs of the chosen faces
only.** Untick **Fit UVs to each window** to keep UVs you mapped yourself.

Dialog options: a single room for every window, your own picture, or **Depth** (how far back the half-sphere
goes, default 0.6 of half the window). In the material panel afterwards: depth, fisheye/ordinary, sheet columns
and rows, fraction lit at night, seed. The Base Color image is the picture.

Not seeing depth? The Blender viewport shows the flat picture; the depth only appears in the engine.

## Making your own pictures

The template is `blender_addon/textures/window/template.png`: paint over it, or give it to an image generator.
The engine unwraps the half-sphere like a fisheye lens, so lines that are straight in the room are curved in the
art. The red line is the window edge seen straight on; the darker band is only seen from the side; the black
corners are never seen.

Two routes with an image generator. **Neither has been tried with GPT yet**, so treat the prompts as a start.

**A. Ordinary picture, then convert** (suggested first: generators are likely to hold a normal perspective better
than a curved one). Ask for:

> A square illustration looking straight into a [shop] from just outside its window. One-point perspective: the
> back wall is a rectangle in the middle, with the side walls, floor and ceiling running out to the edges of the
> image. Keep furniture within the middle two thirds. Even indoor lighting. No window frame, no glass or
> reflections, no text, no lens distortion.

then convert it (needs numpy and Pillow):

```powershell
python scripts\window_fisheye.py convert my-shop.png my-shop-window.png
```

In the dialog set **Own picture** to the result and **It is** to *Fisheye art*.

**B. Paint on the template.** Attach `template.png` and ask:

> Repaint this guide as a [shop] interior. Keep the layout exactly: back wall, side walls, floor and ceiling stay
> where they are, and edges stay curved as drawn. Fill the whole circle, including the darker band. Remove every
> label, grid line and the red line.

An ordinary picture can also be used without converting (**It is** = *Ordinary picture*). It then fills the window
straight on and mirrors at its edges from steep angles.

**Sheets:** one image holding a grid of pictures (up to 8 x 8). Set **Pictures across/down**; every window picks
one. Convert pictures one at a time before assembling the sheet.

## How it behaves

- A wide or tall window crops its picture rather than stretching it. A square picture on a very wide shopfront
  loses its top and bottom.
- By day the interior reads darker than the street. At night a stable share of windows is lit (default 55%).
- It is one surface: no separate furniture layers, and from steep angles the curve of the half-sphere shows in
  straight lines.
- The six built-in rooms are simple flat illustrations meant as stand-ins until real art exists.

## Drawn rooms (the earlier option)

**Inside = Drawn rooms** keeps the first V1.5 behaviour: the engine draws box rooms itself (ray-box interior
mapping), with interior types (residential mix, living, bedroom, kitchen, office, shop, cafe, commercial mix),
**One per window** or **World grid** layout, and room width/height/depth in the material panel. No textures.

## In the engine

`window` record on the material (`schemas/*`, validated by WorldBuilder, assetc and `Revision.cpp`), with an
optional `picture` {columns, rows, depth, projection} -> the opaque `mesh window` pipeline (`WINDOW=1` variant of
the mesh pixel shader, `Shaders.hpp` `PictureRoom`/`WindowShade`). Which picture and whether it is lit come from
the pane's world position, so they are stable as the camera moves. `scripts/window_fisheye.py` shares the lens
constants with the shader (`tests/test_window_fisheye.py` fails if they differ). D3D11 and D3D12; ordinary
materials take the unchanged pipelines.

## Verified (2026-12-10, picture interiors)

- `tests/blender_window_fit.py` (21 checks): one upright, unmirrored square per window for a small, a mullioned
  and a split-triangle window on a rotated object, in Edit and Object Mode; wall UVs untouched.
- `tests/blender_window_picture.py` (10 checks): button -> publish -> validated records with textures.
- `tests/studio/window_picture.json`: template square-on and oblique, shopfront from both sides, facade, one
  small window, grazing, far and night; 33/33 steps on D3D11 and D3D12, no warnings, images match between them.
- `tests/test_window_record.py`, `tests/test_window_fisheye.py`; the earlier drawn-room, building and multipart
  checks still pass.
- Evidence: `docs/evidence/v1.5/windows/window-picture/`. A synthetic test facade, not a Castlefield building;
  nothing in Castlefield was published.

Seen while testing: striped shadows on walls almost edge-on to the sun (existing shadow rendering, not this
material). Not fixed.

## Verified earlier (drawn rooms)

2026-12-09: `tests/blender_window_material.py` and `tests/studio/window_material.json`, 27/27 on both backends;
Castlefield Phase A 35/35 afterwards. Evidence: `docs/evidence/v1.5/windows/window-material/`.

2026-12-10, from a multipart building session: Studio selection of walls, roof and two panes -> one isolated
Blender session -> Assign Window material -> import -> Publish Selected (Delta) (only the three changed parts) ->
Studio, 29/29 on both backends. `tests/blender_studio_group_session.py` with `BOBBIN_KEEP_PUBLISH=1`,
`tests/studio/group_window_material.json`, evidence `docs/evidence/v1.5/windows/group-window/`.
