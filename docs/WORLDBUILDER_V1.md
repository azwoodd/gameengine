# WorldBuilder V1 (Blender extension)

`blender_addon/` is the Bobbin Mill WorldBuilder extension, version 1.0.0, id `bobbin_mill_worldbuilder`
(unchanged from the starter), GPL-3.0-or-later. `scripts/package_worldbuilder.py` builds `dist/WorldBuilder_V1.0.zip`.
The ZIP root is the extension root, so the ZIP installs directly.

Tested on Linux x64 with Blender 5.3.0 and 4.5.17 LTS from download.blender.org, in background mode with isolated
profiles. The evidence is in `docs/evidence/v1/blender-*.txt`. Windows and macOS have not been tested, and neither has
interactive UI use with a window: the panels have been registered, but no one has looked at them on screen.

## Package layout

| Path | Contents |
|---|---|
| `blender_manifest.toml` | Extension manifest: Blender >= 4.5.0, `files` permission. |
| `__init__.py` | Registration. Re-exports the starter API (`identity_error`, `owners`, `valid_id`, ...). |
| `properties/` | Add-on preferences and PropertyGroups on Scene, Object, Mesh and Material. |
| `operators/` | `identity` (starter), `project`, `chunks`, `assets`, `interiors`, `publish`. |
| `panels/` | 3D Viewport > Sidebar > **WorldBuilder** panels. |
| `services/` | `common`, `paths`, `world`, `schema`, `manifest`, `interiors`, `materials` and `jobs` are pure Python without bpy, covered by `tests/test_worldbuilder.py`. `identity`, `scene`, `tasks`, `publish` and `diagnostics` use bpy. |
| `schemas/` | Byte-identical copies of `schemas/{source.v2,revision.v3,interior,world}.schema.json`. A unit test checks the copies. |
| `LICENSES/GPL-3.0-or-later.txt`, `README.md` | Licence and quick start. |

## Identity (starter behaviour preserved)

The three starter operators are unchanged in code, behaviour, `bl_idname`, custom-property keys and IDs:

* **Assign Missing IDs** (`bobbin.identify`)
* **Identify Copied Placement** (`bobbin.copied_placement`)
* **Make Unique** (`bobbin.make_unique`)

The keys are `bobbin_placement_id` on Objects and `bobbin_asset_id` on Mesh datablocks. Loaded chunks and publishing
use the same keys. `tests/blender_smoke.py` still passes.

The add-on adds these keys:

| Key | Where | Holds |
|---|---|---|
| `bobbin_feature_id` | Objects | Room, portal or spawn feature UUID. |
| `bobbin_door_id` | Door placement objects | Door feature UUID. |
| `bobbin_interior_id` | Shell objects | Interior UUID. |
| `bobbin_collection_id` | Collections | World collection UUID. |
| `bobbin_material_id` | Custom materials | Material UUID. |
| `bobbin_source_glb`, `bobbin_import_fp` | Imported meshes | Source GLB path and geometry fingerprint at import. |

## Preferences and project

All paths come from pickers, preferences or environment variables. No drive letter or install location is assumed.

### Preferences (machine-wide)

| Preference | Meaning |
|---|---|
| Engine location | The folder that holds `tools/assetc/revision.py`, `geo_worker/`, the runtime in `bin/` or `build/*/[engine/]`, and `assets/starter_materials.json`. |
| GIS Python | An external interpreter with numpy and shapely, used only for geo_worker. You can give a full path or a command name on PATH. |
| Native tools (optional) | The folder of the native compiler tools. Without it, the add-on looks in `BOBBIN_TOOLS_DIR`, then `engine/build/tools`, then `engine/tools/bin`. |
| Compile cache (optional) | The assetc compile cache. |
| Ack timeout | How long to wait for the runtime's acknowledgement. |
| Generate offline | Pass `--offline` to the generator. |
| Runtime arguments | Extra arguments when launching the engine. |

When the module is registered outside the add-on system (as `tests/blender_smoke.py` does), it reads
`BOBBIN_ENGINE_DIR` and `BOBBIN_GIS_PYTHON` instead.

### Scene (saved in the .blend)

The scene holds the **World project** folder: the folder with `world.json`, `source/` and `store/`.

