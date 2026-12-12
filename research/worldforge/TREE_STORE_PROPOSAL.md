# Proposal: persisting trees in the WorldStore and EditJournal

Status: **proposal only**. Nothing here is wired. Claude Code wrote it on 2026-12-12 with checkpoint 3 of [CLAUDE_NONVISUAL_HANDOFF.md](CLAUDE_NONVISUAL_HANDOFF.md). The production WorldStore (schema 1), the EditJournal, live saves and the terrain journal are untouched. Adopting this needs the owner's decision, an ADR, fixtures and a migration, as CLAUDE.md requires for any incompatible change.

## What the test store proved

The test store is [TreeStore.hpp](../../tests/forge/TreeStore.hpp). It is compiled into `forge_tests` only and mirrors S6:
- one writer;
- versioned ops (`tree.contact`, `tree.fell`, `tree.settle`, `tree.gather`; binary v1 with exact doubles);
- each op row, the materialised rows it changes (`trees`, `actors`) and the committed state hash are written in one `BEGIN IMMEDIATE` transaction, with WAL and `synchronous=FULL`;
- the same connection hardening as the WorldStore (DEFENSIVE, untrusted schema, no triggers or views, `quick_check`).

Opening a store is checked in three ways, and all three must agree:
1. A full replay of the log, comparing the recorded hash after every op.
2. Decoding the materialised rows and running `TreeSim::load` validation on them: identity tuples, contacts against state, unique UUIDv7s, inventory capacity, and timber balance per site.
3. Comparing the result with the committed hash.

A crash at any of five points, before or after the commit, during felling or gathering, recovered to the complete previous or complete next state. A retry with the same swing and request ids preserved the balance. The evidence is in [CLAUDE_TREE_RESULTS.md](CLAUDE_TREE_RESULTS.md).

## Proposed integration

1. **WorldStore schema 2: an additive migration.** It follows the existing `builtin_migrations` pattern, with each migration in its own transaction.
   - Add `tree_sites(site INTEGER PRIMARY KEY NOT NULL, record BLOB NOT NULL)` and `tree_actors(actor INTEGER PRIMARY KEY NOT NULL, record BLOB NOT NULL)`. These carry the canonical `encode_record` and `encode_actor` bytes from `forge/gameplay/TreeInteraction.hpp`.
   - Add `ops.op_uuid BLOB`, nullable for existing brush rows and required for tree ops.
   - Pin `ecology.trees` 1.0 in `pins`. Record minor bumps in `pin_history`, as the test store records them in `upgrades`. A different generator major is refused, because natural-site keys include it.
   - Builds that know only schema 1 already refuse schema 2: `WorldStore::open` reports the store as "newer than this build supports". A new build opening a schema-1 world takes the existing `.pre-v2.bak` backup first, then migrates it forward.
2. **One op sequence for the world.**
   - Brush ops and tree ops share `ops.seq`, so replay order is total.
   - `state_after` becomes `hash_combine(terrain_edit_hash, tree_state_hash)`, with the tree part being `TreeSim::state_hash()`.
   - A terrain edit never moves a downed stem, because its rest pose is ECEF. A standing tree's root follows the edited triangle, as checkpoint 1 showed.
3. **EditJournal.**
   - Generalise the queue item from `BrushOp` to a variant of `BrushOp` and `TreeOp`.
   - The frame thread's `TreeSim` commit callback becomes `journal.submit(op) != 0`. "Accepted" then means queued, as for brushes, and a refused submit (queue full or journal failed) is a `commit_failed` event that changes nothing. The writer thread applies the same ops to its own `TreeSim` and must reproduce the frame thread's hash after every op, the same check brushes already have.
   - A gather therefore shows as Pending until it is durable. If the game crashes first, the pieces return to the stem on reload; they are neither duplicated nor lost.
4. **Write cost.**
   - On `D:` with `synchronous=FULL`, a commit took **34–40 ms per op** (320 ops), so tree ops must never commit on the frame thread.
   - The writer should group-commit each batch it wakes up to in one transaction. Ops stay atomic and every op keeps its own `state_after`.
   - Size: about 243 bytes per touched site row, 300–420 bytes per actor row, about 1.2 KB of log per site felled, settled and gathered, and about 4 KiB of file per site at 32 sites.
   - Reopen time: 16.6 ms for 320 ops, of which replay was 14.6 ms.
5. **Runtime hooks, owned by Codex.**
   - The animation contact marker issues `Swing` commands with increasing per-actor ids.
   - Physics supplies the `RestPose` for `Settle`; for now it comes from a fixture.
   - On load, `TreeSim::rehydrate` reports each falling tree exactly once. The runtime re-simulates that fall without issuing a new op.
   - The renderer draws standing sites from the ecology stand (`accept_owned`, `make_site`), not from its own scatter RNG. It hides any site whose record is not Standing and draws stumps and stems from the records.
6. **Not proposed yet:** stump and root removal, regrowth, timber crafting, multiplayer authority, or merging inventories into a general player-inventory table. Each of these needs its own op type and version.

## First test to write before wiring

Tree ops through an asynchronous EditJournal:
- interleave brush and tree ops in one sequence;
- crash a child process with tree ops still queued;
- the recovered state must be the durable prefix;
- the frame thread's live hash must equal the writer's `state_after` for every op;
- a gather that was Pending at the crash must come back to the stem exactly once.
