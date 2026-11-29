# Runtime streaming corrections (B01, B02, B04, B05): runtime stability agent

Scope: `engine/world/AssetManager.{hpp,cpp}`, `engine/world/World.{hpp,cpp}`, new
`tests/native/streaming_tests.cpp`, and the `streaming_tests` target added to `engine/CMakeLists.txt`.
Evidence: `docs/evidence/v1.1/streaming-*.txt`. The numbers below come from `streaming-tests.txt`;
timing-dependent counts (pending peaks, obsolete counts in load tests) vary slightly between runs.

Build caveat: the in-tree build failed while this was written. The lead's in-progress
`engine/render/Renderer.cpp` stopped at `RenderDeviceVk.h: unknown type name 'VkDevice'`. Every
binary in the evidence (streaming_tests, runtime_tests, BobbinMill for routes) was compiled from the
current tree, except `Renderer.cpp`, which came from `HEAD`. They were linked privately in the agent
scratch directory. Rebuild in-tree and rerun CTest once `Renderer.cpp` compiles.

## B01: collision/mesh/texture cancellation race

**Root cause.** Cancellation used a per-digest `wanted_` flag, not a per-request identity:

* the flag was only cleared while the entry was `Queued`;
* the collision completion handler set an entry `Unloaded` whenever it saw `refs == 0`, or a
  "cancelled" result arrived;
* that also happened when the entry had been reacquired while the old job was in flight, which left
  an `Unloaded` entry with live refs and no request (the World waited forever);
* the mesh handler's retry branch was duplicated, and the second copy was unreachable;
* a late result for an old request could overwrite newer state.

**Fix.** Requests now carry generation-aware identities:

* Each `MeshEntry`, `CollisionEntry` and `TextureEntry` has a `request_id`, and every job carries
  its id.
* A result is integrated only if `entry.request_id == job.id`. Anything else counts in
  `obsolete_results` and is discarded, so obsolete completions never overwrite newer state.
* When a `Queued` entry is released to 0 refs, the entry becomes `Unloaded`, its id is cleared and
  `cancelled` is incremented. The job itself is handled by where it is:
  * pending list: removed (lazily);
  * worker queue: removed, and its slot is freed at once;
  * in flight or completed: its id goes into `cancelled_`. The worker skips parsing it, and
    integration discards it.
* A reacquire always issues a new id.
* Textures: `drop_level`, revision retirement and orphan retirement all cancel by id.
* Shutdown: the destructor drops the queue, sets `stop_` and joins. Workers holding a job finish the
  current read, see `stop_`/cancel, and exit.

## B02: failed collision counted as ready

**Root cause.** `World::collision_ready()` skipped placements whose collision was `Failed`. A
corrupt or missing collision object therefore let gameplay proceed with no body. There was also no
retry and no diagnostic.

**Fix.**

* **Readiness.** A placement whose asset has collision is *required*. `collision_ready()` returns
  false until its body exists, and `Failed` keeps blocking. Assets without collision are never
  required.
* **Retry policy.** It is based on the stage where the load failed:
  * Opening or reading the object file (missing file, read error) is *transient*. It is retried up
    to `Budgets::max_load_retries = 2` times. Retry `n` is submitted no earlier than
    `retry_backoff_frames (30) * n` frames later, and waits in the pending list meanwhile. After
    that the entry is `Failed`.
  * An oversized object, a digest mismatch, an OWPK envelope error or a payload contract error
    (e.g. a degenerate COL1 triangle) is *semantic*. It fails at once (attempts = 1).
  * The same policy applies to meshes. Textures fail at once to the fallback constants (unchanged).
* **Negative cache.** Objects are content-addressed, so a semantically failed entry stays cached at
  0 refs until idle eviction (`kIdleEvictFrames`). Re-entering cells does not re-read a known-bad
  object; the test measures exactly 1 read across 60 back-and-forth frames. A transiently failed
  entry is dropped at 0 refs, so leaving and re-entering retries it.
* **World bookkeeping.**
  * A permanently failed placement moves from `pending_bodies_` to `failed_bodies_` and keeps
    blocking. It returns to pending if the entry stops being `Failed` (e.g. after
    `preload_collision`).
  * `WorldTelemetry::failed_bodies` is the current count; `failed_collisions` stays the cumulative
    event count.
  * A placement that already has a body never gets a second one.
* **Diagnostic.** `World::collision_blocker()` reports the blocker. A permanently failed blocker is
  preferred, then a pending one, then "cell not streamed yet". Readiness is evaluated per
  overlapping cell, so a failed member blocks the whole cell disc test. That is the existing
  `collision_ready` granularity.

