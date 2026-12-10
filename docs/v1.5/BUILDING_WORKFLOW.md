# Building workflow in Blender (V1.5)

Edit a building from the running world in a separate, isolated Blender, with guides taken from the real scene,
then bring it back and publish only what you changed. Nothing is published until you press Publish.

## Steps

1. In Studio, select the building (it sends the selection to WorldBuilder).
2. In WorldBuilder (Bobbin Mill panel), with the world's chunk loaded: **Open isolated Studio edit session**.
   The dialog has two options:
   - **Allow material editing**: off by default. Off: the session edits geometry only and the import refuses
     changed materials (the V1.5 safeguard). On (explicit opt-in): see "Materials" below.
   - **Surrounding references**: copies nearby published meshes in as wire references.
3. A second Blender opens with the building at the origin (`BM_EDITABLE`) and the guides. Edit, apply any
   modifiers and transforms, save (`edit.blend` in the session folder), close it.
4. Back in WorldBuilder: **Import Studio edit as preview** (choose that `edit.blend`). The preview appears at the
   building's position as a Reference (never published). Compare.
5. **Apply selected Studio preview to original**: the building gets the new mesh as a new, unique asset; its
   placement ID, transform, collections, collision/LOD/shadow settings stay; other placements sharing the old
   mesh keep it; the old mesh is kept for recovery.
6. **Source vs published** to check, then **Publish Selected (Delta)**.

## A building made of several parts

Walls, roof, windows and doors that are separate objects edit together in one session.

1. In Studio, Shift + right-click each part (the Outliner shows the count), then **Send selection to Blender**.
2. WorldBuilder > **Open isolated Studio edit session** (the dialog shows how many objects). Every part must be
   loaded, visible, unlocked and a static mesh; otherwise nothing is opened.
3. The session shows all the parts as separate objects in one shared frame: the building is straightened onto the
   axes, centred, base on Z = 0, with one envelope, footprint, ground, road and north guide for the whole group.
   The **Bobbin Mill > Studio session** panel has Select all parts, Assign Window material and Save for return.
4. Edit in Object or Edit Mode (moving a whole part is fine, no Ctrl+A needed). **Keep every part**: do not delete
   or duplicate one; to add detail, join the new geometry into a part (Ctrl+J with the part active).
5. **Import Studio edit as preview** (the newest session is preselected). Only parts that changed get a preview.
6. Select a preview > **Apply selected Studio preview to original**. All changed parts update together or not at
   all, keeping their placement IDs; each gets a new asset. Unchanged parts, and other buildings using a mesh one
   of your parts used, keep the original. The changed originals are left selected.
7. **Publish Selected (Delta)**.

A refusal names the part: moved or reshaped in the main file since the session opened, hidden, missing from the
session, duplicated, or a preview moved before apply. Two changed instances of one mesh become two assets.
A session uses the transforms in your WorldBuilder file: Studio's staged move/rotate/scale reach it only after
**Apply Studio edits** (publish them, then send the selection again).

## Guides in the isolated session

All guides are built from what the scene already holds, in the building's own frame, and are protected:
unselectable, transform-locked, hidden from renders, role Reference, tagged `studio_reference`. Only
`BM_EDITABLE` is ever read back, so guides cannot be published.

| Object | What it is |
|---|---|
| `BM_GREEN_ENVELOPE_REFERENCE` | height envelope: the original's bounding box (green wire) |
| `BM_GREEN_FOOTPRINT_REFERENCE` | footprint: convex hull at the base (green), plus a 1 m inset line |
| `BM_GROUND_REFERENCE` | foundation ground: the loaded terrain/pavement surfaces under and 6 m around the footprint (ray-cast from the scene) |
| `BM_ROAD_REFERENCE` | kerb and back-of-pavement lines of WorldBuilder road curves within 60 m |
| `BM_NORTH_REFERENCE` | world-north arrow with "N" and a 10 m scale bar (1 m ticks) |
| `BM_SURROUNDINGS_REFERENCE` | optional: published meshes within 40 m (wire; at most 200,000 vertices) |

If the scene has no terrain or roads loaded there, that guide is simply absent.

## Materials (explicit material-editing session)

Tick **Allow material editing** when you want to assign Window materials: with it off the panel button is disabled
and any material change is refused on import.

With **Allow material editing**, on import each material slot is resolved:

- an unchanged copy of an existing material becomes that existing material again (no duplicates);
- an edited material becomes a **new** material named `<name> (edited)` with no identity (Publish gives it one).
  The shared original, and every other building using it, are never changed. An edited library material
  becomes a custom material;
