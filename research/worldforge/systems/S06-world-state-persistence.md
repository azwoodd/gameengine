# S6 — World state and persistence

Status: Proposed. Detailed now; store v0 in M1a, runtime integration in M1b, felling/clearing records in M4.

## Purpose and what the player experiences

Whatever the player changes (a dug hole, a felled tree, a cleared field, a building, a road) is still there after walking away, reloading, quitting, crashing or updating the game. Nothing they made is ever silently removed by regeneration.

## First-demo scope vs later

- **M1a:** store v0: meta, version pins, operation log, materialised terrain field edits, crash-safe commit, replay and state hash.
- **M1b:** runtime edit → store → affected tiles regenerate; autosave; restart.
- **M4:** instance edits (felled trees), clearing layer, owned entities (stumps, logs), game clock.
- **M5/M6:** buildings and network entities.
- **Later:** NPC-owned entities, snapshots/compaction at scale, generator-upgrade tooling.

## Data model

Two SQLite files per playthrough. Records are authoritative; everything else is cache.

**World template (`template.db`, read-only during play):** L1 references (bake digests), L3 initial-civilisation entities, generator pins, addressing constants, world seed.

**Save (`save.db`):** references the template digest; holds L4.

| Table | Columns (v0) | Notes |
|---|---|---|
| `meta` | key, value | schema version, addressing v1, template digest, world seed, created, last clean shutdown |
| `pins` | generator, major, minor | Natural generators in use; changed only by explicit upgrade |
| `ops` | seq (PK), uuid, type, tile_key, params (JSON), actor, game_time, gen_versions, crc32 | Append-only. Audit, replay tests and undo |
| `field_edits` | tile_key, layer, epoch, blob | Materialised per-tile rasters: `terrain` int16 cm deltas (129 × 129), `clearing` (M4), `paint` (later). Compressed |
| `instance_edits` | site_id (PK), kind, game_time, op_seq | felled, harvested, mined, moved (M4) |
| `entities` | uuid (PK, v7), type, schema_ver, anchor_tile, ecef_x/y/z, rot, params (JSON), owner, condition, stage, created_by, gen_versions | Buildings, network nodes/segments, stumps, placed objects |
| `entity_tiles` | tile_key, uuid | Spatial index: every chunk tile an entity overlaps. Replaces an R-tree (R-trees do not suit spherical coordinates) |
| `player` | id, anchor/pos, inventory (later), stats (later) | WorldForge player record; the legacy `SaveGame` JSON stays for legacy worlds |

**Why materialised tables plus a log** (departure from "snapshot + replay" in the baseline): applying an operation updates the log and the materialised rows **in the same transaction**. Load time does not depend on history length, the log can be compacted, and replay remains available as a test oracle (replay from empty must equal the materialised state hash).

## Algorithms

- **Commit:** `BEGIN IMMEDIATE; INSERT op; UPSERT materialised rows; COMMIT`, WAL mode, `synchronous=FULL` for explicit saves and `NORMAL` for autosave batches (measured in M1b). Recovery is SQLite's own WAL recovery; the previous committed state survives a crash at any point.
- **State hash:** SHA-256 over materialised tables in primary-key order (canonical serialisation). Used by every persistence test.
- **Change propagation:** an op lists affected tiles (bounds + margin). Each affected tile's `epoch` increments. Caches are keyed by (tile, input digests, pinned versions, epoch). Regeneration runs on workers with request IDs; stale results are discarded (the `AssetManager` pattern).
- **Swap transaction (runtime):** new collision is installed before old collision is removed, and visuals swap after collision; old products stay until the new ones are ready. A tile is never without collision while the player is within the collision radius.
- **Generator upgrades:** pins keep old worlds reproducible. An upgrade is an explicit per-world operation run on a backup copy: natural layers regenerate; every instance edit whose site ID no longer exists becomes a **clearing-mask edit over its old footprint** (conservative: the area stays cleared) and is listed in a report. No nearest-site re-matching by default (the supplement flags it as ambiguous). Owned entities are never dropped; invalid parameters are flagged and kept.
- **Schema migration:** forward-only, numbered, each with fixture tests; the save is backed up before migrating.

## Integration points