**Gameplay effect (lead decision).** A permanently failed required collision now holds the player
or vehicle near it indefinitely, which is the intended B02 behaviour. `Game` should surface
`collision_blocker()`'s reason. The only recovery paths are: leaving and re-entering (transient
failures), or a new revision.

## B04: texture retention across revisions

**Root cause.**

* `set_revision()` replaced `materials_` without touching `textures_`, and eviction looked only at
  active materials, so the previous revision's texture entries (and their GPU objects) stayed
  forever.
* The old materials were "retired" as `{nullptr, frame}`, which kept nothing alive.

**Fix.**

* On `set_revision`, texture entries whose digest no material of the new revision uses are retired
  at once. Shared digests stay `Ready` for reuse; the test checks that a shared level-0 texture
  binds without a new read.
* Old `GpuMaterial`s are kept on `retiring_` for `kRetireFrames`.
* A per-frame orphan pass retires every texture entry that no material binds (`resident_level`) or
  waits for (`pending_level`). It runs after `kTextureGraceFrames = 120` frames, or immediately
  under texture pressure.
* Retirement goes through `retiring_`, and bytes stay counted in `texture_retiring_bytes` until
  `kRetireFrames`. Diligent still defers GPU destruction.
* Stats: `textures_cached`, `textures_referenced`, `textures_retired` and `textures_retired_bytes`
  (cumulative), and `texture_retiring_bytes` (bytes awaiting retirement).
* Texture coverage is headless *bookkeeping* only. The `AssetManager::headless_textures` test flag
  runs residency with `renderer == nullptr`. `create_texture`/`update_material_textures` and GPU
  release are **not** exercised by these tests. The lead's rendered test must cover them.

## B05: unbounded queues

**Root cause.** `max_queued = 512` was never enforced. Every request went straight to the worker
queue, and decoded results piled up in `done_` without limit when integration was slow.

**Fix.**

* **Count limit.** `outstanding = queue + in flight + completed-not-integrated`. Collision jobs may
  be submitted while `outstanding < max_queued`; visual jobs (meshes, textures) only while
  `outstanding < max_queued - collision_reserved` (default 512 / 64). Peak outstanding therefore
  never exceeds `max_queued`, and the reserve keeps collision near the player from being starved by
  speculative visuals.
* **Pending list.** Requests beyond capacity wait in a main-thread pending list.
  * Each frame the list is sorted (collision first, then priority = distance), then drained into
    the capacity that has freed up.
  * Cancellation is lazy, O(1).
  * Requests get the fast path (direct submit) only while nothing of their class is waiting.
  * Priority is fixed at request time (unchanged).
* **Worker order.** Workers take the nearest collision job first, then the nearest visual job.
* **Bytes cap.** `Budgets::max_completed_bytes = 192 MiB` caps decoded results that are not yet
  integrated. Workers stop taking visual jobs while over the cap; collision jobs are exempt. The
  overshoot bound is `worker threads x largest decoded object`, because the size is unknown before
  decoding.
* **Integration.** Collision results, failures and cancelled results are always integrated. Visual
  results stay bounded by `upload_per_frame`.
* **Accounting.** Cancelled jobs release their slot at once (queued) or at integration (in flight).
  `read_file`'s 64 MiB object limit is kept.
* **Stats.** `pending_requests`, `queued`, `in_flight`, `completed`, `completed_bytes`,
  `peak_completed_bytes`, `peak_queued`, `peak_pending`, `backpressure_frames` (frames that ended
  with eligible requests still waiting for capacity), `obsolete_results` and `retries`.
  * `queue_depth` is now pending + queued + in flight + completed. The `main.cpp` replay settle loop
    therefore also waits for pending requests. Deferred retries count too; the loop is bounded at 50
    iterations.
* `wait_idle()` now returns when no worker is busy and no queued job can be taken, so it does not
  spin while visuals are held back by the bytes cap.

## New or changed API (exact)

