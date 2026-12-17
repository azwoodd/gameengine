#include "Game.hpp"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <functional>
#include <string>

namespace bm {

namespace {

// Unit box (half extents 1) with per-face normals, tangents and UVs; CCW front faces (right-handed).
void add_box(MeshData& m, std::uint32_t slot_index, const Vec3& center, const Vec3& half, std::vector<std::vector<std::uint32_t>>& per_slot) {
    const Vec3 normals[6] = {{1, 0, 0}, {-1, 0, 0}, {0, 1, 0}, {0, -1, 0}, {0, 0, 1}, {0, 0, -1}};
    const Vec3 tangents[6] = {{0, 0, -1}, {0, 0, 1}, {1, 0, 0}, {1, 0, 0}, {1, 0, 0}, {-1, 0, 0}};
    for (int f = 0; f < 6; ++f) {
        Vec3 n = normals[f], t = tangents[f], b = cross(n, t);
        std::uint32_t base = std::uint32_t(m.vertices.size());
        const float sx[4] = {-1, 1, 1, -1}, sy[4] = {-1, -1, 1, 1};
        for (int k = 0; k < 4; ++k) {
            Vec3 p = (n + t * sx[k] + b * sy[k]) * half + center;
            MeshVertex v{};
            v.px = p.x; v.py = p.y; v.pz = p.z;
            v.nx = n.x; v.ny = n.y; v.nz = n.z;
            v.tx = t.x; v.ty = t.y; v.tz = t.z; v.tw = 1;
            v.u = (sx[k] + 1) * 0.5f;
            v.v = (1 - sy[k]) * 0.5f;
            m.vertices.push_back(v);
            m.bounds.add(p);
        }
        for (std::uint32_t i : {0u, 1u, 2u, 0u, 2u, 3u}) per_slot[slot_index].push_back(base + i);
    }
}

void add_cylinder_x(MeshData& m, float radius, float half_width, int segments, std::uint32_t tread_slot, std::uint32_t cap_slot,
                    std::vector<std::vector<std::uint32_t>>& per_slot) {
    for (int s = 0; s <= segments; ++s) {
        float a = 2 * kPi * float(s) / segments;
        Vec3 n{0, std::cos(a), std::sin(a)};
        for (float x : {-half_width, half_width}) {
            MeshVertex v{};
            v.px = x; v.py = n.y * radius; v.pz = n.z * radius;
            v.nx = 0; v.ny = n.y; v.nz = n.z;
            v.tx = 1; v.tw = 1;
            v.u = x > 0 ? 1.f : 0.f;
            v.v = float(s) / segments * 4.f;
            m.vertices.push_back(v);
            m.bounds.add({v.px, v.py, v.pz});
        }
    }
    for (int s = 0; s < segments; ++s) {
        std::uint32_t a = std::uint32_t(2 * s), b = a + 2;
        // Outward-facing quad (a: -x, a+1: +x).
        for (std::uint32_t i : {a, b, b + 1, a, b + 1, a + 1}) per_slot[tread_slot].push_back(i);
    }
    for (float side : {-1.f, 1.f}) {
        std::uint32_t center = std::uint32_t(m.vertices.size());
        MeshVertex c{};
        c.px = side * half_width;
        c.nx = side;
        c.tz = side > 0 ? -1.f : 1.f;
        c.tw = 1;
        c.u = c.v = 0.5f;
        m.vertices.push_back(c);
        for (int s = 0; s <= segments; ++s) {
            float a = 2 * kPi * float(s) / segments;
            MeshVertex v = c;
            v.py = std::cos(a) * radius * 0.92f;
            v.pz = std::sin(a) * radius * 0.92f;
            v.u = 0.5f + std::cos(a) * 0.5f;
            v.v = 0.5f + std::sin(a) * 0.5f;
            m.vertices.push_back(v);
        }
        for (int s = 0; s < segments; ++s) {
            std::uint32_t a = center + 1 + std::uint32_t(s), b = a + 1;
            if (side > 0) for (std::uint32_t i : {center, a, b}) per_slot[cap_slot].push_back(i);
            else for (std::uint32_t i : {center, b, a}) per_slot[cap_slot].push_back(i);
        }
    }
}

void finish_mesh(MeshData& m, std::vector<std::vector<std::uint32_t>>& per_slot) {
    m.lods.assign(1, MeshLod{});
    for (std::uint32_t s = 0; s < per_slot.size(); ++s) {
        m.material_slots.push_back(s);
        m.lods[0].submeshes.push_back({std::uint32_t(m.indices.size()), std::uint32_t(per_slot[s].size())});
        m.indices.insert(m.indices.end(), per_slot[s].begin(), per_slot[s].end());
    }
    m.radius = length(m.bounds.extent());
}

MaterialDef constant_material(const char* name, float r, float g, float b, float metallic, float roughness, AlphaMode a = AlphaMode::Opaque,
                              float alpha = 1);
MaterialDef emissive_material(const char* name, float r, float g, float b, float emissive) {
    MaterialDef d = constant_material(name, r, g, b, 0.f, 0.3f);
    d.emissive = emissive;
    return d;
}
MaterialDef constant_material(const char* name, float r, float g, float b, float metallic, float roughness, AlphaMode a,
                              float alpha) {
    MaterialDef d;
    d.name = name;
    d.base_color[0] = r; d.base_color[1] = g; d.base_color[2] = b; d.base_color[3] = alpha;
    d.metallic = metallic;
    d.roughness = roughness;
    d.alpha = a;
    return d;
}

void rows_from(const Mat4& m, float rows[12]) {
    for (int r = 0; r < 3; ++r)
        for (int c = 0; c < 4; ++c) rows[r * 4 + c] = m.m[c][r];
}

Mat4 scale_matrix(const Vec3& s) {
    Mat4 m;
    m.m[0][0] = s.x; m.m[1][1] = s.y; m.m[2][2] = s.z;
    return m;
}

float quat_yaw(const Quat& q) {
    Vec3 f = q.rotate({0, 0, -1});
    return std::atan2(-f.x, -f.z);
}

}  // namespace

Game::Game(Renderer* renderer, PhysicsWorld& physics, AssetManager& assets, World& world, fs::path data_dir)
    : renderer_(renderer), physics_(physics), assets_(assets), world_(world), data_dir_(std::move(data_dir)) {
    character_ = std::make_unique<Character>(physics_);
    if (renderer_) build_meshes(*renderer_);
}

Game::~Game() {
    for (cur_ = 0; cur_ < slots_.size(); ++cur_) release_vehicle_visuals();
}

std::size_t Game::vehicle_count() const {
    std::size_t n = 0;
    for (const auto& s : slots_) n += s->vehicle && s->vehicle->valid();
    return n;
}

void Game::select_nearest_vehicle() {
    // cur_ = the driven vehicle, else the valid vehicle nearest the player (interaction and route actions).
    if (driving_ != kNone && driving_ < slots_.size()) {
        cur_ = driving_;
        return;
    }
    cur_ = 0;  // valid index even before any vehicle has spawned (loops leave cur_ == size)
    double best = 1e300;
    DVec3 c = spawned_ ? character_->position() : spawn_point_;
    for (std::size_t i = 0; i < slots_.size(); ++i) {
        auto& v = slots_[i]->vehicle;
        if (!v || !v->valid()) continue;
        DVec3 p;
        Quat q;
        v->transform(p, q);
        double d = length(p - c);
        if (d < best) {
            best = d;
            cur_ = i;
        }
    }
}

void Game::release_vehicle_visuals() {
    for (auto& part : S().visuals) {
        if (!part.mesh.empty()) assets_.release_mesh(part.mesh);
        for (auto m : part.materials) assets_.release_material(m);
    }
    S().visuals.clear();
}

void Game::acquire_vehicle_visuals() {
    release_vehicle_visuals();
    if (!rev_ || !S().vehicle) return;
    const auto& d = S().vehicle->def();
    std::vector<std::string> ids{d.visual_body};
    for (std::size_t i = 0; i < d.wheels.size(); ++i) ids.push_back(i < d.visual_wheels.size() ? d.visual_wheels[i] : std::string());
    for (const auto& id : ids) {
        VisualPart part;
        auto it = id.empty() ? rev_->asset_index.end() : rev_->asset_index.find(id);
        if (!id.empty() && it == rev_->asset_index.end()) log_event("vehicle visual asset " + id.substr(0, 8) + " not in the revision; placeholder used");
        if (it != rev_->asset_index.end()) {
            const auto& asset = rev_->assets[it->second];
            part.mesh = asset.mesh;
            part.materials = asset.materials;
            assets_.acquire_mesh(part.mesh, 0.f);  // nearest priority: the vehicle is always close to the player
            for (auto m : part.materials) assets_.acquire_material(m);
        }
        S().visuals.push_back(std::move(part));
    }
}

const GpuMesh* Game::visual_ready(VisualPart& part) {
    if (part.mesh.empty()) return nullptr;
    MeshEntry* me = assets_.mesh(part.mesh);
    if (!me || me->state != LoadState::Ready || !me->gpu) return nullptr;
    part.resolved.clear();
    for (auto m : part.materials) {
        const GpuMaterial* g = assets_.material(m);
        if (!g) return nullptr;
        assets_.touch_material(m, 0.f);
        part.resolved.push_back(g);
    }
    return part.resolved.empty() ? nullptr : me->gpu.get();
}

std::pair<int, int> Game::vehicle_visual_status() {
    int referenced = 0, loaded = 0;
    if (slots_.empty()) return {0, 0};
    for (auto& part : S().visuals) {
        if (part.mesh.empty()) continue;
        ++referenced;
        MeshEntry* me = assets_.mesh(part.mesh);
        loaded += me && me->state == LoadState::Ready;
    }
    return {referenced, loaded};
}

void Game::replace_vehicle(const VehicleDef& def) {
    // Republished vehicle definition (WorldBuilder edit): rebuild in place, keeping pose and driver.
    DVec3 p;
    Quat q;
    S().vehicle->transform(p, q);
    Vec3 f = q.rotate({0, 0, -1});
    float yaw = std::hypot(f.x, f.z) > 1e-3f ? std::atan2(-f.x, -f.z) : S().yaw;
    S().def = def;
    S().vehicle->create(def, p + DVec3{0, 0.1, 0}, yaw);
    if (possession_ != Possession::Driving) S().vehicle->drive(0, 0, 0, true);
    S().car_body.reset();
    S().car_wheel.reset();
    S().car_materials.clear();
    S().wheel_materials.clear();
    S().car_material_list.clear();
    S().wheel_material_list.clear();
    acquire_vehicle_visuals();
    log_event("vehicle '" + def.name + "' updated from the new revision");
}

void Game::log_event(const std::string& text) {
    events_.push_back({sim_time_, text});
    if (events_.size() > 400) events_.pop_front();
    BM_INFO("event: %s", text.c_str());
}

void Game::build_meshes(Renderer& r) {
    {
        MeshData m;
        std::vector<std::vector<std::uint32_t>> slots(1);
        add_box(m, 0, {0, 0, 0}, {1, 1, 1}, slots);
        finish_mesh(m, slots);
        unit_box_ = r.create_mesh(m, "unit box");
    }
    const MaterialDef parts[] = {constant_material("skin", 0.78f, 0.6f, 0.48f, 0, 0.6f),
                                 constant_material("shirt", 0.12f, 0.28f, 0.5f, 0, 0.8f),
                                 constant_material("trousers", 0.1f, 0.1f, 0.12f, 0, 0.85f),
                                 constant_material("shoes", 0.05f, 0.04f, 0.04f, 0, 0.5f),
                                 constant_material("hair", 0.1f, 0.07f, 0.04f, 0, 0.7f)};
    for (const auto& p : parts) {
        body_materials_.push_back(r.create_material(p, nullptr, nullptr, nullptr));
        part_material_lists_.push_back({body_materials_.back().get()});
    }
    // Pedestrian clothing palettes (V1.2): skin, shirt, trousers, shoes, hair combinations.
    const float skin[][3] = {{0.78f, 0.6f, 0.48f}, {0.55f, 0.38f, 0.28f}, {0.33f, 0.22f, 0.15f}, {0.9f, 0.74f, 0.62f}};
    const float shirt[][3] = {{0.12f, 0.28f, 0.5f}, {0.6f, 0.1f, 0.08f}, {0.85f, 0.85f, 0.82f}, {0.1f, 0.1f, 0.11f},
                              {0.2f, 0.4f, 0.2f}, {0.75f, 0.55f, 0.15f}, {0.45f, 0.2f, 0.45f}, {0.35f, 0.36f, 0.4f}};
    const float trousers[][3] = {{0.1f, 0.1f, 0.12f}, {0.12f, 0.17f, 0.32f}, {0.4f, 0.33f, 0.22f}, {0.25f, 0.25f, 0.27f}};
    const float hair[][3] = {{0.1f, 0.07f, 0.04f}, {0.03f, 0.03f, 0.03f}, {0.55f, 0.4f, 0.2f}, {0.5f, 0.5f, 0.5f}};
    auto mat = [&](const char* name, const float* c, float rough) {
        npc_materials_.push_back(r.create_material(constant_material(name, c[0], c[1], c[2], 0, rough), nullptr, nullptr, nullptr));
        return npc_materials_.back().get();
    };
    const GpuMaterial* shoes = mat("shoes", parts[3].base_color, 0.5f);
    for (int k = 0; k < 16; ++k) {
        npc_material_lists_.push_back({{mat("skin", skin[k % 4], 0.6f)}, {mat("shirt", shirt[(k * 3) % 8], 0.8f)},
                                       {mat("trousers", trousers[(k / 2) % 4], 0.85f)}, {shoes},
                                       {mat("hair", hair[(k / 4 + k) % 4], 0.7f)}});
    }
}

void Game::activate(std::shared_ptr<const Revision> rev) {
    bool first = rev_ == nullptr;
    std::vector<std::pair<std::string, bool>> doors;
    for (const auto& d : interiors_.doors()) doors.push_back({d.def->id, d.open});
    world_.set_revision(rev);
    water_.set_revision(rev.get(), renderer_);
    interiors_.set_revision(rev.get(), &world_);
    for (const auto& [id, open] : doors)
        if (auto* d = interiors_.door(id)) d->open = open;  // persistent door state survives republishing
    rev_ = rev;
    // Kill plane (V1.2): 100 m below the lowest authored content (placement origins, water beds, spawns).
    // Anything that falls below it fell off the edge of the world or through a hole and is recovered.
    double low = 0;
    bool any = false;
    auto lower = [&](double y) { low = any ? std::min(low, y) : y; any = true; };
    for (const auto& p : rev->placements) lower(p.position.y);
    for (const auto& w : rev->water) lower(w.bottom_y);
    for (const auto& sp : rev->spawns) lower(sp.position.y);
    for (const auto& v : rev->vehicles) lower(v.position.y);
    kill_y_ = (any ? low : 0.0) - 100.0;
    log_event("revision " + rev->digest.substr(0, 12) + " active");
    if (!first) {
        // Republished vehicles, matched by feature ID: changed definitions rebuild in place; new ones spawn;
        // removed ones are destroyed unless the player is driving them.
        std::vector<bool> seen(slots_.size(), false);
        for (const auto& vs : rev->vehicles) {
            std::size_t i = 0;
            while (i < slots_.size() && slots_[i]->id != vs.id) ++i;
            if (i == slots_.size()) {
                auto slot = std::make_unique<VehicleSlot>();
                slot->id = vs.id;
                slot->vehicle = std::make_unique<Vehicle>(physics_);
                slot->spawn = vs.position;
                slot->yaw = vs.yaw_deg * kPi / 180.f;
                try {
                    slot->def = parse_vehicle(vs.definition_json);
                    slot->json = vs.definition_json;
                    slot->pending = true;
                } catch (const std::exception& e) {
                    log_event(std::string("vehicle definition rejected: ") + e.what());
                }
                slots_.push_back(std::move(slot));
                seen.push_back(true);
                continue;
            }
            seen[i] = true;
            cur_ = i;
            if (S().vehicle && S().vehicle->valid() && vs.definition_json != S().json) {
                try {
                    VehicleDef def = parse_vehicle(vs.definition_json);
                    S().json = vs.definition_json;
                    replace_vehicle(def);
                } catch (const std::exception& e) {
                    log_event(std::string("updated vehicle definition rejected (previous kept): ") + e.what());
                }
            } else if (S().vehicle && S().vehicle->valid()) {
                acquire_vehicle_visuals();  // asset digests can change with the revision
            }
        }
        for (std::size_t i = slots_.size(); i-- > 0;) {
            if (seen[i] || i == driving_ || slots_[i]->id.empty()) continue;  // keep the driven / default / traffic cars
            cur_ = i;
            release_vehicle_visuals();
            if (S().vehicle) S().vehicle->destroy();
            log_event("vehicle '" + S().def.name + "' removed by the new revision");
            slots_.erase(slots_.begin() + std::ptrdiff_t(i));
            if (driving_ != kNone && driving_ > i) --driving_;
        }
        cur_ = 0;
        rebuild_traffic();
        rebuild_pedestrians();
        rebuild_light_sources();
        if (!slots_.empty()) select_nearest_vehicle();
        return;
    }
    if (!rev->spawns.empty()) {
        spawn_point_ = rev->spawns[0].position;
        spawn_yaw_ = rev->spawns[0].yaw_deg * kPi / 180.f;
    } else if (!rev->placements.empty()) {
        spawn_point_ = rev->placements[0].position + DVec3{2, 0, 2};
    }
    // Every vehicle feature spawns (V1.2). A world without any gets the default hatchback beside the spawn.
    struct Source { std::string id, text; DVec3 pos; float yaw; };
    std::vector<Source> sources;
    for (const auto& vs : rev->vehicles) sources.push_back({vs.id, vs.definition_json, vs.position, vs.yaw_deg * kPi / 180.f});
    // The opt-in wilderness revision starts on foot, without a debug car following travel.
    if (sources.empty() && rev->digest != "worldforge-loweswater-nature")
        sources.push_back({"", read_text(data_dir_ / "vehicles" / "hatchback.json", 1 << 20), spawn_point_ + DVec3{4.0, 0, -3.0}, spawn_yaw_});
    for (const auto& src : sources) {
        auto slot = std::make_unique<VehicleSlot>();
        slot->id = src.id;
        slot->vehicle = std::make_unique<Vehicle>(physics_);
        slot->spawn = src.pos;
        slot->yaw = src.yaw;
        try {
            slot->def = parse_vehicle(src.text);
            slot->json = src.text;
            slot->pending = true;
        } catch (const std::exception& e) {
            log_event(std::string("vehicle definition rejected: ") + e.what());
        }
        slots_.push_back(std::move(slot));
    }
    cur_ = 0;
    rig_.set_yaw(spawn_yaw_);
    rebuild_traffic();
    rebuild_pedestrians();
    rebuild_light_sources();
}

DVec3 Game::ground_below(const DVec3& p, bool& ok) const {
    RayHit hit;
    ok = physics_.raycast(p + DVec3{0, 40, 0}, {0, -120, 0}, hit, false);
    return ok ? hit.point : p;
}

void Game::try_spawn() {
    if (!world_.collision_ready(spawn_point_, 4.f)) return;
    bool ok = false;
    DVec3 g = ground_below(spawn_point_ + DVec3{0, 2, 0}, ok);
    DVec3 feet = ok ? g + DVec3{0, 0.05, 0} : spawn_point_;
    character_->spawn(feet, spawn_yaw_);
    spawned_ = true;
    last_focus_ = feet;
    log_event(format("player %s spawned at (%.2f, %.2f, %.2f)%s", kPlayerId, feet.x, feet.y, feet.z, ok ? "" : " (no ground found)"));
}

void Game::fixed_tick(float dt, const InputState& in) {
    sim_time_ += dt;
    time_s_ += dt;
    if (!rev_) return;
    if (!spawned_) try_spawn();
    for (cur_ = 0; cur_ < slots_.size(); ++cur_)
        if (S().pending && world_.collision_ready(S().spawn, 5.f)) spawn_vehicle_slot();
    if (!slots_.empty()) select_nearest_vehicle();
    interiors_.tick(dt);
    if (++character_poll_ % 60 == 0 && !character_dirs_.empty()) poll_character();  // once a second
    if (!spawned_) return;
    if (travel_) {
        tick_travel(dt);
        last_focus_ = focus();
        return;
    }
    if (in.interact_pressed) interact();
    DVec3 f = focus();
    float look = 4.f + std::min(30.f, length(focus_velocity()) * 0.6f);
    bool ready = world_.collision_ready(f, look);
    if (!ready && !collision_hold_) log_event("collision not ready ahead; holding position");
    if (!ready) world_.note_collision_wait();
    collision_hold_ = !ready;
    if (possession_ == Possession::OnFoot) {
        character_->tick(dt, in, rig_.yaw(), water_, ready);
        if (character_->grounded() && ready) last_safe_ = character_->position();
        if (character_->position().y < kill_y_) {
            DVec3 to = last_safe_ ? *last_safe_ : spawn_point_;
            log_event(format("player %s fell out of the world; returned to (%.1f, %.1f, %.1f)", kPlayerId, to.x, to.y, to.z));
            character_->teleport(to + DVec3{0, 0.05, 0});
        }
    } else if (auto* v = vehicle()) {
        if (in.reset_vehicle) {
            std::string reason;
            recover_vehicle(reason);
        }
        if (ready) v->drive(in.throttle, in.brake, in.steer, in.handbrake);
        else v->drive(0, 0, 0, true);  // hold with the handbrake until collision ahead exists
        if (v->uprightness() < 0.5f && std::fabs(v->forward_speed()) < 2.f) {
            tipped_time_ += dt;
            if (tipped_time_ > 1.5f && notice_ != Notice::Overturned)
                set_notice(Notice::Overturned, "Vehicle overturned: press R (gamepad Back) to recover, or E to exit");
        } else {
            tipped_time_ = 0;
        }
    }
    // Every vehicle: kill plane (back to its spawn, with its driver), pre-step transform for interpolation,
    // water forces (occupied or not).
    for (cur_ = 0; cur_ < slots_.size(); ++cur_) {
        Vehicle* v = S().vehicle && S().vehicle->valid() ? S().vehicle.get() : nullptr;
        if (!v) continue;
        DVec3 p;
        Quat q;
        v->transform(p, q);
        // A parked car whose ground has streamed out would fall through the world: hold it until it returns.
        // (Beyond the world there are no cells, so "ready" is true and the kill plane below still applies.)
        if (!S().traffic && !(possession_ == Possession::Driving && cur_ == driving_)) {
            if (!world_.collision_ready(p, 4.f)) {
                v->freeze();
                v->store_previous();
                S().frozen = true;
                continue;
            }
            if (S().frozen) v->thaw();
        }
        S().frozen = false;
        if (p.y < kill_y_) {
            v->place(S().spawn + DVec3{0, v->def().susp_max + v->def().wheel_radius, 0}, S().yaw);
            v->clear_flood();
            S().flooded_logged = false;
            log_event("vehicle '" + v->def().name + "' fell out of the world; returned to its spawn");
        }
        v->store_previous();
        update_vehicle_water(dt);
        if (possession_ == Possession::Driving && cur_ == driving_) {
            v->transform(p, q);
            // Logical seated position (save/diagnostics). Rendering uses the interpolated vehicle
            // transform directly so the driver cannot lag the car (V1.2 defect V02).
            character_->place(v->seat_position() - DVec3{0, animator_.seated_pelvis_height(), 0}, quat_yaw(q));
        }
    }
    if (!slots_.empty()) select_nearest_vehicle();  // the loop above leaves cur_ == slots_.size()
    update_traffic(dt);
    update_pedestrians(dt);
    if (!slots_.empty()) select_nearest_vehicle();
    refresh_notice();
    last_focus_ = f;
}

void Game::set_notice(Notice kind, std::string text) {
    notice_ = kind;
    message_ = kind == Notice::None ? std::string() : std::move(text);
    notice_time_ = sim_time_;
}

void Game::refresh_notice() {
    if (notice_ == Notice::None) return;
    const Vehicle* v = nullptr;
    if (possession_ == Possession::Driving && driving_ != kNone && driving_ < slots_.size() && slots_[driving_]->vehicle &&
        slots_[driving_]->vehicle->valid())
        v = slots_[driving_]->vehicle.get();
    bool keep = false;
    switch (notice_) {
    case Notice::Flooded: keep = v && v->engine_flooded(); break;
    case Notice::Overturned: keep = v && v->uprightness() < 0.5f; break;
    case Notice::ExitBlocked: keep = v && sim_time_ - notice_time_ < 4.0; break;
    case Notice::None: break;
    }
    if (!keep) set_notice(Notice::None, {});
}

void Game::spawn_vehicle_slot() {
        // Spawn height from the highest ground under every wheel and body corner (the footprint can sit on
        // a kerb or bank), cleared by the wheels' full suspension drop. V1.1 sampled one point and added a
        // constant; a lower body then clipped the towpath edge and flipped at spawn.
        const auto& d = S().def;
        float clearance = 0.05f;
        for (const auto& w : d.wheels) clearance = std::max(clearance, d.susp_max + d.wheel_radius - w.position.y + 0.05f);
        std::vector<Vec3> probes{{0, 0, 0}};
        for (const auto& w : d.wheels) probes.push_back({w.position.x, 0, w.position.z});
        for (float sx : {-1.f, 1.f})
            for (float sz : {-1.f, 1.f})
                probes.push_back({d.body_offset.x + sx * d.body_half_extents.x, 0, d.body_offset.z + sz * d.body_half_extents.z});
        Quat yq = Quat::yaw(S().yaw);
        bool any = false;
        double top = -1e300, bottom_clear = -1e300;
        for (const auto& pr : probes) {
            bool hit = false;
            DVec3 g = ground_below(S().spawn + DVec3(yq.rotate(pr)) + DVec3{0, 2, 0}, hit);
            if (!hit) continue;
            any = true;
            top = std::max(top, g.y);
            // Body corners must clear obstacles by the body's own ground clearance.
            bottom_clear = std::max(bottom_clear, g.y - double(d.body_offset.y - d.body_half_extents.y) + 0.05);
        }
        double y = any ? std::max(top + clearance, bottom_clear) : S().spawn.y + clearance;
        S().vehicle->create(d, {S().spawn.x, y, S().spawn.z}, S().yaw);
        S().vehicle->drive(0, 0, 0, true);  // parked
        acquire_vehicle_visuals();
        S().pending = false;
        if (!S().traffic) log_event("vehicle '" + S().def.name + "' ready");
    }

bool Game::water_at(const DVec3& p, double& surface_y) const {
    auto w = water_.query(p.x, p.z);
    if (!w) return false;
    surface_y = w.surface_y;
    return true;
}

void Game::update_vehicle_water(float dt) {
    auto* v = vehicle();
    if (!v) return;
    DVec3 p;
    Quat q;
    v->transform(p, q);
    double surface = 0;
    bool wet = water_at(p, surface);
    bool was_flooded = v->engine_flooded();
    S().water_depth = v->apply_water(surface, wet, dt);
    if (v->engine_flooded() && !was_flooded && !S().flooded_logged) {
        S().flooded_logged = true;
        log_event("vehicle '" + v->def().name + "' flooded: engine stalled");
        if (possession_ == Possession::Driving && cur_ == driving_) set_notice(Notice::Flooded, "Engine flooded: press E to get out and swim");
    }
}

bool Game::recover_vehicle(std::string& reason) {
    auto* v = vehicle();
    if (!v) {
        reason = "no vehicle";
        return false;
    }
    if (v->uprightness() > 0.7f) {
        reason = "vehicle is upright";
        return false;
    }
    DVec3 p;
    Quat q;
    v->transform(p, q);
    if (Vec3 vel = Vec3(p - v->prev_pos) * 60.f; length(vel) > 4.f) {
        reason = "vehicle still moving";
        return false;
    }
    bool ok = false;
    DVec3 g = ground_below(p + DVec3{0, 3, 0}, ok);
    v->recover(ok ? g.y : p.y);
    if (S().water_depth <= 0) {  // a recovered car on dry land restarts
        v->clear_flood();
        S().flooded_logged = false;
    }
    tipped_time_ = 0;
    if (notice_ == Notice::Overturned) set_notice(Notice::None, {});
    log_event("vehicle '" + v->def().name + "' recovered onto its wheels");
    return true;
}

std::size_t Game::checked_cursor() const {
    if (cur_ >= slots_.size()) {
        BM_ERROR("internal error: vehicle slot cursor %zu with %zu slots (driving %zu); stopping", cur_, slots_.size(),
                 driving_ == kNone ? std::size_t(0) : driving_);
        std::fflush(nullptr);
        std::abort();
    }
    return cur_;
}

DVec3 Game::focus() const {
    if (const VehicleSlot* d = driven_slot()) {
        DVec3 p;
        Quat q;
        d->vehicle->transform(p, q);
        return p;
    }
    return spawned_ ? character_->position() : spawn_point_;
}

Vec3 Game::focus_velocity() const {
    if (const VehicleSlot* d = driven_slot()) {
        DVec3 p;
        Quat q;
        d->vehicle->transform(p, q);
        return Vec3(p - d->vehicle->prev_pos) * 60.f;
    }
    return character_->velocity();
}

bool Game::interact() {
    if (!spawned_) return false;
    if (possession_ == Possession::Driving) {
        std::string reason;
        return exit_vehicle(reason);
    }
    if (!slots_.empty()) select_nearest_vehicle();
    if (auto* v = vehicle()) {
        DVec3 door = v->to_world(v->def().seat + Vec3{0.9f, -0.6f, 0});
        DVec3 c = character_->position();
        if (std::hypot(door.x - c.x, door.z - c.z) < 2.2 && std::fabs(door.y - c.y) < 1.5) return enter_vehicle();
    }
    if (auto* d = interiors_.nearest_door(character_->position(), 2.0f)) {
        interiors_.toggle_door(d->def->id);
        log_event("door " + d->def->id + (d->open ? " opened" : " closed"));
        return true;
    }
    return false;
}

bool Game::enter_vehicle() {
    auto* v = vehicle();
    if (!v || possession_ == Possession::Driving) return false;
    possession_ = Possession::Driving;
    driving_ = cur_;
    tipped_time_ = 0;
    set_notice(Notice::None, {});  // nothing from the previous vehicle carries over
    character_->set_enabled(false);
    rig_.set_mode(CameraMode::Vehicle);
    log_event(std::string("player ") + kPlayerId + " entered vehicle '" + v->def().name + "' (driver seat)");
    return true;
}

bool Game::choose_exit(DVec3& exit, bool& swim_exit) const {
    swim_exit = false;
    const Vehicle* v = S().vehicle && S().vehicle->valid() ? S().vehicle.get() : nullptr;
    if (!v) return false;
    const auto& cfg = character_->config();
    float half = 0.5f * (cfg.height - 2 * cfg.radius);
    auto over_water = [this](const DVec3& p) {
        auto w = water_.query(p.x, p.z);
        return w && p.y < w.surface_y + 0.05;
    };
    if (v->find_exit(half, cfg.radius, exit, over_water)) return true;
    // In water every dry exit is over water. Leave into the water as a swimmer instead of trapping
    // the player (V1.2 defect V06); geometry-blocked exits on land still refuse (AC-09).
    auto at = [this](const DVec3& p, double& y) { return water_at(p, y); };
    double swim_feet = cfg.height - 0.35;  // Character swim height: head 0.35 m above the surface
    swim_exit = v->find_water_exit(half, cfg.radius, swim_feet, at, exit);
    return swim_exit;
}

bool Game::exit_vehicle(std::string& reason) {
    auto* v = vehicle();
    if (!v || possession_ != Possession::Driving) {
        reason = "not driving";
        return false;
    }
    DVec3 exit;
    bool swim_exit = false;
    bool found = choose_exit(exit, swim_exit);
    if (!found) {
        reason = "all exits blocked";
        set_notice(Notice::ExitBlocked, "Cannot exit: all exits are blocked");
        log_event(std::string("player ") + kPlayerId + " exit refused: all exits blocked (remains seated)");
        return false;
    }
    v->drive(0, 0, 0, true);  // parking brake: an empty car must not roll away on a slope (dev world ramp)
    character_->set_enabled(true);
    character_->teleport(exit);
    possession_ = Possession::OnFoot;
    driving_ = kNone;
    tipped_time_ = 0;
    set_notice(Notice::None, {});  // vehicle notices end with the drive (V1.3 defect H01)
    rig_.set_mode(CameraMode::Follow);
    log_event(format("player %s exited vehicle%s at (%.2f, %.2f, %.2f)", kPlayerId, swim_exit ? " into water" : "", exit.x, exit.y,
                     exit.z));
    return true;
}

std::int64_t Game::character_stamp() const {
    for (const auto& dir : character_dirs_) {
        std::error_code ec;
        auto t = fs::last_write_time(dir / "character.json", ec);
        if (!ec) return std::int64_t(t.time_since_epoch().count()) ^ std::int64_t(std::hash<std::string>{}(dir.string()));
    }
    return 0;
}

void Game::poll_character() {
    // Publish Character writes character.json last (atomic replace), so its timestamp marks a complete package.
    std::int64_t stamp = character_stamp();
    if (stamp == character_stamp_) return;
    character_stamp_ = stamp;
    if (stamp == 0) return;  // package removed: keep the current character until restart
    log_event("character package changed; reloading");
    load_character(character_dirs_);
}

void Game::load_character(const std::vector<fs::path>& dirs) {
    character_dirs_ = dirs;
    character_stamp_ = character_stamp();
    for (const auto& dir : dirs) {
        std::error_code ec;
        if (!fs::is_regular_file(dir / "character.json", ec)) continue;
        std::string error;
        if (animator_.load_package(dir.string(), error)) {
            skin_mesh_.reset();  // a reload replaces the mesh (or drops it when the package has none)
            skin_remap_.clear();
            skin_gpu_.reset();
            skin_materials_.clear();
            skin_material_list_.clear();
            std::string missing;
            for (auto st : {MoveState::Jump, MoveState::Fall, MoveState::Land, MoveState::Swim, MoveState::Seated})
                if (!animator_.has_clip(st)) missing += std::string(missing.empty() ? "" : ", ") + move_state_name(st);
            log_event(format("character '%s' loaded: %d joints%s%s", dir.filename().string().c_str(), animator_.joint_count(),
                             missing.empty() ? "" : "; idle stands in for ", missing.c_str()));
            std::error_code ec2;
            if (fs::is_regular_file(dir / "body.skm", ec2)) {
                try {
                    auto mesh = std::make_unique<SkinnedMesh>(parse_skm1(read_file(dir / "body.skm", 64ull << 20)));
                    std::vector<int> remap;
                    for (const auto& name : mesh->joint_names) {
                        int j = animator_.joint_index(name);
                        require(j >= 0, "skinned mesh joint '" + name + "' is not in the skeleton");
                        remap.push_back(j);
                    }
                    skin_remap_ = std::move(remap);
                    skin_mesh_ = std::move(mesh);
                    character_dir_ = dir;
                    skin_textures_.clear();
                    auto doc = nlohmann::json::parse(read_text(dir / "character.json", 4u << 20));
                    if (doc.contains("materials")) {
                        for (const auto& m : doc["materials"]) {
                            std::array<std::string, 3> t;
                            const char* roles[3] = {"base", "normal", "orm"};
                            for (int k = 0; k < 3; ++k) {
                                std::string rel = m.value(roles[k], std::string());
                                require(rel.empty() || (rel.rfind("textures/", 0) == 0 && rel.find("..") == std::string::npos),
                                        "character: unsafe texture path");
                                t[size_t(k)] = rel;
                            }
                            skin_textures_.push_back(t);
                        }
                    }
                    log_event(format("skinned mesh: %zu vertices, %zu triangles, %zu materials", skin_mesh_->base.vertices.size(),
                                     skin_mesh_->base.indices.size() / 3, skin_mesh_->materials.size()));
                } catch (const std::exception& e) {
                    log_event(std::string("skinned mesh rejected (segments drawn instead): ") + e.what());
                }
            }
        } else {
            log_event("character in " + dir.string() + " rejected (procedural character kept): " + error);
        }
        return;
    }
}

namespace {
constexpr double kTravelHoldY = 700.0;  // above any ground in the county, while the destination streams in
constexpr float kTravelBesideM = 3.5f;  // an unoccupied car arrives this far east of the player
}  // namespace

bool Game::travel(double x, double z, std::optional<double> y) {
    if (!spawned_ || !std::isfinite(x) || !std::isfinite(z)) return false;
    const DVec3 from = travel_ ? travel_->from : focus();
    travel_ = Travel{x, z, y, from};
    set_notice(Notice::None, {});
    log_event(format("travelling to (%.0f, %.0f)", x, z));
    hold_for_travel();
    return true;
}

void Game::hold_for_travel() {
    const bool driving = possession_ == Possession::Driving;
    const DVec3 up{travel_->x, kTravelHoldY, travel_->z};
    if (!driving) character_->teleport(up);
    if (free_camera()) rig_.set_free_position(up);  // Studio streams around its camera
    if (auto* v = vehicle()) {  // the driven car, otherwise the nearest one comes along
        DVec3 p;
        Quat q;
        v->transform(p, q);
        v->place(up + DVec3{driving ? 0.0 : kTravelBesideM, 0, 0}, quat_yaw(q));
        v->freeze();
    }
}

void Game::tick_travel(float dt) {
    Travel& t = *travel_;
    t.waited += dt;
    auto* v = vehicle();
    if (v) {
        v->freeze();
        v->store_previous();
    }
    const bool ready = world_.collision_ready({t.x, 0, t.z}, 12.f);
    if (!ready) {
        world_.note_collision_wait();
        if (t.waited < 30.f) return;
    }
    const double top = t.y ? *t.y + 2.0 : kTravelHoldY - 1.0;
    const auto ground = [&](double x, double z, double& out) {
        RayHit hit;
        if (!physics_.raycast_static({x, top, z}, {0.f, -1400.f, 0.f}, hit, {})) return false;
        out = hit.point.y;
        return true;
    };
    double here = 0;
    if (!ready || !ground(t.x, t.z, here)) {
        if (t.fallbacks < 2) {
            const DVec3 back = t.fallbacks == 0 ? t.from : spawn_point_;
            log_event(format("travel: no ground at (%.0f, %.0f); going back", t.x, t.z));
            travel_ = Travel{back.x, back.z, back.y, spawn_point_, 0.f, t.fallbacks + 1};
            hold_for_travel();
            return;
        }
        here = spawn_point_.y;
    }
    const DVec3 feet{t.x, here + 0.05, t.z};
    const bool driving = possession_ == Possession::Driving;
    if (v) {
        DVec3 p;
        Quat q;
        v->transform(p, q);
        const float yaw = quat_yaw(q);
        const double cx = t.x + (driving ? 0.0 : kTravelBesideM), cz = t.z;
        // Highest ground under the body, so a slope never starts inside it.
        const Quat turn = Quat::yaw(yaw);
        const Vec3 half = v->def().body_half_extents;
        double highest = here, g = 0;
        for (const Vec3& corner : {Vec3{0, 0, 0}, Vec3{-half.x, 0, -half.z}, Vec3{half.x, 0, -half.z},
                                   Vec3{-half.x, 0, half.z}, Vec3{half.x, 0, half.z}}) {
            const Vec3 o = turn.rotate(corner);
            if (ground(cx + o.x, cz + o.z, g)) highest = std::max(highest, g);
        }
        v->place({cx, highest - v->lowest_wheel_point() + 0.05, cz}, yaw);
    }
    if (!driving) character_->teleport(feet);
    if (free_camera()) {
        rig_.set_free_position(feet + DVec3{0, 120, 180});
        rig_.set_yaw(0);
        rig_.set_pitch(-0.55f);
    }
    last_safe_ = feet;
    collision_hold_ = false;
    log_event(format("arrived at (%.0f, %.1f, %.0f) after %.1f s", feet.x, feet.y, feet.z, t.waited));
    travel_.reset();
}

void Game::teleport(const DVec3& feet) {
    travel_.reset();
    if (possession_ == Possession::Driving) {
        character_->set_enabled(true);
        possession_ = Possession::OnFoot;
    driving_ = kNone;
        rig_.set_mode(CameraMode::Follow);
    }
    if (!spawned_) {
        spawn_point_ = feet;
        return;
    }
    character_->teleport(feet);
    log_event(format("teleport to (%.1f, %.1f, %.1f)", feet.x, feet.y, feet.z));
}

void Game::toggle_free_camera() {
    if (rig_.mode() == CameraMode::Free) {
        rig_.set_mode(possession_ == Possession::Driving ? CameraMode::Vehicle : CameraMode::Follow);
    } else {
        rig_.set_free_position(rig_.position());
        rig_.set_mode(CameraMode::Free);
    }
}

float Game::time_of_day_hours() const { return float(std::fmod(time_s_ * clock_rate / 3600.0, 24.0)); }
void Game::set_time_of_day(float hours) { time_s_ = double(hours) * 3600.0 / clock_rate; }

Lighting Game::lighting() const {
    Lighting L;
    // Approximate solar position for Manchester (53.48 N) with a late-spring declination.
    const float lat = 53.48f * kPi / 180.f, dec = 12.f * kPi / 180.f;
    float H = (time_of_day_hours() - 12.f) * 15.f * kPi / 180.f;
    float sin_el = std::sin(lat) * std::sin(dec) + std::cos(lat) * std::cos(dec) * std::cos(H);
    float el = std::asin(clampf(sin_el, -1, 1));
    float az = std::atan2(-std::sin(H), std::tan(dec) * std::cos(lat) - std::sin(lat) * std::cos(H));  // from north, clockwise
    Vec3 sun{std::cos(el) * std::sin(az), std::sin(el), -std::cos(el) * std::cos(az)};
    float day = clampf((sin_el + 0.08f) / 0.25f, 0, 1);  // smooth twilight
    if (sin_el > 0.02f) {
        L.sun_dir = normalize(sun);
        L.sun_intensity = 2.5f * clampf(sin_el / 0.3f, 0.25f, 1.f);
        float warm = clampf(1.f - sin_el / 0.35f, 0, 1);
        L.sun_color = lerp(Vec3{1.0f, 0.95f, 0.88f}, Vec3{1.0f, 0.62f, 0.35f}, warm);
    } else {
        // Night: dim cool moonlight from the opposite side of the sky.
        L.sun_dir = normalize(Vec3{-sun.x, std::max(0.35f, -sun.y), -sun.z});
        L.sun_intensity = 0.12f;
        L.sun_color = {0.6f, 0.7f, 1.0f};
    }
    L.sky_zenith = lerp(Vec3{0.01f, 0.015f, 0.04f}, Vec3{0.22f, 0.42f, 0.78f}, day);
    L.sky_horizon = lerp(Vec3{0.03f, 0.04f, 0.08f}, Vec3{0.66f, 0.74f, 0.86f}, day);
    L.ground = lerp(Vec3{0.02f, 0.02f, 0.025f}, Vec3{0.28f, 0.26f, 0.23f}, day);
    L.ambient = 0.3f + 0.5f * day;
    L.exposure = 0.85f + (1 - day) * 1.5f;
    L.lights_on = 1.f - day;  // street lamps and windows come on through dusk
    return L;
}

void Game::frame(float dt, float alpha, const InputState& in, Camera& cam) {
    if (in.toggle_free_camera) toggle_free_camera();
    DVec3 target;
    float target_yaw = 0;
    std::uint32_t ignore = 0xffffffffu;
    if (possession_ == Possession::Driving && vehicle()) {
        DVec3 p;
        Quat q;
        S().vehicle->transform(p, q);
        target = lerp(S().vehicle->prev_pos, p, double(alpha));
        target_yaw = quat_yaw(q);
        ignore = S().vehicle->body();
    } else {
        target = lerp(character_->previous_position(), character_->position(), double(alpha));
        target.y+=character_->eye_height()-1.634f;
    }
    // Water under the camera pivot: keep the camera above the surface (swimming, wading, driving through a ford).
    double floor_y = CameraRig::kNoFloor;
    if (auto w = water_.query(target.x, target.z); w && target.y + 1.5 > w.surface_y) floor_y = w.surface_y;  // pivot (head height) above the surface
    rig_.update(dt, in, target, target_yaw, &physics_, ignore, floor_y);
    rig_.fill(cam);
    cam.far_m = world_.has_base_terrain() ? std::max(Camera{}.far_m, world_.config().terrain_radius * 1.25f) : Camera{}.far_m;
    // Matrices for portal visibility (the renderer recomputes them with the real aspect ratio).
    float aspect = renderer_ && renderer_->height() > 0 ? float(renderer_->width()) / float(renderer_->height()) : 16.f / 9.f;
    cam.view = Mat4::look_to({0, 0, 0}, cam.forward, cam.up);
    cam.proj = Mat4::perspective_reversed(cam.fov_y, aspect, cam.near_m, cam.far_m);
    cam.view_proj = cam.view * cam.proj;
    cam.frustum = Frustum::from(cam.view_proj, true);
    interiors_.update_visibility(cam);
    const auto& c = *character_;
    animator_.update(dt, c.state(), c.horizontal_speed(), c.velocity().y, c.config().anim_walk_ref, c.config().anim_run_ref);
    // Foot IK (V1.2): plant the feet on kerbs, steps and slopes. Ground heights under each foot come from
    // ray casts (static geometry), relative to the capsule's feet; physics keeps the capsule authoritative.
    if (spawned_ && possession_ == Possession::OnFoot) {
        MoveState st = c.state();
        bool grounded = st == MoveState::Idle || st == MoveState::Walk || st == MoveState::Run || st == MoveState::Land ||
                        st == MoveState::Wade;
        float off[2] = {0, 0};
        Vec3 normal[2] = {{0, 1, 0}, {0, 1, 0}};
        if (grounded) {
            DVec3 feet = c.position();
            Quat yq = Quat::yaw(c.yaw());
            for (int side = 0; side < 2; ++side) {
                Vec3 local = animator_.foot_position(side == 0);
                DVec3 w = feet + DVec3(yq.rotate({local.x, 0.f, local.z}));
                RayHit hit;
                if (physics_.raycast(w + DVec3{0, 0.6, 0}, {0, -1.2f, 0}, hit, false)) {
                    off[side] = float(hit.point.y - feet.y);
                    normal[side] = yq.conjugate().rotate(hit.normal);  // character space
                }
            }
        }
        animator_.apply_foot_ik(off[0], off[1], dt, normal[0], normal[1]);
    }
}

void Game::render(Renderer& r, const Camera& cam, float alpha, bool external_player) {
    water_.render(r, cam);
    // An authored character without a seated clip would stand through the roof: hide it while driving.
    bool hide_driver = possession_ == Possession::Driving && vehicle() &&
                       (S().vehicle->def().hide_driver || !animator_.has_clip(MoveState::Seated));
    if (spawned_ && unit_box_ && !hide_driver && !external_player) {
        DVec3 feet = lerp(character_->previous_position(), character_->position(), double(alpha));
        float yaw = character_->previous_yaw() + wrap_angle(character_->yaw() - character_->previous_yaw()) * alpha;
        Mat4 world = Mat4::trs(Vec3(feet - cam.position), Quat::yaw(yaw), 1.f);
        if (possession_ == Possession::Driving && vehicle()) {
            // Seated: rigidly attached to the interpolated vehicle (pitch and roll included), so the
            // driver neither lags the car by a tick nor stays upright through the roof (V02, V04).
            DVec3 vp;
            Quat vq;
            S().vehicle->interpolated(alpha, vp, vq);
            Vec3 seat_origin = S().vehicle->def().seat - Vec3{0, animator_.seated_pelvis_height(), 0};
            world = Mat4::translation(seat_origin) * Mat4::trs(Vec3(vp - cam.position), vq, 1.f);
        }
        const auto& models = animator_.model_matrices();
        if (skin_mesh_ && renderer_) {
            if (!skin_gpu_) {
                skin_gpu_ = r.create_mesh(skin_mesh_->base, "player skinned", true);
                for (std::size_t k = 0; k < skin_mesh_->materials.size(); ++k) {
                    const auto& m = skin_mesh_->materials[k];
                    std::shared_ptr<GpuTexture> tex[3];
                    for (int role = 0; role < 3 && k < skin_textures_.size(); ++role) {
                        const std::string& rel = skin_textures_[k][size_t(role)];
                        if (rel.empty()) continue;
                        try {  // a bad texture falls back to the constants; the character still draws
                            Bytes bytes = read_file(character_dir_ / rel, 256ull << 20);
                            tex[role] = r.create_texture(parse_dds(bytes), "character " + rel, 0);
                        } catch (const std::exception& e) {
                            log_event("character texture " + rel + " rejected: " + e.what());
                        }
                    }
                    skin_materials_.push_back(r.create_material(constant_material("character", m.rgba[0], m.rgba[1], m.rgba[2], m.metallic, m.roughness),
                                                                tex[0], tex[1], tex[2]));
                    skin_material_list_.push_back(skin_materials_.back().get());
                }
            }
            // CPU skinning (ADR-018): skin[j] = inverse(bind) * pose, in character space.
            const auto& rest = animator_.rest_models();
            skin_matrices_.resize(skin_remap_.size());
            for (std::size_t k = 0; k < skin_remap_.size(); ++k) {
                std::size_t j = std::size_t(skin_remap_[k]);
                skin_matrices_[k] = inverse(rest[j]) * models[j];
            }
            skin_vertices(*skin_mesh_, skin_matrices_, skin_scratch_);
            r.update_mesh_vertices(*skin_gpu_, skin_scratch_.data(), skin_scratch_.size());
            DrawInstance di;
            di.mesh = skin_gpu_.get();
            di.materials = &skin_material_list_;
            rows_from(world, di.rows);
            di.center = world.transform_point(skin_gpu_->bounds.center());
            di.radius = skin_gpu_->radius;
            di.visible = cam.frustum.sphere_visible(di.center, di.radius);
            di.cast_shadow = true;
            r.submit(di);
        }
        for (const auto& part : animator_.parts()) {
            if (skin_mesh_ && renderer_) break;
            Mat4 m = scale_matrix(part.half_extents) * Mat4::translation(part.offset) * models[size_t(part.joint)] * world;
            DrawInstance di;
            di.mesh = unit_box_.get();
            di.materials = &part_material_lists_[size_t(part.material)];
            rows_from(m, di.rows);
            di.center = m.transform_point({0, 0, 0});
            di.radius = length(part.half_extents);
            di.visible = cam.frustum.sphere_visible(di.center, di.radius);
            di.cast_shadow = true;
            r.submit(di);
        }
    }
    if (renderer_) {
        std::size_t keep = cur_;
        for (cur_ = 0; cur_ < slots_.size(); ++cur_) render_vehicle(r, cam, alpha);
        cur_ = keep;
        render_pedestrians(r, cam, alpha);
    }
}

void Game::render_vehicle(Renderer& r, const Camera& cam, float alpha) {
    if (auto* v = vehicle()) {
        if (!S().car_body) {
            // Build the placeholder car meshes from the vehicle definition (original geometry).
            const auto& d = v->def();
            MeshData m;
            std::vector<std::vector<std::uint32_t>> slots(5);
            for (const auto& b : placeholder_body_boxes(d)) add_box(m, b.slot, b.center, b.half, slots);
            finish_mesh(m, slots);
            S().car_body = r.create_mesh(m, "car body");
            MeshData w;
            std::vector<std::vector<std::uint32_t>> ws(2);
            add_cylinder_x(w, d.wheel_radius, d.wheel_width * 0.5f, 20, 0, 1, ws);
            finish_mesh(w, ws);
            S().car_wheel = r.create_mesh(w, "car wheel");
            S().car_materials = {r.create_material(constant_material("paint", d.paint[0], d.paint[1], d.paint[2], 0.4f, 0.35f), nullptr, nullptr, nullptr),
                              r.create_material(constant_material("car glass", 0.05f, 0.07f, 0.09f, 0.0f, 0.08f), nullptr, nullptr, nullptr),
                              r.create_material(constant_material("trim", 0.03f, 0.03f, 0.03f, 0.0f, 0.6f), nullptr, nullptr, nullptr),
                              r.create_material(emissive_material("headlight", 0.95f, 0.93f, 0.85f, 3.0f), nullptr, nullptr, nullptr),
                              r.create_material(emissive_material("tail light", 0.8f, 0.05f, 0.03f, 2.0f), nullptr, nullptr, nullptr)};
            S().wheel_materials = {r.create_material(constant_material("tyre", 0.02f, 0.02f, 0.02f, 0, 0.9f), nullptr, nullptr, nullptr),
                                r.create_material(constant_material("hub", 0.6f, 0.6f, 0.62f, 1.0f, 0.35f), nullptr, nullptr, nullptr)};
            for (auto& mm : S().car_materials) S().car_material_list.push_back(mm.get());
            for (auto& mm : S().wheel_materials) S().wheel_material_list.push_back(mm.get());
        }
        DVec3 ip;
        Quat iq;
        v->interpolated(alpha, ip, iq);
        Mat4 body_world = Mat4::trs(Vec3(ip - cam.position), iq, 1.f);
        DrawInstance di;
        const GpuMesh* body = S().visuals.empty() ? nullptr : visual_ready(S().visuals[0]);
        di.mesh = body ? body : S().car_body.get();
        di.materials = body ? &S().visuals[0].resolved : &S().car_material_list;
        rows_from(body_world, di.rows);
        di.center = Vec3(ip - cam.position) + iq.rotate(di.mesh->bounds.center());
        di.radius = di.mesh->radius;
        di.visible = cam.frustum.sphere_visible(di.center, di.radius);
        r.submit(di);
        for (std::size_t i = 0; i < v->wheel_count(); ++i) {
            // Wheels = interpolated body * wheel-in-vehicle-frame. V1.1 drew them at the current physics
            // tick while the body was interpolated, so at render rates above 60 Hz they visibly
            // separated from the body and appeared doubled at speed (V1.2 defect V01).
            Vec3 wl;
            Quat wq;
            v->wheel_local_transform(i, wl, wq);
            Mat4 wm = Mat4::trs(wl, wq, 1.f) * body_world;
            DrawInstance wd;
            const GpuMesh* wheel = i + 1 < S().visuals.size() ? visual_ready(S().visuals[i + 1]) : nullptr;
            wd.mesh = wheel ? wheel : S().car_wheel.get();
            wd.materials = wheel ? &S().visuals[i + 1].resolved : &S().wheel_material_list;
            rows_from(wm, wd.rows);
            wd.center = wm.transform_point({0, 0, 0});
            wd.radius = wd.mesh->radius;
            wd.visible = cam.frustum.sphere_visible(wd.center, wd.radius);
            r.submit(wd);
        }
    }
}

bool Game::save(const fs::path& path, std::string& error, SaveFault fault) {
    if (!rev_ || !spawned_) {
        error = "nothing to save yet";
        return false;
    }
    SaveGame s;
    s.world = rev_->world.empty() ? "00000000-0000-0000-0000-000000000000" : rev_->world;
    s.world_revision = rev_->digest;
    s.player = kPlayerId;
    s.position = character_->position();
    if (possession_ == Possession::Driving && vehicle()) {
        DVec3 exit;
        bool swim = false;
        if (choose_exit(exit, swim)) s.position = exit;  // a load puts the player where an exit would
    }
    s.spawn = spawn_point_;
    s.time_seconds = time_s_;
    for (const auto& d : interiors_.doors()) s.doors.push_back({d.def->id, d.open});
    if (settings) {
        s.volume = settings->volume;
        s.invert_y = settings->invert_y;
    }
    bool ok = write_save(path, s, error, fault);
    log_event(ok ? "saved to " + path.filename().string() : "save failed: " + error);
    return ok;
}

bool Game::load(const fs::path& path, std::string& error) {
    bool backup = false;
    auto s = read_save(path, error, &backup);
    if (!s) {
        log_event("load rejected: " + error);
        return false;
    }
    std::string world = rev_->world.empty() ? "00000000-0000-0000-0000-000000000000" : rev_->world;
    if (s->world != world) {
        error = "save belongs to a different world";
        log_event("load rejected: " + error);
        return false;
    }
    for (const auto& [id, open] : s->doors) {
        if (!interiors_.door(id)) {
            error = "save references unknown door " + id;
            log_event("load rejected: " + error);
            return false;  // validated before applying anything
        }
    }
    if (s->player != kPlayerId) {
        error = "save belongs to another player profile";
        log_event("load rejected: " + error);
        return false;
    }
    // Apply (immutable world assets are untouched; only runtime state changes).
    if (s->world_revision != rev_->digest) log_event("note: save was written against revision " + s->world_revision.substr(0, 12));
    for (const auto& [id, open] : s->doors) interiors_.door(id)->open = open;
    if (settings && (settings->invert_y != s->invert_y || settings->volume != s->volume)) {
        settings->invert_y = s->invert_y;
        settings->volume = s->volume;
        settings_changed = true;
    }
    spawn_point_ = s->spawn;
    time_s_ = s->time_seconds;
    teleport(s->position);
    log_event(std::string("loaded ") + path.filename().string() + (backup ? " (from backup)" : ""));
    return true;
}

}  // namespace bm

