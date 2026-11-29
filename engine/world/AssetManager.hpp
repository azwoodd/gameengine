// Asynchronous, reference-counted residency for meshes, collision shapes and textures.
// Workers read + verify + parse; the main thread uploads within a per-frame byte budget.
#pragma once
#include "physics/Physics.hpp"
#include "render/Renderer.hpp"
#include "world/Revision.hpp"

#include <atomic>
#include <condition_variable>
#include <deque>
#include <functional>
#include <mutex>
#include <unordered_set>
#include <thread>
#include <unordered_map>

namespace bm {

enum class LoadState : std::uint8_t { Unloaded, Queued, Loading, Ready, Failed };
const char* load_state_name(LoadState s);

struct Budgets {
    std::uint64_t geometry = 768ull << 20;
    std::uint64_t textures = 1536ull << 20;
    std::uint64_t collision = 384ull << 20;   // estimated CPU bytes of collision payloads
    std::uint64_t upload_per_frame = 24ull << 20;
    // Streaming queue limits (B05). `max_queued` bounds every submitted job: worker queue + in flight +
    // completed but not yet integrated. Visual jobs (meshes, textures) may only use
    // max_queued - collision_reserved slots, so speculative visuals cannot starve collision. Requests
    // beyond capacity wait in a main-thread pending list sorted by priority.
    std::uint32_t max_queued = 512;
    std::uint32_t collision_reserved = 64;
    // Workers stop taking visual jobs while decoded-but-not-integrated bytes exceed this. Collision
    // jobs are exempt. Overshoot is bounded by (worker threads x largest decoded object).
    std::uint64_t max_completed_bytes = 192ull << 20;
    // Transient (IO) load failures are retried this many times, `retry_backoff_frames * attempt`
    // frames apart, then the entry is Failed. Semantic failures (digest, envelope, payload contract)
    // fail immediately.
    std::uint32_t max_load_retries = 2;
    std::uint32_t retry_backoff_frames = 30;
};

struct MeshEntry {
    LoadState state = LoadState::Unloaded;
    std::uint32_t refs = 0;
    std::shared_ptr<GpuMesh> gpu;
    std::uint64_t bytes = 0;
    std::uint64_t last_used_frame = 0;
    float priority = 1e9f;  // distance of the nearest requester (smaller loads first)
    std::string error;
    std::uint64_t request_id = 0;  // current outstanding request (0: none); stale results are ignored
    std::uint32_t attempts = 0;    // load attempts for the current acquisition (retry bookkeeping)
    bool transient_error = false;  // last failure was IO (retried) rather than semantic
};
struct CollisionEntry {
    LoadState state = LoadState::Unloaded;
    std::uint32_t refs = 0;
    ShapeRef shape;
    Surface surface = Surface::Default;
    std::uint64_t bytes = 0;
    std::uint64_t last_used_frame = 0;
    float priority = 1e9f;
    std::string error;
    std::uint64_t request_id = 0;
    std::uint32_t attempts = 0;
    bool transient_error = false;  // last failure was IO (retried) rather than semantic. A semantic
                                   // failure is negative-cached (objects are content-addressed) until idle eviction.
};
// One texture object at one residency level (first source mip).
struct TextureEntry {
    LoadState state = LoadState::Unloaded;
    std::shared_ptr<GpuTexture> gpu;
    std::uint32_t first_mip = 0;
    std::uint64_t bytes = 0;
    std::string error;
    std::uint64_t request_id = 0;
    std::uint64_t last_used_frame = 0;  // last frame a material bound or requested it
};
struct MaterialEntry {
    std::shared_ptr<GpuMaterial> gpu;
    std::uint32_t refs = 0;
    int resident_level = -1;  // first mip currently bound (-1: constants/fallback textures)
    int desired_level = 3;
    int pending_level = -1;
    float nearest = 1e9f;     // nearest instance distance this frame
};

struct AssetStats {
    std::uint32_t meshes_ready = 0, meshes_pending = 0, meshes_failed = 0;
    std::uint32_t collisions_ready = 0, collisions_pending = 0, collisions_failed = 0;
    std::uint32_t textures_ready = 0, textures_pending = 0, textures_failed = 0;
    std::uint64_t geometry_bytes = 0, texture_bytes = 0, texture_retiring_bytes = 0, collision_bytes = 0;
    std::uint64_t uploaded_last_frame = 0;
    std::uint32_t cancelled = 0, evicted = 0, queue_depth = 0;
    bool texture_pressure = false, geometry_pressure = false;
    std::uint32_t fallback_materials = 0;  // materials drawn with constants because textures are not resident
    // Queue accounting (B05). queue_depth = pending_requests + queued + in_flight + completed.
    std::uint32_t pending_requests = 0, queued = 0, in_flight = 0, completed = 0;
    std::uint64_t completed_bytes = 0, peak_completed_bytes = 0;
    std::uint32_t peak_queued = 0;          // peak of queued + in_flight + completed (never > max_queued)
    std::uint32_t peak_pending = 0;
    std::uint64_t backpressure_frames = 0;  // frames that ended with requests waiting for capacity
    std::uint32_t obsolete_results = 0;     // completions discarded because their request was superseded
    std::uint32_t retries = 0;              // transient failures re-requested
    // Texture cache (B04).
    std::uint32_t textures_cached = 0, textures_referenced = 0;
    std::uint32_t textures_retired = 0;     // cumulative entries retired (orphaned, replaced, revision change)
    std::uint64_t textures_retired_bytes = 0;
};

// Snapshot of the worker-side counters, readable at any time (tests, diagnostics).
struct QueueSnapshot {
    std::uint32_t pending = 0, queued = 0, in_flight = 0, completed = 0;
    std::uint64_t completed_bytes = 0, peak_completed_bytes = 0;
    std::uint32_t peak_outstanding = 0;
};

class AssetManager {
public:
    AssetManager(const RevisionStore& store, Renderer* renderer, int threads = 2);
    ~AssetManager();
    void set_revision(std::shared_ptr<const Revision> rev);
    const Revision* revision() const { return rev_.get(); }
    Budgets& budgets() { return budgets_; }

