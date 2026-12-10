# Building workflow in Blender (V1.5)

Edit one building from the running world in a separate, isolated Blender, with guides taken from the real scene,
then bring it back and publish only that building. Nothing is published until you press Publish.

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