namespace bm {

// ---- ambient traffic (V1.2) ---------------------------------------------------------------------------------
void Game::set_traffic(int n, std::uint64_t seed) {
    traffic_target_ = std::clamp(n, 0, 64);
    traffic_rng_.state = seed ? seed * 0x9E3779B97F4A7C15ull : 0x9E3779B97F4A7C15ull;
    if (rev_) rebuild_traffic();
}

std::size_t Game::slot_index(const VehicleSlot* slot) const {
    for (std::size_t i = 0; i < slots_.size(); ++i)
        if (slots_[i].get() == slot) return i;
    return kNone;
}

void Game::remove_slot(std::size_t i) {
    cur_ = i;
    release_vehicle_visuals();
    if (S().vehicle) S().vehicle->destroy();
    slots_.erase(slots_.begin() + std::ptrdiff_t(i));
    if (driving_ != kNone && driving_ > i) --driving_;
    cur_ = 0;
    if (!slots_.empty()) select_nearest_vehicle();  // keep cur_ on the driven/nearest vehicle
}

void Game::rebuild_traffic() {
    for (std::size_t i = slots_.size(); i-- > 0;)
        if (slots_[i]->traffic && i != driving_) remove_slot(i);
    ai_.clear();
    lanes_ = LaneGraph{};
    if (traffic_target_ <= 0 || !rev_) return;
    lanes_.build(rev_->roads, true);
    if (traffic_json_.empty()) {
        traffic_json_ = read_text(data_dir_ / "vehicles" / "hatchback.json", 1 << 20);
        try {
            traffic_def_ = parse_vehicle(traffic_json_);
        } catch (const std::exception& e) {
            log_event(std::string("traffic vehicle definition rejected: ") + e.what());
            traffic_json_.clear();
        }
    }
    log_event(format("traffic: %zu lanes from %zu roads (up to %d cars)", lanes_.lanes.size(), rev_->roads.size(), traffic_target_));
}

bool Game::spawn_traffic_car(const DVec3& f) {
    const int n = int(lanes_.lanes.size());
    for (int attempt = 0; attempt < 16; ++attempt) {
        int lane = traffic_rng_.below(n);
        const Lane& L = lanes_.lanes[std::size_t(lane)];
        if (L.length() < 12.0) continue;
        double s = 4.0 + traffic_rng_.uniform() * (L.length() - 8.0);
        DVec3 p = lanes_.point_at(lane, s);
        double d = std::hypot(p.x - f.x, p.z - f.z);
        if (d < 30.0 || d > 180.0) continue;
        bool clear = true;
        for (const auto& slot : slots_) {
            DVec3 q = slot->spawn;
            if (slot->vehicle && slot->vehicle->valid()) {
                Quat r;
                slot->vehicle->transform(q, r);
            }
            if (std::hypot(q.x - p.x, q.z - p.z) < 14.0) clear = false;
        }
        if (spawned_) {
            DVec3 c = character_->position();
            if (std::hypot(c.x - p.x, c.z - p.z) < 14.0) clear = false;
        }
        if (!clear || !world_.collision_ready(p, 6.f)) continue;
        DVec3 dir = lanes_.direction_at(lane, s);
        auto slot = std::make_unique<VehicleSlot>();
        slot->traffic = true;
        slot->vehicle = std::make_unique<Vehicle>(physics_);
        slot->spawn = p;
        slot->yaw = float(std::atan2(-dir.x, -dir.z));
        slot->def = traffic_def_;
        // Common real-world paint colours (linear RGB): silver, white, black, grey, dark blue, red, dark green, beige.
        static const float kPaint[][3] = {{0.55f, 0.56f, 0.58f}, {0.80f, 0.80f, 0.78f}, {0.02f, 0.02f, 0.025f},
                                          {0.18f, 0.19f, 0.20f}, {0.03f, 0.06f, 0.20f}, {0.50f, 0.04f, 0.03f},
                                          {0.03f, 0.12f, 0.06f}, {0.45f, 0.38f, 0.26f}};
        const float* paint = kPaint[traffic_rng_.below(int(sizeof(kPaint) / sizeof(kPaint[0])))];
        for (int c = 0; c < 3; ++c) slot->def.paint[c] = paint[c];
        slot->json = traffic_json_;
        slot->pending = true;
        AiCar car;
        car.slot = slot.get();
        car.lane = lane;
        car.s = s;
        car.pace = float(0.85 + 0.25 * traffic_rng_.uniform());
        car.serial = ++traffic_serial_;
        slots_.push_back(std::move(slot));
        ai_.push_back(car);
        return true;
    }
    return false;
}

void Game::update_traffic(float dt) {
    if (traffic_target_ <= 0 || lanes_.empty() || traffic_json_.empty()) return;
    DVec3 f = focus();
    for (std::size_t k = ai_.size(); k-- > 0;) {
        AiCar& a = ai_[k];
        std::size_t idx = slot_index(a.slot);
        if (idx == kNone) {
            ai_.erase(ai_.begin() + std::ptrdiff_t(k));
            continue;
        }
        if (idx == driving_) {  // the player took this car: it is an ordinary vehicle from now on
            a.slot->traffic = false;
            ai_.erase(ai_.begin() + std::ptrdiff_t(k));
            log_event("traffic car taken by the player");
            continue;
        }
        Vehicle* v = a.slot->vehicle.get();
        if (a.slot->pending || !v || !v->valid()) {
            a.age += dt;
            if (a.age > 10.f) {
                remove_slot(idx);
                ai_.erase(ai_.begin() + std::ptrdiff_t(k));
            }
            continue;
        }
        DVec3 p;
        Quat q;
        v->transform(p, q);
        double dist = std::hypot(p.x - f.x, p.z - f.z);
        // Out of sight: far away, or behind the camera and not right next to the player.
        double cy = rig_.yaw();
        bool behind = (p.x - f.x) * -std::sin(cy) + (p.z - f.z) * -std::cos(cy) < 0.0;
        bool unseen = dist > 40.0 || (behind && dist > 12.0);
        bool overturned = v->uprightness() < 0.3f;
        if (std::fabs(v->forward_speed()) < 0.3f) a.blocked += dt;
        else a.blocked = 0.f;
        if (dist > 260.0 || (a.stuck > 15.f && unseen) || (a.stuck > 45.f && dist > 20.0) || (overturned && unseen) ||
            (a.blocked > 25.f && unseen)) {
            remove_slot(idx);
            ai_.erase(ai_.begin() + std::ptrdiff_t(k));
            continue;
        }
        const Lane* L = &lanes_.lanes[std::size_t(a.lane)];
        a.s = lanes_.project(a.lane, p, a.s, 30.0);
        auto choose_next = [&](const Lane& from) {
            std::vector<int> onward;
            for (int n : from.next) {
                const Lane* nl = &lanes_.lanes[std::size_t(n)];
                if (nl->connector && !nl->next.empty()) nl = &lanes_.lanes[std::size_t(nl->next[0])];  // across the junction
                if (!(nl->next.size() == 1 && nl->next[0] == nl->reverse)) onward.push_back(n);  // not into a dead end
            }
            const auto& pool = onward.empty() ? from.next : onward;
            return pool[std::size_t(traffic_rng_.below(int(pool.size())))];
        };
        if (a.next < 0 && L->length() - a.s < 35.0 && !L->next.empty() && L->next[0] != L->reverse)
            a.next = choose_next(*L);
        // Move onto the next lane at the end of this one, or as soon as the car is nearer the next lane (a car
        // that restarts a little off its path at a junction would otherwise never reach the switch point).
        bool nearer_next = false;
        if (a.next >= 0 && L->length() - a.s < 12.0) {
            DVec3 on_cur = lanes_.point_at(a.lane, a.s);
            double sn = lanes_.project(a.next, p, 0.0, 20.0);
            DVec3 on_next = lanes_.point_at(a.next, sn);
            nearer_next = sn > 0.5 && std::hypot(p.x - on_next.x, p.z - on_next.z) < std::hypot(p.x - on_cur.x, p.z - on_cur.z);
        }
        if (a.next >= 0 && (a.s >= L->length() - 1.5 || nearer_next)) {
            a.lane = a.next;
            a.next = -1;
            a.s = lanes_.project(a.lane, p, 0.0, 15.0);
            L = &lanes_.lanes[std::size_t(a.lane)];
            if (L->length() - a.s < 35.0 && !L->next.empty() && L->next[0] != L->reverse)
                a.next = choose_next(*L);
        }
        // Lost (pushed or wandered more than 8 m off its lane): re-acquire the nearest lane heading the car's way;
        // if there is none within 10 m, stop and leave (despawned below once out of sight, or after 20 s).
        {
            DVec3 on = lanes_.point_at(a.lane, a.s);
            if (std::hypot(p.x - on.x, p.z - on.z) > 8.0) {
                Vec3 cf = q.rotate({0, 0, -1});
                int best = -1;
                double best_d = 10.0, best_s = 0.0;
                for (std::size_t li = 0; li < lanes_.lanes.size(); ++li) {
                    double sl = lanes_.project(int(li), p);
                    DVec3 o = lanes_.point_at(int(li), sl), dl = lanes_.direction_at(int(li), sl);
                    double d = std::hypot(p.x - o.x, p.z - o.z);
                    if (d < best_d && dl.x * cf.x + dl.z * cf.z > 0.3) {
                        best = int(li);
                        best_d = d;
                        best_s = sl;
                    }
                }
                if (best >= 0) {
                    a.lane = best;
                    a.s = best_s;
                    a.next = -1;
                    L = &lanes_.lanes[std::size_t(best)];
                    a.lost = 0.f;
                } else {
                    a.lost += dt;
                }
            } else {
                a.lost = 0.f;
            }
        }
        if (a.lost > 20.f || (a.lost > 2.f && unseen)) {
            remove_slot(idx);
            ai_.erase(ai_.begin() + std::ptrdiff_t(k));
            continue;
        }
        float speed = v->forward_speed();
        double look = std::clamp(4.0 + 0.5 * double(speed), 5.0, 18.0);
        auto ahead_point = [&](double s) {
            if (s <= L->length()) return lanes_.point_at(a.lane, s);
            if (a.next >= 0) return lanes_.point_at(a.next, s - L->length());
            // No lane beyond (dead end, one-way end): aim straight on past the end so the steering stays
            // calm while the car stops, instead of homing in on the end point.
            return lanes_.point_at(a.lane, L->length()) + lanes_.direction_at(a.lane, L->length()) * (s - L->length());
        };
        DVec3 target = ahead_point(a.s + look);
        float vmax = L->speed * a.pace;
        // Bends: lateral acceleration at most 2.5 m/s^2 over the next 25 m (this lane and the next).
        double r = lanes_.min_radius(a.lane, a.s, a.s + 25.0);
        if (a.next >= 0 && L->length() - a.s < 25.0) {
            r = std::min(r, lanes_.min_radius(a.next, 0.0, 25.0 - (L->length() - a.s)));
            // A turn at the junction: slow to walking-pace cornering speed for sharp turns.
            DVec3 d0 = lanes_.direction_at(a.lane, L->length()), d1 = lanes_.direction_at(a.next, 0.0);
            double turn = std::acos(std::clamp(dot(d0, d1), -1.0, 1.0));
            if (turn > 0.5) vmax = std::min(vmax, float(4.0 + 2.0 * (L->length() - a.s) / 25.0 * 4.0));
        }
        vmax = std::min(vmax, std::max(3.f, float(std::sqrt(2.5 * r))));
        {   // Not yet lined up with the lane (coming out of a junction turn, recovering): stay slow.
            DVec3 ld = lanes_.direction_at(a.lane, a.s);
            Vec3 cf = q.rotate({0, 0, -1});
            double cl = std::hypot(double(cf.x), double(cf.z));
            double align = cl > 1e-6 ? (ld.x * cf.x + ld.z * cf.z) / cl : 1.0;
            DVec3 on = lanes_.point_at(a.lane, a.s);
            double off = std::hypot(p.x - on.x, p.z - on.z);
            if (align < 0.94 || off > 1.2) vmax = std::min(vmax, 4.f);  // > 20 deg or > 1.2 m off
        }
        // Keep distance: the nearest vehicle or pedestrian ahead in a 2.2 m wide corridor.
        Vec3 fwd = q.rotate({0, 0, -1});
        double fl = std::hypot(double(fwd.x), double(fwd.z));
        double fx = fl > 1e-6 ? fwd.x / fl : 0.0, fz = fl > 1e-6 ? fwd.z / fl : -1.0;
        double gap = 1e9;
        std::string blocker;
        const VehicleSlot* blocking = nullptr;
        // Overtaking a parked vehicle uses the opposite lane (to the right with left-hand traffic).
        const RoadRecord& road = rev_->roads[std::size_t(L->road)];
        double lane_off = road.oneway ? 0.0 : std::min(double(road.width_m) * 0.25, 1.9);
        double rx = -fz, rz = fx;
        bool oncoming_close = false;
        if (a.pass > 0.f) a.pass -= dt;
        if (a.pass <= 0.f) a.passing = nullptr;
        // Corridor half width: another car (1.8 m wide) in our lane, or a pedestrian in our own path only (one
        // on the pavement beside the lane is not in the way).
        auto consider = [&](const DVec3& o, double size, const char* what, const VehicleSlot* who, double half = 2.2) {
            double dx = o.x - p.x, dz = o.z - p.z;
            double ahead = dx * fx + dz * fz, lateral = std::fabs(-dx * fz + dz * fx);
            if (ahead > 0.0 && ahead < 45.0 && lateral < half && std::fabs(o.y - p.y) < 4.0 && ahead - size < gap) {
                gap = ahead - size;
                blocker = what;
                blocking = who;
            }
        };
        for (const auto& slot : slots_) {
            if (slot.get() == a.slot || !slot->vehicle || !slot->vehicle->valid()) continue;
            DVec3 o;
            Quat oq;
            slot->vehicle->transform(o, oq);
            Vec3 of = oq.rotate({0, 0, -1});
            // Oncoming cars in the other lane are not in the way; only same-direction or crossing traffic, or
            // anything close to our line.
            double heading = (double(of.x) * fx + double(of.z) * fz) / std::max(1e-6, std::hypot(double(of.x), double(of.z)));
            double lateral = std::fabs(-(o.x - p.x) * fz + (o.z - p.z) * fx);
            if (heading < -0.7) {
                double ahead_o = (o.x - p.x) * fx + (o.z - p.z) * fz;
                double side = (o.x - p.x) * rx + (o.z - p.z) * rz;  // + = to our right (the opposite lane)
                if (ahead_o > -5.0 && ahead_o < 60.0 && std::fabs(side - 2.0 * lane_off) < 2.4) oncoming_close = true;
            }
            if (heading < -0.7 && lateral > 1.2) continue;
            if (slot.get() == a.passing) {  // overtaking it: done once it is behind us
                if ((o.x - p.x) * fx + (o.z - p.z) * fz < -6.0) a.pass = std::min(a.pass, 0.8f);
                continue;
            }
            // Mutual wait (two cars crossing a junction each see the other ahead): the older car goes.
            if (slot->traffic) {
                const AiCar* other = nullptr;
                for (const auto& b : ai_)
                    if (b.slot == slot.get()) other = &b;
                if (other && other->blocking == a.slot && a.serial < other->serial) continue;
            }
            consider(o, 4.5, slot->traffic ? "traffic car" : "vehicle", slot.get());
        }
        if (spawned_ && possession_ == Possession::OnFoot) consider(character_->position(), 1.5, "pedestrian", nullptr, 1.4);
        for (const auto& w : walkers_) consider(w.pos, 0.8, "pedestrian", nullptr, 1.4);
        a.gap = gap;
        a.blocker = blocker;
        a.blocking = gap < 45.0 ? blocking : nullptr;
        // Waiting behind a parked (non-traffic, stationary) vehicle: overtake when the opposite lane is clear.
        bool parked = blocking && !blocking->traffic && blocking->vehicle && std::fabs(blocking->vehicle->forward_speed()) < 0.3f;
        a.behind_parked = parked && gap < 15.0 ? a.behind_parked + dt : 0.f;
        if (a.behind_parked > 1.5f && lane_off > 0.0 && !oncoming_close && a.pass <= 0.f) {
            a.pass = 8.f;
            a.passing = blocking;
            gap = 1e9;
        }
        if (a.pass > 0.f) {
            if (oncoming_close && std::fabs(speed) < 1.f) vmax = 0;  // hold in the opposite lane? wait instead
            target = target + DVec3{rx, 0, rz} * (2.0 * lane_off);
            vmax = std::min(vmax, 6.f);
        }
        if (gap < 45.0) vmax = std::min(vmax, float(std::max(0.0, (gap - 2.5) * 0.6)));
        // Give way (minor road into a junction): hold at the line while a priority car is approaching the junction
        // node (within 30 m, moving) or crossing it on a connector.
        if (L->give_way && !L->connector && L->length() - a.s < 15.0) {
            int node = L->end_node;
            const DVec3& centre = lanes_.nodes[std::size_t(node)];
            bool conflict = false;
            for (const auto& b : ai_) {
                if (&b == &a || !b.slot || !b.slot->vehicle || !b.slot->vehicle->valid()) continue;
                const Lane& bl = lanes_.lanes[std::size_t(b.lane)];
                DVec3 bp;
                Quat bq;
                b.slot->vehicle->transform(bp, bq);
                double bd = std::hypot(bp.x - centre.x, bp.z - centre.z);
                bool approaching = !bl.give_way && !bl.connector && bl.end_node == node && bl.length() - b.s < 30.0 &&
                                   std::fabs(b.slot->vehicle->forward_speed()) > 1.0f;
                bool crossing = bl.connector && bl.start_node == node && bd < 20.0;
                conflict = conflict || approaching || crossing;
            }
            if (driving_ != kNone && driving_ < slots_.size() && slots_[driving_]->vehicle) {  // the player has priority
                DVec3 pp;
                Quat pq;
                slots_[driving_]->vehicle->transform(pp, pq);
                if (std::hypot(pp.x - centre.x, pp.z - centre.z) < 25.0 && std::fabs(slots_[driving_]->vehicle->forward_speed()) > 1.0f)
                    conflict = true;
            }
            if (conflict) {
                vmax = std::min(vmax, float(std::max(0.0, (L->length() - a.s - 2.0) * 0.6)));
                a.blocker = "give way";
            }
        }
        // Dead end (the only way on is a U-turn): stop before the end; despawn once out of sight.
        bool dead_end = L->next.size() == 1 && L->next[0] == L->reverse;
        if (dead_end) {
            double left = L->length() - a.s;
            vmax = std::min(vmax, float(std::max(0.0, (left - 5.0) * 0.6)));
            if (left < 8.0 && std::fabs(speed) < 0.5f) a.waiting += dt;
            if (a.waiting > 3.f && unseen) {
                remove_slot(idx);
                ai_.erase(ai_.begin() + std::ptrdiff_t(k));
                continue;
            }
            a.next = -1;  // never steer into the U-turn
        }
        float wheelbase = 2.5f;
        if (!traffic_def_.wheels.empty()) {
            float zmin = 1e9f, zmax = -1e9f;
            for (const auto& w : traffic_def_.wheels) {
                zmin = std::min(zmin, w.position.z);
                zmax = std::max(zmax, w.position.z);
            }
            wheelbase = std::max(1.0f, zmax - zmin);
        }
        a.vmax = vmax;
        DriveCommand c = drive_toward(p, fwd, speed, target, vmax, wheelbase, traffic_def_.max_steer_deg);
        v->drive(c.throttle, c.brake, c.steer, c.handbrake);
        // Stuck: wants to move but has not progressed 2 m along its lanes in 15 s (rocking against a kerb or
        // wall reads as small speeds, so speed alone is not a test). Lane changes reset the checkpoint.
        if (a.s > a.checkpoint + 2.0 || a.lane != a.checkpoint_lane || vmax <= 2.f) {
            a.checkpoint = a.s;
            a.checkpoint_lane = a.lane;
            a.stuck = 0.f;
        } else {
            a.stuck += dt;
        }
        a.driven += std::fabs(double(speed)) * dt;
    }
    traffic_spawn_timer_ -= dt;
    if (int(ai_.size()) < traffic_target_ && traffic_spawn_timer_ <= 0.f) {
        traffic_spawn_timer_ = 0.5f;
        spawn_traffic_car(f);
    }
}

Game::TrafficStats Game::traffic_stats() const {
    TrafficStats st;
    for (const auto& a : ai_) {
        if (!a.slot || a.slot->pending || !a.slot->vehicle || !a.slot->vehicle->valid()) continue;
        const Vehicle& v = *a.slot->vehicle;
        DVec3 p;
        Quat q;
        v.transform(p, q);
        ++st.cars;
        st.moving += std::fabs(v.forward_speed()) > 1.0f;
        st.overturned += v.uprightness() < 0.3f;
        DVec3 on = lanes_.point_at(a.lane, lanes_.project(a.lane, p, a.s, 30.0));
        double err = std::hypot(p.x - on.x, p.z - on.z);
        if (a.next >= 0) {  // crossing a junction towards the next lane
            DVec3 on2 = lanes_.point_at(a.next, lanes_.project(a.next, p, 0.0, 30.0));
            err = std::min(err, std::hypot(p.x - on2.x, p.z - on2.z));
        }
        if (a.pass > 0.f) {  // overtaking: measured against the passing line in the opposite lane
            const RoadRecord& road = rev_->roads[std::size_t(lanes_.lanes[std::size_t(a.lane)].road)];
            double shift = 2.0 * std::min(double(road.width_m) * 0.25, 1.9);
            err = std::fabs(err - shift);
        }
        st.max_lane_error = std::max(st.max_lane_error, err);
        st.distance += a.driven;
        st.detail.push_back({p, a.lane, a.next, a.s, lanes_.lanes[std::size_t(a.lane)].length(), err, v.forward_speed(), a.gap, a.blocker, a.vmax, a.stuck, a.blocked});
    }
    return st;
}

}  // namespace bm

