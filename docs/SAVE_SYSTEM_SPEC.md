# Save slots and recovery

A versioned delta identifies its world and authored revision, player and spawn, world-space pose, game clock, user settings and overrides keyed by authored UUID. Write a new file beside the slot, validate it and replace the slot while retaining the previous complete save. Validate the world/revision and schema before applying any changes. On incompatible IDs preserve the slot and report unresolved overrides. Future Lua actions queue the same typed commands as player input. Future authoritative servers can replay these commands against snapshots.

## Research basis

The following design notes come from physical page 60 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

The authored world is immutable at runtime. Save games record only differences from the published world, rather
than copying every building, texture or prop into the save. Stable IDs from v0.3 are the link between an authored
placement and its persistent changes.

 Record                         Suggested fields

 Save header                    schema_version, world_id, base_revision, game_build, timestamps, seed, content manifest hash.

 Player                         Persistent ID, global double-precision position, orientation, movement mode, health, inventory,
                                occupied vehicle and seat.

 Entity delta                   Stable instance ID, component type, versioned state, modified tick. Doors, lights, moved props
                                and similar state.

 Created entities               New UUID, asset ID, transform, physics/gameplay state; explicit lifetime.

 Deleted entities               Tombstone for removed authored object, with source revision.

 Environment                    Game clock, weather state, transition progress and wetness parameters.

 Configuration                  Separate user settings file: controls, graphics profile, audio, accessibility; not embedded in world
                                packages.

Storage and consistency
SQLite is a practical local persistence candidate. Use one bounded writer and transactional saves; read/commit
state at a consistent simulation tick. Autosave asynchronously from a bounded snapshot. WAL can allow
concurrent reads, but use the documented backup API or clean close/checkpoint, not a naive copy of an active
database. Keep a previous known-good save, schema migration tests and corruption handling. Publishing a new
world revision does not silently rewrite player state; missing IDs become explicit orphans and are handled through
migration/fallback.

V1 requirements and tests
At least a basic save/reload for player spawn, one door state, game time and user settings once the playable prototype exists. Test
missing/corrupt saves, interrupted commit, incompatible world revision, deleting a placed asset, and restore after
leaving/re-entering a cell. No permanent simulation of every pedestrian. A transient vehicle may be discarded according to explicit
persistence rules.
Executed SQLite Python fixture: rollback retained the previous door state; online backup reproduced the committed new state.
These two checks do not establish crash/power-loss durability in the eventual Windows game.
