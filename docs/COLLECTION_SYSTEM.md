# Collections and shared instances

Give a copied placement a new UUID and retain its shared asset UUID. Make Unique forks the definition. Compile grouping independent of residency. Union transformed asset AABBs for indexing but choose one owner by pivot. Per-cell overlap lists refer to the owner ID. The fixture checks a transform-only change against identical compiled mesh bytes.

## Research basis

The following design notes come from physical page 14 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

Our format separation takes conceptual inspiration from GTA asset placement and archetypes, not Rockstar's
binary formats. A World Collection contains placements; an Asset Definition describes reusable model, material,
LOD, collision and gameplay metadata. A collection is a logical authoring group, not necessarily a streaming unit
or a single combined mesh.

 Concept                                    Runtime representation
 World collection (YMAP-like)               Stable ID, bounds, hierarchy, flags, revision, placement records
 Asset definition (YTYP-like)               Asset ID, mesh/material/collision dependencies, bounds, type,
                                            metadata
 Mesh / mesh group                          One or multiple reusable optimized meshes and LODs
 Texture library                            Shared DDS resources; content-based deduplication
 Collision asset                            Separate primitive, convex or static mesh shape
 Interior definition                        Room/portal graph, shell and interior placements
 Navigation / routes                        Tile navmesh and lane graph data
 Dynamic asset                              Articulated vehicle, skeleton and interaction markers

Collection types: static, instanced, interactive, dynamic, interior, conditional and HLOD proxy. Conditions can
represent season, time, construction, events or gameplay flags; V1 only needs static/instanced and basic
interactive/interior. Compiler computes world and local bounds, partitions placements into runtime cells,
preserves canonical IDs and records dependency revisions. Each collection can publish independently. Large
objects may be indexed into multiple cells without duplicating their instance or collision bodies.

Memory principle
For illustration, 10,000 instances of a 1 MiB asset would require ~9.77 GiB if the payload were fully duplicated.
One shared asset plus 10,000 hypothetical 64-byte placement records is about 1.61 MiB, excluding instance
buffers, collision, registry and driver costs. This is not a total memory measurement. Static props should not all
become EnTT entities. Use dense placement buffers; create full entities for interactive objects or simulation
promotion. Instancing groups by compatible mesh/material/LOD; unique material variants should not cause
unnecessary texture duplication.

Artist controls
Create collection, add selected objects, set streaming/collision policy, edit placement, globally replace asset,
Make Unique, copy collection, compute bounds, validate, publish selection or collection, test in engine. Maintain
asset IDs separately from display names and filenames. Renames do not create new IDs. Duplicating a Blender
object creates a new placement ID but may retain the asset ID. Linked assets and collection instances should
preserve shared references through the exporter, not be baked into thousands of separate meshes.

In starter v0.2, each independently copied mesh needs an independent canonical UUID; a Blender Object sharing the original Mesh keeps the same asset UUID. See BLENDER_ADDON_SPEC.md for copy resolution. ASSET_PIPELINE.md defines the bounded collection membership packet and its explicit detach and delete operations. The runtime index remains independent of Blender collection names.