namespace bm {

// ---- ambient pedestrians (V1.2) -----------------------------------------------------------------------------
void Game::set_pedestrians(int n, std::uint64_t seed) {
    ped_target_ = std::clamp(n, 0, 128);
    ped_rng_.state = (seed + 7) * 0xD1B54A32D192ED03ull;
    if (rev_) rebuild_pedestrians();
}

void Game::rebuild_pedestrians() {
    walkers_.clear();
    walk_ = WalkNetwork{};
    if (ped_target_ <= 0 || !rev_) return;
    walk_.build(rev_->roads);
    log_event(format("pedestrians: %zu walk lines from %zu roads (up to %d people)", walk_.lines.size(), rev_->roads.size(), ped_target_));
}

void Game::update_pedestrians(float dt) {
    if (ped_target_ <= 0 || walk_.empty()) return;
    DVec3 f = focus();
    auto ground = [&](DVec3 p, bool& ok) {
        RayHit hit;
        ok = physics_.raycast(p + DVec3{0, 1.6, 0}, {0, -4.0f, 0}, hit, false);
        return ok ? hit.point.y : p.y;
    };
    for (std::size_t k = walkers_.size(); k-- > 0;) {
        Walker& w = walkers_[k];
        if (std::hypot(w.pos.x - f.x, w.pos.z - f.z) > 120.0) {
            walkers_.erase(walkers_.begin() + std::ptrdiff_t(k));
            continue;
        }
        w.prev_pos = w.pos;
        w.prev_yaw = w.yaw;
        DVec3 dir = walk_.direction_at(w.line, w.s) * double(w.dir);
        // Wait for the player or a vehicle in the way (kinematic walkers do not push through anything).
        bool blocked = false;
        auto in_way = [&](const DVec3& o, double reach, double half) {
            double dx = o.x - w.pos.x, dz = o.z - w.pos.z;
            double ahead = dx * dir.x + dz * dir.z, lateral = std::fabs(-dx * dir.z + dz * dir.x);
            return ahead > 0.0 && ahead < reach && lateral < half && std::fabs(o.y - w.pos.y) < 2.5;
        };
        if (spawned_ && possession_ == Possession::OnFoot && in_way(character_->position(), 1.2, 0.7)) blocked = true;
        for (const auto& slot : slots_) {
            // Yield to moving vehicles only: a car waiting for this walker must not be waited for in turn
            // (deadlock at junctions, where walk lines cross the carriageway).
            if (blocked || !slot->vehicle || !slot->vehicle->valid() || std::fabs(slot->vehicle->forward_speed()) < 0.5f) continue;
            DVec3 o;
            Quat oq;
            slot->vehicle->transform(o, oq);
            if (in_way(o, 3.5, 1.6)) blocked = true;
        }
        w.current = blocked ? 0.f : w.speed;
        w.s += double(w.dir) * double(w.current) * dt;
        const WalkLine& L = walk_.lines[std::size_t(w.line)];
        if (w.s < 0.0 || w.s > L.length()) {
            DVec3 end = walk_.point_at(w.line, w.s);
            auto near = walk_.ends_near(end, 5.0, w.line);
            if (!near.empty() && ped_rng_.below(4) != 0) {
                auto [line, at_start] = near[std::size_t(ped_rng_.below(int(near.size())))];
                w.line = line;
                w.dir = at_start ? 1 : -1;
                w.s = at_start ? 0.0 : walk_.lines[std::size_t(line)].length();
            } else {
                w.dir = -w.dir;  // walk back
                w.s = std::clamp(w.s, 0.0, L.length());
            }
        }
        DVec3 p = walk_.point_at(w.line, w.s);
        bool ok = false;
        double gy = ground(p, ok);
        p.y = ok ? gy : p.y;
        w.ground_gap = ok ? 0.f : 1.f;
        w.pos = p;
        DVec3 d = walk_.direction_at(w.line, w.s) * double(w.dir);
        if (std::hypot(d.x, d.z) > 1e-6) {
            float target = float(std::atan2(-d.x, -d.z));
            w.yaw += wrap_angle(target - w.yaw) * std::min(1.f, dt * 8.f);  // turn smoothly
        }
        w.anim->update(dt, w.current > 0.1f ? MoveState::Walk : MoveState::Idle, w.current, 0.f, 1.4f, 5.0f);
    }
    ped_spawn_timer_ -= dt;
    if (int(walkers_.size()) < ped_target_ && ped_spawn_timer_ <= 0.f) {
        ped_spawn_timer_ = 0.25f;
        const int n = int(walk_.lines.size());
        for (int attempt = 0; attempt < 12; ++attempt) {
            int line = ped_rng_.below(n);
            const WalkLine& L = walk_.lines[std::size_t(line)];
            double s = ped_rng_.uniform() * L.length();
            DVec3 p = walk_.point_at(line, s);
            double d = std::hypot(p.x - f.x, p.z - f.z);
            if (d < 12.0 || d > 80.0 || !world_.collision_ready(p, 3.f)) continue;
            bool clear = true;
            for (const auto& o : walkers_)
                if (std::hypot(o.pos.x - p.x, o.pos.z - p.z) < 1.5) clear = false;
            bool ok = false;
            double gy = ground(p, ok);
            if (!clear || !ok) continue;
            Walker w;
            w.line = line;
            w.s = s;
            w.dir = ped_rng_.below(2) ? 1 : -1;
            w.speed = float(1.1 + 0.5 * ped_rng_.uniform());
            w.palette = ped_rng_.below(int(npc_material_lists_.empty() ? 1 : npc_material_lists_.size()));
            w.pos = w.prev_pos = DVec3{p.x, gy, p.z};
            DVec3 dd = walk_.direction_at(line, s) * double(w.dir);
            w.yaw = w.prev_yaw = float(std::atan2(-dd.x, -dd.z));
            w.anim = std::make_unique<CharacterAnimator>();
            walkers_.push_back(std::move(w));
            break;
        }
    }
}

Game::PedestrianStats Game::pedestrian_stats() const {
    PedestrianStats st;
    st.lines = walk_.lines.size();
    for (const auto& w : walkers_) {
        ++st.walkers;
        st.moving += w.current > 0.1f;
        st.max_ground_gap = std::max(st.max_ground_gap, double(w.ground_gap));
    }
    return st;
}

void Game::render_pedestrians(Renderer& r, const Camera& cam, float alpha) {
    if (walkers_.empty() || !unit_box_ || npc_material_lists_.empty()) return;
    (void)r;
    for (const auto& w : walkers_) {
        DVec3 feet = lerp(w.prev_pos, w.pos, double(alpha));
        if (length(feet - cam.position) > 150.0) continue;
        float yaw = w.prev_yaw + wrap_angle(w.yaw - w.prev_yaw) * alpha;
        Mat4 world = Mat4::trs(Vec3(feet - cam.position), Quat::yaw(yaw), 1.f);
        const auto& models = w.anim->model_matrices();
        const auto& lists = npc_material_lists_[std::size_t(w.palette) % npc_material_lists_.size()];
        for (const auto& part : w.anim->parts()) {
            Mat4 m = scale_matrix(part.half_extents) * Mat4::translation(part.offset) * models[size_t(part.joint)] * world;
            DrawInstance di;
            di.mesh = unit_box_.get();
            di.materials = &lists[size_t(part.material)];
            rows_from(m, di.rows);
            di.center = m.transform_point({0, 0, 0});
            di.radius = length(part.half_extents);
            di.visible = cam.frustum.sphere_visible(di.center, di.radius);
            di.cast_shadow = true;
            r.submit(di);
        }
    }
}

}  // namespace bm

