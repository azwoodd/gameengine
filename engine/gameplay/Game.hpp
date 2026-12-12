// Gameplay orchestration: player possession (on foot / driving), interaction, doors, water,
// day clock, save/load and revision activation. Fixed-tick simulation, interpolated presentation.
#pragma once
#include "anim/CharacterAnim.hpp"
#include "anim/SkinnedMesh.hpp"
#include "gameplay/CameraRig.hpp"
#include "gameplay/Character.hpp"
#include "gameplay/Interiors.hpp"
#include "gameplay/Pedestrians.hpp"
#include "gameplay/Save.hpp"
#include "gameplay/Traffic.hpp"
#include "gameplay/Vehicle.hpp"
#include "gameplay/Water.hpp"
#include "core/Settings.hpp"
#include "world/World.hpp"

#include <array>
#include <deque>
#include <optional>

namespace bm {

enum class Possession { OnFoot, Driving };

struct GameEvent {
    double t;
    std::string text;
};

class Game {
public:
    static constexpr const char* kPlayerId = "5b0b6d3e-7a52-4c55-9a0f-000000000001";
    Game(Renderer* renderer, PhysicsWorld& physics, AssetManager& assets, World& world, fs::path data_dir);
    ~Game();

    // Activates a revision (initial or hot swap). The player keeps their position and identity.
    void activate(std::shared_ptr<const Revision> rev);
    void fixed_tick(float dt, const InputState& in);
    void frame(float dt, float alpha, const InputState& in, Camera& cam);
    void render(Renderer& r, const Camera& cam, float alpha, bool external_player = false);

    // Possession and interaction.
    Possession possession() const { return possession_; }
    bool enter_vehicle();
    bool exit_vehicle(std::string& reason);
    bool interact();
    // Puts an overturned vehicle back on its wheels (R / gamepad Back while driving). Refused while the
    // vehicle is upright or still moving quickly.
    bool recover_vehicle(std::string& reason);
    float vehicle_water_depth() const { return slots_.empty() ? 0.f : S().water_depth; }
    // Authored vehicle visual parts: (referenced, loaded). Loaded = mesh entry Ready (GPU upload is not
    // required, so headless runs can check the pipeline).
    std::pair<int, int> vehicle_visual_status();
    // Persistence.
    bool save(const fs::path& path, std::string& error, SaveFault fault = SaveFault::None);
    bool load(const fs::path& path, std::string& error);
    void teleport(const DVec3& feet);
    // Moves the player, and the current vehicle with them, to the ground at (x, z), which may be far outside the
    // loaded area: both are held high above until its collision has streamed in. `y` is the expected ground
    // height of a known spot (so cover overhead is ignored); without it the highest surface is used. A
    // destination without ground returns the player to where they were. False before the player has spawned.
    bool travel(double x, double z, std::optional<double> y = std::nullopt);
    bool travelling() const { return travel_.has_value(); }
    DVec3 spawn_point() const { return spawn_point_; }
    // Authored player character: the first of <dirs> holding character.json (docs/v1.2/HUMANOID_STANDARD.md).
    void load_character(const std::vector<fs::path>& dirs);
    bool skinned_character() const { return skin_mesh_ != nullptr; }
    // Hot reload: checks the package's character.json once a second (fixed_tick) and reloads it when
    // WorldBuilder republishes it (no engine restart).
    void poll_character();
    std::size_t skinned_vertex_count() const { return skin_mesh_ ? skin_mesh_->base.vertices.size() : 0; }

