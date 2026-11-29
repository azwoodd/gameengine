# Engine architecture

engine owns process lifetime, fixed ticks and telemetry. world resolves immutable revisions and submits resource tickets. renderer owns all device objects and retires them on completed fences. physics owns Jolt and collision readiness. gameplay submits commands and receives snapshots. No module calls back into Blender, GDAL or the compiler. A ticket carries revision, generation and resource class. A late completion must check all three before installation.

## Research basis

The following design notes come from physical page 9 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

The repository should enforce dependency direction, not simply divide files into folders. Each subsystem has a
narrow public interface and owns its resources. No circular imports or direct Blender dependency in the
runtime. The lead Claude agent owns interfaces and merges; specialists own implementation directories.

 Module                      Owns                                         May depend on
 core                        IDs, logging, jobs, clocks, allocators,      Standard library/platform
                             errors
 platform                    Window/input, files, process helpers         core, SDL
 formats                     Schemas, validation, binary reader           core
 assets                      Registry, references, residency, loaders     core, formats, platform
 renderer                    Device, passes, render handles, uploads      core, assets API, Diligent
 world                       Spatial index, cells, collections, portals   core, formats, assets API
 physics                     Jolt world, queries, shape ownership         core, assets API, world contract
 gameplay                    Possession, characters, vehicle              core, world/physics/input interfaces
                             definitions
 animation/audio/nav         Specialised runtime services                 core, assets, documented interfaces
 tools                       Compiler, geo worker, Blender                formats; no runtime ownership
                             integration
 app                         Composition, lifecycle, main loop            Public APIs of above

Shared contracts for implementation
AssetHandle = stable ID + generation; WorldPosition = double-precision metres; LocalTransform = local
position, quaternion, scale; CellKey = signed grid coordinates; RevisionID = immutable publish version. Resource
loaders expose request/release/status, not raw lifetime ownership. World provides streaming demand and
active snapshots; renderer never mutates gameplay state. Physics exposes queries and controlled commands
applied on simulation boundaries. Gameplay uses the same possession API for players, AI and future passenger
systems.

Runtime scheduling
Main thread processes platform events and gameplay decisions; fixed-step simulation updates physics and
publishes snapshots; rendering interpolates snapshots; I/O workers decode data and submit bounded
completion queues. Initial implementation may be single-threaded for game/render orchestration plus bounded
background workers. Do not prematurely implement a complex job graph or split all systems across threads.
Explicitly document which thread owns each API, how shutdown joins workers, how resource destruction waits
for GPU completion and how exceptions/errors propagate.

Test before expanding
A headless core test target should exercise world IDs, coordinate conversions, package parsing, collection
ownership, streaming state machines and revision handling without a graphics device. A separate graphical
smoke target proves actual rendering. Do not use mocks as evidence of GPU capability. The engine should start
and exit repeatedly without leak growth; invalid assets are rejected with useful errors, not undefined behaviour.
