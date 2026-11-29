# Cell streaming

For each (revision, cell, resource class), progress through absent, queued, reading, prepared, resident and retiring. Cancel obsolete queued work and discard stale completions by generation. Apply bounded per-frame upload bytes, max pending IO and an independent collision horizon based on speed and braking distance. Clamp movement at the last supported surface when collision misses its deadline. A spanning bridge owns one placement. Other cells index that ID. Release only after all cell pins, physics readers and GPU fences complete.

## Research basis

The following design notes come from physical page 8 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

 Level                             Role
 World                             Full city, geographic origin, versions and asset registry
 Region                            High-level management and spatial index
 Development chunk                 250 x 250 m editable Blender file; configurable
 Runtime cell                      125 x 125 m default; four per development chunk
 HLOD group                        500 m district proxy; later extension
 Skyline group                     1 km+ representation; later extension

Every cell contains independently streamable references to terrain, roads, buildings, props, collision, navigation
and interiors. No monolithic mesh or giant in-memory city. Shared assets are resolved once. A bridge or building
crossing a cell boundary gets one canonical instance ID and overlap references in all relevant cells. Keep it
loaded until the last valid requirement is released.

Predictive scheduling and activation
Velocity, camera direction, destination, height, available RAM/VRAM and storage throughput inform a
prioritised request queue. A pedestrian needs a smaller predictive envelope than a fast vehicle or aircraft. At
250 mph, travel is approximately 112 m/s; a five-second lookahead covers ~559 m before additional safety
margin. Priority: ready collision and terrain -> essential visible geometry -> interactive objects -> texture/mesh
upgrades -> interior contents -> decorations. For missing collision, use safe coarse fallback or stop movement at
the valid boundary; never allow the player to fall into an unloaded void.
Requested -> queued -> reading -> decoding -> uploading -> resident -> evictable -> unloaded. Add cancelled
and failed states; generation tokens discard obsolete completions. Workers only produce owned immutable
payloads; designated threads integrate render and physics changes. Separate readiness flags for visual, collision,
navigation and simulation data. Unload through safe physics boundaries and GPU completion. Do not rely on
render visibility alone to deactivate physics.

Large-world precision
Source CRS is British National Grid EPSG:27700; record vertical datum and transformations. World positions
use double-precision metres relative to a fixed project origin. Blender objects and compiled meshes use local
chunk coordinates. Rendering uses camera-relative floats. Use Jolt large-world mode or a verified rebasing
strategy; test the choice, memory overhead and interactions with navigation. Define explicit Blender Z-up ->
runtime right-handed Y-up axis mapping, handedness, winding, normals/tangents and unit conversion;
round-trip landmarks and rotations. Do not feed large absolute map coordinates into float GPU transforms.

File I/O and terrain
Use bounded asynchronous reads and independently compressed blocks (Zstandard candidate); do not
decompress an entire city archive to access a cell. Use adaptive detailed meshes near infrastructure, optional
simplified heightfields far away; preserve shared terrain vertices and stitch LOD boundaries. Explicit meshes for
tunnels, bridges, cliff overhangs and retaining walls. [9,10,20-22]