    // State for streaming focus, diagnostics and route assertions.
    DVec3 focus() const;
    Vec3 focus_velocity() const;
    bool spawned() const { return spawned_; }
    Character& character() { return *character_; }
    // The vehicle the player drives, otherwise the nearest one (route actions and interaction use it).
    Vehicle* vehicle() {
        return cur_ < slots_.size() && S().vehicle && S().vehicle->valid() ? S().vehicle.get() : nullptr;
    }
    std::size_t vehicle_count() const;
    // Ambient traffic (V1.2): up to n AI cars driving the road features' lanes near the player (0 = off,
    // the default; deterministic for a given seed).
    void set_traffic(int n, std::uint64_t seed = 1);
    std::size_t traffic_count() const { return ai_.size(); }
    struct TrafficStats {
        std::size_t cars = 0, moving = 0, overturned = 0;
        double max_lane_error = 0, distance = 0;  // plan metres; distance = total driven by AI cars
        struct Car {
            DVec3 position;
            int lane = 0, next = -1;
            double s = 0, lane_length = 0, lane_error = 0;
            float speed = 0;
            double gap = 1e9;
            std::string blocker;
            float vmax = 0, stuck = 0, blocked = 0;
        };
        std::vector<Car> detail;
    };
    TrafficStats traffic_stats() const;
    std::size_t traffic_lanes() const { return lanes_.lanes.size(); }
    // Ambient pedestrians (V1.2): up to n walkers on the pavements of the road features near the player
    // (0 = off, the default).
    void set_pedestrians(int n, std::uint64_t seed = 1);
    struct PedestrianStats {
        std::size_t walkers = 0, moving = 0, lines = 0;
        double max_ground_gap = 0;  // largest |feet - ground| (m)
    };
    PedestrianStats pedestrian_stats() const;
    CameraRig& camera_rig() { return rig_; }
    Interiors& interiors() { return interiors_; }
    WaterSystem& water() { return water_; }
    CharacterAnimator& animator() { return animator_; }
    const std::deque<GameEvent>& events() const { return events_; }
    void log_event(const std::string& text);
    double time_seconds() const { return time_s_; }
    double sim_time() const { return sim_time_; }
    float time_of_day_hours() const;
    void set_time_of_day(float hours);
    Lighting lighting() const;
    // V1.2: point lights for the frame: the strongly emissive placements (street lamp lanterns) nearest the
    // camera, scaled by the night factor already in L (none by day).
    void fill_lights(Lighting& L, const DVec3& camera) const;
    std::size_t light_source_count() const { return light_sources_.size(); }
    bool free_camera() const { return rig_.mode() == CameraMode::Free; }
    void toggle_free_camera();
    bool collision_hold() const { return collision_hold_; }
    // HUD notice (V1.3 defect H01): each notice belongs to the gameplay state that raised it and is cleared as
    // soon as that state ends (refresh_notice, every fixed tick), so e.g. "Engine flooded" cannot outlive the
    // flooded car once the player has left it.
    enum class Notice { None, Overturned, Flooded, ExitBlocked };
    const std::string& last_message() const { return message_; }
    Notice notice() const { return notice_; }
    float clock_rate = 30.f;           // game seconds per real second (48-minute day)
    UserSettings* settings = nullptr;  // owned by the application; saves carry invert-Y and volume
    bool settings_changed = false;     // set when a loaded save changed settings (application re-applies/persists)

private:
    void try_spawn();
    struct Travel {
        double x = 0, z = 0;
        std::optional<double> y;
        DVec3 from;
        float waited = 0;
        int fallbacks = 0;  // 1: returning to `from`; 2: to the spawn point
    };
    std::optional<Travel> travel_;
    void hold_for_travel();
    void tick_travel(float dt);
    void build_meshes(Renderer& r);
    DVec3 ground_below(const DVec3& p, bool& ok) const;

