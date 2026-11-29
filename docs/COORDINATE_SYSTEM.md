# Positions, rotations and ownership

Manifest positions and quaternions use Blender local axes. Geometry in the GLB is already converted by the exporter. assetc applies B(x,y,z)=(x,z,-y) only to placement data. Inverse B⁻¹(x,y,z)=(x,-z,y). For a unit quaternion apply B to the vector component and preserve w, equivalent to B R B⁻¹. Runtime ownership uses floor(x / cell_m), floor(-z / cell_m). Store doubles until cell-relative subtraction. Seam samples use absolute integer grid keys, including the on-boundary vertices shared by both meshes.

## Research basis

The following design notes come from physical page 40 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

Use metres and right-handed Y-up coordinates throughout runtime interfaces. For British National Grid, define +X
east, +Y up, -Z north. Blender editing is X east, Y north, Z up. glTF already defines a right-handed Y-up convention
and XYZW quaternions [74]. Export conversion must occur exactly once; convert rotation by basis conjugation,
not component guessing.

  Runtime position = (E - E0, H - H0, -(N - N0))
  Blender local (x, y, z) -> runtime (x, z, -y)
  cell_e = floor((E - E0) / 125)
  cell_n = floor((N - N0) / 125)
  Bounds: [min, max) except explicit shared seam vertices

Retain global doubles for the project and cell origins; use local float vertex positions. H0 is a documented vertical
reference, not an arbitrary zero assigned per tile. Use the project-wide vertical datum; do not flatten elevations
individually. Non-uniform scale and mirrored transforms require explicit compiler handling; V1 can bake them into
unique mesh assets. Negative cell coordinates use floor, never integer truncation.

Golden fixture G01: one unique asset, two placements
  {"schema_major":1,"cell":[0,0],"placements":[
     {"id":"p1","asset":"lamp","position_m":[10,2,-20],
      "rotation_xyzw":[0,0,0,1],"scale":1},
     {"id":"p2","asset":"lamp","position_m":[30,2,-20],
      "rotation_xyzw":[0,0,0,1],"scale":1}
  ]}

Illustrative reduced JSON, not the complete production schema. In the actual fixture use real stable UUIDs, one
textured asymmetric mesh with a labelled front face, a known material and collision shape, two placements, and
two cells sharing a seam. Add a fictional two-room interior and door in a separate fixture. Expected outputs
include mesh count = 1, placement count = 2, unchanged IDs on transform-only republish, correct orientation and
metre-scale dimensions.

Executed research checks
 Local Python-only check                     Result

 Reduced JSON Schema + semantic              Valid manifest accepted; zero scale, missing asset, non-unit quaternion and
 validator                                   duplicate ID rejected. 5 cases.

 Signed cell boundaries                      -125.01 -> -2; -125 -> -1; -0.01 -> -1; 0 -> 0; 124.999 -> 0; 125 -> 1. 6 cases.

 Binary envelope (next page)                 Valid payload accepted; short header, truncated payload, changed digest and
                                             unsupported major rejected. 5 cases.

16 illustrative assertions passed. These were small Python research checks, not Blender exports, C++ tests, graphics tests or
engine implementation. Production schemas, matrix round-trip, collision, and actual GLB validation remain untested.

## v0.2 supported extent

Global project coordinates are binary64 metres in the inclusive interval ±2,000,000,000. This retains the billion-metre regression fixture and allows worldwide expansion. Cells span 1–10,000 m inclusive. Mathematical floor produces a signed 32-bit key; prospective serialized cell pairs use little-endian int32 east then north. GEO1 contains local float32 vertices only. The worker requires integral chunk/cell ratios and constrains its buffered window to the same project extent. Blender placement producers must validate against the source schema before publishing. H0 may be null for grid planning only. A real-data publisher must require a validated fixed datum.
