#include "AssetManager.hpp"

#include <algorithm>

namespace bm {

const char* load_state_name(LoadState s) {
    switch (s) {
        case LoadState::Unloaded: return "unloaded";
        case LoadState::Queued: return "queued";
        case LoadState::Loading: return "loading";
        case LoadState::Ready: return "ready";
        case LoadState::Failed: return "failed";
    }
    return "?";
}

namespace {
constexpr std::uint64_t kRetireFrames = 4;       // frames in flight + margin before dropping old textures
constexpr std::uint64_t kIdleEvictFrames = 900;  // unreferenced resources are dropped after ~15 s at 60 Hz
int level_for_distance(float d) {
    if (d < 35.f) return 0;
    if (d < 100.f) return 1;
    if (d < 240.f) return 2;
    return 3;
}
}  // namespace

AssetManager::AssetManager(const RevisionStore& store, Renderer* renderer, int threads) : store_(store), renderer_(renderer) {
    threads = std::max(1, std::min(threads, 4));
    for (int i = 0; i < threads; ++i) threads_.emplace_back([this] { worker(); });
}

AssetManager::~AssetManager() {
    {
        std::lock_guard lock(mutex_);
        stop_ = true;
        queue_.clear();
    }
    cv_.notify_all();
    for (auto& t : threads_) t.join();
}

void AssetManager::set_revision(std::shared_ptr<const Revision> rev) {
    rev_ = std::move(rev);
    // Materials are rebuilt for the new revision; GPU objects of the previous one are released when
    // their last reference (draw lists of this frame, retiring list) goes away.
    for (auto& m : materials_)
        if (m.gpu) retiring_.push_back({nullptr, frame_});
    materials_.assign(rev_ ? rev_->materials.size() : 0, MaterialEntry{});
}

void AssetManager::enqueue(Job job) {
    std::string key = job.kind == Kind::Texture ? texture_key(job.digest, job.first_mip) : job.digest + (job.kind == Kind::Mesh ? "#m" : "#c");
    {
        std::lock_guard lock(mutex_);
        wanted_[key] = 1;
        queue_.push_back(std::move(job));
    }
    cv_.notify_one();
}

bool AssetManager::still_wanted(const Job& j) {
    std::string key = j.kind == Kind::Texture ? texture_key(j.digest, j.first_mip) : j.digest + (j.kind == Kind::Mesh ? "#m" : "#c");
    auto it = wanted_.find(key);
    return it != wanted_.end() && it->second > 0;
}

void AssetManager::worker() {
    for (;;) {
        Job job;
        {
            std::unique_lock lock(mutex_);
            cv_.wait(lock, [&] { return stop_ || !queue_.empty(); });
            if (stop_) return;
            auto best = std::min_element(queue_.begin(), queue_.end(), [](const Job& a, const Job& b) { return a.priority < b.priority; });
            job = std::move(*best);
            queue_.erase(best);
            if (!still_wanted(job)) {  // obsolete request: cancelled before it started
                Result r;
                r.job = job;
                r.error = "cancelled";
                done_.push_back(std::move(r));
                continue;
            }
            ++active_jobs_;
        }
        Result r;
        r.job = job;
        try {
            if (job.kind == Kind::Collision && collision_delay_ms > 0)
                std::this_thread::sleep_for(std::chrono::milliseconds(collision_delay_ms.load()));
            Bytes payload = store_.read_object(job.digest);
            r.bytes = payload.size();
            if (job.kind == Kind::Mesh) {
                r.mesh = std::make_unique<MeshData>(parse_mesh(payload));
            } else if (job.kind == Kind::Collision) {
                CollisionData c = parse_col1(payload);
                r.surface = c.surface;
                r.shape = PhysicsWorld::build_shape(c);
            } else {
                r.image = std::make_unique<DdsImage>(parse_dds(payload, job.first_mip));
                r.bytes = r.image->data.size();
            }
            r.ok = true;
        } catch (const std::exception& e) {
            r.error = e.what();
        }
        {
            std::lock_guard lock(mutex_);
            done_.push_back(std::move(r));
            --active_jobs_;
        }
    }
}

MeshEntry& AssetManager::acquire_mesh(const std::string& digest, float priority) {
    auto& e = meshes_[digest];
    ++e.refs;
    e.priority = std::min(e.priority, priority);
    e.last_used_frame = frame_;
    if (e.state == LoadState::Queued && e.refs == 1) {  // re-acquired before the job ran: keep it wanted
        std::lock_guard lock(mutex_);
        wanted_[digest + "#m"] = 1;
    }
    if (e.state == LoadState::Unloaded) {
        e.state = LoadState::Queued;
        enqueue({Kind::Mesh, digest, 0, priority});
    }
    return e;
}

void AssetManager::release_mesh(const std::string& digest) {
    auto it = meshes_.find(digest);
    if (it == meshes_.end() || it->second.refs == 0) return;
    if (--it->second.refs == 0 && it->second.state == LoadState::Queued) {
        std::lock_guard lock(mutex_);
        wanted_[digest + "#m"] = 0;
    }
}

MeshEntry* AssetManager::mesh(const std::string& digest) {
    auto it = meshes_.find(digest);
    return it == meshes_.end() ? nullptr : &it->second;
}

CollisionEntry& AssetManager::acquire_collision(const std::string& digest, float priority) {
    auto& e = collisions_[digest];
    ++e.refs;
    e.priority = std::min(e.priority, priority);
    e.last_used_frame = frame_;
    if (e.state == LoadState::Queued && e.refs == 1) {  // re-acquired before the job ran: keep it wanted
        std::lock_guard lock(mutex_);
        wanted_[digest + "#c"] = 1;
    }
    if (e.state == LoadState::Unloaded) {
        e.state = LoadState::Queued;
        enqueue({Kind::Collision, digest, 0, priority * 0.5f});  // collision outranks visuals at equal distance
    }
    return e;
}

void AssetManager::release_collision(const std::string& digest) {
    auto it = collisions_.find(digest);
    if (it == collisions_.end() || it->second.refs == 0) return;
    if (--it->second.refs == 0 && it->second.state == LoadState::Queued) {
        std::lock_guard lock(mutex_);
        wanted_[digest + "#c"] = 0;
    }
}

CollisionEntry* AssetManager::collision(const std::string& digest) {
    auto it = collisions_.find(digest);
    return it == collisions_.end() ? nullptr : &it->second;
}

const GpuMaterial* AssetManager::material(std::uint32_t index) {
    if (!renderer_ || index >= materials_.size()) return nullptr;
    auto& m = materials_[index];
    if (!m.gpu) m.gpu = renderer_->create_material(rev_->materials[index], nullptr, nullptr, nullptr);
    return m.gpu.get();
}

void AssetManager::touch_material(std::uint32_t index, float distance) {
    if (index < materials_.size()) materials_[index].nearest = std::min(materials_[index].nearest, distance);
}
void AssetManager::acquire_material(std::uint32_t index) {
    if (index < materials_.size()) ++materials_[index].refs;
}
void AssetManager::release_material(std::uint32_t index) {
    if (index < materials_.size() && materials_[index].refs) --materials_[index].refs;
}

void AssetManager::update_textures(std::uint64_t frame) {
    if (!renderer_ || !rev_) return;
    stats_.texture_pressure = stats_.texture_bytes + stats_.texture_retiring_bytes > budgets_.textures;
    stats_.fallback_materials = 0;
    auto request = [&](const std::string& digest, int level) {
        if (digest.empty()) return true;
        auto key = texture_key(digest, std::uint32_t(level));
        auto& t = textures_[key];
        if (t.state == LoadState::Unloaded) {
            t.state = LoadState::Queued;
            t.first_mip = std::uint32_t(level);
            enqueue({Kind::Texture, digest, std::uint32_t(level), level >= 3 ? 0.f : float(3 - level) * 40.f});
        }
        return t.state == LoadState::Ready || t.state == LoadState::Failed;
    };
    auto drop_level = [&](const MaterialDef& def, int level) {
        if (level < 0) return;
        for (const auto* d : {&def.tex_base, &def.tex_normal, &def.tex_orm}) {
            if (d->empty()) continue;
            auto key = texture_key(*d, std::uint32_t(level));
            auto it = textures_.find(key);
            if (it == textures_.end()) continue;
            // Keep it if another material still binds the same texture at the same level.
            bool shared = false;
            for (size_t k = 0; k < materials_.size() && !shared; ++k) {
                const auto& other = rev_->materials[k];
                if ((materials_[k].resident_level == level || materials_[k].pending_level == level) &&
                    (other.tex_base == *d || other.tex_normal == *d || other.tex_orm == *d) && &other != &def)
                    shared = true;
            }
            if (shared) continue;
            if (it->second.gpu) retiring_.push_back({it->second.gpu, frame});
            if (it->second.state == LoadState::Queued) {
                std::lock_guard lock(mutex_);
                wanted_[key] = 0;
            }
            textures_.erase(it);
        }
    };
    for (size_t i = 0; i < materials_.size(); ++i) {
        auto& m = materials_[i];
        const auto& def = rev_->materials[i];
        bool textured = !def.tex_base.empty() || !def.tex_normal.empty() || !def.tex_orm.empty();
        if (!textured || !m.gpu) {
            m.nearest = 1e9f;
            continue;
        }
        int want = m.refs ? level_for_distance(m.nearest) : -1;
        if (want >= 0 && stats_.texture_pressure && m.nearest > 35.f) want = std::min(want + 1, 4);
        m.desired_level = want;
        m.nearest = 1e9f;
        if (want < 0) {
            if (m.resident_level >= 0) {
                renderer_->update_material_textures(*m.gpu, nullptr, nullptr, nullptr);
                drop_level(def, m.resident_level);
                m.resident_level = -1;
            }
            if (m.pending_level >= 0) { drop_level(def, m.pending_level); m.pending_level = -1; }
            continue;
        }
        if (m.resident_level < 0 && m.refs) ++stats_.fallback_materials;
        if (want == m.resident_level) {
            if (m.pending_level >= 0 && m.pending_level != want) { drop_level(def, m.pending_level); m.pending_level = -1; }
            continue;
        }
        // Progressive residency: with nothing resident yet, fetch a small mip first (fast, tiny) so
        // surfaces do not stay on constant fallbacks, then refine to the wanted level.
        if (m.resident_level < 0 && want < 3) want = 3;
        if (m.pending_level != want) {
            if (m.pending_level >= 0) drop_level(def, m.pending_level);
            m.pending_level = want;
        }
        bool ready = request(def.tex_base, want) & request(def.tex_normal, want) & request(def.tex_orm, want);
        if (ready) {
            auto get = [&](const std::string& d) -> std::shared_ptr<GpuTexture> {
                if (d.empty()) return nullptr;
                return textures_[texture_key(d, std::uint32_t(want))].gpu;
            };
            renderer_->update_material_textures(*m.gpu, get(def.tex_base), get(def.tex_normal), get(def.tex_orm));
            int old = m.resident_level;
            m.resident_level = want;
            m.pending_level = -1;
            drop_level(def, old);
        }
    }
    // Retire replaced textures only after frames in flight have completed. Their bytes stay counted
    // until then, so replacement overlap is part of the budget.
    stats_.texture_retiring_bytes = 0;
    retiring_.erase(std::remove_if(retiring_.begin(), retiring_.end(), [&](const Retiring& r) { return frame >= r.frame + kRetireFrames; }),
                    retiring_.end());
    for (const auto& r : retiring_)
        if (r.tex) stats_.texture_retiring_bytes += r.tex->bytes;
}

void AssetManager::update(std::uint64_t frame, bool allow_speculative) {
    frame_ = frame;
    (void)allow_speculative;
    std::uint64_t uploaded = 0;
    // Integrate finished work, bounded by the upload budget (cancelled/failed results are free).
    for (;;) {
        Result r;
        {
            std::lock_guard lock(mutex_);
            if (done_.empty()) break;
            if (uploaded >= budgets_.upload_per_frame && done_.front().ok) break;
            r = std::move(done_.front());
            done_.pop_front();
        }
        const Job& j = r.job;
        if (j.kind == Kind::Mesh) {
            auto it = meshes_.find(j.digest);
            if (it == meshes_.end()) continue;
            auto& e = it->second;
            if (!r.ok || e.refs == 0) {
                if (!r.ok && r.error != "cancelled") {
                    e.state = LoadState::Failed;
                    e.error = r.error;
                    BM_WARN("mesh %s failed: %s", j.digest.substr(0, 12).c_str(), r.error.c_str());
                } else if (e.refs > 0) {  // cancelled, then wanted again
                    e.state = LoadState::Queued;
                    enqueue({Kind::Mesh, j.digest, 0, j.priority});
                } else if (e.refs > 0) {  // cancelled, then wanted again
                    e.state = LoadState::Queued;
                    enqueue({Kind::Collision, j.digest, 0, j.priority});
                } else {
                    e.state = LoadState::Unloaded;
                    ++stats_.cancelled;
                }
                continue;
            }
            try {
                e.bytes = r.mesh->vertices.size() * sizeof(MeshVertex) + r.mesh->indices.size() * 4;
                if (renderer_) e.gpu = renderer_->create_mesh(*r.mesh, j.digest.substr(0, 12));  // CPU copy freed here
                e.state = LoadState::Ready;
                uploaded += e.bytes;
            } catch (const std::exception& ex) {
                e.state = LoadState::Failed;
                e.error = ex.what();
            }
        } else if (j.kind == Kind::Collision) {
            auto it = collisions_.find(j.digest);
            if (it == collisions_.end()) continue;
            auto& e = it->second;
            if (!r.ok || e.refs == 0) {
                if (!r.ok && r.error != "cancelled") {
                    e.state = LoadState::Failed;
                    e.error = r.error;
                    BM_WARN("collision %s failed: %s", j.digest.substr(0, 12).c_str(), r.error.c_str());
                } else {
                    e.state = LoadState::Unloaded;
                    ++stats_.cancelled;
                }
                continue;
            }
            e.shape = r.shape;
            e.surface = r.surface;
            e.bytes = r.bytes;
            e.state = LoadState::Ready;
        } else {
            auto key = texture_key(j.digest, j.first_mip);
            auto it = textures_.find(key);
            if (it == textures_.end()) {
                ++stats_.cancelled;
                continue;
            }
            auto& t = it->second;
            if (!r.ok) {
                t.state = LoadState::Failed;
                t.error = r.error;
                if (r.error != "cancelled") BM_WARN("texture %s failed: %s", j.digest.substr(0, 12).c_str(), r.error.c_str());
                continue;
            }
            try {
                if (renderer_) t.gpu = renderer_->create_texture(*r.image, j.digest.substr(0, 12), j.first_mip);
                t.bytes = r.bytes;
                t.state = LoadState::Ready;
                uploaded += r.bytes;
            } catch (const std::exception& ex) {
                t.state = LoadState::Failed;
                t.error = ex.what();
            }
        }
    }
    stats_.uploaded_last_frame = uploaded;
    update_textures(frame);

    // Accounting and eviction of unreferenced resources (LRU), over budget or idle for long.
    auto evict = [&](auto& map, std::uint64_t budget, std::uint64_t& total, bool& pressure) {
        total = 0;
        for (auto& [k, e] : map) if (e.state == LoadState::Ready) total += e.bytes;
        pressure = total > budget;
        std::vector<std::pair<std::uint64_t, std::string>> idle;
        for (auto& [k, e] : map)
            if (e.refs == 0 && (e.state == LoadState::Ready || e.state == LoadState::Failed || e.state == LoadState::Unloaded))
                idle.push_back({e.last_used_frame, k});
        std::sort(idle.begin(), idle.end());
        for (auto& [last, k] : idle) {
            auto& e = map[k];
            bool old = frame > last + kIdleEvictFrames;
            if (!(total > budget || old || e.state != LoadState::Ready)) continue;
            if (e.state == LoadState::Ready) {
                total -= e.bytes;
                ++stats_.evicted;
            }
            map.erase(k);
        }
    };
    bool dummy = false;
    evict(meshes_, budgets_.geometry, stats_.geometry_bytes, stats_.geometry_pressure);
    evict(collisions_, budgets_.collision, stats_.collision_bytes, dummy);

    stats_.texture_bytes = 0;
    stats_.meshes_ready = stats_.meshes_pending = stats_.meshes_failed = 0;
    stats_.collisions_ready = stats_.collisions_pending = stats_.collisions_failed = 0;
    stats_.textures_ready = stats_.textures_pending = stats_.textures_failed = 0;
    for (auto& [k, e] : meshes_) {
        e.priority = 1e9f;
        if (e.state == LoadState::Ready) ++stats_.meshes_ready;
        else if (e.state == LoadState::Failed) ++stats_.meshes_failed;
        else if (e.state != LoadState::Unloaded) ++stats_.meshes_pending;
    }
    for (auto& [k, e] : collisions_) {
        e.priority = 1e9f;
        if (e.state == LoadState::Ready) ++stats_.collisions_ready;
        else if (e.state == LoadState::Failed) ++stats_.collisions_failed;
        else if (e.state != LoadState::Unloaded) ++stats_.collisions_pending;
    }
    for (auto& [k, t] : textures_) {
        if (t.state == LoadState::Ready) { ++stats_.textures_ready; stats_.texture_bytes += t.bytes; }
        else if (t.state == LoadState::Failed) ++stats_.textures_failed;
        else ++stats_.textures_pending;
    }
    {
        std::lock_guard lock(mutex_);
        stats_.queue_depth = std::uint32_t(queue_.size()) + std::uint32_t(active_jobs_.load());
        // Forget cancellation flags for jobs that no longer exist anywhere.
        if (wanted_.size() > 8192) {
            for (auto it = wanted_.begin(); it != wanted_.end();) it = it->second == 0 ? wanted_.erase(it) : std::next(it);
        }
    }
}

std::vector<std::pair<std::string, const MeshEntry*>> AssetManager::debug_meshes() const {
    std::vector<std::pair<std::string, const MeshEntry*>> out;
    for (const auto& [k, e] : meshes_) out.push_back({k, &e});
    std::sort(out.begin(), out.end(), [](auto& a, auto& b) { return a.first < b.first; });
    return out;
}

void AssetManager::wait_idle(double timeout_s) {
    Stopwatch sw;
    while (sw.seconds() < timeout_s) {
        {
            std::lock_guard lock(mutex_);
            if (queue_.empty() && active_jobs_ == 0) return;
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(2));
    }
}

}  // namespace bm