- New `engine/forge/store/` (`WorldStore.hpp/.cpp`, `Ops.hpp`). Behind an interface so tests can use an in-memory store.
- Vendored SQLite amalgamation under `third_party/` (needs approval: D-03).
- M1b: an edit service called from gameplay input; `World`-side tile layer subscribes to tile epochs.
- `engine/gameplay/Save.*` is unchanged; legacy worlds keep their JSON saves.

## Persistence

This system *is* the persistence. Template digest mismatch on load is a hard, explained error (no silent load against a different template).

## Performance budget (proposed, measured in M1a/M1b)

- One brush op commit ≤ 5 ms on the main thread with `NORMAL` sync, or moved to a writer thread if not.
- Load of a 4 km² heavily edited save ≤ 1 s.
- Save size: ≤ 50 MB for 4 km² with 10,000 ops (target).

## Tests and measurable acceptance

- M1a: 1,000 random terrain ops → close → reopen → identical state hash; replay of the log from empty → identical hash; crash injected (child process killed) at 5 points in a commit → reopen yields the last committed hash, never a mix; template-mismatch refusal; schema v0 fixture.
- M1b: edit → restart → identical heights on affected tiles (hash); edit at a tile corner updates all 4 tiles; autosave during streaming never blocks a frame beyond budget.
- M4: felled tree stays felled after unload, reload, restart; minor generator bump keeps every edit; major bump on a copy produces the conversion report with counts.

## Manual assets

None.

## Dependencies

S18 (keys, anchors). Used by S2, S3, S7, S9, S10 and everything that edits.

## Risks

- SQLite write latency on the main thread → writer thread if measured too slow.
- Save growth from heavy terraforming → per-tile rasters are bounded (129 × 129 × 2 bytes before compression), so growth is bounded by touched tiles.
- Uncommitted gameplay state at a crash → autosave interval is a tunable; document what can be lost (at most one interval).

## M1a implementation notes and measurements (2026-12-11)

Implemented subset (`engine/forge/store/`, commits `af58a63`, `1f21a99`, `c10af48`): one SQLite file per save, schema v1 = `meta`, `pins`, `pin_history`, `ops`, `field_edits`. Not yet: `template.db`, entity tables, `entity_tiles` (they arrive with the first entity types, M4+, as migrations).

- One transaction per op (WAL, `synchronous=FULL`): op row, changed rasters, state hash and op count commit together.
- Op payloads: versioned binary (`terrain.brush` v1), doubles stored as exact bytes.
- State hash: sum of per-raster hashes mod 2^64 (order-independent, updated incrementally); checked against the rasters on every open.
- Migrations: `PRAGMA user_version`; each step in its own transaction after a `.pre-vN.bak` backup made with the SQLite backup API; a failed step rolls back and leaves the store at its old version; newer stores are refused.
- Generator pins: major mismatch, older minor or missing generator refused; newer minor accepted and recorded in `pin_history`. Unknown edit layers/formats are refused, never skipped.
- Backup/restore: backup API (consistent, includes WAL commits). Restore deletes the target's `-wal`/`-shm` before replacing the file.
- Hostile saves: `quick_check`, triggers/views/foreign keys disabled per connection, `DEFENSIVE` and `trusted_schema=OFF`, required columns must exist and be NOT NULL, text columns read null-safely.
- **Replay scope (decision T-14):** replay is bit-exact within one build. Brush weights use `tan`/`sqrt`, so another compiler could round a rare sample differently; the materialised rasters, not replay, are the truth that loads a save.

| Measurement (1,000 random brush ops, radius 4–40 m, 3 hotspots incl. a face edge and a cube corner) | Value |
|---|---|
| Commit latency mean / p95 / max | 34.6 / 44.2 / 226 ms (brush computation + fsync; not yet profiled) |
| Store file after close | 2,514,944 bytes (71 edited tiles, uncompressed int16 rasters) |
| Replay of 1,000 ops into an empty store | 42.5 s |
| Naive copy of the main file with 3 commits in the WAL | 20 of 23 ops recovered (backup API: 23 of 23) |

## Explicitly out of scope

Multiplayer, cloud saves, NPC simulation state, compaction tooling (until saves grow), save editing tools.
