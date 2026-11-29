# Playable slice

Keep a stable player UUID across possession transitions. Fixed-step at 60 Hz with bounded catch-up and interpolated render snapshots. Validate seat and nearby collision before switching control, preserve character state during driving and test exit candidates before release. Surface swimming requires a water volume and a reachable bank or ladder. Use one Jolt world. Save before and after transfer, then reload and traverse the same door, stairs and slope with both input devices.

## Research basis

The following design notes come from physical page 70 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

V1 is a working engineering vertical slice rather than a complete GTA-like game. The earlier full movement and
transport catalogue is the long-term vision, not a requirement for the first Claude run.

 Must ship (G1–G6)                   Acceptance definition

 Runtime and renderer                Standalone executable; lit PBR meshes, shared props, LOD choice, bounded streaming, free
                                     camera, terrain collision, debug telemetry. Basic day lighting and canal water; overcast/night
                                     preview if stable.

 WorldBuilder                        Installable separate Blender extension; select origin, generate/edit chunk and neighbour,
                                     preserve overrides; basic roads, buildings, water and material assignment; collections,
                                     collision, LOD/texture compilation, direct publish and rollback.

 Interior                            One fictional accessible multi-room building, shell, room volumes, door and window portals;
                                     no loading screen; closed door affects visibility without deleting collision/persistent state;
                                     conservative fallback for unknown room.

 Character                           Third-person walk, run, jump, basic animation blending, slopes/stairs, falling and landing,
                                     keyboard/mouse and gamepad; camera collision. Jolt CharacterVirtual baseline, fixed
                                     simulation timestep with bounded catch-up.

 Car and water                       One drivable four-wheel car, configurable handling, seat/door entry and exit; basic surface
                                     swimming and return to land via marked exit. No polished ragdoll or realistic full vehicle
                                     damage required.

 Persistence                         Basic player spawn/position, one door state, game time and user settings save/reload,
                                     transactional or atomic safe save and rollback. Explicit incompatibility handling.

Stretch / future
Stretch: motorboat, motorbike, basic pedestrians and traffic, richer spatial audio, simple Lua bindings, expanded
weather and interior lighting. Only after mandatory gates are working. Deferred: bicycles with full physical rider
simulation, helicopters/planes, advanced motion matching and active ragdolls, mass city traffic, train/Underground
networks, complex LiDAR roof reconstruction, multiplayer, combat, missions and public mod ecosystem.
Keep possession, commands, stable entity IDs, fixed physics and data-driven transport definitions extensible. Do not implement
speculative networking, a full editor or a second engine to claim readiness. Future vehicles can use Jolt forces; research references
remain available in earlier chapters.