    Renderer* renderer_;
    PhysicsWorld& physics_;
    AssetManager& assets_;
    World& world_;
    fs::path data_dir_;
    std::shared_ptr<const Revision> rev_;
    std::unique_ptr<Character> character_;
    float tipped_time_ = 0;
    double kill_y_ = -1e9;               // kill plane (activate)
    std::optional<DVec3> last_safe_;     // last grounded on-foot position with collision ready
    void update_vehicle_water(float dt);
    bool water_at(const DVec3& p, double& surface_y) const;
    bool choose_exit(DVec3& exit, bool& swim_exit) const;
    CharacterAnimator animator_;
    CameraRig rig_;
    Interiors interiors_;
    WaterSystem water_;
    Possession possession_ = Possession::OnFoot;
    bool spawned_ = false, collision_hold_ = false;
    DVec3 spawn_point_;
    float spawn_yaw_ = 0;
    DVec3 last_focus_;
    double time_s_ = 8.5 * 3600 / 30.0;  // game clock in real seconds (08:30 at start)
    double sim_time_ = 0;
    std::deque<GameEvent> events_;
    std::string message_;
    Notice notice_ = Notice::None;
    double notice_time_ = 0;  // sim_time_ when raised
    void set_notice(Notice kind, std::string text);
    void refresh_notice();
    // Authored vehicle visuals (ADR-015): [0] body, [1..] wheels; empty digest = use the placeholder.
    struct VisualPart {
        std::string mesh;                     // object digest, acquired from the asset manager
        std::vector<std::uint32_t> materials; // revision material indices, acquired
        std::vector<const GpuMaterial*> resolved;
    };
    // Every vehicle of the world (V1.2: all vehicle features spawn). cur_ = the driven vehicle, else the one
    // nearest the player; per-vehicle code works on S() (the slot at cur_), loops set cur_ per slot.
    struct VehicleSlot {
        std::string id;
        std::unique_ptr<Vehicle> vehicle;
        VehicleDef def;
        DVec3 spawn;
        float yaw = 0;
        bool pending = false, flooded_logged = false;
        bool frozen = false;  // parked on ground whose collision is not loaded
        float water_depth = 0;
        std::string json;  // definition currently spawned (to detect republished changes)
        bool traffic = false;  // an ambient AI car (not a world feature; never saved)
        std::vector<VisualPart> visuals;
        std::shared_ptr<GpuMesh> car_body, car_wheel;
        std::vector<std::shared_ptr<GpuMaterial>> car_materials, wheel_materials;
        std::vector<const GpuMaterial*> car_material_list, wheel_material_list;
    };
    std::vector<std::unique_ptr<VehicleSlot>> slots_;
    std::size_t cur_ = 0;
    static constexpr std::size_t kNone = ~std::size_t(0);
    std::size_t driving_ = kNone;
    // Bounds-checked (V1.3 defect E02: a per-slot loop left cur_ == slots_.size() and focus() read one past the
    // end of slots_ while driving with traffic or pedestrians enabled - the Castlefield crash after "player
    // entered vehicle"). An invalid cursor is a programming error: report it and stop instead of corrupting memory.
    VehicleSlot& S() { return *slots_[checked_cursor()]; }
    const VehicleSlot& S() const { return *slots_[checked_cursor()]; }
    std::size_t checked_cursor() const;
    // The vehicle the player is driving (nullptr when on foot). Independent of cur_.
    const VehicleSlot* driven_slot() const {
        return possession_ == Possession::Driving && driving_ < slots_.size() && slots_[driving_]->vehicle &&
                       slots_[driving_]->vehicle->valid()
                   ? slots_[driving_].get()
                   : nullptr;
    }
    void select_nearest_vehicle();
    void spawn_vehicle_slot();
    void render_vehicle(Renderer& r, const Camera& cam, float alpha);
    void acquire_vehicle_visuals();
    void release_vehicle_visuals();
    const GpuMesh* visual_ready(VisualPart& part);
    void replace_vehicle(const VehicleDef& def);
    void remove_slot(std::size_t i);
    // Ambient traffic.
    struct AiCar {
        VehicleSlot* slot = nullptr;
        int lane = 0, next = -1;
        double s = 0;
        float pace = 1, stuck = 0, age = 0, waiting = 0, blocked = 0, lost = 0;
        double driven = 0, gap = 1e9;
        float vmax = 0;
        double checkpoint = -1e9;  // lane position at the last progress check (stuck = no 2 m in 15 s)
        int checkpoint_lane = -1;
        std::string blocker;  // diagnostics: what the gap was measured to
        const VehicleSlot* blocking = nullptr;  // the vehicle we are waiting for (mutual-wait tie-break)
        const VehicleSlot* passing = nullptr;   // parked vehicle being overtaken
        float pass = 0, behind_parked = 0;      // overtake time left; time spent waiting behind it
        std::uint64_t serial = 0;               // spawn order: the older car goes first in a mutual wait
    };
    LaneGraph lanes_;
    std::vector<AiCar> ai_;
    int traffic_target_ = 0;
    TrafficRng traffic_rng_;
    float traffic_spawn_timer_ = 0;
    std::uint64_t traffic_serial_ = 0;
    std::string traffic_json_;
    VehicleDef traffic_def_;
    void rebuild_traffic();
    // Ambient pedestrians.
    struct Walker {
        int line = 0, dir = 1, palette = 0;
        double s = 0;
        DVec3 pos, prev_pos;
        float yaw = 0, prev_yaw = 0, speed = 1.3f, current = 0, ground_gap = 0;
        std::unique_ptr<CharacterAnimator> anim;
    };
    WalkNetwork walk_;
    std::vector<Walker> walkers_;
    int ped_target_ = 0;
    TrafficRng ped_rng_;
    float ped_spawn_timer_ = 0;
    std::vector<std::vector<std::vector<const GpuMaterial*>>> npc_material_lists_;  // [palette][part material]
    std::vector<std::shared_ptr<GpuMaterial>> npc_materials_;
    void rebuild_pedestrians();
    std::vector<PointLight> light_sources_;  // from emissive placements (activate)
    void rebuild_light_sources();
    void update_pedestrians(float dt);
    void render_pedestrians(Renderer& r, const Camera& cam, float alpha);
    void update_traffic(float dt);
    bool spawn_traffic_car(const DVec3& focus);
    std::size_t slot_index(const VehicleSlot* slot) const;
    // Skinned player mesh (ADR-018): parsed SKM1, joint remap (mesh joint -> animator joint), GPU mesh.
    std::unique_ptr<SkinnedMesh> skin_mesh_;
    std::vector<fs::path> character_dirs_;
    fs::path character_dir_;                                // loaded package
    std::vector<std::array<std::string, 3>> skin_textures_; // per submesh: base, normal, orm (package-relative)
    std::int64_t character_stamp_ = 0;
    std::uint64_t character_poll_ = 0;
    std::int64_t character_stamp() const;
    std::vector<int> skin_remap_;
    std::shared_ptr<GpuMesh> skin_gpu_;
    std::vector<std::shared_ptr<GpuMaterial>> skin_materials_;
    std::vector<const GpuMaterial*> skin_material_list_;
    std::vector<MeshVertex> skin_scratch_;
    std::vector<Mat4> skin_matrices_;
    // Procedural presentation meshes (original placeholder content).
    std::shared_ptr<GpuMesh> unit_box_;
    std::vector<std::shared_ptr<GpuMaterial>> body_materials_;
    std::vector<std::vector<const GpuMaterial*>> part_material_lists_;
};

}  // namespace bm