- a material created in the session is kept.

Apply refuses a mesh whose materials would publish one identity twice. To change a material for every building
that uses it, edit it in the main WorldBuilder file instead (not in a session).

## Source vs published, and the world target

**Source vs published** compares the selected meshes (or the whole scene) with the world's active revision:
`published` (unchanged), `changed` (geometry differs from what was exported), `moved`, `new asset` (applied
edit not yet published), `not published`, `reference` (never published), `other world`.

World-target safeguard: chunk collections carry an ID derived from their world. Publish refuses any object from
another world's chunk collection, so a scene mixing worlds cannot publish into the wrong one.

## Verified (2026-12-09)

`tests/blender_building_workflow.py` (setup/edit/import, three fresh Blender processes on a new synthetic world):
statuses, world-target refusal with nothing published, all six guides present and protected (ground 2,288 quads
from the test terrain), material resolution (2 window copies -> originals, facade -> "(edited)", trim kept),
shared neighbour untouched, Publish Selected delta with the new asset and materials and the original facade
record unchanged. `tests/blender_studio_sessions.py` (geometry-only sessions) and `tests/blender_worldbuilder.py`
still pass. Logs: `docs/evidence/v1.5/windows/building-workflow/`.

Not covered: a visual check of the guides in an interactive Blender (they are hidden from renders by design),
and the 356 LAG meshes' outstanding material changes in Castlefield (left as they are, unpublished).

## Multipart sessions and in-session Window material — verified 2026-12-10

`tests/blender_studio_group_session.py` (three fresh Blender processes, new synthetic world: rotated building of
separate walls, roof and two instanced panes with geometry baked away from each origin, plus a neighbour block and
a third pane instance): straightened shared frame with the layout preserved, one guide set that excludes the parts,
Window material assigned by the real operator inside the session, no publish operator there, stale member and moved
preview refused with nothing changed, three changed parts applied, the unchanged pane and the neighbour keeping the
shared asset, Publish Selected delta and rollback. Single-object session and building-workflow regressions pass.
`workspace.png` is the real windowed session (taken before the group view was pulled back from 1.6x to 2.4x).
Evidence: `group-session/`.

Real geometry: `tests/blender_studio_group_real.py` on the 1830 Warehouse (massing + roof, appended from the copied
review scene into a light file because the whole scene would breach the 4 GiB floor at the time): one session,
99.6 x 21.6 x 14.9 m, raised roof returns to its geographic position, nothing saved or published. It found that an
untouched textured material came back as a new "(edited)" duplicate in material-editing sessions (single and group),
because the comparison used image and node-group datablock names. Fixed: materials compare by content (image file,
node-group graph, Value/RGB outputs, colour ramps, curves). Not yet done: your own hands-on pass in the GUI.

## Interactive feedback corrections — 2026-12-10

Foundation guides now raycast a dedicated set of recognised terrain/generated road and pavement meshes,
not arbitrary visible scene geometry. Explicit `studio_ground = true` also opts a mesh in. Separate roofs,
walls, windows and balconies are excluded. If no recognised ground exists, the guide is omitted. Nearby
ground input is capped at one million vertices. Terrain recognition follows the existing road-audit rule
(terrain name or layered-terrain material); untagged custom pavement needs explicit opt-in.

The isolated viewport now uses material colours for solids and object colours for wires, and frames the
editable mesh's transformed bounds rather than its potentially distant origin. Actual material nodes/slots
are unchanged by these display settings. Material Preview is still needed to see texture shading.

Factory Blender regression PASS: roof/balcony over terrain, hidden ground omitted, reference protection and
wire-colour API. Evidence: selection-session-fixes/ground-regression.txt. Interactive visual confirmation,
axis-straightening and multi-object sessions remain pending.

New isolated sessions also centre the footprint at X/Y zero, put its base at Z zero, and align the longest
convex-footprint edge to the nearest modelling axis. This is a deterministic convenience for mostly rectangular
buildings, not a semantic detector of the front facade. A rigid source-local -> modelling matrix is stored in
the descriptor; every copied guide receives the same transform. Import validates and reverses it before
creating the source-position preview. Existing descriptors without it keep their prior behaviour.

Three fresh Blender processes passed an offset, rotated mesh round trip: aligned coordinates, local origin,
protected guide, original material datablocks restored, unchanged placement matrix/ID, separate new asset,
shared neighbour and original mesh retained, and every vertex returned to its original source coordinates
except the intentional 0.25 m height edit. No publication. Evidence: session-alignment-*.txt.