**Check Project** validates world.json against the world-schema rules and checks the engine files, the native tools,
the runtime, the material library and the GIS Python. It reports each problem and writes the list to the
`WorldBuilder Project` text. **Check GIS Python** runs `python -I -c "import numpy, shapely"` in the background.
Blender's own Python (`sys.executable`) runs `revision.py`, which is pure Python plus numpy and the native tools.

## World panel

Reads `world.json` and shows:

* CRS, origin E/N, H0, chunk and cell size, and the world UUID;
* the active revision (`store/active`);
* `store/runtime_ack.json`: revision, state, time and reason;
* **Launch Engine** / **Stop Engine**. These start `BobbinMill --world <world> --log <world>/worldbuilder-engine.log [--data <engine>/data] [runtime arguments]` and track the process.

The panel caches file reads by mtime.

## Geo / Chunks

The panel lists `source/chunks/c_<i>_<j>/` with:

* the chunk.json `status`;
* the number of records locked in `source/overrides.json`;
* the number of `conflicts.json` entries;
* the placement count.

Click a chunk to select it.

**Generate Chunk (I, J)** and **Generate Adjacent N/E/S/W** run a background task:

1. `GIS_PYTHON -B <engine>/geo_worker/generate.py --world W --chunk I J [--offline]`
2. then `assemble.py --world W`

A `bpy.app.timers` callback (0.2 s) polls the task, so the UI thread is never blocked. **Cancel** terminates the
process. North is J+1 and east is I+1. The worker's refusal to overwrite a complete chunk is shown verbatim
("chunk (0,0) is complete; refusing to overwrite without --force"). The add-on never passes `--force`: regenerating a
completed chunk is labelled not available in V1.

**Load Chunk Into Scene** runs on the main thread, 4 assets per timer tick, and can be cancelled. For each asset:

* It imports the GLB once with Blender's glTF importer, which converts Y-up to Z-up, and keeps only the mesh datablock.
* All placements of the same asset (for example the shared tree) link that one mesh.
* Each placement becomes an object with `matrix_world` set from the manifest `position_m`, `rotation_xyzw` and
  `scale`, in the authoring frame (+X east, +Y north, +Z up).
* Objects go into a collection `chunk c_i_j` whose `bobbin_collection_id` equals assemble.py's chunk collection UUID.
* Library material slots map to one shared Blender material per library name.
* Asset settings (collision, LOD, cast shadow) come from the record.
* Spawn features become spawn empties.

Placements and assets already in the scene are skipped, not duplicated. Road and water features are not loaded: they
stay in the base manifest and cannot be edited in V1.

## Assets / Collections

* **Mark as Reusable Asset**: `ID.asset_mark()` plus a `bobbin-mill` tag. The asset then appears in Blender's Asset
  Browser.
* **Per-asset settings** (on the Mesh, because the mesh is the asset):
  * collision: mesh, convex, box or none;
  * LOD enable, ratios (strictly decreasing, in (0, 1), at most 7) and max error;
  * cast shadow;
  * streaming: cell or always. `always` is written as the source `streaming` field.
* **Assign Library Material** puts a starter-library material (`assets/starter_materials.json`) into the active slot.
  A Blender material maps to a library material through its `library` field or by name (`brick`, `brick.001`, ...).
  The manifest record is identical to `geo_worker/assemble.py`'s, and the textures are hard-linked or copied into
  `source/tex/<name>/`.
* A **custom PBR set** is a Principled BSDF fed by:
  * Image Texture nodes on Base Color, Roughness or Metallic, or a packed ORM image through Separate Color (G
    roughness, B metallic);
  * a tangent-space Normal Map node on Normal.

  Unlinked inputs give the constants. Images must be unpacked PNG or JPEG files. They are copied content-addressed to
  `source/worldbuilder/tex/`.
* **Validate Materials** checks that every used slot of every placement mesh maps to a library material or a valid
  set, and lists every problem.
* **Make World Collection** gives the active collection a UUID, so its membership is published.
* **Delete From World** records a tombstone and removes the object. The next delta publishes a `delete` operation.

## Interiors

| Operator | What it does |
|---|---|
| **Create Room Volume** | A cube empty, or one fitted to a selected mesh's bounds, bound to the active shell placement. |
| **Create Portal** | A 1 x 2 m quad. In the panel you set side A and side B (a room or outside), see, walk and the shell. |
| **Make Door** | The active mesh placement becomes a door. It gets a hinge empty child at its bounding-box minimum corner and is bound to the selected portal. In the panel you set open_deg and starts-open. |
| **Create Spawn** | Yaw comes from the object's +Y axis: 0 is north, and positive is counter-clockwise. |

