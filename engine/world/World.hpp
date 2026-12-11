// World streaming: spatial cells, placement activation, LOD, culling and streamed collision.
#pragma once
#include "world/AssetManager.hpp"
#include "world/WindowPictures.hpp"
#include <map>

#include <functional>
#include <optional>
#include <unordered_map>
#include <unordered_set>

namespace bm {

struct StreamingConfig {
    float render_radius = 650.f;     // cells whose rectangle is within this distance stream visuals
    float collision_radius = 170.f;  // cells within this distance stream collision
    float unload_margin = 60.f;      // hysteresis before a cell is released
    float predict_seconds = 1.5f;    // velocity look-ahead for loading
    float max_draw_distance = 1200.f;
    float terrain_radius = 12000.f;  // base terrain only; other streaming and draw distances are unchanged
    float shadow_distance = 220.f;
    float lod_hysteresis = 0.2f;     // fraction beyond the switching distance before changing LOD again
};

struct WorldTelemetry {
    std::uint32_t render_cells = 0, collision_cells = 0;
    std::uint32_t active_placements = 0, visible_instances = 0, shadow_instances = 0, culled = 0;
    std::uint32_t pending_meshes = 0, missing_meshes = 0;
    std::uint32_t static_bodies = 0, pending_bodies = 0, failed_collisions = 0;  // failed_collisions: cumulative events
    std::uint32_t failed_bodies = 0;  // placements currently held without a body because their collision Failed
    std::uint32_t lod_histogram[8] = {};
    std::uint32_t collision_not_ready_events = 0;  // times gameplay had to wait for collision
    std::int32_t focus_cell_x = 0, focus_cell_z = 0;
    double streaming_ms = 0, render_build_ms = 0;
    std::uint32_t terrain_regions = 0, terrain_resident = 0, terrain_collision = 0;
};

// Why collision near a point is not ready (B02 diagnostic for gameplay holds).
struct CollisionBlocker {
    std::uint32_t placement = 0xffffffffu;  // 0xffffffff when a whole cell is not streamed yet
    std::string placement_id, asset_id, digest;
    LoadState state = LoadState::Unloaded;
    std::string error;
    std::uint32_t attempts = 0;
    bool permanent = false;  // collision Failed after retries / semantic error: needs leave + re-enter or a new revision
};

class World {
public:
    World(AssetManager& assets, PhysicsWorld& physics, StreamingConfig cfg = {});
    ~World();
    // Replaces the active revision. All streamed bodies of the previous revision are removed and
    // its placements released; caller guarantees this happens at a safe frame boundary.
    void set_revision(std::shared_ptr<const Revision> rev);
    const Revision* revision() const { return rev_.get(); }
    std::shared_ptr<const Revision> revision_ptr() const { return rev_; }
    StreamingConfig& config() { return cfg_; }

    void update(const DVec3& focus, const Vec3& velocity, std::uint64_t frame);
    void render(Renderer& renderer, const Camera& camera);
    // True when every collidable placement overlapping the disc (x,z,radius) has its body in the world.
    // A placement whose asset has collision is "required": it blocks until its body exists, and a
    // Failed collision keeps blocking (B02). Assets without collision never block.
    bool collision_ready(const DVec3& p, float radius) const;
    // When collision near (p, radius) is not ready, returns true and describes the first blocker
    // (a permanently failed one is preferred over a pending one); `reason` is a one-line summary.
    bool collision_blocker(const DVec3& p, float radius, CollisionBlocker& out, std::string& reason) const;
    void note_collision_wait() { ++telemetry_.collision_not_ready_events; }
    // True when the revision has regional base terrain (drawn far beyond ordinary content).
    bool has_base_terrain() const { return !terrain_.empty(); }
    const WorldTelemetry& telemetry() const { return telemetry_; }

