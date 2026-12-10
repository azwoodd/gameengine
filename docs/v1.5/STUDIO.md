# BobbinMill Studio (V1.5) — editing workspace

`BobbinMill --studio --world <world>` opens the published world in the real runtime renderer with an editor
around it. Studio never publishes: WorldBuilder (Blender) stays the source of truth and the only publisher.

## Layout

- **Toolbar** (top): Play world / Return to editor · Selection mode · tools Select / Move / Rotate / Scale ·
  World / Local axes · Snap · Undo / Redo · Frame / To ground / Deselect · camera speed · show/hide Outliner and
  Inspector.
- **Outliner** (left, resizable): revision, search, catalogue (placements, assets, materials, cells; staged
  placements in yellow; double-click a placement to frame it), overlays (bounds, cell grid, map, collision near
  the view, lit / normals / albedo) and the published-world map (click a cell to fly there).
- **Inspector** (right, resizable): the selected placement's transform (editable), asset, materials, and the
  **Staged edits** list with Send edits to WorldBuilder.
- **Status bar** (bottom): mode, tool, revision, staged count, camera, FPS/CPU/GPU and the controls.

## Viewport controls (edit mode)

| Input | Action |
|---|---|
| Right-click (Selection mode on) | select what is under the cursor |
| Ctrl + left-drag | select everything wholly inside the box (add Shift to keep what is selected) |
| Esc | clear the selection (if the mouse is captured, release it) |
| G | rest the selection on the surface below it |
| Left- or right-drag on empty space | look around (cursor stays free) |
| W A S D / arrows, Q / E | move; down / up. Shift = x5 |
| Mouse wheel | dolly forward / back |
| F | frame the selection between the panels |
| 1 / 2 / 3 / 4 | Select / Move / Rotate / Scale tool |
| L | world / local gizmo axes |
| Ctrl+Z, Ctrl+Y (Ctrl+Shift+Z) | undo / redo staged edits |
| Tab | capture the mouse for free look (as in V1.4) |

Gizmos: **Move** — drag an arrow along its axis, or the centre square across the ground plane. **Rotate** —
drag a ring. **Scale** — drag an axis handle or the centre square (placements have uniform scale only).
Snap: 0.5 m, 15 deg, 0.1. The Inspector also takes typed values (position, heading/pitch/roll, scale) and
Heading ±15 buttons.

## Edit -> publish

1. Move / rotate / scale placements in Studio. Each edit is a **staged preview**: it renders, picks and collides
   at the new transform in Studio only; nothing is written to the world.
2. Inspector > **Send edits to WorldBuilder** writes `store/studio_edits.json` (revision-bound: refused if the
   active revision changed).
3. In Blender (world scene loaded): WorldBuilder > **Apply Studio edits**. Every object must still sit at the
   transform Studio edited from (otherwise nothing is applied); the edited objects are moved and selected.
   Ctrl+Z undoes it.
4. Review, then **Publish Selected (Delta)**. The running Studio/engine hot-reloads the new revision; staged
   edits that the revision now publishes disappear from the list.

Geometry edits use the isolated session instead: Send selection to Blender > Select Studio entity > Open
isolated session > Import preview > Apply > Publish Selected (Delta).

### Delete and duplicate (2026-12-10)

- **Delete** (Del, or Inspector > Delete) stages the selection for deletion: it disappears in Studio only. Ctrl+Z
  brings it back.
- **Duplicate here** (Ctrl+D): move the object to where the copy should be, then press it. The original returns to
  its published place and a tinted copy stays where you left it. The copy cannot be picked or moved afterwards and has
  no collision until published: undo and stage it again to reposition.
- Both go through Send edits to WorldBuilder like a move. **Apply Studio edits** removes the deleted objects (each
  recorded as a deletion) and creates the copies with new identities on the same mesh. **Publish Selected (Delta)**
  includes the deletions applied from Studio; deletions made by hand in Blender still wait for Publish Collection /
  All, as before. An engine MCP publish must name every pending Studio deletion or it is refused.
- Ctrl+Z in Blender after Apply restores the objects and removes the recorded deletions.

Verified 2026-12-10: `tests/blender_studio_delete_duplicate.py` (15 checks, then 4 on a Studio-written request),
`tests/studio_delete_duplicate.py` 28/28 on D3D11 and D3D12, both new MCP tools against a live Studio; Phase B 54/54,
group building 46/46 and selection 36/36 re-run on D3D11. Blender's own Ctrl+Z after Apply was not exercised.

Not yet: adding new assets from Studio, non-uniform scale, moving a placement into another owner cell's streaming set
before publish (previews stream with their published cell).

## Everyday additions (2026-12-10)

- **Names.** The Outliner, group list and Inspector show Blender object names ("1830 Warehouse | roof  [0a69c8bd]")
  and the search box matches them. Names come from `source/worldbuilder/names.json`, written on each publish.
- **Box selection** takes whole objects only, within 400 m: a building half in the box, or the ground under it, is
  left alone. It also takes objects hidden behind what you see.
- **To ground** moves the selection (a group as one) so its lowest point rests on the surface under its centre,
  as a staged edit. It needs that area's collision loaded (move the camera near).
- **Group list.** With several selected, the Inspector lists the members (x removes one, click makes it primary) and
  the group's size; the group has its own outline.
- **Remembered layout.** Panel widths and visibility, tool, axes, snap, camera speed and overlays are saved per
  world in `<world>/studio_workspace.json` (not during scripted runs).
- A group drag that cannot complete (a member would leave the scale range) now restores everything.

## Multi-selection and grouped editing (2026-12-10)
Shift + right-click (viewport) or Shift + click (Outliner list) adds a placement to the selection or removes it,
up to 256. Every member is outlined and the Outliner shows the count. With more than one selected, Move / Rotate /
Scale act on the group about the average of the members' geometry centres, keeping their relative layout; one
Ctrl+Z undoes the whole drag. Scale is refused if any member would leave 0.01–100. The typed Inspector fields are
for a single placement only.

**Send selection to Blender** writes protocol version 2 (`placements: [{placement, asset}]`) for a group and the
unchanged version 1 for a single object. WorldBuilder > **Select Studio entity** selects the whole group in the
main scene, or nothing if any member is missing, hidden, locked or a different asset.

Verified: `tests/studio/group_building_editing.json` 46/46 and `phase_b_editing.json` 54/54 on D3D11 and D3D12,
31/31 protocol tests, `tests/blender_studio_group_selection.py`. Evidence: `selection-session-fixes/group-*`.
No publication.

## Selected geometry pivot correction (2026-12-10)
Gizmos now use the selected mesh bounds centre, transformed by the current staged pose, rather than the
placement origin. Placement origins/identities remain intact. Rotation/scale preserve that geometry centre.
Guarded build and 17-step D3D11 regression on the offset 1830 Warehouse roof passed: direct move/rotate/scale,
injected mouse move/rotate/scale, one undo each, and centre-preservation assertions. Capture inspected.
Initial 2 m mouse movement at this building-wide zoom spanned only two pixels and missed the distance tolerance
(1.796 m); exact mathematics passed. The mouse test now requests 20 m (20.015 m measured) without widening
its tolerance. No publish. D3D12 and broad Phase B re-run pending. Test: tests/studio/offset_building_pivot.json.

## Group pivot (2026-12-10)
Toolbar **Pivot** cycles what a group turns and scales about: its centre (default), the active (last picked)
object, or each object's own centre. Remembered per world. `tests/studio_pivot_modes.py` passes on D3D11 and D3D12;
Phase B 54/54, group building 46/46 and offset pivot 17/17 re-run on D3D11.
