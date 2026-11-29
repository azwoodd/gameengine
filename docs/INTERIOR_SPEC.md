# Fictional warehouse rooms

An exterior sentinel and two room UUIDs form the graph. Each edge has a planar opening polygon, endpoints, visibility and traversal flags and an optional door UUID. A closed opaque door disables sight across that edge. A window admits light and sight with traversal disabled. Iterate (room, clipped frustum) with dominance checks. When depth/work is exhausted, conservatively include unresolved rooms. Never destroy collision or persistent door state because a room was culled.

## Research basis

The following design notes come from physical page 43 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

Authoring collections remain independently editable even if the runtime subdivides them into spatial cells.
Collection membership is not ownership of mesh payloads. A stable placement owns one world instance, while
spatial cells and authoring collections reference it. Deleting a collection requires an explicit choice to remove
placements or move them to another collection.

Interior definition
 Record                       Minimum V1 content

 Interior                     ID, exterior shell reference, transform, world bounds, room IDs and portal IDs.

 Room                         ID, one or more convex local volumes, geometry/placement references, optional lighting
                              and audio profile.

 Portal                       ID, room_a, room_b (or EXTERIOR), ordered convex aperture vertices, visibility flag,
                              traversal flag, optional door placement and state.

 Door                         Stable placement, hinge transform, open range, state, collision profile, interaction and
                              associated portal.

 Entry marker                 Local transform and clearance; optional navigation link. Separate movement validity from
                              visibility.

Visibility algorithm and streaming rules
Find the camera room using local volumes; classify uncertain/boundary cases conservatively. Starting with the
camera frustum, traverse portals that intersect the current clipped visibility region, clip the frustum through each
visible aperture, then render candidate room geometry. Preserve multiple routes to a room: a single global visited
flag can incorrectly hide rooms visible through a second opening. Bound depth/work and fall back to conservative
visibility rather than hiding valid geometry. Windows can be visible but non-traversable; door state must
correspond to the actual opening, not merely an interaction boolean.
Streaming preloads candidate adjacent rooms before entry. Rendering culling does not imply collision unloading,
removal of occupants or cancellation of sound. Keep collision pinned while a character can reach it. Use separate
collision, gameplay, audio and visibility budgets. Exterior view through windows and interior view back outside
require an explicit exterior connection.

Golden fixture G02
Fictional warehouse, not a real floor plan: rooms A and B (each 4 x 4 x 3 m), exterior door, internal door,
non-traversable exterior window. Add a loop with a third room for recursion testing. Verify closed door blocks its
aperture, open door restores view, window permits view but not passage, room boundary transition never loses
collision, and two paths can expose different portions of a room. Test multi-floor and cross-cell ownership
separately. No portal rendering or Blender UI has been built yet.