    // Requests (main thread). acquire/release are reference counts; priority = distance in metres.
    MeshEntry& acquire_mesh(const std::string& digest, float priority);
    void release_mesh(const std::string& digest);
    MeshEntry* mesh(const std::string& digest);
    CollisionEntry& acquire_collision(const std::string& digest, float priority);
    void release_collision(const std::string& digest);
    CollisionEntry* collision(const std::string& digest);
    // Inserts a Ready collision entry built elsewhere (revision preparation, B03). It keeps its
    // current reference count (0 for a new entry) and stays cached until evicted. A queued request
    // for the same digest is cancelled.
    void preload_collision(const std::string& digest, ShapeRef shape, Surface surface, std::uint64_t bytes);
    // Materials: always available (fallback textures), textures stream by distance.
    const GpuMaterial* material(std::uint32_t index);
    void touch_material(std::uint32_t index, float distance);
    void acquire_material(std::uint32_t index);
    void release_material(std::uint32_t index);

    // Main thread, once per frame: integrate finished loads, upload within budget, adjust texture
    // residency and evict unreferenced resources when over budget.
    void update(std::uint64_t frame, bool allow_speculative);
    const AssetStats& stats() const { return stats_; }
    std::vector<std::pair<std::string, const MeshEntry*>> debug_meshes() const;
    const std::vector<MaterialEntry>& materials() const { return materials_; }
    // Blocks (bounded) until queued work for the given meshes/collisions is done. Used by headless tests.
    void wait_idle(double timeout_s);
    // Test hook: artificial delay for collision reads (simulates slow IO, acceptance AC-06).
    std::atomic<int> collision_delay_ms{0};
    // Test hook (set before the first request, never while workers run): called on a worker thread
    // before each object read; a test can block here to hold a job "in flight".
    std::function<void(const std::string& digest)> test_before_read;
    // Test mode: run texture residency bookkeeping without a renderer (no GPU objects are created;
    // entries become Ready with their decoded byte size).
    bool headless_textures = false;
    QueueSnapshot queue_snapshot();
    const TextureEntry* texture(const std::string& digest, std::uint32_t first_mip) const;
    std::size_t texture_count() const { return textures_.size(); }
    std::size_t pending_request_count() const { return pending_live_.size(); }

private:
    enum class Kind { Mesh, Collision, Texture };
    struct Job {
        Kind kind;
        std::string digest;
        std::uint32_t first_mip = 0;
        float priority = 0;
        std::uint64_t id = 0;          // request identity; results apply only if the entry still holds it
        std::uint64_t not_before = 0;  // pending list only: earliest frame to submit (retry backoff)
    };
    struct Result {
        Job job;
        bool ok = false;
        bool cancelled = false;
        bool transient = false;  // IO failure (eligible for retry)
        std::string error;
        std::unique_ptr<MeshData> mesh;
        ShapeRef shape;
        Surface surface = Surface::Default;
        std::unique_ptr<DdsImage> image;
        std::uint64_t bytes = 0;  // decoded bytes held by this result (counted against max_completed_bytes)
    };
    void worker();
    void execute(Job& job, Result& r);
    int pick_job_locked() const;  // index into queue_ or -1
    // Main thread: issue a new request (pending list or worker queue) and return its id.
    std::uint64_t request(Kind kind, const std::string& digest, std::uint32_t mip, float priority, std::uint64_t not_before = 0);
    // Main thread: withdraw a request wherever it is (pending list, worker queue, in flight).
    void cancel(std::uint64_t id);
    bool has_capacity_locked(Kind kind) const;
    void submit_locked(Job job);
    bool pump_submissions();  // true when eligible requests had to keep waiting (backpressure)
    std::string texture_key(const std::string& digest, std::uint32_t mip) const { return digest + "@" + std::to_string(mip); }
    void update_textures(std::uint64_t frame);
    void retire_texture(std::unordered_map<std::string, TextureEntry>::iterator it, std::uint64_t frame);
    void integrate(Result& r, std::uint64_t& uploaded);

