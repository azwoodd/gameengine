# Architecture decisions

| ADR | Context and alternative | Decision and status | Consequence | Evidence required |
|---|---|---|---|---|
| 001 | Page 64 supersedes the ten-stage catalogue and expanded gameplay ambitions. | Adopt G0–G7 and the single two-chunk playable slice. Accepted. | Route, car and interior drive the integration order. | Eight gate reports. |
| 002 | A second maintained renderer adds QA cost before measuring either one. | Compare D3D11/D3D12 once on identical workloads. Selection open at G0. | One V1 primary. Record the losing backend and evidence. | Captures, adapter, cold/warm timings, VRAM, stalls. |
| 003 | OBJ names and content hashes both change under normal edits. | Stable authored UUID, typed generated source identity, SHA-256 for compiled bytes. Accepted for starter. | Transform edits keep shared meshes. | Duplicate, rename, move and republish fixture. |
| 004 | Cell definitions and Blender collections serve different operations. | Single canonical owner and spatial overlap references. Accepted. | Large features stay interactive across tile boundaries. | Span a boundary and unload in either order. |
| 005 | Custom packed databases add complexity at unknown IO scale. | Individual indexed OWPK payloads first. Proposed for G1 freeze. | Separate payload digests and atomic revision pointer. | Independent readers, corruption, many-file IO trace. |
| 006 | Linking GIS into the runtime or Blender risks ABI conflicts and pressure. | Local bounded worker, file protocol, native Blender Asset Browser. Accepted. | Offline reruns and separate deployable tools. | Clean Blender profile, geographic provenance and seams. |
| 007 | Different tile datums cause steps across shared edges. | One project H0 chosen after real raster validation. Open at G4. | Grid metadata supports pending datum, actual elevation publish must reject null. | Real DTM and DSM reports. |
| 008 | Unbounded build trees exhausted this machine previously. | Windows Job Object, mutex, headroom preflight and 2 compiler workers. Accepted, verify on target. | Refuse work if limits cannot be installed. | Child cleanup, timeout and aggregate cap tests. |
