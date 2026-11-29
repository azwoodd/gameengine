# Open implementation work

| Area | Demonstrated | Open before promotion |
|---|---|---|
| Toolchain | Native Windows x64 compiler and CTest, bounded job self-test | Test a supported Windows 10 installation, clean reproducible third-party pins and upstream samples. Measure DX11 against DX12. |
| Geometry | Synthetic GLB, real Blender GLB, position/index-only GEO1, SHA-256 integrity | Normals, tangent frames, UVs, materials, skinned meshes, actual LOD selection and independent Jolt collision cooking. The reader accepts a narrow one-node fixture profile. |
| Materials | Actual BC5/BC7 DDS files, mip/layout and CPU pixel checks | Shader sampling, normal convention, coverage preservation and visual judgement on real materials under matched lighting. |
| Placement | Coordinate conversion, signed half-open cells, shared mesh and stable fixture IDs | Full authoring metadata, native runtime placement ingestion, intersecting-cell indexing, persistent collision and rendering. |
| Publishing | Windows single-writer expected-parent selection, immutable content, transform reuse and rollback in a private development store | Runtime prepare/activate, GPU fences, durable power-loss trials, cancellation UI, verified reparse resistance under concurrent filesystem mutation and garbage collection. Never ingest a concurrently writable third-party staging tree. |
| Extension | ID operator, panel, real exporter smoke and 5.3 packaging | Test 4.5 LTS; add integrated publishing, native asset catalogue editing, rooms, portals and road tools. |
| Castlefield | EPSG:27700 grid windows for adjacent tiles and recorded official indices | Actual GIS files, data licences, vertical datum, measured coverage, seams, heights, roads and locked edits. |
| Performance/gameplay | Acceptance routes, measurement schema and budgets | Rendered FPS, GPU timing, 8 GiB minimum-spec testing, character, car, swim, interior and save runtime. |
| Source/art | Candidate and rights registers, 41 material pages and 7 selections | Per-download licences, exact free character/clip inventory, file hashes, physical scale and redistribution checks. |