Publishing writes `features.interiors` and `features.doors` like this:

* Room bounds and portal polygons are in the shell placement's local **runtime** frame: inverse world matrix
  (including scale), then (x, y, z) -> (x, z, -y). Room bounds are the axis-aligned bounds of the 8 transformed corners.
* `hinge_local_m` is in the door placement's local runtime frame.
* A portal's `door` comes from the door that names that portal.

The test reproduces `fixtures/golden/interior.json` exactly from Blender objects. **Validate Interiors** checks:

* UUIDs are valid and unique across interiors, rooms, portals and doors;
* the shell and door placements exist;
* there are at least 2 rooms and at least 1 portal;
* room min < max;
* each portal end is a room of its interior or `outside`, and the two ends differ;
* each polygon has 3..16 points and is planar to 1 cm;
* door-portal binding is consistent both ways;
* every room is reachable from outside.

**Export Interiors JSON** writes `source/worldbuilder/interiors.json` for inspection.

## Publishing

**Publish Collection** covers the objects of the chosen (or active) collection. **Publish All** covers the whole scene.

### On the main thread

1. Gather the scope. A mesh object with role NONE is a placement. A placement is refused when:
   * IDs are missing;
   * the identity check fails (copied placement, shared asset ID);
   * the data is linked or overridden;
   * the scale is non-uniform or negative.
2. Decide each unique mesh's GLB:
   * An imported chunk mesh whose fingerprint is unchanged reuses its source GLB.
   * A mesh whose fingerprint matches the WorldBuilder cache reuses its earlier export.
   * Otherwise the glTF exporter writes the mesh at the identity transform. A temporary object holds it, with the
     representative object's modifiers copied and applied. Exporter options: selected only, +Y up, normals,
     tangents, UVs, materials, no images, no animation, skins, morphs, cameras, lights or extras.

   The result is checked: one node, identity transform, every primitive has a material, no required extensions. It is
   stored content-addressed at `source/worldbuilder/meshes/<asset>/<sha>.glb`. The fingerprint covers positions,
   corners, polygons, material indices, smooth flags, UVs, corner normals, slot material names and the modifier
   settings. The asset's `materials` list follows the exported GLB's material order. Blender skips unused slots, so
   the list is read back from the GLB.
3. Write the manifest or packet:
   * **Full** writes `source/worldbuilder.manifest.json`, a version-2 manifest: the base `source/manifest.json` (from
     assemble.py, if present) overlaid with the scene. Unchanged placements keep the base record verbatim, within a
     tolerance of 1e-4 m / 1e-5. Collections are merged, and features such as roads and water pass through.
   * **Delta** writes `source/worldbuilder.delta.json`, a version-2 `transaction` packet with only the differences
     against the active index:
     * material and asset operations, only for records not already behind that revision;
     * `placement` operations for moved or new placements;
     * `collection` attach/detach;
     * `feature` operations for spawns, interiors and doors;
     * `delete` operations for tombstones.

   Both are checked against the bundled schema first.

   **Auto** mode uses Full when there is no version-3 active revision, or for Publish All when WorldBuilder has no
   record of the active revision's sources. Otherwise it uses Delta. Tombstones always need Delta. If nothing changed,
   the add-on reports "Nothing to publish" and writes no revision.

### In the background

The add-on runs:

```
sys.executable -E -s <engine>/tools/assetc/revision.py STORE <expected parent> --source|--delta FILE --progress --tools-dir T --cancel-file F [--cache-dir C]
```

It parses `asset` progress events into a progress bar.

### Exit codes

| Code | Meaning |
|---|---|
| 0 | Published. |
| 1 | Rejected (invalid input). |
| 2 | Usage error: an internal error. |
| 4 | Stale parent or the lock is busy: refresh and retry. |
| 5 | Cancelled. |
| 6 | Compile or IO failure. |

Every failure message says that the previous revision stays active. This is revision.py's guarantee, and the test
checks `store/active` for each case.

**Cancel** creates the cancel file. If the child has not exited 10 s later, the add-on terminates it, and kills it 5 s
after that.

After exit 0, `source/worldbuilder/state.json` records which source asset and material records produced the revision
(last 32 revisions) and the mesh fingerprint cache. The add-on then waits (non-blocking, up to the ack timeout) for
`store/runtime_ack.json` to name the new revision. The status shows one of:

* **active**: the runtime acknowledged and activated it;
* **rejected**: the runtime refused it, with its reason;
* **published (not acknowledged within N s)**: no engine is watching this world.

## Revisions and rollback

The Revisions panel follows `parent` from the active revision, or optionally lists every file in `store/revisions/`.
For each revision it shows the digest, version, time, parent and counts of assets, materials, placements and
collections. **Roll Back** runs `revision.py STORE <active> --rollback <digest>` in the background, then waits for the
runtime acknowledgement. Rollback only moves the pointer. Publishing after a rollback deltas against the rolled-back
revision.

## Diagnostics

**Run Diagnostics** writes to the panel and to the `WorldBuilder Diagnostics` text. It reports:

* missing IDs;
* starter identity errors: copied placement, shared asset UUID, distinct-UUID rule;
* linked or overridden data;
* non-uniform or negative placement scale;
* placements in several world collections;
* differing modifier stacks on one mesh;
* every material problem;
* duplicated feature, door or interior IDs (copied objects);
* objects beyond ±2e9 m;
* placements outside the world bounds plus `buffer_m`. The bounds are the generated chunks' `bounds_bng`, else the
  `geo.json` acquisition chunks. When neither exists, the check is skipped and the panel says so;
* portal-graph errors;
* pending deletions.

## Not available in V1

These are shown as labels in the "Not available in V1" panel, with no buttons:

* terrain sculpt, paint and grade;
* road, rail and water curve editing;
* navigation meshes and lane graphs;
* DDS profile and bake controls;
* collision and LOD preview overlays;
* spawn-at-cursor in the engine;
* chunk lock/unlock editing (edit `source/overrides.json`);
* regenerating a complete chunk (`--force`).

## Tests

| Command | What it covers |
|---|---|
| `python3 -B -m unittest tests.test_worldbuilder -v` | 30 tests of the pure services. They check against geo_worker's ID derivation, `assetc.compile_placement`, castlefield's assembled material records and collection IDs, and the golden interior. Placement-only deltas, collection moves, tombstones, state, job cancellation and termination, schema pre-flight. |
| `blender --background --factory-startup --python-exit-code 1 --python tests/blender_smoke.py` | Starter identity lifecycle (unchanged test). |
| `BLENDER_USER_CONFIG=... BLENDER_USER_SCRIPTS=... BLENDER_USER_EXTENSIONS=... blender --background --factory-startup --python-exit-code 1 --python tests/blender_worldbuilder.py -- --zip dist/WorldBuilder_V1.0.zip [--runtime] [--castlefield]` | Installs the ZIP into the isolated profile and runs the full flow in `tests/blender_worldbuilder.py` (described in its docstring). |
| `python3 scripts/package_worldbuilder.py --blender /path/to/blender` | `extension build`, then `extension validate`, a layout check and the SHA-256. Without `--blender`, a zipfile fallback writes the same layout. |

## Limitations

* **Change detection.** A delta skips an asset only when WorldBuilder recorded the exact source record behind the
  active revision. Otherwise, for example after a command-line publish, the add-on sends an `asset` operation and
  relies on the compiler cache, which produces identical digests and no new objects; the castlefield test checks
  this. Modifier-parameter edits are detected through RNA values; driver or animation-driven changes are not.
* **Placement transforms.** Blender stores them in float32, and they are compared with tolerances of 1e-4 m and
  1e-5 per quaternion component. Hinge and portal coordinates carry float32 inversion noise of about 2e-6 m.
* **Asset settings** are per mesh (asset), not per object. Objects sharing a mesh share collision, LOD, shadow and
  streaming.
* **Materials.**
  * Only one material record per Blender material.
  * Alpha and surface for custom materials come from the panel, not from the shader.
  * Texture wrap and quality settings are those of `bobbin_texc` (see TOOLS_V1.md).
  * Library materials missing from the engine fall back to geo_worker's constant colours.
* **Features.** Road, water and vehicle features cannot be edited in Blender. They pass through from the base
  manifest in full snapshots, and deltas never touch them.
* **Deletions.** Deleting a whole interior or door requires removing its objects and publishing a full snapshot, which
  revision.py refuses for published IDs. V1 tombstones cover placements and spawns only.
* **Untested.** Windows, macOS, interactive UI, and an engine shipped in `bin/` (the runtime discovery for that layout
  is implemented, but only the build-tree layout was exercised).