namespace bm {

// ---- local lights from emissive placements (V1.2) -----------------------------------------------------------
void Game::rebuild_light_sources() {
    light_sources_.clear();
    if (!rev_) return;
    const float kLampEmissive = 1.5f;  // lanterns (lamp_glow 2.0) light the street; lit windows (0.7) only glow
    std::vector<int> lamp(rev_->assets.size(), -1);  // asset -> emissive material index, or -1
    for (std::size_t a = 0; a < rev_->assets.size(); ++a)
        for (auto m : rev_->assets[a].materials)
            if (m < rev_->materials.size() && rev_->materials[m].emissive >= kLampEmissive) lamp[a] = int(m);
    for (const auto& pl : rev_->placements) {
        if (pl.asset >= lamp.size() || lamp[pl.asset] < 0) continue;
        const auto& asset = rev_->assets[pl.asset];
        Vec3 local = asset.has_bounds ? Vec3{asset.bounds.center().x, asset.bounds.min.y + (asset.bounds.max.y - asset.bounds.min.y) * 0.9f,
                                             asset.bounds.center().z}
                                      : Vec3{0, 0, 0};
        PointLight light;
        light.position = pl.position + DVec3(pl.rotation.rotate(local * pl.scale));
        const auto& md = rev_->materials[size_t(lamp[pl.asset])];
        float intensity = 12.f * md.emissive;
        light.color = Vec3{md.base_color[0], md.base_color[1], md.base_color[2]} * intensity;
        light.radius = 22.f;
        light_sources_.push_back(light);
        if (light_sources_.size() >= 65536) break;
    }
    if (!light_sources_.empty()) log_event(format("lights: %zu lamp light(s) from emissive placements", light_sources_.size()));
}

void Game::fill_lights(Lighting& L, const DVec3& camera) const {
    L.lights.clear();
    if (L.lights_on <= 0.01f) return;
    std::vector<PointLight> candidates;
    for (const auto& l : light_sources_)
        if (length(l.position - camera) < 120.0) candidates.push_back(l);
    // Headlights: one beam per vehicle, from the front of the body, dipped 8 degrees.
    for (const auto& slot : slots_) {
        if (!slot->vehicle || !slot->vehicle->valid()) continue;
        DVec3 p;
        Quat q;
        slot->vehicle->transform(p, q);
        if (length(p - camera) > 120.0) continue;
        const auto& d = slot->vehicle->def();
        Vec3 front{0, d.body_offset.y - d.body_half_extents.y + 0.3f, d.body_offset.z - d.body_half_extents.z - 0.1f};
        PointLight h;
        h.position = p + DVec3(q.rotate(front));
        h.direction = normalize(q.rotate(Vec3{0, -0.14f, -1}));
        h.cos_outer = std::cos(28.f * kPi / 180.f);
        h.color = Vec3{1.0f, 0.95f, 0.85f} * 60.f;
        h.radius = 40.f;
        candidates.push_back(h);
    }
    std::size_t n = std::min<std::size_t>(kMaxPointLights, candidates.size());
    std::partial_sort(candidates.begin(), candidates.begin() + std::ptrdiff_t(n), candidates.end(),
                      [&](const PointLight& a, const PointLight& b) { return length(a.position - camera) < length(b.position - camera); });
    for (std::size_t k = 0; k < n; ++k) {
        PointLight pl = candidates[k];
        pl.color = pl.color * L.lights_on;
        L.lights.push_back(pl);
    }
}

}  // namespace bm
