#include "World.hpp"

#include <algorithm>

namespace bm {

namespace {
constexpr std::uint32_t kNoBody = 0xffffffffu;
constexpr std::uint64_t kPlacementUserTag = 1ull << 40;

void make_rows(const DVec3& pos, const Quat& rot, float scale, const DVec3& camera, float rows[12]) {
    Vec3 ax = rot.rotate({1, 0, 0}) * scale, ay = rot.rotate({0, 1, 0}) * scale, az = rot.rotate({0, 0, 1}) * scale;
    DVec3 t = pos - camera;
    rows[0] = ax.x; rows[1] = ay.x; rows[2] = az.x; rows[3] = float(t.x);
    rows[4] = ax.y; rows[5] = ay.y; rows[6] = az.y; rows[7] = float(t.y);
    rows[8] = ax.z; rows[9] = ay.z; rows[10] = az.z; rows[11] = float(t.z);
}
}  // namespace

World::World(AssetManager& assets, PhysicsWorld& physics, StreamingConfig cfg) : assets_(assets), physics_(physics), cfg_(cfg) {}

World::~World() { set_revision(nullptr); }

std::uint64_t World::cell_of(double x, double z) const {
    double c = cell_size();
    return cell_key(std::int32_t(std::floor(x / c)), std::int32_t(std::floor(-z / c)));
}

void World::set_revision(std::shared_ptr<const Revision> rev) {
    // Release everything held for the previous revision.
    if (rev_) {
        for (std::uint32_t p = 0; p < state_.size(); ++p) {
            auto& s = state_[p];
            if (s.body != kNoBody) physics_.remove(s.body);
            s.body = kNoBody;
            const auto& asset = rev_->assets[rev_->placements[p].asset];
            if (s.mesh_acquired) {
                assets_.release_mesh(asset.mesh);
                for (auto m : asset.materials) assets_.release_material(m);
            }
            if (s.collision_acquired) assets_.release_collision(asset.collision);
        }
    }
    cells_.clear();
    state_.clear();
    render_cells_.clear();
    collision_cells_.clear();
    always_.clear();
    terrain_.clear();
    terrain_render_.clear();
    detail_over_.clear();
    collision_replaced_.clear();
    water_material_.reset();
    pending_bodies_.clear();
    failed_bodies_.clear();
    materials_cache_.clear();
    dressed_.clear();
    picture_materials_.clear();
    dressed_version_ = 0;
    ghosts.clear();
    rev_ = std::move(rev);
    assets_.set_revision(rev_);
    telemetry_ = {};
    if (!rev_) return;
    state_.resize(rev_->placements.size());
    double c = rev_->cell_m;
    for (std::uint32_t p = 0; p < rev_->placements.size(); ++p) {
        const auto& pl = rev_->placements[p];
        const auto& asset = rev_->assets[pl.asset];
        if (asset.base_terrain) terrain_.push_back(p);
        if (asset.always_resident) {
            always_.push_back(p);
            continue;
        }
        double minx = pl.position.x, maxx = minx, minz = pl.position.z, maxz = minz, miny = pl.position.y, maxy = miny;
        if (asset.has_bounds) {
            for (int i = 0; i < 8; ++i) {
                Vec3 corner{i & 1 ? asset.bounds.max.x : asset.bounds.min.x, i & 2 ? asset.bounds.max.y : asset.bounds.min.y,
                            i & 4 ? asset.bounds.max.z : asset.bounds.min.z};
                Vec3 w = pl.rotation.rotate(corner * pl.scale);
                minx = std::min(minx, pl.position.x + w.x); maxx = std::max(maxx, pl.position.x + w.x);
                miny = std::min(miny, pl.position.y + w.y); maxy = std::max(maxy, pl.position.y + w.y);
                minz = std::min(minz, pl.position.z + w.z); maxz = std::max(maxz, pl.position.z + w.z);
            }
        }
        // Overlapping cells: x index from X, north index from -Z. Capped at 16 x 16 cells per placement.
        std::int32_t x0 = std::int32_t(std::floor(minx / c)), x1 = std::int32_t(std::floor(maxx / c));
        std::int32_t n0 = std::int32_t(std::floor(-maxz / c)), n1 = std::int32_t(std::floor(-minz / c));
        if (x1 - x0 > 15 || n1 - n0 > 15) { x0 = x1 = pl.cell_x; n0 = n1 = pl.cell_z; }
        for (std::int32_t x = x0; x <= x1; ++x)
            for (std::int32_t n = n0; n <= n1; ++n) {
                auto& cell = cells_[cell_key(x, n)];
                cell.members.push_back(p);
                cell.min_y = std::min(cell.min_y, float(miny));
                cell.max_y = std::max(cell.max_y, float(maxy));
            }
    }
    // Detailed ground replaces a base-terrain region: it collides in its place (if it has collision of its own) and
    // is drawn instead of it while resident; the base region remains the distant view.
    std::unordered_map<std::string, std::uint32_t> covered;
    for (std::uint32_t p = 0; p < rev_->placements.size(); ++p)
        if (const auto& a = rev_->assets[rev_->placements[p].asset]; !a.covers.empty()) covered[a.covers] = p;
    if (!covered.empty())
        for (std::uint32_t p = 0; p < rev_->placement_ids.size(); ++p)
            if (auto it = covered.find(rev_->placement_ids[p]); it != covered.end()) {
                detail_over_[p] = it->second;
                if (!rev_->assets[rev_->placements[it->second].asset].collision.empty()) collision_replaced_.insert(p);
            }
    for (auto p : always_) {
        activate_render(p, 0);
        activate_collision(p, 0);
    }
    BM_INFO("world: revision %s, %zu placements in %zu cells, %zu always resident", rev_->digest.substr(0, 12).c_str(),
            rev_->placements.size(), cells_.size(), always_.size());
}

void World::activate_render(std::uint32_t p, float priority) {
    auto& s = state_[p];
    if (s.render_refs++ > 0) return;
    const auto& asset = rev_->assets[rev_->placements[p].asset];
    assets_.acquire_mesh(asset.mesh, priority);
    for (auto m : asset.materials) assets_.acquire_material(m);
    s.mesh_acquired = true;
}
void World::deactivate_render(std::uint32_t p) {
    auto& s = state_[p];
    if (s.render_refs == 0 || --s.render_refs > 0) return;
    const auto& asset = rev_->assets[rev_->placements[p].asset];
    assets_.release_mesh(asset.mesh);
    for (auto m : asset.materials) assets_.release_material(m);
    s.mesh_acquired = false;
}
void World::activate_collision(std::uint32_t p, float priority) {
    auto& s = state_[p];
    if (s.collision_refs++ > 0) return;
    const auto& asset = rev_->assets[rev_->placements[p].asset];
    if (asset.collision.empty() || collision_replaced_.count(p)) return;
    assets_.acquire_collision(asset.collision, priority);
    s.collision_acquired = true;
    pending_bodies_.insert(p);
}
void World::deactivate_collision(std::uint32_t p) {
    auto& s = state_[p];
    if (s.collision_refs == 0 || --s.collision_refs > 0) return;
    if (s.body != kNoBody) {
        physics_.remove(s.body);
        s.body = kNoBody;
    }
    pending_bodies_.erase(p);
    failed_bodies_.erase(p);
    if (s.collision_acquired) {
        assets_.release_collision(rev_->assets[rev_->placements[p].asset].collision);
        s.collision_acquired = false;
    }
}

void World::cells_in_radius(double x, double z, float radius, std::vector<std::uint64_t>& out) const {
    double c = cell_size();
    std::int32_t x0 = std::int32_t(std::floor((x - radius) / c)), x1 = std::int32_t(std::floor((x + radius) / c));
    std::int32_t n0 = std::int32_t(std::floor((-z - radius) / c)), n1 = std::int32_t(std::floor((-z + radius) / c));
    for (std::int32_t cx = x0; cx <= x1; ++cx)
        for (std::int32_t cn = n0; cn <= n1; ++cn) {
            // Distance from the point to the cell rectangle (x east, n north = -z).
            double rx0 = cx * c, rx1 = rx0 + c, rn0 = cn * c, rn1 = rn0 + c;
            double dx = std::max({rx0 - x, 0.0, x - rx1}), dn = std::max({rn0 - (-z), 0.0, -z - rn1});
            if (dx * dx + dn * dn > double(radius) * radius) continue;
            auto key = cell_key(cx, cn);
            if (cells_.count(key)) out.push_back(key);
        }
}

void World::update(const DVec3& focus, const Vec3& velocity, std::uint64_t frame) {
    if (!rev_) return;
    Stopwatch sw;
    frame_ = frame;
    focus_ = focus;
    DVec3 predicted = focus + DVec3(velocity) * double(cfg_.predict_seconds);
    double c = cell_size();
    auto cell_distance = [&](std::uint64_t key) {
        std::int32_t cx = std::int32_t(key >> 32), cn = std::int32_t(std::uint32_t(key));
        double rx0 = cx * c, rx1 = rx0 + c, rn0 = cn * c, rn1 = rn0 + c;
        double dx = std::max({rx0 - focus.x, 0.0, focus.x - rx1}), dn = std::max({rn0 + focus.z, 0.0, -focus.z - rn1});
        return float(std::sqrt(dx * dx + dn * dn));
    };
    auto update_set = [&](std::unordered_set<std::uint64_t>& current, float radius, bool collision) {
        std::vector<std::uint64_t> want;
        cells_in_radius(focus.x, focus.z, radius, want);
        if (!collision || true) cells_in_radius(predicted.x, predicted.z, radius * (collision ? 1.f : 0.6f), want);
        std::unordered_set<std::uint64_t> wanted(want.begin(), want.end());
        // Release cells outside radius + margin (hysteresis).
        std::vector<std::uint64_t> drop;
        for (auto key : current)
            if (!wanted.count(key) && cell_distance(key) > radius + cfg_.unload_margin) drop.push_back(key);
        for (auto key : drop) {
            current.erase(key);
            for (auto p : cells_[key].members) collision ? deactivate_collision(p) : deactivate_render(p);
        }
        std::vector<std::pair<float, std::uint64_t>> add;
        for (auto key : wanted)
            if (!current.count(key)) add.push_back({cell_distance(key), key});
        std::sort(add.begin(), add.end());
        for (auto& [d, key] : add) {
            current.insert(key);
            for (auto p : cells_[key].members) collision ? activate_collision(p, d) : activate_render(p, d);
        }
    };
    update_set(render_cells_, cfg_.render_radius, false);
    update_set(collision_cells_, cfg_.collision_radius, true);

    // A separate visual reference lets coarse ground extend beyond authored
    // scenery without loading all the buildings in those distant cells. The
    // same bounded asynchronous asset queue and budgets still own the data.
    std::vector<std::pair<float, std::uint32_t>> terrain_add;
    for (auto p : terrain_) {
        const auto& pl = rev_->placements[p];
        const auto& a = rev_->assets[pl.asset];
        const float radius = length(a.bounds.max - a.bounds.min) * pl.scale * .5f;
        const Vec3 centre = pl.rotation.rotate(a.bounds.center() * pl.scale);
        const float distance = float(std::hypot(pl.position.x + centre.x - focus.x, pl.position.z + centre.z - focus.z)) - radius;
        if (distance < cfg_.terrain_radius && !terrain_render_.count(p)) terrain_add.push_back({distance, p});
        if (distance > cfg_.terrain_radius + cfg_.unload_margin && terrain_render_.erase(p)) deactivate_render(p);
    }
    std::sort(terrain_add.begin(), terrain_add.end());
    for (auto [distance, p] : terrain_add) {
        terrain_render_.insert(p);
        activate_render(p, distance);
    }

    // Create bodies whose shapes have arrived. Bounded per frame; broad phase rebuilt after big batches.
    std::uint32_t added = 0;
    // A failed collision can recover (preloaded by revision preparation, or re-requested): poll again.
    for (auto it = failed_bodies_.begin(); it != failed_bodies_.end();) {
        const auto* e = assets_.collision(rev_->assets[rev_->placements[*it].asset].collision);
        if (e && e->state != LoadState::Failed) {
            pending_bodies_.insert(*it);
            it = failed_bodies_.erase(it);
        } else {
            ++it;
        }
    }
    for (auto it = pending_bodies_.begin(); it != pending_bodies_.end() && added < 4000;) {
        std::uint32_t p = *it;
        auto& s = state_[p];
        const auto& pl = rev_->placements[p];
        const auto& asset = rev_->assets[pl.asset];
        auto* e = assets_.collision(asset.collision);
        if (!e) {  // entry lost while referenced (should not happen): request it again
            assets_.acquire_collision(asset.collision, 0);
            ++it;
            continue;
        }
        if (e->state == LoadState::Failed) {
            // Permanent failure: stop polling, but keep the placement blocking collision_ready().
            ++telemetry_.failed_collisions;
            failed_bodies_.insert(p);
            it = pending_bodies_.erase(it);
            continue;
        }
        if (e->state != LoadState::Ready) {
            ++it;
            continue;
        }
        if (s.body != kNoBody) {  // already has a body: never create a duplicate
            it = pending_bodies_.erase(it);
            continue;
        }
        DVec3 pos;
        Quat rot;
        float scale;
        transform_of(p, pos, rot, scale);
        ShapeRef shape = PhysicsWorld::scaled(e->shape, scale);
        std::uint64_t user = kPlacementUserTag | p;
        s.body = s.kinematic ? physics_.add_kinematic(shape, pos, rot, surface_friction(e->surface), user)
                             : physics_.add_static(shape, pos, rot, surface_friction(e->surface), user);
        ++added;
        it = pending_bodies_.erase(it);
    }
    if (added > 200) physics_.optimize_broadphase();

    telemetry_.render_cells = std::uint32_t(render_cells_.size());
    telemetry_.collision_cells = std::uint32_t(collision_cells_.size());
    telemetry_.static_bodies = physics_.static_body_count();
    telemetry_.pending_bodies = std::uint32_t(pending_bodies_.size());
    telemetry_.failed_bodies = std::uint32_t(failed_bodies_.size());
    telemetry_.focus_cell_x = std::int32_t(std::floor(focus.x / c));
    telemetry_.focus_cell_z = std::int32_t(std::floor(-focus.z / c));
    std::uint32_t active = 0;
    for (const auto& s : state_) active += s.render_refs > 0;
    telemetry_.active_placements = active;
    telemetry_.terrain_regions = std::uint32_t(terrain_.size());
    telemetry_.terrain_resident = std::uint32_t(terrain_render_.size());
    telemetry_.terrain_collision = 0;
    for (auto p : terrain_) telemetry_.terrain_collision += state_[p].body != kNoBody;
    telemetry_.streaming_ms = sw.ms();
}

bool World::collision_ready(const DVec3& p, float radius) const {
    if (!rev_) return false;
    if (external_collision_ready && !external_collision_ready(p, radius)) return false;
    std::vector<std::uint64_t> cells;
    cells_in_radius(p.x, p.z, radius, cells);
    for (auto key : cells) {
        if (!collision_cells_.count(key)) return false;
        for (auto m : cells_.at(key).members) {
            const auto& asset = rev_->assets[rev_->placements[m].asset];
            if (asset.collision.empty() || state_[m].body != kNoBody || collision_replaced_.count(m)) continue;  // not required, or present
            return false;  // pending or Failed: a required collision never counts as ready
        }
    }
    return true;
}

bool World::collision_blocker(const DVec3& p, float radius, CollisionBlocker& out, std::string& reason) const {
    out = {};
    reason.clear();
    if (!rev_) {
        reason = "no active revision";
        return true;
    }
    std::vector<std::uint64_t> cells;
    cells_in_radius(p.x, p.z, radius, cells);
    bool found = false;
    for (auto key : cells) {
        if (!collision_cells_.count(key)) {
            if (!found) {
                found = true;
                out = {};
                reason = format("collision cell (%d, %d) not streamed yet", std::int32_t(key >> 32), std::int32_t(std::uint32_t(key)));
            }
            continue;
        }
        for (auto m : cells_.at(key).members) {
            const auto& pl = rev_->placements[m];
            const auto& asset = rev_->assets[pl.asset];
            if (asset.collision.empty() || state_[m].body != kNoBody || collision_replaced_.count(m)) continue;
            const auto* e = const_cast<AssetManager&>(assets_).collision(asset.collision);
            CollisionBlocker b;
            b.placement = m;
            b.placement_id = m < rev_->placement_ids.size() ? rev_->placement_ids[m] : std::string{};
            b.asset_id = asset.id;
            b.digest = asset.collision;
            b.state = e ? e->state : LoadState::Unloaded;
            b.error = e ? e->error : std::string{};
            b.attempts = e ? e->attempts : 0;
            b.permanent = e && e->state == LoadState::Failed;
            if (found && !(b.permanent && !out.permanent)) continue;
            found = true;
            out = b;
            reason = b.permanent ? format("placement %s (asset %s): collision %s failed after %u attempt(s): %s", b.placement_id.c_str(),
                                          b.asset_id.c_str(), b.digest.substr(0, 12).c_str(), b.attempts, b.error.c_str())
                                 : format("placement %s (asset %s): collision %s %s%s%s", b.placement_id.c_str(), b.asset_id.c_str(),
                                          b.digest.substr(0, 12).c_str(), load_state_name(b.state),
                                          b.error.empty() ? "" : ", retrying after: ", b.error.c_str());
            if (b.permanent) return true;
        }
    }
    return found;
}

void World::world_bounds(std::uint32_t p, Vec3& center, float& radius) const {
    const auto& pl = rev_->placements[p];
    const auto& asset = rev_->assets[pl.asset];
    Vec3 local = asset.has_bounds ? asset.bounds.center() : Vec3{};
    center = pl.rotation.rotate(local * pl.scale);
    radius = asset.has_bounds ? length(asset.bounds.extent()) * pl.scale : 1.f;
}

void World::dress_windows(Renderer& r) {
    if (dressed_version_ == window_pictures.version()) return;
    dressed_version_ = window_pictures.version();
    dressed_.clear();
    std::map<std::pair<std::string, std::uint32_t>, std::shared_ptr<GpuMaterial>> kept;
    std::map<std::string, std::shared_ptr<GpuTexture>> textures;
    for (const auto& [id, slots] : window_pictures.shown()) {
        const auto found = rev_->placement_index.find(id);
        if (found == rev_->placement_index.end()) continue;
        const auto& asset = rev_->assets[rev_->placements[found->second].asset];
        for (const auto& [slot, picture] : slots) {
            if (slot >= asset.materials.size() || !window_pictures.has(picture)) continue;
            const auto material = asset.materials[slot];
            if (material >= rev_->materials.size() || !rev_->materials[material].window_material()) continue;
            const auto key = std::make_pair(picture, material);
            auto& gpu = kept[key];
            if (!gpu) {
                if (auto old = picture_materials_.find(key); old != picture_materials_.end()) gpu = old->second;
            }
            if (!gpu) try {
                auto& texture = textures[picture];
                if (!texture) texture = r.create_texture(window_pictures.load(picture), "window " + picture, 0);
                MaterialDef def = rev_->materials[material];  // the published window, showing one other picture
                def.window[2][0] = def.window[2][1] = 1;
                if (def.window[2][2] <= 0) def.window[2][2] = 0.6f;
                for (auto& c : def.base_color) c = 1;
                const float identity[6] = {1, 0, 0, 0, 1, 0};
                for (int i = 0; i < 6; ++i) def.uv_xform[0][i] = identity[i];
                gpu = r.create_material(def, texture, nullptr, nullptr);
            } catch (const std::exception& e) {
                log_message(LogLevel::Warn, "window picture " + picture + ": " + e.what());
                continue;
            }
            dressed_[found->second].slots.emplace_back(slot, gpu);
        }
    }
    picture_materials_.swap(kept);
}

void World::render(Renderer& r, const Camera& cam) {
    if (!rev_) return;
    dress_windows(r);
    Stopwatch sw;
    ++frame_stamp_;
    telemetry_.visible_instances = telemetry_.shadow_instances = telemetry_.culled = 0;
    telemetry_.pending_meshes = telemetry_.missing_meshes = 0;
    std::fill(std::begin(telemetry_.lod_histogram), std::end(telemetry_.lod_histogram), 0u);
    auto& materials_cache = materials_cache_;
    if (materials_cache.size() != rev_->assets.size()) materials_cache.assign(rev_->assets.size(), {});
    double c = cell_size();
    const float hyst = cfg_.lod_hysteresis;
    // The base region is hidden only while its detailed ground is certainly being drawn: otherwise there is a hole.
    auto detail_drawn = [&](std::uint32_t d) {
        const auto& a = rev_->assets[rev_->placements[d].asset];
        auto* me = assets_.mesh(a.mesh);
        if (!state_[d].render_refs || !me || me->state != LoadState::Ready || !me->gpu) return false;
        for (auto m : a.materials)
            if (!assets_.material(m)) return false;
        DVec3 pos;
        Quat rot;
        float scale;
        transform_of(d, pos, rot, scale);
        const Vec3 center = Vec3(pos - cam.position) + rot.rotate(me->gpu->bounds.center() * scale);
        return length(center) - me->gpu->radius * scale <= cfg_.max_draw_distance;
    };
    auto draw_placement = [&](std::uint32_t p) {
        auto& s = state_[p];
        if (s.seen == frame_stamp_) return;
        s.seen = frame_stamp_;
        if (visibility_filter && !visibility_filter(p)) return;
        const auto& pl = rev_->placements[p];
        const auto& asset = rev_->assets[pl.asset];
        auto* me = assets_.mesh(asset.mesh);
        if (!me || me->state != LoadState::Ready || !me->gpu) {
            ++(me && me->state == LoadState::Failed ? telemetry_.missing_meshes : telemetry_.pending_meshes);
            return;
        }
        me->last_used_frame = frame_;
        const GpuMesh* mesh = me->gpu.get();
        DVec3 pos;
        Quat rot;
        float scale;
        transform_of(p, pos, rot, scale);
        Vec3 center = Vec3(pos - cam.position) + rot.rotate(mesh->bounds.center() * scale);
        float radius = mesh->radius * scale;
        float dist = std::max(0.f, length(center) - radius);
        if (dist > (asset.base_terrain ? cfg_.terrain_radius + radius : cfg_.max_draw_distance)) { ++telemetry_.culled; return; }
        bool visible = cam.frustum.sphere_visible(center, radius);
        bool shadow = asset.cast_shadow && dist < cfg_.shadow_distance;
        if (!visible && !shadow) { ++telemetry_.culled; return; }
        if (!detail_over_.empty())
            if (auto d = detail_over_.find(p); d != detail_over_.end() && detail_drawn(d->second)) { ++telemetry_.culled; return; }
        if (asset.water_surface) {
            if (!visible) { ++telemetry_.culled; return; }
            if (!water_material_) {
                const float colour[4] = {0.05f, 0.11f, 0.10f, 0.82f};  // the canal colour used for authored water
                water_material_ = r.create_water_material(colour);
            }
            float rows[12];
            make_rows(pos, rot, scale, cam.position, rows);
            const float extra[4] = {float(std::fmod(cam.position.x, 1024.0)), float(std::fmod(cam.position.z, 1024.0)), 0, 0};
            r.submit_water(mesh, water_material_.get(), rows, extra);
            ++telemetry_.visible_instances;
            return;
        }
        // LOD: coarsest level whose projected error stays below the pixel threshold, with hysteresis.
        std::uint32_t target = 0;
        for (std::uint32_t l = 1; l < mesh->lods.size(); ++l)
            if (r.lod_distance(mesh->lods[l].error_m * scale) < dist) target = l;
        std::uint32_t cur = std::min<std::uint32_t>(s.lod, std::uint32_t(mesh->lods.size() - 1));
        if (target > cur && dist < r.lod_distance(mesh->lods[target].error_m * scale) * (1 + hyst)) target = cur;
        if (target < cur && dist > r.lod_distance(mesh->lods[cur].error_m * scale) * (1 - hyst)) target = cur;
        s.lod = std::uint8_t(target);
        auto& mats = materials_cache[pl.asset];
        if (mats.empty()) {
            for (auto m : asset.materials) mats.push_back(assets_.material(m));
            if (mats.empty() || std::find(mats.begin(), mats.end(), nullptr) != mats.end()) { mats.clear(); return; }
        }
        for (auto m : asset.materials) assets_.touch_material(m, dist);
        DrawInstance di;
        di.mesh = mesh;
        di.lod = target;
        di.materials = &mats;
        if (!dressed_.empty())
            if (auto d = dressed_.find(p); d != dressed_.end()) {
                d->second.materials = mats;
                for (const auto& [slot, material] : d->second.slots)
                    if (slot < d->second.materials.size()) d->second.materials[slot] = material.get();
                di.materials = &d->second.materials;
            }
        make_rows(pos, rot, scale, cam.position, di.rows);
        if (p == highlight) { di.extra[0] = 0.35f; di.extra[1] = 0.25f; }
        di.center = center;
        di.radius = radius;
        di.cast_shadow = shadow;
        di.visible = visible;
        r.submit(di);
        if (visible) {
            ++telemetry_.visible_instances;
            ++telemetry_.lod_histogram[std::min<std::uint32_t>(target, 7)];
        } else {
            ++telemetry_.shadow_instances;
        }
        if (draw_bounds && visible && dist < 150.f)
            r.box(mesh->bounds, Mat4::trs(Vec3(pos - cam.position), rot, scale), p == highlight ? 0xff00ffffu : 0xff808080u);
    };
    for (const auto& g : ghosts) {
        if (g.source >= rev_->placements.size()) continue;
        const auto& pl = rev_->placements[g.source];
        const auto& asset = rev_->assets[pl.asset];
        auto* me = assets_.mesh(asset.mesh);
        if (!me || me->state != LoadState::Ready || !me->gpu) continue;
        auto& mats = materials_cache[pl.asset];
        if (mats.empty()) {
            for (auto m : asset.materials) mats.push_back(assets_.material(m));
            if (mats.empty() || std::find(mats.begin(), mats.end(), nullptr) != mats.end()) { mats.clear(); continue; }
        }
        DrawInstance di;
        di.mesh = me->gpu.get();
        di.materials = &mats;
        make_rows(g.position, g.rotation, g.scale, cam.position, di.rows);
        di.extra[1] = 0.2f;  // blue-green tint: a staged copy
        di.extra[2] = 0.35f;
        di.center = Vec3(g.position - cam.position) + g.rotation.rotate(di.mesh->bounds.center() * g.scale);
        di.radius = di.mesh->radius * g.scale;
        di.cast_shadow = asset.cast_shadow;
        di.visible = cam.frustum.sphere_visible(di.center, di.radius);
        r.submit(di);
    }
    for (auto key : render_cells_) {
        const auto& cell = cells_[key];
        std::int32_t cx = std::int32_t(key >> 32), cn = std::int32_t(std::uint32_t(key));
        // Coarse cell test (skipped near the camera so shadow casters are kept).
        Vec3 cc{float(cx * c + c * 0.5 - cam.position.x), float((cell.min_y + cell.max_y) * 0.5 - cam.position.y),
                float(-(cn * c + c * 0.5) - cam.position.z)};
        float cr = float(c * 0.7072) + (cell.max_y - cell.min_y) * 0.5f + 60.f;  // margin for members overhanging the cell
        float cd = length(cc) - cr;
        if (cd > cfg_.shadow_distance && !cam.frustum.sphere_visible(cc, cr)) {
            telemetry_.culled += std::uint32_t(cell.members.size());
            continue;
        }
        for (auto p : cell.members) draw_placement(p);
        if (draw_cell_grid) {
            float y = float(focus_.y - cam.position.y) + 0.3f;
            Vec3 a{float(cx * c - cam.position.x), y, float(-cn * c - cam.position.z)};
            Vec3 b{float((cx + 1) * c - cam.position.x), y, float(-(cn + 1) * c - cam.position.z)};
            std::uint32_t col = collision_cells_.count(key) ? 0xff00c0ffu : 0xff606060u;
            r.line(a, {b.x, y, a.z}, col);
            r.line({b.x, y, a.z}, b, col);
            r.line(b, {a.x, y, b.z}, col);
            r.line({a.x, y, b.z}, a, col);
        }
    }
    for (auto p : always_) draw_placement(p);
    for (auto p : terrain_render_) draw_placement(p);
    telemetry_.render_build_ms = sw.ms();
}

void World::set_kinematic(std::uint32_t p, bool k) {
    if (p < state_.size()) state_[p].kinematic = k;
}

void World::set_override(std::uint32_t p, const DVec3& pos, const Quat& rot) {
    if (p >= state_.size()) return;
    auto& s = state_[p];
    s.has_override = true;
    s.override_pos = pos;
    s.override_rot = rot;
    if (s.body != kNoBody && s.kinematic) physics_.move_kinematic(s.body, pos, rot, 1.f / 60.f);
}

bool World::placement_transform(std::uint32_t p, DVec3& pos, Quat& rot, float& scale) const {
    if (!rev_ || p >= state_.size()) return false;
    transform_of(p, pos, rot, scale);
    return true;
}

void World::transform_of(std::uint32_t p, DVec3& pos, Quat& rot, float& scale) const {
    const auto& s = state_[p];
    const auto& pl = rev_->placements[p];
    if (s.has_preview) {
        pos = s.preview_pos;
        rot = s.preview_rot;
        scale = s.preview_scale;
        return;
    }
    pos = s.has_override ? s.override_pos : pl.position;
    rot = s.has_override ? s.override_rot : pl.rotation;
    scale = pl.scale;
}

void World::rebuild_body(std::uint32_t p) {
    auto& s = state_[p];
    if (s.body == kNoBody) return;
    physics_.remove(s.body);
    s.body = kNoBody;
    pending_bodies_.insert(p);  // re-created by update() from the effective transform
}

void World::set_preview(std::uint32_t p, const DVec3& pos, const Quat& rot, float scale, bool rebuild_collision) {
    if (!rev_ || p >= state_.size() || !(scale > 0.f)) return;
    auto& s = state_[p];
    s.has_preview = true;
    s.preview_pos = pos;
    s.preview_rot = rot.normalized();
    s.preview_scale = scale;
    if (rebuild_collision) rebuild_body(p);
}

void World::clear_preview(std::uint32_t p) {
    if (!rev_ || p >= state_.size() || !state_[p].has_preview) return;
    state_[p].has_preview = false;
    rebuild_body(p);
}

std::uint32_t World::placement_body(std::uint32_t p) const { return p < state_.size() ? state_[p].body : kNoBody; }

std::optional<double> World::surface_below(const DVec3& from, float max_dist, const std::vector<std::uint32_t>& ignore) const {
    std::vector<std::uint32_t> bodies;
    for (auto p : ignore)
        if (auto body = placement_body(p); body != kNoBody) bodies.push_back(body);
    RayHit hit;
    if (!physics_.raycast_static(from, Vec3{0.f, -max_dist, 0.f}, hit, bodies)) return std::nullopt;
    return hit.point.y;
}

std::uint32_t World::pick(const DVec3& origin, const Vec3& dir, float max_dist) const {
    // V1.5 Studio: exact collision geometry first, then oriented local bounds for placements without a body.
    // (V1.4 ranked bounding spheres by their centre's projection, so large terrain tiles beat the building
    // under the cursor.)
    if (!rev_) return kNoBody;
    std::uint32_t best = kNoBody;
    float best_t = max_dist;
    RayHit hit;
    if (physics_.raycast(origin, dir * max_dist, hit, false) && (hit.user & ~0xffffffffull) == kPlacementUserTag) {
        auto p = std::uint32_t(hit.user & 0xffffffffull);
        if (p < state_.size()) {
            best = p;
            best_t = float(hit.distance);
        }
    }
    for (std::uint32_t p = 0; p < state_.size(); ++p) {
        if (!state_[p].render_refs || state_[p].body != kNoBody) continue;  // bodies were ray-cast exactly above
        const auto& pl = rev_->placements[p];
        const auto& asset = rev_->assets[pl.asset];
        DVec3 pos;
        Quat rot;
        float scale;
        transform_of(p, pos, rot, scale);
        if (!asset.has_bounds || !(scale > 0) || asset.base_terrain) continue;  // a region's box would swallow every ray
        const Quat inv = rot.conjugate();
        const Vec3 o = inv.rotate(Vec3(origin - pos)) * (1.f / scale);
        const Vec3 d = inv.rotate(dir) * (1.f / scale);  // same ray parameter as world space
        float t0 = 0.f, t1 = best_t;
        const float oo[3] = {o.x, o.y, o.z}, dd[3] = {d.x, d.y, d.z};
        const float lo[3] = {asset.bounds.min.x, asset.bounds.min.y, asset.bounds.min.z};
        const float hi[3] = {asset.bounds.max.x, asset.bounds.max.y, asset.bounds.max.z};
        bool miss = false;
        for (int k = 0; k < 3 && !miss; ++k) {
            if (std::fabs(dd[k]) < 1e-12f) {
                miss = oo[k] < lo[k] || oo[k] > hi[k];
                continue;
            }
            float a = (lo[k] - oo[k]) / dd[k], b = (hi[k] - oo[k]) / dd[k];
            if (a > b) std::swap(a, b);
            t0 = std::max(t0, a);
            t1 = std::min(t1, b);
            miss = t0 > t1;
        }
        if (!miss && t0 < best_t) {
            best_t = t0;
            best = p;
        }
    }
    return best;
}

std::vector<std::uint32_t> World::placements_in_cell(std::int32_t x, std::int32_t z) const {
    auto it = cells_.find(cell_key(x, z));
    return it == cells_.end() ? std::vector<std::uint32_t>{} : it->second.members;
}

}  // namespace bm