    const RevisionStore& store_;
    Renderer* renderer_;
    std::shared_ptr<const Revision> rev_;
    Budgets budgets_;
    AssetStats stats_;
    std::unordered_map<std::string, MeshEntry> meshes_;
    std::unordered_map<std::string, CollisionEntry> collisions_;
    std::unordered_map<std::string, TextureEntry> textures_;
    std::vector<MaterialEntry> materials_;
    struct Retiring {
        std::shared_ptr<GpuTexture> tex;
        std::shared_ptr<GpuMaterial> material;
        std::uint64_t frame = 0;
        std::uint64_t bytes = 0;  // texture bytes still counted until the GPU is done with them
    };
    std::vector<Retiring> retiring_;
    std::uint64_t frame_ = 0;
    std::uint64_t next_request_id_ = 0;
    // Main thread only: requests waiting for queue capacity. Cancellation is lazy: a job whose id is
    // no longer in pending_live_ is dropped at the next pump.
    std::vector<Job> pending_;
    std::unordered_map<std::uint64_t, Kind> pending_live_;
    std::uint32_t pending_collision_ = 0, pending_visual_ = 0;

    std::mutex mutex_;
    std::condition_variable cv_;
    std::vector<Job> queue_;                        // guarded by mutex_
    std::deque<Result> done_;                       // guarded by mutex_
    std::unordered_set<std::uint64_t> cancelled_;   // guarded: ids cancelled while in flight / completed
    std::uint64_t completed_bytes_ = 0, peak_completed_bytes_ = 0;  // guarded
    std::uint32_t peak_outstanding_ = 0;            // guarded
    std::atomic<int> active_jobs_{0};
    bool stop_ = false;
    std::vector<std::thread> threads_;
};

}  // namespace bm
