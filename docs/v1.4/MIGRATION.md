# Updating from V1.3 to V1.4

## Back up first

Before opening anything with V1.4, copy these somewhere safe:

- `worlds\TestWorld.blend`
- `worlds\test_island`
- `worlds\Manchester.blend`
- `worlds\Manchester`

Copy the whole world folders, including `store\` and `source\`.

V1.4 does not rewrite your files on its own. However, once V1.4 has rebuilt roads, graded terrain or assigned
identities, saving a `.blend` stores the new data. Install V1.4 into a **new folder**, and leave your V1.2 and V1.3
installs as they are.

## What stays compatible

- **World folders.** World folders, revision stores, `world.json`, and asset and placement IDs keep the same format.
  Rollback to earlier revisions works.
- **Source manifest v2 and revision v3** gain only optional fields (ADR-025). Each field is written only when it is
  used, so existing records stay byte-identical:

  | Field | Written for |
  | --- | --- |
  | `uv_transforms` | per-texture UV transforms, e.g. the imported "Floor" material |
  | `channel_ops` and `normal_options` | DDS / legacy texture sets: invert, gloss to roughness, green flip, two-channel normals |
  | `variation` | road surface variation |
  | `normal_options.layout` (`"rg"` or `"ag"`) | two-channel normals chosen in Texture Import (BC5, DXT5nm); absent for ordinary RGB normals |

  A world that uses them needs V1.4: a V1.3 engine or compiler rejects it, because both validate strictly.
- **Engine.** V1.3 worlds load unchanged.
  - The new `g_Var` shader constants are zero when a material has no variation.
  - The new `g_Weather` frame constant is zero unless you ask for wetness (`--wetness`) or cascade blending
    (`--shadow-blend 1`), so default frames render as before.

## What changes when you use V1.4

### Text files

All pipeline text files are now read and written as UTF-8 with LF line endings.

- Old Castlefield_Full chunks written in cp1252 are reported as *unreadable*, and the other chunks keep working.
- Run **Repair Text Encoding** (Geo / Chunks) to convert them. It keeps `*.cp1252.bak` backups.

### Native tools

`bobbin_texc` is now version 3 and reads DDS sources. Cache keys include the tool version, so the first publish
after updating recompiles textures once.

### Identities

Shift+D, Alt+D, and copied materials and collections now get fresh WorldBuilder IDs automatically. Opening an
older file that contains duplicate IDs repairs them, keeping the original holder's ID. Valid unique IDs are never
changed.

### Roads

- **Physical texture scale across the road.** Material UVs across the road are now in world metres, at the same
  4 m per repeat as along it. V1.3 stretched one repeat across the whole cross-section. Each road gets the new
  mapping the first time it is rebuilt (Road From Curve, Rebuild All, or a crossing road being rebuilt), so wide
  roads show more repeats across than before. Published revisions do not change until you rebuild.
- **Cross-section changes.** These are stored with the road (`sections`). V1.3 roads have none, so they build
  exactly as before apart from the UV scale.
- **Crossings and dropped kerbs.** These are stored with the road (`crossings`, `dropped`), and are absent on V1.3
  roads.
  - A road gets the extra pavement-ramp vertex row only if it uses one, so other roads keep their geometry.
  - Roundabouts are ordinary closed roads, with an island object.

### Large geographic worlds

- **Generation modes.** Batches, generation modes and overviews add files under `source\worldbuilder\`:
  `batch.json`, `parked\c_i_j.blend`, overview data and logs.
- **Reference geometry.** Reference geometry (`--mode reference`) is never published.
- **Partial loading.** While any generated chunk is unloaded or parked, Publish uses DELTA, and FULL is refused,
  so that unloaded content is never removed by mistake.
- **Expand World.** This writes a `geo.json` backup and never moves `world.json`'s origin.

### Infrastructure

These items are all new; nothing existing changes:

- the infrastructure library, as `infrastructure_library.json` in the folder set in Preferences;
- texture mappings, in Blender's config folder `bobbin_worldbuilder/texture_mappings.json`;
- railways (with turnouts and crossovers), viaducts, steel and concrete bridges, canal walls, decals and the
  proving ground;
- building replacements, in `source\worldbuilder\replacements.json` (see `BUILDING_REPLACEMENT.md`). Full
  snapshots leave replaced generated buildings out. Back this file up together with `source\`.

Generated railway and structure parts use deterministic IDs, so rebuilding replaces them in place.

### Canal walls

Graded terrain stores two things on the terrain mesh:

- the surveyed heights, as the `bobbin_surveyed_z` attribute;
- the walls that graded it, as the `bobbin_graded_walls` property.

Re-grading always starts from the surveyed heights. If you delete a wall's curve, rebuilding any other wall
restores the terrain behind the deleted one.

Two walls facing each other across one canal now share one water body. Rebuilding a wall built before this
change replaces its own water body with the shared one. The old body is retired through a tombstone in the next
delta.

### Prepare Imported Asset

It now also reports flipped or inconsistent face winding and backwards custom normals, and can fix them. With **Inspect only** ticked, it only
reports; otherwise **Fix normals** (on by default) repairs them.

## Going back

Reinstall WorldBuilder 1.3 and open your backup copies.

V1.3 can read V1.4 world folders unless a material uses one of the new optional fields listed above. Revisions
published by V1.4 that contain those fields need V1.4 to run.