```cpp
// Budgets (added fields)
std::uint32_t collision_reserved = 64;
std::uint64_t max_completed_bytes = 192ull << 20;
std::uint32_t max_load_retries = 2;
std::uint32_t retry_backoff_frames = 30;
// Entries (added fields)
MeshEntry:      std::uint64_t request_id; std::uint32_t attempts; bool transient_error;
CollisionEntry: std::uint64_t request_id; std::uint32_t attempts; bool transient_error;
TextureEntry:   std::uint64_t request_id; std::uint64_t last_used_frame;
// AssetStats (added): pending_requests, queued, in_flight, completed, completed_bytes, peak_completed_bytes,
//   peak_queued, peak_pending, backpressure_frames, obsolete_results, retries, textures_cached,
//   textures_referenced, textures_retired, textures_retired_bytes
struct QueueSnapshot { std::uint32_t pending, queued, in_flight, completed; std::uint64_t completed_bytes,
                       peak_completed_bytes; std::uint32_t peak_outstanding; };
// AssetManager (added)
void preload_collision(const std::string& digest, ShapeRef shape, Surface surface, std::uint64_t bytes);
QueueSnapshot queue_snapshot();
const TextureEntry* texture(const std::string& digest, std::uint32_t first_mip) const;
std::size_t texture_count() const;
std::size_t pending_request_count() const;
std::function<void(const std::string& digest)> test_before_read;  // test hook; set before first request
bool headless_textures = false;                                     // test mode
// World (added)
struct CollisionBlocker { std::uint32_t placement; std::string placement_id, asset_id, digest; LoadState state;
                          std::string error; std::uint32_t attempts; bool permanent; };
bool World::collision_blocker(const DVec3& p, float radius, CollisionBlocker& out, std::string& reason) const;
WorldTelemetry::failed_bodies
```

`preload_collision` inserts or overwrites a `Ready` entry and keeps its current refs (0 when new).
It cancels any outstanding request for that digest. The entry is cached and subject to normal LRU
or idle eviction (900 frames at refs 0). Every existing API keeps its signature.

## Tests (`tests/native/streaming_tests.cpp`)

The tests use deterministic disposable stores, real `AssetManager`/`World`/`PhysicsWorld`, a null
renderer, and a worker gate on `test_before_read`. Result: **509 checks, 0 failures**. The suite
ran 60 times with default affinity and 30 times on one core with 0 failures
(`streaming-repeat.txt`).

| Test | Covers | Recorded numbers |
|---|---|---|
| B01 collision lifecycle / B01 mesh lifecycle | Basic request. Release before completion. Reacquire before cancellation completes, with the new result delivered first and the obsolete one after it: ignored, shape identity unchanged. Obsolete delivered while the new request is in flight: entry stays Queued. Reacquire after cancellation. Queued-job release frees its slot. Eviction after final release. | cancelled=10, obsolete=6, evicted=4 |
| B01 world single body per placement | 5 release/reacquire cycles while held; exactly one body per placement; full release + eviction | 12 placements, 12 unique bodies |
| B01/B04 texture cache | Progressive 3→0; in-flight texture cancelled; revision change retires an unused texture and keeps and reuses a shared one; retiring bytes drop after 4 frames; orphan grace retirement | retired=9, retired_bytes=356, cached=0 at end |
| B02 collision failures | Missing file (2 retries, then Failed, attempts=3). Digest mismatch and degenerate COL1 (immediate). Delayed load. Decorative asset. Rapid movement (negative cache, 1 read). Failure during revision change. | blocker reasons printed |
| B05 queue limits | 100 requests vs max_queued=16/reserve 4; collision served while visuals saturated + bytes cap hit; cancellation releases all accounting | peak_outstanding=12, peak_pending=88; collision Ready with 38 meshes pending |
| B05 completed bytes cap | Stalled integration, then drain under upload budget | cap 3.54 MB, stalled 4.42 MB (bound 5.31 MB), max upload 1.77 MB/frame |
| B05 rapid transitions | 300 frames of oscillating focus, slow IO, corrupt objects, then revision replacement under load | worst outstanding 32/32, worst pending 86, failed_bodies=3, settled queue 0, completed_bytes 0 |
| B05 shutdown under load | Destructor with full queue + pending; destructor with 2 held in-flight reads released 50 ms later | 0.002 s / 0.050 s, no new reads after stop |
| B03 preload_collision | Preloaded entry served without a read; preload during an in-flight read: result ignored | obsolete=1 |

Other suites:

* `runtime_tests`: 76 checks, 0 failures.
* `run_routes.py`: 6/6 routes pass, 38/38 assertions.
* Python suite: 149 run; 2 failures, both in the lead's new untracked
  `tests/test_runtime_activation.py` at the assetc publish step
  (`$.assets[0]: missing fields ['cast_shadow']`). Excluding the new modules: 131 run, 130 OK,
  1 skip.

## Not done / limitations

* The in-tree build and CTest have not run with these changes, because the lead's `Renderer.cpp`
  does not compile. Binaries were privately linked against `HEAD` `Renderer.cpp`.
* GPU texture creation, binding and deferred destruction are not tested (headless bookkeeping only).
* `LoadState::Loading` is still never set; in-flight entries report `Queued`.
* The priority of a pending request is not raised when a nearer requester reacquires it.
* Collision readiness is per cell, not per placement footprint (unchanged semantics).
