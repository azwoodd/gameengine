// Asynchronous, reference-counted residency for meshes, collision shapes and textures.
// Workers read + verify + parse; the main thread uploads within a per-frame byte budget.
#pragma once
#include "physics/Physics.hpp"
#include "render/Renderer.hpp"
#include "world/Revision.hpp"

#include <condition_variable>
#include <deque>
#include <mutex>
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
    std::uint32_t max_queued = 512;
};

struct MeshEntry {
    LoadState state = LoadState::Unloaded;
    std::uint32_t refs = 0;
    std::shared_ptr<GpuMesh> gpu;
    std::uint64_t bytes = 0;
    std::uint64_t last_used_frame = 0;
    float priority = 1e9f;  // distance of the nearest requester (smaller loads first)
    std::string error;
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
};
// One texture object at one residency level (first source mip).
struct TextureEntry {
    LoadState state = LoadState::Unloaded;
    std::shared_ptr<GpuTexture> gpu;
    std::uint32_t first_mip = 0;
    std::uint64_t bytes = 0;
    std::string error;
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

private:
    enum class Kind { Mesh, Collision, Texture };
    struct Job {
        Kind kind;
        std::string digest;
        std::uint32_t first_mip = 0;
        float priority = 0;
    };
    struct Result {
        Job job;
        bool ok = false;
        std::string error;
        std::unique_ptr<MeshData> mesh;
        ShapeRef shape;
        Surface surface = Surface::Default;
        std::unique_ptr<DdsImage> image;
        std::uint64_t bytes = 0;
    };
    void worker();
    void enqueue(Job job);
    bool still_wanted(const Job& j);
    std::string texture_key(const std::string& digest, std::uint32_t mip) const { return digest + "@" + std::to_string(mip); }
    void update_textures(std::uint64_t frame);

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
        std::uint64_t frame;
    };
    std::vector<Retiring> retiring_;
    std::uint64_t frame_ = 0;

    std::mutex mutex_;
    std::condition_variable cv_;
    std::vector<Job> queue_;           // guarded by mutex_
    std::deque<Result> done_;          // guarded by mutex_
    std::unordered_map<std::string, int> wanted_;  // job key -> still referenced (guarded)
    std::atomic<int> active_jobs_{0};
    bool stop_ = false;
    std::vector<std::thread> threads_;
};

}  // namespace bm
