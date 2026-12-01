# Updating from V1.2 to V1.3

**Back up first.** Copy `worlds\TestWorld.blend`, `worlds\test_island`, `worlds\Manchester.blend`, `worlds\Manchester`
(the whole world folders, including `store\` and `source\`) somewhere safe before opening them with V1.3. V1.3 does not
rewrite your files on its own, but saving a .blend after V1.3 has rebuilt roads or materials stores the new data.

## What stays compatible
- World folders, revision stores, asset/placement IDs: unchanged formats. Rollback to V1.2 revisions works.
- Source manifest v2: **optional** material fields were added. They are written only for materials that need them:
  - `channels` and `normal_strength` (ADR-022): imported glTF materials with separate roughness/metallic channels, or
    a normal strength other than 1;
  - `terrain` (ADR-024): materials made by *Paint Terrain Layers*.

  A world that uses them cannot be compiled by the V1.2 tools. Revision v3 likewise gains the optional `terrain`
  section and `textures.splat`, and a V1.2 engine rejects a revision that contains them.
- Engine: V1.2 worlds load unchanged; Castlefield simulation is bit-identical to V1.2.

## What changes when you use V1.3
- **Native tools**: `bobbin_texc` is version 2. The first publish after updating recompiles textures once (the cache key
  includes the tool), then caching works as before.
- **Library materials**: *Show Library Textures* (or assigning a library material) replaces the flat V1.2 viewport
  material by textured nodes — same material, same name, same assignments. Materials whose nodes you edited are kept.
- **Imported materials**: factors now come from the shader nodes. A textured material with a roughness map now uses
  factor 1 (as glTF) instead of the viewport Roughness value (default 0.4); metallic textures are no longer forced to 0.
  Expect imported assets to look less glossy and closer to Blender. Hand-authored materials with only constants are
  unchanged.
- **Roads**: the first road operation (Road From Curve / Rebuild All / Roads From Curves) rebuilds the whole network
  with the V1.3 planner. Unedited road and junction meshes update in place (same IDs); V1.2's false junctions at OSM
  way splits are removed (only if you did not edit them); edited meshes are always kept. Gentle curves get smoother
  edges, so their meshes re-export once. If a previously built road is invalid under the new checks, nothing is changed
  and the road is named: use *Repair Alignment* or tick *Build without invalid roads*.
- **Terrain**: *Conform Terrain* now stores two per-vertex attributes (`bobbin_source_z`, `bobbin_conform_z`) so that
  re-grading is not cumulative; your sculpting after a conform is kept. The first V1.3 conform treats the current
  terrain as the source.
- **Starter library**: `gravel` and `rock` (Poly Haven CC0) were added. Run `scripts/fetch_materials.py` once to
  download their textures. Existing materials are unchanged.
- **Import OSM** defaults:
  - Buildings are placed on a plinth: floor at the highest ground + 0.15 m. V1.2 sank them to the lowest ground.
  - Untagged heights come from LiDAR where the world has it.

  Buildings you have already imported are not touched.
- **Settings**: `settings.json` gains `msaa` (default 4). Older files load unchanged and get 4x anti-aliasing; set
  `"msaa": 1` for the V1.2 look and cost. `--no-vsync` now really disables vsync.
- **Publish log**: `source\worldbuilder\publish-log.jsonl` and `source\worldbuilder\logs\` are new (safe to delete).

## Going back
Reinstall WorldBuilder 1.2 and open your backup copies. V1.2 can read V1.3 world folders unless a material uses the new
optional fields.