    // Gameplay hooks.
    void set_kinematic(std::uint32_t placement, bool kinematic);
    void set_override(std::uint32_t placement, const DVec3& pos, const Quat& rot);
    bool placement_transform(std::uint32_t placement, DVec3& pos, Quat& rot, float& scale) const;
    // V1.5 Studio: a staged transform shown instead of the published one (render, bounds, picking and, when
    // `rebuild_collision`, the static body). Never set outside Studio; a new revision clears every preview.
    void set_preview(std::uint32_t placement, const DVec3& pos, const Quat& rot, float scale, bool rebuild_collision);
    void clear_preview(std::uint32_t placement);
    bool has_preview(std::uint32_t placement) const { return placement < state_.size() && state_[placement].has_preview; }
    std::uint32_t placement_body(std::uint32_t placement) const;
    std::function<bool(std::uint32_t placement)> visibility_filter;  // false = do not draw (portals)
    // WorldForge (M1b, opt-in): collision owned outside the revision (canonical terrain tiles). When set,
    // collision near p is ready only if this also returns true. Unset (the default) changes nothing.
    std::function<bool(const DVec3& p, float radius)> external_collision_ready;
    std::uint32_t highlight = 0xffffffffu;
    WindowPictures window_pictures;  // V1.5: pictures chosen per window in the engine
    // V1.5 Studio: staged copies, drawn (tinted) as extra instances of a placement; not pickable, no collision.
    struct Ghost { std::uint32_t source; DVec3 position; Quat rotation; float scale; };
    std::vector<Ghost> ghosts;
    bool draw_cell_grid = false, draw_bounds = false;
    // Placement under a world-space ray for the developer inspector: streamed collision geometry, then
    // oriented local bounds of render-only placements (V1.5).
    std::uint32_t pick(const DVec3& origin, const Vec3& dir, float max_dist) const;
    // V1.5 Studio: height of the first loaded static surface under `from` that is not one of `ignore`.
    std::optional<double> surface_below(const DVec3& from, float max_dist, const std::vector<std::uint32_t>& ignore) const;
    std::uint64_t cell_key(std::int32_t x, std::int32_t z) const { return (std::uint64_t(std::uint32_t(x)) << 32) | std::uint32_t(z); }
    std::vector<std::uint32_t> placements_in_cell(std::int32_t x, std::int32_t z) const;
    double cell_size() const { return rev_ ? rev_->cell_m : 125.0; }

private:
    struct PState {
        std::uint16_t render_refs = 0, collision_refs = 0;
        bool mesh_acquired = false, collision_acquired = false;
        std::uint32_t body = 0xffffffffu;
        std::uint8_t lod = 0;
        std::uint32_t seen = 0;
        bool kinematic = false, has_override = false;
        DVec3 override_pos;
        Quat override_rot;
        bool has_preview = false;  // V1.5 Studio staged edit
        float preview_scale = 1.f;
        DVec3 preview_pos;
        Quat preview_rot;
    };
    // Effective transform: Studio preview, else runtime override (doors), else the published placement.
    void transform_of(std::uint32_t p, DVec3& pos, Quat& rot, float& scale) const;
    void rebuild_body(std::uint32_t p);
    struct CellInfo {
        std::vector<std::uint32_t> members;
        float min_y = 1e30f, max_y = -1e30f;
        std::uint32_t pending_collision = 0;
    };
    void activate_render(std::uint32_t p, float priority);
    void deactivate_render(std::uint32_t p);
    void activate_collision(std::uint32_t p, float priority);
    void deactivate_collision(std::uint32_t p);
    void cells_in_radius(double x, double z, float radius, std::vector<std::uint64_t>& out) const;
    std::uint64_t cell_of(double x, double z) const;
    void world_bounds(std::uint32_t p, Vec3& center_rel_origin, float& radius) const;

    AssetManager& assets_;
    PhysicsWorld& physics_;
    StreamingConfig cfg_;
    std::shared_ptr<const Revision> rev_;
    std::unordered_map<std::uint64_t, CellInfo> cells_;
    std::vector<PState> state_;
    std::unordered_set<std::uint64_t> render_cells_, collision_cells_;
    std::vector<std::uint32_t> always_;
    std::vector<std::uint32_t> terrain_;
    std::unordered_set<std::uint32_t> terrain_render_;
    std::unordered_map<std::uint32_t, std::uint32_t> detail_over_;  // base region -> the detailed ground over it
    std::unordered_set<std::uint32_t> collision_replaced_;          // base regions whose cover has its own collision
    std::shared_ptr<GpuMaterial> water_material_;
    std::unordered_set<std::uint32_t> pending_bodies_;
    std::unordered_set<std::uint32_t> failed_bodies_;  // collision acquired but Failed (still blocking)
    std::vector<std::vector<const GpuMaterial*>> materials_cache_;  // per asset, stable during a frame
    // placements whose windows show a chosen picture
    struct Dressed {
        std::vector<std::pair<std::uint32_t, std::shared_ptr<GpuMaterial>>> slots;
        std::vector<const GpuMaterial*> materials;
    };
    std::unordered_map<std::uint32_t, Dressed> dressed_;
    std::map<std::pair<std::string, std::uint32_t>, std::shared_ptr<GpuMaterial>> picture_materials_;
    std::uint64_t dressed_version_ = 0;
    void dress_windows(Renderer& renderer);
    std::uint32_t frame_stamp_ = 0;
    std::uint64_t frame_ = 0;
    WorldTelemetry telemetry_;
    DVec3 focus_;
};

}  // namespace bm
