# Replacing generated buildings with authored ones (WorldBuilder V1.4)

Geographic generation gives each building a simple volume, from footprints and heights. These volumes are a
**reference layout**. Over time you replace them with finished buildings, modelled by hand or assembled from
modular pieces. Replace Building does this one building at a time. Both stay in the scene while you work:

- the generated volume, as a wireframe reference to model against;
- your finished building.

Only your building is published.

## Workflow

1. **Load the chunk** that holds the building (Chunk Manager), or open the scene where it was generated.
2. **Model or assemble** the finished building. It can be one object or several (body, roof, details), made from
   any material in the library or browser.
3. **Select your building's objects**, then make the generated building the **active** object (click it last).
4. Choose **WorldBuilder › Assets / Collections › Replace Building** (next to Project Decal).

## What Replace Building does

- **The generated building** becomes a `REFERENCE`:
  - it is shown as a wireframe;
  - it is hidden in renders;
  - it is never published;
  - it records which objects replaced it (`bobbin_replaced_by`).
- **Each replacement object** gets a placement ID (if it has none) and records the building it replaces
  (`bobbin_replaces`).
- **The world's replacement registry** gets an entry for the generated building's placement ID, with its name,
  generation record and replacement IDs. The registry is `source/worldbuilder/replacements.json` (see
  *Registry* below).
- **A tombstone** is queued if the generated building is already in the published revision. The next delta
  removes the building from the game.

Replace Building refuses, with the reason, when:

- the active object is not a generated building;
- no other mesh object is selected.

## Publishing

| Publish | Result |
| --- | --- |
| Delta | The tombstone removes the generated building, and your building is added. The tombstone is cleared after the publish. |
| Full snapshot | Full snapshots start from the generated base manifest (`source/manifest.json`), which still lists the generated building. Replaced buildings are left out of it: their placement and any collection membership. |
| Chunk reload | A replaced building loads as a wireframe reference again, so a later session cannot publish it by accident. |

**The generated building and its replacement are never both published.** If a replaced building is made a normal
object again (its role set back to None), publishing is refused with the building's name. To fix it, either:

- make it a Reference again; or
- use Restore Generated Building.

## Undo: Restore Generated Building

Select the generated building or any of its replacement objects, then choose **Restore**. This:

- removes the registry entry and the links between the objects;
- removes any pending tombstone for the generated building;
- makes the generated building a normal, visible object again.

The next delta publishes the generated building again. Your replacement objects stay as ordinary objects:
delete or keep them as you wish.

## Registry

`source/worldbuilder/replacements.json`:

```json
{"version": 1,
 "replaced": {"<generated placement id>": {"name": "generated mill", "record": "osm-way-123456",
                                            "by": ["<replacement placement id>", "..."]}}}
```

The registry is part of the world's source, so back it up together with the `.blend` and the `source/` folder.
A missing or malformed registry is treated as empty, which means nothing is replaced. Regenerating a chunk keeps
placement IDs that are stable, so their replacements are kept. A building whose ID changes on regeneration needs
replacing again.

## Evidence

All of the following were run on Linux. Direct3D has not been run.

- **Unit tests:** `tests/test_worldbuilder.py` (`test_replacement_registry`,
  `test_full_manifest_leaves_out_replaced_buildings`).
- **Blender 5.3:** `tests/blender_building_replace.py`. The test covers:
  - publish the generated building, then record it in the base manifest;
  - the two refusals;
  - replace it with a two-object building;
  - a delta removes it and adds the replacement;
  - a full snapshot leaves it out of the base;
  - publishing both is refused;
  - restore, and the next delta brings it back;
  - a chunk record that was replaced loads as a reference.

## Limits

- **One generated building per replacement.** To replace a terrace of several generated buildings with one
  authored block, replace each generated building in turn, using the same block as the replacement.
- **Not geometry matching.** The tool links the two buildings and controls what is published. It does not fit
  your building to the generated footprint. Use the wireframe to model to it.
