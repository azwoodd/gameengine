# GEO1 fixture import profile

The product of this importer is an indexed triangle shape. Blender placement conversion happens separately. A successful import guarantees only vertex positions and indexed topology. Inspect and compile label their JSON output with this profile.

| Input | Rule |
|---|---|
| GLB 2 container | One JSON chunk and one embedded BIN chunk, declared size, padded and bounded. No external buffer or image. |
| Scene graph | Exactly one scene with one reachable identity mesh node, one mesh, one triangle-list primitive. Explicit TRS/matrices, hierarchies, cameras, instancing and extra scenes are rejected. |
| Deformation | Reject morph targets/weights, skins, animation, sparse position/index accessors, compressed data and extension semantics. |
| Vertices | FLOAT VEC3 positions, bounded accessor/view ranges with aligned offsets and legal explicit strides. |
| Indices | Unsigned 8-, 16- or 32-bit tightly packed integers, checked against vertex count. |
| Shading | NORMAL, TANGENT, TEXCOORD_0/1, COLOR_0, embedded textures and an in-range material selection may accompany positions. Their bytes do not enter GEO1. Full shaded export, including materials and validated shading attributes, is a G1 deliverable. Unknown vertex semantics fail. |
| Metadata | Names, author extras, generator and copyright have no geometry semantics and may be present. |

No axis flip occurs during mesh ingestion. The recorded Blender smoke exports Y-up positions and independently loads the compiled GEO1 in C++. Future cgltf integration needs matching fixtures before expanding this contract.
