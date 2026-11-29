# WorldBuilder

The starter panel reports the current selection and assigns shared mesh and unique placement IDs. Publication controls arrive when their transactions exist. Keep native Asset Browser catalogues, link or append the same asset, and use local editable overrides. All bpy access occurs on the main thread. Submit heavy work to a guarded child, poll bounded progress using application timers, and release timers and handlers on unregister. Test install, enable, disable and re-enable in clean 4.5 LTS and 5.3 profiles.

## Research basis

The following design notes come from physical page 13 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

Blender is the primary world creation application, not the game's runtime. Reuse native Collections, linked mesh
data, Asset Browser, collection instances, Geometry Nodes, curves, modifiers, armatures, empties and evaluated
geometry. The add-on defines engine metadata and orchestrates tools. Target the user's installed Blender
version after verification; Blender 5.x and earlier versions must not be assumed API-compatible. Existing
TerrainFlow and AssetForge remain untouched.

 Panel                             Designer workflow
 Project                           Create/open world, origin, paths, profiles, engine executable
 Geo / chunks                      Search or coordinates, preview bounds, select layers, generate neighbour, load
                                   reference, lock
 Terrain / roads                   Sculpt, paint, grade, road curves, junctions, rail, water, seams
 Architecture                      Templates, material palettes, generated building edit, Make Unique
 Assets / collections              Browse, instance, replace, create collection, calculate bounds
 Interior                          Create interior/room/portal, assign props, visibility and collision overlay
 Materials                         Engine-compatible shaders, DDS profiles, texture budget and bake
 Collision / LOD                   Auto/custom/none, asset category, preview and overrides
 Navigation                        Pedestrian meshes and traffic lane graph, manual fixes
 Publish / test                    Selection, collection, chunk, full build, rollback, spawn and engine launch
 Diagnostics                       Validation, source attribution, status, performance and expensive assets

Non-destructive editing
Source data immutable; generated objects stable IDs, seeds, source refs and generator version; manual
overrides and additions independent. Record explicit user locks and deletions (tombstones) so regeneration
does not resurrect removed items. Regenerate untouched items or selected items only; show diff, conflicts,
affected cells and explicit confirmation for destructive operations. A generated object crossing chunks has one
owner; reference-only neighbors are read-only by default. A manually modified boundary needs shared seam
override or conflict resolution, not automatic modification of a completed chunk.

Heavy work outside Blender
Blender's Python API is not thread-safe. External worker processes perform geo processing, texture conversion
and geometry compilation. Application timers poll status; Blender data access stays on the main thread. Use
cancellation, bounded logs, progress/error status and atomic staging. A failed operation must not corrupt .blend
files or active world. Engine can use an editing FPS cap. Validate .blend compatibility, installation,
registration/unregistration and repeated operations in a clean Blender profile. [37-39]

## Starter v0.2 identity operations

Asset UUIDs live on Blender Mesh datablocks. One Mesh can be shared by any number of Objects, each with its own placement UUID. Assign Missing IDs checks selected objects against all mesh and placement owners, then fills missing values. Renaming and editing an existing mesh retain its UUID. An edit that changes compiled geometry changes the payload digest.

Blender object duplication copies custom properties. If it produces duplicate placement UUIDs, select only the intended copy and choose **Identify Copied Placement**. The operator assigns a fresh placement UUID on that object. **Make Unique** forks its mesh with a new asset UUID and keeps its placement UUID. When an independent, single-user Mesh copy already carries the original's asset UUID, Make Unique rekeys that selected mesh directly. Ambiguous multi-user conflicts require explicit author repair. Linked or library-override datablocks are reported without writes. Source library edits remain the owner's responsibility. See tests/blender_smoke.py for isolated rename, repeat-assignment, copied mesh, save/reopen and linked data checks.
