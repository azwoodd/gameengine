# Compiler and revision publication

Implemented CLI: inspect SOURCE validates the fixture and prints a JSON index. compile SOURCE NEW_DIR additionally stages immutable mesh payloads. Success is 0, validation/IO failure is 1, usage is 2. A partial staging directory is disposable; neither command changes an active world. G3 adds a single writer per world, parent comparison inside that lock, unique revision name, fsync/close, same-volume pointer replacement, cancellation checkpoints and rollback. Revalidate paths on opened handles before supporting untrusted or concurrently writable source roots.

## Research basis

The following design notes come from physical page 44 of the supplied register. Pages 64–75 govern scope and gate decisions. Historical work described below belongs to the research stage.

Windows file replacement requires compatible sharing permissions [79]. SQLite WAL allows concurrent readers
on the same host, not a general cross-filesystem transaction [80]. Consequently, use one writer, immutable
content and a tiny committed revision pointer on the same local volume. Do not overwrite payloads currently
used by the engine.

Proposed CLI surface (names are placeholders)
  assetc validate --manifest <job.json>
  assetc compile --manifest <job.json> --result <result.json>
  assetc commit --revision <id> --expected-parent <id>
  engine --project <path> --spawn <id> --profile low
  engine --benchmark <name> --report <path>

Each job manifest includes job_id, world_id, schema version, source revision, expected parent, changed
assets/collections, deletion tombstones, compiler profile and input paths. Result includes status, exit code,
diagnostics with asset IDs, byte counts, output revision, duration and stage. Proposed exit codes: 0 success; 2
invalid input; 3 resource guard; 4 stale parent/lock; 5 cancelled; 6 I/O or compile failure. Progress via bounded
JSON-lines events; never interpret partial output as success.

Commit and runtime activation
Write staging data, hash and validate all references, flush and close completed files, then publish the pointer using
a tested same-volume replacement operation. Do not claim full power-loss durability without a crash test. A stale
expected parent fails rather than silently clobbering another edit. Runtime detects committed revision, loads
critical dependencies, prepares collision and swaps at safe simulation/render boundaries. Return a separate
activation acknowledgement: published does not mean active.
Old resources remain alive until CPU references and GPU use are finished. D3D12 has explicit fence-based
retirement; D3D11 event queries can signal completion [81, 82]. Use the selected Diligent backend abstraction
where appropriate. No frame-count-only guarantee, blocking flush on every edit or unbounded upload queue.
Budget the old/new overlap; defer a revision when memory or player safety requires it.

Failure injection
Kill compiler mid-write; corrupt a payload; fill the disk; hold the pointer open; race two publishers; remove collision under the
player; trigger GPU memory pressure; request rollback while streaming. In every case either activate a complete valid revision or
retain the prior one, with a clear reason. Keep active, rollback and in-flight revisions pinned; garbage collection is an explicit
bounded operation. Test on Windows NTFS before claiming reliability.

## Implemented fixture revision store

revision.py STORE EXPECTED --source MANIFEST acquires a Windows byte-range writer lock, checks the active parent inside that lock, stores immutable mesh and index bytes, verifies digests, then selects the revision by same-volume atomic pointer replacement. --rollback DIGEST verifies the retained target before selection. Objects are retained indefinitely for this small proof. Keep the store on private local disk. Runtime safe activation, power-loss durability and garbage collection remain G3 work.

## Starter v0.2 revision selection

Windows CLI: `python tools/assetc/revision.py STORE EXPECTED --source SOURCE` creates a complete world snapshot. On the first snapshot, `--collections MEMBERS.json` can supply a JSON object mapping collection UUIDs to lists of placement UUIDs. Membership is a projection for this small store. The authored collection schema also contains names, policies, bounds and other production fields. A placement has at most one collection in this projection. Omitted placement and asset IDs in subsequent full publishes are errors. Full publishes preserve existing membership. Once selected, the world UUID and cell size are fixed.

Use `--delta PACKET.json` for a single atomic change. Every packet supplies integer `version: 1`, `world` (world UUID) and one `kind`. The packet's parent directory is the source root for a relative GLB. The complete merged index is validated under the writer lock before pointer replacement.

| Kind | Additional fields | Effect |
| --- | --- | --- |
| asset | `value` with the source asset fields `id`, `glb` | Compile this asset and insert or replace just its digest. |
| placement | `value` with the source placement fields | Insert or replace one placement; compile its transform using the world's cell size. Other placements and memberships survive. |
| collection | `id`, `attach` and `detach` arrays of placement UUIDs | Create a collection or edit its membership. Detachments are explicit. Reject missing or multiply owned placements. |
| delete | `type` (asset, placement or collection) and `id` | Delete exactly the requested record. Remove a deleted placement from membership. A referenced asset or nonempty collection cannot be deleted. |
| chunk | Reserved | Reject before selection. G3 owns transactional chunk content and multi-record edits. |

A rollback verifies the retained index, its placement references, asset hashes and envelopes before selection. Active, historical and unfinished immutable files stay on disk. Each operation checks its expected parent inside the lock. Use `none` only when the store has no active revision. Exit code 0 prints the selected digest; validation and IO failures return 1. Unreachable objects after a failed write can be discarded only by a future verified garbage collector. Runtime activation, handle-level defence against a concurrently hostile local writer and power-loss durability remain G3 requirements. Use a private local store. Existing reparse points in its paths are refused.

Version-1 index bytes remain immutable and can be verified and rolled back. Their original format omitted world UUID, cell size and collections. To enable deltas, publish a complete matching source with all previous IDs as a version-2 snapshot. Its source establishes the missing world/grid metadata. The tests in `tests/test_revision_delta.py` exercise this migration, two collections, shared assets, transform-only reuse, stale parents, explicit deletion, broken references and rollback.
